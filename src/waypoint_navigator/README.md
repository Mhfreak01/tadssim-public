# waypoint_navigator

A self-contained waypoint drive for the forest world built on
`nav2_simple_commander`. It predates the TADS integration, does not listen to
anomalies or decisions, and is kept for two reasons: it is a quick way to verify that
Nav2 can follow a multi-pose route, and it ships the only occupancy map of the forest
in this repository.

The package was recovered from build artefacts; the node source is identical to the
originally built version, `setup.py` and `setup.cfg` were recreated.

## Contents

| Path | Purpose |
|---|---|
| `waypoint_navigator/waypoint_navigator_node.py` | `WaypointNavigator` node |
| `launch/waypoint_navigator_only.launch.py` | Starts the node only; expects a running Nav2 |
| `launch/waypoint_navigation_forest.launch.py` | Starts Gazebo, `map_server` + AMCL with the bundled map, EKF, Nav2 and RViz, then the node. Untested; it duplicates nodes that `rover_gazebo forest.launch.py` already starts |
| `maps/my_forest_map.yaml`, `maps/my_forest_map.pgm` | Occupancy grid of the forest, resolution 0.1 m, origin `[-51, -51, 0]` |

Executable: `waypoint_navigator`.

## Behaviour

On start the node blocks in `BasicNavigator.waitUntilNav2Active()`, then sends five
poses with `followWaypoints` and logs the current waypoint index once per second until
the task completes:

| # | x | y | yaw [rad] |
|---|---|---|---|
| 0 | 0.0 | 0.0 | 0.0 |
| 1 | 5.0 | 5.0 | 1.57 |
| 2 | -5.0 | 5.0 | 3.14 |
| 3 | -5.0 | -5.0 | -1.57 |
| 4 | 0.0 | 0.0 | 0.0 |

The route is hard-coded. Ctrl+C cancels the running task.

## Usage

```bash
# with rover_gazebo forest.launch.py already running and Nav2 active
ros2 launch waypoint_navigator waypoint_navigator_only.launch.py
```

Launch argument `use_sim_time` (default `true`).

## Relation to `rover_square_nav`

`rover_square_nav` is the maintained test driver: it waits for Nav2 readiness
explicitly, retries rejected goals, and integrates with the anomaly and decision
topics. Prefer it for anything that involves the agents.
