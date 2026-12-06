# TADS Simulation Workspace

**TADS** (Traceable Agentic Decision-Making System) is a ROS 2 workspace that couples a
simulated ground rover with an LLM-based multi-agent decision layer. The rover drives
through a Gazebo forest, a YOLO detector flags anomalies (landmines) in its camera
stream, and three cooperating OpenAI agents decide how the rover should react. Every
decision carries a reasoning trace and a verification record, so the behaviour of the
system can be audited after the fact.

| | |
|---|---|
| ROS distribution | ROS 2 Humble on Ubuntu 22.04 (native or WSL2) |
| Simulator | Gazebo Classic via `gazebo_ros` |
| Navigation | Nav2 (Smac Hybrid-A* planner, Regulated Pure Pursuit controller) |
| Localization | RTAB-Map visual SLAM + `robot_localization` EKF |
| Perception | Ultralytics YOLO, custom landmine weights |
| Decision layer | OpenAI Agents SDK, GPT-6 models, ChromaDB knowledge bases |
| Language | Python 3.10 (system interpreter of Ubuntu 22.04) |

## Table of contents

1. [System overview](#system-overview)
2. [Repository layout](#repository-layout)
3. [Installation](#installation)
4. [Running the system](#running-the-system)
5. [Configuration](#configuration)
6. [Testing without the detector](#testing-without-the-detector)
7. [Troubleshooting](#troubleshooting)
8. [Known gaps](#known-gaps)
9. [Further documentation](#further-documentation)

## System overview

```
            Gazebo forest world (ros2_rover)
                      │ /camera/image_raw
                      ▼
   ┌──────────────────────────────────┐
   │ operational_interface_layer      │
   │   anomaly_detector  (YOLO)       │──── /anomaly (tads_msgs/Problem) ────┐
   │   action_interface  (Nav2 client)│◄─── /decision (tads_msgs/Decision) ─┐│
   └──────────────────────────────────┘                                     ││
                      │ /navigate_to_pose                                   ││
                      ▼                                                     ▼│
                    Nav2                                  ┌───────────────────┴┐
                      ▲                                   │ tads (TADS node)   │
                      │ /navigate_to_pose                 │  Semantic Proc.    │
   ┌──────────────────┴───────────────┐                   │  Multi-Agent Coord.│
   │ rover_square_nav / waypoint_nav  │◄── /anomaly ──────│  Knowledge Layer   │
   │   scripted test drives           │◄── /decision ─────│  (OpenAI, ChromaDB)│
   └──────────────────────────────────┘                   └────────────────────┘
```

A full cycle looks like this:

1. The rover drives a scripted route (`rover_square_nav`) while the camera streams
   images.
2. `anomaly_detector` runs YOLO on the stream and publishes a throttled
   `tads_msgs/Problem` (type and confidence) on `/anomaly`.
3. `rover_square_nav` cancels its current goal and pauses. The TADS node builds a
   *case* from the message and the mission parameters, embeds it, looks up similar
   past cases and sends a prompt through the agent pipeline:
   **Decision Agent** proposes an action, **Evaluator Agent** verifies the reasoning
   against the document knowledge base (chain of verification), **Actuator Agent**
   turns the accepted action into a tool call.
4. The result is published as `tads_msgs/Decision` on `/decision`.
5. `action_interface` executes `navigateTo(A|B|C|D)` through Nav2;
   `continueMission` leaves the route untouched and `rover_square_nav` resumes.

The agents have exactly two actions: `navigateTo` with one of four fixed coordination
points and `continueMission`. The mission text that frames every prompt lives in
`src/tads/tads/Utils/mission.py`.

## Repository layout

| Path | Type | Purpose |
|---|---|---|
| [`src/tads`](src/tads/README.md) | ament_python | The decision layer: TADS ROS node, three agents, knowledge bases, optional web UI |
| [`src/tads_msgs`](src/tads_msgs/README.md) | ament_cmake | Message definitions `Problem` and `Decision` |
| [`src/operational_interface_layer`](src/operational_interface_layer/README.md) | ament_python | Perception (YOLO anomaly detector) and actuation (Nav2 action interface) |
| [`src/rover_square_nav`](src/rover_square_nav/README.md) | ament_python | Scripted square test drive that waits for Nav2 and reacts to anomalies and decisions |
| [`src/waypoint_navigator`](src/waypoint_navigator/README.md) | ament_python | Legacy five-waypoint drive via `nav2_simple_commander`; ships the forest occupancy map |
| `src/ros2_rover` | git submodule | [mgonzs13/ros2_rover](https://github.com/mgonzs13/ros2_rover) 1.1.0, `humble` branch: rover model, Gazebo worlds, localization and Nav2 bring-up (MIT) |
| `src/*.db/` | runtime data | ChromaDB databases, created on first start of the TADS node, ignored by git |
| `requirements.txt` | | Python dependencies with pinned versions and the reasons for each pin |
| `docs/` | | [Architecture](docs/architecture.md) and [operations](docs/operations.md) documentation |
| `yolov8n.pt`, `yolov10m.pt` | | Stock YOLO weights from the initial commit. Not referenced by any code; the detector uses `src/operational_interface_layer/operational_interface_layer/yolo_mine_detector.pt` |

No top-level license is declared for this repository. The `ros2_rover` submodule is
MIT-licensed, `waypoint_navigator` declares MIT in its manifest.

## Installation

### Windows: WSL2 (optional)

ROS 2 Humble is only packaged for Ubuntu 22.04. In an administrative PowerShell:

```powershell
wsl --install -d Ubuntu-22.04
wsl --set-default Ubuntu-22.04
```

Open "Ubuntu 22.04", create a user and run everything below inside it. On Windows 11,
Gazebo and RViz appear as normal windows through WSLg. If the Gazebo window stays black
or crashes, export `LIBGL_ALWAYS_SOFTWARE=1` before launching.

### 1. ROS 2 Humble and Gazebo

Following the [official instructions](https://docs.ros.org/en/humble/Installation/Ubuntu-Install-Debs.html):

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y software-properties-common curl git python3-pip
sudo add-apt-repository -y universe
export ROS_APT_SOURCE_VERSION=$(curl -fsSL -o /dev/null -w '%{url_effective}' https://github.com/ros-infrastructure/ros-apt-source/releases/latest | awk -F/ '{print $NF}')
curl -L -o /tmp/ros2-apt-source.deb "https://github.com/ros-infrastructure/ros-apt-source/releases/download/${ROS_APT_SOURCE_VERSION}/ros2-apt-source_${ROS_APT_SOURCE_VERSION}.$(. /etc/os-release && echo ${UBUNTU_CODENAME:-${VERSION_CODENAME}})_all.deb"
sudo dpkg -i /tmp/ros2-apt-source.deb
sudo apt update
sudo apt install -y ros-humble-desktop ros-dev-tools ros-humble-gazebo-ros-pkgs
echo "source /opt/ros/humble/setup.bash" >> ~/.bashrc
source ~/.bashrc
```

### 2. Clone with the submodule

```bash
git clone --recurse-submodules https://github.com/Mhfreak01/tadssim-public.git ~/tadssim
cd ~/tadssim
# if cloned without --recurse-submodules:
git submodule update --init
```

Keep exactly **one** built and sourced clone on a machine. Running binaries from one
clone against the databases of another is the most common source of confusing
behaviour (see [Troubleshooting](#troubleshooting)).

### 3. ROS dependencies

```bash
sudo rosdep init        # first time only; "already exists" is fine
rosdep update
rosdep install --from-paths src --ignore-src -r -y
```

### 4. Python dependencies

```bash
# CPU-only PyTorch first (smaller download; sufficient for YOLO inference)
pip install --user torch torchvision --index-url https://download.pytorch.org/whl/cpu
pip install --user -r requirements.txt
```

`requirements.txt` documents every pin. The important ones: NumPy must stay below 2.0
for Humble's `cv_bridge`; `openai`/`openai-agents` are pinned to versions that support
the GPT-6 Responses API; `chromadb` 1.5.x avoids a FastAPI/Starlette conflict; `Brotli`
1.1+ is required to decode OpenAI responses on Ubuntu 22.04.

### 5. Build

```bash
cd ~/tadssim
colcon build
echo "source ~/tadssim/install/setup.bash" >> ~/.bashrc
source ~/.bashrc
```

### 6. OpenAI API key

```bash
echo 'export OPENAI_API_KEY="sk-..."' >> ~/.bashrc
source ~/.bashrc
```

Only the terminal that launches the TADS node needs the key. The key is read from the
environment; `.env` files are ignored by git but not read by the code.

## Running the system

Open each terminal in the workspace directory (database paths are relative to the
current directory) with the workspace sourced.

```bash
# Terminal 1: Gazebo forest, localization, Nav2, RViz
ros2 launch rover_gazebo forest.launch.py

# Terminal 2: perception + actuation
ros2 launch operational_interface_layer operational_interface.launch.py

# Terminal 3: agents
ros2 launch tads tads.launch.py

# Terminal 4: mission start (scripted square drive), start after Nav2 is active
ros2 launch rover_square_nav square_nav.launch.py
```

Nav2 accepts goals only after its lifecycle manager reports all nodes active. Wait for
this line in terminal 1 before starting a drive; under WSL this can take several
minutes:

```
[lifecycle_manager-13] [INFO] [lifecycle_manager_navigation]: Managed nodes are active
```

`rover_square_nav` checks this itself and logs what it is still waiting for. See
[docs/operations.md](docs/operations.md) for the full start-up checklist.

### Web monitor (optional)

A small web page shows what the three agents are doing, with the reasoning of each
step. It receives events from the TADS node, buffers the last 500 and replays them to
every browser that connects, so it can be opened before or after the agents run.

```bash
# any terminal with the workspace sourced
ros2 run tads tads_web            # serves http://localhost:8000
```

The TADS node posts to `http://localhost:8000/event` by default, so no further
configuration is needed. Open http://localhost:8000 in the browser (on Windows the WSL
port is reachable as `localhost`). To use another address, set the node parameter
`event_url` or the environment variable `MCL_EVENT_URL`; an empty `event_url`
disables posting. `ros2 run tads tads_web --host 0.0.0.0 --port 9000` binds elsewhere.

## Configuration

### Agent models

Defaults live in `src/tads/tads/MultiAgentCoordinationLayer/models.py` (OpenAI model
catalogue, December 2026):

| Agent | Model | `reasoning.effort` | Rationale |
|---|---|---|---|
| Decision | `gpt-6.2-sol` | `high` | Derives the action and the reasoning trace |
| Evaluator | `gpt-6.2-sol` | `medium` | Chain of verification against document knowledge |
| Actuator | `gpt-6.1-terra` | `low` | Maps an already validated action onto a tool call |

The SDK is configured for the Responses API, which GPT-6 models require for tool
calling. `temperature` and `top_p` are not supported by these models and are not set.
Models can be overridden per agent when constructing `MultiAgentCoordinationLayer`
(see the [tads package README](src/tads/README.md)).

### TADS node parameters

The case that the agents evaluate is built from the incoming `/anomaly` message and
these parameters of the `tads_node`:

| Parameter | Default | Meaning |
|---|---|---|
| `mission` | `Mine detection` | Operative mission objective |
| `system` | `Rover` | Platform |
| `location` | `Urban Forest` | Where the rover operates |
| `terrain` | `Uneven` | Terrain description |
| `battery_level` | `100%` | The simulation has no battery model, so this is a parameter |

```bash
ros2 run tads tads_node --ros-args -p battery_level:="35%" -p terrain:="Muddy"
```

A low battery level reliably makes the reasoning models choose `continueMission`
instead of `navigateTo`.

### Anomaly throttling

One decision takes roughly 20 seconds to two minutes, while the camera delivers about
30 frames per second. Throttling happens in three places:

| Node | Parameter | Default | Effect |
|---|---|---|---|
| `anomaly_detector` | `max_fps` | `2.0` | Upper bound on frames per second passed to YOLO |
| `anomaly_detector` | `min_confidence` | `0.5` | Weaker detections are not reported |
| `anomaly_detector` | `anomaly_cooldown` | `60.0` | At most one report per anomaly type per period (s) |
| `tads` | – | – | Drops a report while a decision for the same type is queued or running |
| `square_nav` | `anomaly_cooldown` | `30.0` | No new pause for this period after `continueMission` (s) |

## Testing without the detector

Anomalies and decisions are plain topics, so each stage can be exercised by hand:

```bash
# trigger the agents (use a type the detector is not currently reporting)
ros2 topic pub -t 2 -w 1 /anomaly tads_msgs/msg/Problem "{anomaly_type: test_object, confidence: 0.77}"

# watch the result
ros2 topic echo /decision

# drive the action interface or square_nav without agents
ros2 topic pub -1 /decision tads_msgs/msg/Decision "{action_name: navigateTo, params: 'C'}"
ros2 topic pub -1 /decision tads_msgs/msg/Decision "{action_name: continueMission, params: ''}"
```

The TADS node logs `Anomalie: ...` when a message is accepted, `verworfen` when the
duplicate filter dropped it, and `Entscheidung: ...` / `Aktion: ...` when the pipeline
finishes. Messages sent before the node prints `TADSNode bereit` are lost.

## Troubleshooting

Short version; the full runbook is in [docs/operations.md](docs/operations.md).

| Symptom | Cause | Fix |
|---|---|---|
| `Goal abgelehnt` / goals rejected without reason | Nav2 lifecycle not active yet, usually because `map -> base_link` is missing | Wait for "Managed nodes are active"; check `ros2 run tf2_ros tf2_echo map base_link` |
| `api_key client option must be set` | `OPENAI_API_KEY` not set in the launching shell | Export it, re-source `~/.bashrc` |
| `TypeError: process() takes no keyword arguments` | System `python3-brotli` 1.0.9 shadows the required 1.1+ | `pip install --user "Brotli>=1.1.0"` |
| `no such column: collections.schema_str` | Database files replaced underneath a running node | Stop the node, delete `src/*.db`, restart |
| Nodes behave like old code | Shell sources a different clone than the one you edited | `ros2 pkg prefix tads` must point to your clone's `install/` |
| Duplicate `/rviz` nodes, Gazebo survives Ctrl+C | Leftover processes | `pkill -9 -f "gzserver|gzclient|lifecycle_manager|planner_server|smoother_server|bt_navigator"` |
| `spawn_entity.py` exits with code 1 | Gazebo spawn service times out on slow machines; the rover still appears | Ignore unless the robot is missing |

## Known gaps

- **No mines in the world.** The original workspace used custom Gazebo models (`mine`,
  `building`, `house`, `tower`, `wall`, `windmill`) and a modified `forest.world` that
  only existed on the machine where they were built. The stock `ros2_rover` forest
  contains trees only, so the detector never fires in simulation. Trigger anomalies
  manually (see above) until the models are recreated.
- **Knowledge bases start empty.** Documents can be ingested with
  `KnowledgeLayer().ingest_documents("<directory with PDFs>")`, but no code path calls
  it. The case base is read at runtime but never written: `KnowledgeLayer.add_case`
  exists, yet decisions are not stored back as cases, so retrieval always returns
  nothing until that loop is closed.
- **No spatial context in the prompt.** The agents know neither the rover's pose nor
  where the anomaly is relative to points A–D. The decision models explicitly flag this
  in their reasoning.
- **`waypoint_navigator` is legacy.** Recovered from build artefacts; its combined
  forest launch duplicates nodes that `forest.launch.py` already starts and is
  untested.
- **Package manifests** declare version `0.0.0` and no license.

## Further documentation

- [docs/architecture.md](docs/architecture.md): data flow, interfaces, the agent
  pipeline and the knowledge layer in detail.
- [docs/operations.md](docs/operations.md): start-up checklist, verification commands,
  diagnostics and recovery procedures.
- Package READMEs: [tads](src/tads/README.md),
  [tads_msgs](src/tads_msgs/README.md),
  [operational_interface_layer](src/operational_interface_layer/README.md),
  [rover_square_nav](src/rover_square_nav/README.md),
  [waypoint_navigator](src/waypoint_navigator/README.md).
