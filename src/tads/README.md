# tads

The decision layer of TADS: a ROS 2 node that turns anomaly reports into traceable,
verified actions using three cooperating LLM agents, two ChromaDB knowledge bases and
an optional web view of the agents' reasoning.

For the overall data flow see [docs/architecture.md](../../docs/architecture.md).

## Contents

| Path | Purpose |
|---|---|
| `tads/tads.py` | `TADSNode`: ROS/asyncio bridge, node parameters, tool definitions, case construction, publication of decisions |
| `tads/Utils/mission.py` | `MISSION_CONTEXT`: the mission narrative inserted into every agent prompt, including the definition of the two available actions |
| `tads/Utils/case.py` | Pydantic models `Problem`, `Solution`, `Outcome`, `Metadata`, `Case` |
| `tads/SemanticProcessingLayer/` | `StateEncoder` (embedding), `CaseRetriever`, `PromptGenerator`, `SemanticProcessingLayer` facade |
| `tads/MultiAgentCoordinationLayer/` | `models.py` (model configuration), `DecisionAgent`, `EvaluatorAgent`, `ActuatorAgent`, `MultiAgentCoordinationLayer` orchestration |
| `tads/KnowledgeLayer/` | `DocumentKnowledge` (PDF chunks), `CaseKnowledge` (cases), `KnowledgeLayer` facade |
| `tads/web/` | FastAPI server (`tads_web`) and HTML page that show agent events live, with history replay |
| `launch/tads.launch.py` | Starts `tads_node` under the node name `TADS` |

Executables: `tads_node` (`ros2 run tads tads_node`) and `tads_web` (`ros2 run tads tads_web`).

## ROS interface

| Direction | Name | Type |
|---|---|---|
| Subscribes | `/anomaly` | `tads_msgs/msg/Problem` |
| Publishes | `/decision` | `tads_msgs/msg/Decision` |

External: OpenAI API over HTTPS (requires `OPENAI_API_KEY`); HTTP POST of agent
events to the `event_url` parameter (default: the local web monitor).

### Parameters

| Parameter | Type | Default | Meaning |
|---|---|---|---|
| `mission` | string | `Mine detection` | Operative mission objective in the case |
| `system` | string | `Rover` | Platform name in the case |
| `location` | string | `Urban Forest` | Operating area in the case |
| `terrain` | string | `Uneven` | Terrain description in the case |
| `battery_level` | string | `100%` | Battery level in the case. The simulation has no battery model. Low values make the agents prefer `continueMission`. |
| `event_url` | string | `http://localhost:8000/event` (or `MCL_EVENT_URL`) | Where agent events are posted. Empty string disables posting. Unreachable servers are ignored silently. |

The anomaly's `anomaly_type` and `confidence` become the case's `sensor_event`
(`"<type> detected (detector confidence <x.xx>)"`).

### Environment variables

| Variable | Required | Meaning |
|---|---|---|
| `OPENAI_API_KEY` | yes | API key for the OpenAI client |
| `MCL_EVENT_URL` | no | Overrides the default of the `event_url` parameter |

## Processing model

1. The subscription callback runs in a two-thread `MultiThreadedExecutor`. It drops
   the message if a decision for the same `anomaly_type` is queued or in progress
   (log: `verworfen`), otherwise it enqueues it into an asyncio queue.
2. One worker coroutine in the main-thread event loop processes the queue serially.
   A failing decision is logged (`Entscheidung fehlgeschlagen`) and does not stop the
   worker.
3. `SemanticProcessingLayer.generate_prompt(case)` embeds the case with
   `all-MiniLM-L6-v2`, retrieves up to three similar cases (distance < 0.5) and renders
   the prompt.
4. `MultiAgentCoordinationLayer.run(prompt)` executes decision → evaluation →
   actuation with up to ten decision revisions when the evaluator rejects.
5. The actuator's `action` and `arguments` are published as `Decision`; decision,
   evaluation and action are logged.

Latency per anomaly is typically 20 s to 2 min.

## Agents and models

Model IDs and reasoning efforts are defined once in
`tads/MultiAgentCoordinationLayer/models.py`:

| Agent | Default model | Effort | Output type | Tools |
|---|---|---|---|---|
| `DecisionAgent` | `gpt-6.2-sol` | `high` | `DecisionOutputCOT` (`action`, `arguments`, `reasoning`, `steps`) | none; sees the tool list as text |
| `EvaluatorAgent` | `gpt-6.2-sol` | `medium` | `EvaluationOutputCoVE` (`status`, `detail`, `citations`, `steps`) | `document_lookup(query)` |
| `ActuatorAgent` | `gpt-6.1-terra` | `low` | `ActionOutput` (`action`, `arguments`, `detail`) | `navigateTo(location)`, `continueMission()` |

`configure_openai()` registers a shared `AsyncOpenAI` client and selects the Responses
API, which GPT-6 models require for tool calling. `temperature`/`top_p` are not set.
Chain of thought (`cot`) and chain of verification (`cove`) are enabled by default in
`tads.py` and switch the output models to their simpler variants when disabled.

Overriding models:

```python
MultiAgentCoordinationLayer(
    tools=[...],
    knowledge_layer=KnowledgeLayer(),
    mission_context=MISSION_CONTEXT,
    decision_model="gpt-6.2-astra",   # highest quality for the decision only
    actuator_model="gpt-6-luna",      # cheapest for the actuator
)
```

### Actions (tools)

Both tools are defined in `TADSNode.__init__` as closures so they can log through the
node:

| Tool | Signature | Semantics |
|---|---|---|
| `navigateTo` | `(location: Literal["A","B","C","D"]) -> str` | Send the rover to a coordination point. Executed by `action_interface`. |
| `continueMission` | `() -> str` | Keep the current route. `action_interface` treats it as a no-op; `rover_square_nav` resumes. |

The mission context names both actions and tells the agents when to prefer continuing.
Adding an action means: define a new `@function_tool`, pass it in the `tools` list,
mention it in `MISSION_CONTEXT`, and add a handler in `action_interface`.

## Knowledge Layer

| Class | Database | Embedding | Notes |
|---|---|---|---|
| `DocumentKnowledge` | `src/Document_Knowledge_Layer.db` | `BAAI/bge-base-en-v1.5` | `ingest_pdfs(directory)` splits PDFs into 300-token chunks (100 overlap) with `source`/`page` metadata; `similarity_search(query, k)` returns `DocumentChunk`s |
| `CaseKnowledge` | `src/Case_Based_Memory_Layer.db` | caller-provided (`all-MiniLM-L6-v2`) | `add_case(case, vector)`, `similarity_search(vector, threshold, k)` |

Paths are relative to the working directory of the process. The directories are
created on first use and ignored by git. Ingesting documents is a manual step:

```python
from tads.KnowledgeLayer.knowledge_layer import KnowledgeLayer
KnowledgeLayer().ingest_documents("/path/to/pdfs")
```

Nothing writes cases at runtime yet; `add_case` is available for closing that loop.

## Web monitor

`tads/web/server.py` is a FastAPI app:

| Route | Purpose |
|---|---|
| `GET /` | The monitor page (`index.html`): one entry per agent step with time, agent, metadata and message; connection status; auto-reconnect |
| `WS /ws` | Streams events to browsers; on connect the buffered history (last 500 events) is replayed first |
| `POST /event` | Accepts `{agent, message, meta}` from the coordination layer, stamps it with `time`, buffers and broadcasts it |
| `GET /events` | The buffer as JSON, for debugging |

```bash
ros2 run tads tads_web                      # http://127.0.0.1:8000
ros2 run tads tads_web --host 0.0.0.0 --port 9000
```

The TADS node posts to `http://localhost:8000/event` unless `event_url` or
`MCL_EVENT_URL` say otherwise. If no server is listening the POST fails instantly and
is ignored, so the monitor can be started or stopped at any time.

## Development notes

- Source files in this package use CRLF line endings (`multi_agent_coordination_layer.py`
  is mixed). Preserve them when editing to keep diffs readable.
- `python3 -m py_compile` and a construction test without network calls (set a dummy
  `OPENAI_API_KEY`) are the quickest checks after changing agents or prompts. The
  agents build eagerly in `TADSNode.__init__`, so a prompt or schema error fails at
  node start, not at the first anomaly.
- `tiktoken`'s `o200k_base` encoding is used for the chunk statistics printed during
  PDF ingestion; it matches the tokenizer of the GPT-6 family.
