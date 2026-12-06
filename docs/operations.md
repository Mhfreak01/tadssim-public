# Operations guide

A runbook for starting, verifying and recovering the TADS simulation. Commands assume
a sourced workspace (`source ~/tadssim/install/setup.bash`) and the workspace directory
as the current directory.

## 1. Pre-flight checks

Run these once per shell before launching anything. Each should succeed silently or
print the expected value.

```bash
ros2 pkg prefix tads                     # must be <your clone>/install
echo ${OPENAI_API_KEY:+set}              # prints "set"
python3 -c "import brotli; assert brotli.__version__ >= '1.1'"
python3 -c "import numpy; assert numpy.__version__ < '2'"
pgrep -fa "gzserver|gzclient|lifecycle_manager|rviz2" || echo "no leftovers"
```

If `ros2 pkg prefix` points to a different clone, fix the `source` line in `~/.bashrc`
and open a new shell. Multiple clones of this repository on one machine have caused
every "it worked before" incident so far: binaries from one clone, databases from
another, and a `ROS_DOMAIN_ID` that differs between terminals.

## 2. Start-up order

| Step | Terminal | Command | Wait for |
|---|---|---|---|
| 1 | 1 | `ros2 launch rover_gazebo forest.launch.py` | `Managed nodes are active` from `lifecycle_manager_navigation` |
| 2 | 2 | `ros2 launch operational_interface_layer operational_interface.launch.py` | `PyTorch model loaded`, `ActionInterfaceNode gestartet` |
| 3 | 3 | `ros2 launch tads tads.launch.py` | `TADSNode bereit. (async-Bridge aktiv)` |
| 4 | 4 | `ros2 launch rover_square_nav square_nav.launch.py` | `Nav2 bereit`, then `Sende Ziel 1/5` and `Goal akzeptiert` |
| (opt.) | 5 | `ros2 run tads tads_web` | `Uvicorn running on http://127.0.0.1:8000`; open http://localhost:8000 |

Step 1 takes one to several minutes under WSL. Steps 2 and 3 can be started earlier;
they only consume CPU that the localization needs during bring-up. `square_nav` waits
on its own and logs `Warte auf Nav2: ...` with the missing item every ten seconds.

### Verifying Nav2 readiness by hand

```bash
ros2 service call /lifecycle_manager_navigation/is_active std_srvs/srv/Trigger
ros2 run tf2_ros tf2_echo map base_link        # must print transforms, Ctrl+C afterwards
ros2 action list | grep navigate_to_pose
```

Do not leave `tf2_echo` running; stray instances keep consuming CPU.

## 3. Exercising the pipeline

### Inject an anomaly

```bash
ros2 topic pub -t 2 -w 1 /anomaly tads_msgs/msg/Problem "{anomaly_type: test_object, confidence: 0.77}"
```

`-w 1` waits for a subscriber, `-t 2` sends twice. Expected log lines, in order:

| Node | Line |
|---|---|
| `square_nav` | `Anomalie entdeckt (test_object, 0.77) – Fahrt pausiert, warte auf Entscheidung der Agenten` |
| `TADS` | `Anomalie: test_object detected (detector confidence 0.77)` |
| `TADS` (20 s – 2 min later) | `Entscheidung: action='continueMission' ...` and `Aktion: ...` |
| `square_nav` | `Entscheidung: Mission fortsetzen – Ziel n/5 wird erneut gesendet` |

If the TADS node instead logs `verworfen – Entscheidung dazu läuft bereits`, a decision
for that type is still in progress; use another `anomaly_type` or wait.

### Inject a decision

```bash
ros2 topic pub -1 /decision tads_msgs/msg/Decision "{action_name: navigateTo, params: 'B'}"
```

`action_interface` logs `Aktion 'navigateTo' eingereiht`, `Sende NavigateTo-Goal: B`
and finally `NavigateTo beendet: SUCCEEDED`. `square_nav` ends its route with
`Quadratfahrt beendet, die Agenten übernehmen die Navigation`.

### Observe

```bash
ros2 topic echo /anomaly
ros2 topic echo /decision
ros2 topic hz /camera/image_raw            # ~30 Hz from Gazebo
ros2 topic info -v /anomaly                # one publisher, subscribers TADS and square_nav
```

The web monitor (http://localhost:8000 after `ros2 run tads tads_web`) shows every agent
step with its reasoning, including steps that happened before the page was opened.
The OpenAI dashboard ("Logs → Agents SDK") lists one workflow per agent run with
execution time and tool-call count; a complete decision shows Decision, Evaluator and
Actor Agent entries, the last with one tool call.

## 4. Diagnostics

### Goals rejected

`Goal abgelehnt` from `square_nav`, or `NavigateTo-Goal abgelehnt` from
`action_interface`, means the `bt_navigator` is not active. Nav2 Humble gives no reason.
Check in this order:

1. `ros2 service call /lifecycle_manager_navigation/is_active std_srvs/srv/Trigger`
   returns `success: False` → the lifecycle manager is still activating.
2. Terminal 1 repeats `Timed out waiting for transform from base_link to map` → RTAB-Map
   has not produced the map transform. Usually CPU starvation (YOLO, RViz, RTAB-Map
   viewer, duplicate processes) or odometry loss (`Odom: quality=0`). Reduce load,
   restart terminal 1 after cleaning up.
3. Duplicate node names in `ros2 node list` (two `/rviz`, two `/bt_navigator`) → stale
   processes from a previous launch; see §5.

### Rover twitches instead of driving

Goal tolerances larger than or close to the distance between goals make every goal
count as reached immediately. Keep `xy_goal_tolerance` well below `side_len`
(defaults: 0.5 m vs. 10 m).

### Agents answer `NO_SAFE_ACTION` or similar invented actions

The decision agent only knows `navigateTo` and `continueMission`. An invented action
means the prompt contained constraints that made both look wrong, most often a low
`battery_level` parameter. Check the node parameters:

```bash
ros2 param get /TADS battery_level
```

### Nothing happens after publishing an anomaly

- The TADS node is not up yet: wait for `TADSNode bereit`.
- Different `ROS_DOMAIN_ID` between terminals: `echo $ROS_DOMAIN_ID` in each.
- Duplicate filter: see "Inject an anomaly" above.
- API error: the node logs `Entscheidung fehlgeschlagen: ...` with the exception.

### Python errors from the OpenAI client

| Error | Cause | Fix |
|---|---|---|
| `The api_key client option must be set` | Key missing in that shell | `export OPENAI_API_KEY=...` |
| `TypeError: process() takes no keyword arguments` | Old system Brotli | `pip install --user "Brotli>=1.1.0"` |
| `ResolutionImpossible ... starlette` during `pip install` | Old `chromadb`/`fastapi` pins | Use the current `requirements.txt` |
| Model not found / deprecated | OpenAI retired the model | Update `models.py`; the retired `o3-mini`/`o4-mini` were shut down on 2026-10-23 |

### ChromaDB errors

`no such column: collections.schema_str` or similar schema errors mean the SQLite files
under `src/*.db` were created or modified by a different ChromaDB version than the one
running, or were replaced while a node had them open. Both databases are empty in
normal operation, so the fix is to stop the TADS node, delete the two directories and
start again; they are recreated on start.

## 5. Clean restart

Gazebo and several Nav2 nodes survive Ctrl+C regularly. Before relaunching terminal 1:

```bash
pkill -9 -f "gzserver|gzclient|lifecycle_manager|planner_server|smoother_server|bt_navigator|controller_server|rviz2|rtabmap|tf2_echo"
ros2 daemon stop && ros2 daemon start
```

Then follow the start-up order in §2. If `ros2 node list` still shows nodes from the
old run, wait ten seconds for discovery to time out.

## 6. Logs

- Launch-level logs: `~/.ros/log/<timestamp>-<host>-<pid>/launch.log`. Node stdout
  (`output="screen"`) is **not** written there; keep the terminals visible or redirect
  them.
- RTAB-Map database: `~/.ros/rtabmap.db`, grows with every session (hundreds of MB).
  Delete it to start mapping from scratch.
- OpenAI traces: platform dashboard, Logs → Agents SDK.

## 7. Resource notes (WSL2)

The full stack with Gazebo client, RViz, RTAB-Map viewer, YOLO and the agents has been
run on 16 CPUs and 15 GB RAM. Symptoms of overload are EKF "delayed" warnings,
`rgbd_odometry` losing track and Nav2 never activating. Mitigations, in order of
effect: lower `max_fps` of the detector, close `rtabmap_viz` and RViz, start perception
and agents only after Nav2 is active, and never run two copies of the stack.
