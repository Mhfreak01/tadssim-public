# Architecture

This document describes how the TADS workspace is put together: the ROS 2 interfaces
between the packages, the internal layers of the decision node, and the timing and
failure behaviour that follow from them. For installation and day-to-day operation see
the [top-level README](../README.md) and [operations.md](operations.md).

## 1. Layered view

TADS follows a three-layer design. Each layer is a separate ROS 2 package with a narrow
interface to its neighbours.

| Layer | Package | Responsibility |
|---|---|---|
| Operational Interface Layer | `operational_interface_layer` | Sensing (camera → anomaly) and actuation (decision → Nav2 goal) |
| Decision layer | `tads` | Semantic processing, multi-agent coordination, knowledge bases |
| Platform | `ros2_rover` (submodule), `rover_square_nav`, `waypoint_navigator` | Simulation, localization, navigation, scripted drives |

The layers communicate only through two custom messages (`tads_msgs/Problem`,
`tads_msgs/Decision`) and the standard Nav2 action `nav2_msgs/action/NavigateToPose`.

## 2. ROS 2 interface map

### Nodes

| Node name | Package / executable | Subscribes | Publishes / calls |
|---|---|---|---|
| `/anomaly_detector` | `operational_interface_layer` / `anomaly_detector_node` | `/camera/image_raw` (`sensor_msgs/Image`, best effort) | `/anomaly` (`tads_msgs/Problem`, reliable) |
| `/TADS` (class name `tads_node`) | `tads` / `tads_node` | `/anomaly` | `/decision` (`tads_msgs/Decision`); OpenAI API over HTTPS; HTTP POST of agent events to the `event_url` parameter (default: local `tads_web` monitor) |
| `/action_interface` | `operational_interface_layer` / `action_interface_node` | `/decision` | Action client `/navigate_to_pose` |
| `/square_nav` (class name `multi_goal_nav`) | `rover_square_nav` / `square_nav` | `/anomaly`, `/decision`, TF | Action client `/navigate_to_pose`; services `/lifecycle_manager_navigation/is_active`, `/controller_server/set_parameters` |
| `/waypoint_navigator` | `waypoint_navigator` / `waypoint_navigator` | – | `nav2_simple_commander` (`/follow_waypoints`) |

The camera topic is produced by the ASUS Xtion plugin in the rover description of the
submodule (`rover_description/urdf/sensors/asus_xtion.urdf.xacro`).

### Messages

`tads_msgs/Problem` (sensor layer → decision layer):

| Field | Type | Meaning |
|---|---|---|
| `anomaly_type` | `string` | Class name from the detector (`landmines`, `person`, `vehicle`) or any free text when published by hand |
| `confidence` | `float32` | Detector confidence in `[0, 1]` |

`tads_msgs/Decision` (decision layer → actuation):

| Field | Type | Meaning |
|---|---|---|
| `action_name` | `string` | `navigateTo`, `continueMission`, or `No action taken` when the actuator produced no output |
| `params` | `string` | Free-form argument string from the actuator agent, e.g. `A`, `Point B`, `location='C'`; the action interface extracts the letter |

The field comments inside the `.msg` files are outdated (they describe an earlier
design); the table above is authoritative.

### Coordination points

The four navigation targets are hard-coded in `action_interface` in the `map` frame
and coincide with the default square of `rover_square_nav` (origin `(0,0)`, side 10 m):

| Point | x [m] | y [m] |
|---|---|---|
| A | 0 | 0 |
| B | 0 | 10 |
| C | 10 | 10 |
| D | 10 | 0 |

## 3. Sequence of one anomaly

```
camera ──► anomaly_detector ──► /anomaly ──┬──► TADS node ──► /decision ──┬──► action_interface ──► Nav2
                                           │                              │
                                           └──► square_nav (pause)        └──► square_nav (resume / hand over)
```

1. **Detection.** `anomaly_detector` limits inference to `max_fps`, discards
   detections below `min_confidence` and publishes at most one `Problem` per class per
   `anomaly_cooldown`. Only classes containing `landmines`, or equal to `person` or
   `vehicle`, are reported.
2. **Pause.** `square_nav` receives the same `/anomaly` message, cancels the active
   Nav2 goal (not counted as failed) and stops sending goals. It ignores further
   anomalies while paused.
3. **Case construction.** The TADS node's ROS callback drops the message if a decision
   for the same `anomaly_type` is already queued or running; otherwise it hands the
   message to an asyncio worker. The worker builds a `Problem` case model (see §4.1)
   from the message and the node parameters.
4. **Prompt generation.** The Semantic Processing Layer embeds the case, retrieves up
   to three similar cases from the case base and renders a prompt with a
   `[PREVIOUS CASES]` and a `[CURRENT PROBLEM]` section.
5. **Agent pipeline.** The Multi-Agent Coordination Layer runs decision → evaluation
   (→ revised decision, up to ten rounds) → actuation (see §4.2).
6. **Publication.** The actuator's `action` and `arguments` are published as a
   `Decision`. The decision, evaluation and action are logged by the node.
7. **Execution.** `action_interface` queues the command and, for `navigateTo`, sends a
   `NavigateToPose` goal; `continueMission` is a no-op. `square_nav` re-sends its
   interrupted goal on `continueMission` (and ignores anomalies for its own
   `anomaly_cooldown`), or ends its route on any other action so that the two
   navigation clients never compete for Nav2.

Typical latency between `/anomaly` and `/decision` is 20 s to 2 min, dominated by the
three model calls (high reasoning effort on the decision agent, document lookups in the
evaluator).

## 4. The `tads` package internals

```
tads/
├── tads.py                      ROS node, asyncio bridge, tool definitions
├── Utils/
│   ├── case.py                  Pydantic models: Problem, Solution, Outcome, Metadata, Case
│   └── mission.py               MISSION_CONTEXT text prepended to every agent prompt
├── SemanticProcessingLayer/
│   ├── state_encoder.py         Problem → embedding (SentenceTransformer all-MiniLM-L6-v2)
│   ├── case_retriever.py        Embedding → similar Case objects (via KnowledgeLayer)
│   ├── prompt_generator.py      Cases + problem → prompt text
│   └── semantic_processing_layer.py  Facade: generate_prompt(problem) → (prompt, vector)
├── MultiAgentCoordinationLayer/
│   ├── models.py                Model IDs, reasoning efforts, OpenAI client setup
│   ├── decision_agent.py        DecisionAgent (chain of thought)
│   ├── evaluator_agent.py       EvaluatorAgent (chain of verification, document_lookup tool)
│   ├── actuator_agent.py        ActuatorAgent (function calling with the CPS tools)
│   └── multi_agent_coordination_layer.py  Orchestration and web events
├── KnowledgeLayer/
│   ├── document_knowledge.py    PDF ingestion and semantic search (ChromaDB, bge-base-en-v1.5)
│   ├── case_knowledge.py        Case storage and similarity search (ChromaDB)
│   └── knowledge_layer.py       Facade over both
└── web/
    ├── server.py                FastAPI: GET /, WS /ws, POST /event
    └── index.html               Minimal live log of agent events
```

### 4.1 Case model

A `Case` is the unit of experience in the case base. Its `Problem` part is what the
rover perceives; the remaining parts describe what was done and how it turned out.

| Model | Fields |
|---|---|
| `Problem` | `mission`, `system`, `location`, `terrain`, `sensor_event`, `battery_level` (all strings) |
| `Solution` | `action_taken`, `reasoning` |
| `Outcome` | `mission_status`, `time_penalty`, `energy_usage`, `safety_impact` |
| `Metadata` | `timestamp`, `agent_id`, `environment` |
| `Case` | `case_id` (UUID), `problem`, `solution`, `outcome`, `metadata` |

`Problem.as_embedding_input()` flattens the problem into one line
(`MISS: ..., SYS: ..., LOC: ..., TERR: ..., SENS_EV: ..., BATT: ...`); that line is what
gets embedded and compared. At runtime the TADS node fills `sensor_event` with
`"<anomaly_type> detected (detector confidence <x.xx>)"` and the other fields from its
parameters.

### 4.2 Multi-Agent Coordination Layer

`MultiAgentCoordinationLayer.run(prompt)` executes the following loop:

```
decision  = DecisionAgent(prompt)                      # action, arguments, reasoning[, steps]
eval      = EvaluatorAgent(decision.reasoning)         # status, detail, citations[, steps]
tries = 0
while eval.status != "accepted" and tries < 10:
    decision = DecisionAgent(prompt + previous action + eval.detail)
    eval     = EvaluatorAgent(decision.reasoning)
    tries += 1
action    = ActuatorAgent("Action: ...\nArguments: ...")  # calls a tool, returns ActionOutput
```

| Agent | Input | Output model | Notes |
|---|---|---|---|
| Decision | System prompt with mission context, the rendered list of available tools and the case prompt | `DecisionOutputCOT` (`action`, `arguments`, `reasoning`, `steps[]`) or `DecisionOutput` without steps when `cot=False` | Instructed to select exactly one listed action |
| Evaluator | The decision's reasoning text | `EvaluationOutputCoVE` (`status`, `detail`, `citations`, `steps[]`) or `EvaluationOutput` when `cove=False` | Has one tool, `document_lookup(query)`, backed by the document knowledge base. Status is one of `accepted`, `normative_violation`, `feasibility_violation`; with no contradicting evidence it must default to `accepted` |
| Actuator | `Action: <name>\nArguments: <args>` | `ActionOutput` (`action`, `arguments`, `detail`) | Tools: `navigateTo(location: "A"|"B"|"C"|"D")`, `continueMission()`; both are closures over the ROS node defined in `tads.py` |

Every agent step is also posted as JSON (`agent`, `message`, `meta`) to the node's
`event_url` (default `http://localhost:8000/event`, the local `tads_web` monitor);
network errors are ignored so the pipeline never blocks on the UI. The monitor buffers
the last 500 events and replays them to newly connected browsers.

### 4.3 Model configuration

`models.py` is the single place that knows about OpenAI model IDs. It registers a
shared `AsyncOpenAI` client with the Agents SDK, selects the Responses API (required
for tool calling on GPT-6 models) and builds `ModelSettings` with `reasoning.effort`
per agent. Overrides:

```python
MultiAgentCoordinationLayer(
    tools=[...], knowledge_layer=kl, mission_context=MISSION_CONTEXT,
    model="gpt-6.2-sol",             # one model for all agents, or
    decision_model="gpt-6.2-astra",  # per-agent, takes precedence over `model`
    evaluator_model=None,
    actuator_model="gpt-6-luna",
)
```

### 4.4 Knowledge Layer

Two ChromaDB persistent collections, opened relative to the current working directory
of the node:

| Collection | Path | Embedding | Content |
|---|---|---|---|
| `DocumentKnowledge` | `src/Document_Knowledge_Layer.db` | `BAAI/bge-base-en-v1.5` (computed by Chroma) | 300-token chunks of PDF pages with `source` and `page` metadata, produced by `ingest_pdfs(directory)` |
| `CaseKnowledge` | `src/Case_Based_Memory_Layer.db` | Vector supplied by the caller (`all-MiniLM-L6-v2` from the state encoder) | One document per case, the full case as flat metadata |

`search_cases` returns cases whose distance is below `distance_threshold` (default 0.5),
at most `k` (default 3). ChromaDB rewrites the SQLite files on every open, which is
why the directories are not tracked in git. The current code never calls `add_case`
at runtime; see the known gaps in the README.

### 4.5 Threading model of the TADS node

`tads.py` runs a `MultiThreadedExecutor` (two threads) in a daemon thread for ROS
callbacks and an asyncio event loop in the main thread for the agent pipeline. The
subscription callback only enqueues the message via `loop.call_soon_threadsafe`; a
single worker coroutine processes the queue serially, so decisions never overlap.
Exceptions inside one decision are logged and do not stop the worker.

## 5. Navigation clients

Two packages send goals to Nav2; the design ensures only one of them is active at a
time.

- **`rover_square_nav`** is the test driver. Before the first goal it waits until the
  action server is reachable, the lifecycle manager reports active and the TF
  `map -> base_link` exists. Rejected goals are retried after `goal_retry_delay` up to
  `max_goal_retries` times, because in Nav2 Humble a rejection only means the
  `bt_navigator` is not active yet. It sets the goal tolerance on the controller
  server's goal-checker plugin and reacts to `/anomaly` and `/decision` as described in
  §3.
- **`action_interface`** executes agent decisions. Commands are queued and executed one
  at a time; a `navigateTo` goal must finish (succeeded, aborted or cancelled) before
  the next command starts.
- **`waypoint_navigator`** is an older, self-contained drive that uses
  `BasicNavigator.followWaypoints` and does not listen to anomalies. It is not part of
  the standard launch sequence.

## 6. Simulation stack (submodule)

`ros2_rover` `forest.launch.py` starts Gazebo with `worlds/forest.world`, spawns the
rover with its controllers, and brings up RTAB-Map (`rgbd_odometry`, `rtabmap`,
`rtabmap_viz`), the `robot_localization` EKF, Nav2 with
`rover_navigation/params/SmacHybrid_RPP.yaml` and RViz. The Nav2 goal checker is the
`SimpleGoalChecker` plugin named `goal_checker`, which is why `rover_square_nav` sets
`goal_checker.xy_goal_tolerance` rather than a bare parameter name.

Nav2 activation blocks until `map -> base_link` is available, and that transform is
produced by RTAB-Map once it has synchronized camera images and odometry. On a loaded
machine (WSL, several GUI processes, YOLO at full frame rate) this can take minutes,
and running the detector before Nav2 is active makes it slower. Start the perception
and decision nodes after the lifecycle manager reports active, or accept the delay.
