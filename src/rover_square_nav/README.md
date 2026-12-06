# rover_square_nav

A scripted test drive for the rover: it sends the corners of a square to Nav2 one
after another, waits for Nav2 to be truly ready before the first goal, retries goals
that Nav2 rejects, and cooperates with the TADS decision layer by pausing on anomalies
and following the agents' decision.

Node: `square_nav` (class name `multi_goal_nav`), executable `square_nav`.

## ROS interface

| Direction | Name | Type |
|---|---|---|
| Action client | `/navigate_to_pose` | `nav2_msgs/action/NavigateToPose` |
| Service client | `/<lifecycle_manager>/is_active` | `std_srvs/srv/Trigger` |
| Service client | `/controller_server/set_parameters` | `rcl_interfaces/srv/SetParameters` |
| Subscribes | `/anomaly` | `tads_msgs/msg/Problem` |
| Subscribes | `/decision` | `tads_msgs/msg/Decision` |
| TF listener | `global_frame -> robot_frame` | |

## Parameters

| Parameter | Type | Default | Meaning |
|---|---|---|---|
| `origin` | double[3] | `[0.0, 0.0, 0.0]` | Corner A as `[x, y, yaw]` in the global frame; the square is rotated by `yaw` |
| `side_len` | double | `10.0` | Edge length in metres. The default square coincides with points A–D of `action_interface` |
| `loops` | int | `1` | Number of rounds B→C→D→A after the initial move to A |
| `xy_goal_tolerance` | double | `0.5` | Set on the controller's goal checker before the first goal (metres) |
| `yaw_goal_tolerance_deg` | double | `30.0` | Same, in degrees |
| `goal_retry_delay` | double | `3.0` | Seconds to wait before re-sending a rejected goal |
| `max_goal_retries` | int | `20` | Rejections tolerated per goal before it is counted as failed and skipped |
| `anomaly_cooldown` | double | `30.0` | After `continueMission`, seconds during which further anomalies are ignored |
| `lifecycle_manager` | string | `lifecycle_manager_navigation` | Name of the Nav2 lifecycle manager to query |
| `goal_checker` | string | `goal_checker` | Plugin name of the goal checker in the Nav2 parameters; tolerances are set as `<goal_checker>.xy_goal_tolerance` |
| `global_frame` | string | `map` | |
| `robot_frame` | string | `base_link` | |

`launch/square_nav.launch.py` sets all of them explicitly plus `use_sim_time: true`.
Keep `xy_goal_tolerance` well below `side_len`; a tolerance close to the edge length
makes every goal count as reached at once and the rover only twitches.

## Behaviour

Goals are A, then `loops` × (B, C, D, A), with B = A + (0, side), C = A + (side, side),
D = A + (side, 0), rotated by the origin yaw. A 1 Hz timer drives a small state
machine:

1. **Readiness.** Until Nav2 is ready the node logs `Warte auf Nav2: <what is
   missing>` (first tick, then every tenth). Ready means: the action server is
   reachable, the lifecycle manager's `is_active` returns success, and the TF
   `map -> base_link` can be looked up. Then the goal tolerance is set (a warning is
   logged if the parameter service is unreachable) and the first goal is sent.
2. **Rejection.** In Nav2 Humble a rejected goal only means the `bt_navigator` is not
   active. The node resets its readiness flags, waits `goal_retry_delay`, and re-sends
   the same goal, up to `max_goal_retries` times. Rejected goals are never silently
   skipped.
3. **Result.** `SUCCEEDED` advances to the next goal; `ABORTED` or an external cancel
   counts as failed and also advances.
4. **Anomaly.** On `/anomaly` the active goal is cancelled, the cancel is not counted
   as a failure, and the node enters *paused* (`Fahrt pausiert, warte auf Entscheidung
   der Agenten`). Further anomalies are ignored while paused.
5. **Decision.** `continueMission` leaves the paused state, re-sends the interrupted
   goal and starts the `anomaly_cooldown`. Any other action (`navigateTo`) ends the
   route (`Quadratfahrt beendet, die Agenten übernehmen die Navigation`), so the node
   never competes with `action_interface` for Nav2.
6. **Finish.** When the goal list is exhausted the node logs an honest summary:
   `Alle n Ziele erreicht`, `Fertig: k/n Ziele erreicht, m fehlgeschlagen`, or
   `Kein Ziel erreicht`.

## Usage

```bash
ros2 launch rover_square_nav square_nav.launch.py
# or with overrides
ros2 run rover_square_nav square_nav --ros-args -p side_len:=5.0 -p loops:=2 -p use_sim_time:=true
```

Start it any time after `rover_gazebo forest.launch.py`; it waits on its own. To test
the anomaly path without the detector or agents:

```bash
ros2 topic pub -1 /anomaly  tads_msgs/msg/Problem  "{anomaly_type: mine, confidence: 0.9}"
ros2 topic pub -1 /decision tads_msgs/msg/Decision "{action_name: continueMission, params: ''}"
```

## Dependencies

`rclpy`, `nav2_msgs`, `geometry_msgs`, `rcl_interfaces`, `tads_msgs`, `tf2_ros_py`,
`std_srvs`, `action_msgs`, `nav2_simple_commander`, `tf_transformations`
(the quaternion helper in `quaternation.py` is a NumPy port and needs no TF package at
runtime).
