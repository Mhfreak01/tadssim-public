# operational_interface_layer

The Operational Interface Layer connects the TADS decision layer to the physical (here:
simulated) platform. It contains two nodes: a YOLO-based anomaly detector that turns
camera images into `tads_msgs/Problem` reports, and an action interface that executes
`tads_msgs/Decision` commands through Nav2.

## Contents

| Path | Purpose |
|---|---|
| `operational_interface_layer/anomaly_detector.py` | `AnomalyDetectorNode`: camera subscription, throttling, publication of anomalies |
| `operational_interface_layer/mine_detector.py` | `MineDetector`: thin wrapper around an Ultralytics YOLO model |
| `operational_interface_layer/yolo_mine_detector.pt` | Custom YOLO weights trained for landmine detection (installed with the package) |
| `operational_interface_layer/action_interface.py` | `ActionInterfaceNode`: decision queue and Nav2 action client |
| `operational_interface_layer/quaternation.py` | NumPy port of `tf_transformations.quaternion_from_euler` |
| `operational_interface_layer/retention_module.py` | Empty placeholder |
| `launch/operational_interface.launch.py` | Starts both nodes |
| `launch/anomaly_detector.launch.py`, `launch/action_interface.launch.py` | Start one node each |

Executables: `anomaly_detector_node`, `action_interface_node`.

## `anomaly_detector`

| Direction | Name | Type / QoS |
|---|---|---|
| Subscribes | `/camera/image_raw` | `sensor_msgs/msg/Image`, best effort, depth 10 |
| Publishes | `/anomaly` | `tads_msgs/msg/Problem`, reliable |

Processing per frame:

1. Skip the frame unless at least `1/max_fps` seconds have passed since the last
   inference.
2. Convert with `cv_bridge` to BGR, run `MineDetector.predict`, which returns
   `class_id`, `class_name` and `confidence` per box (image size 640, CUDA if
   available, otherwise CPU).
3. For each detection whose class name contains `landmines` or equals `person` or
   `vehicle`: drop it below `min_confidence`; drop it if the same class was reported
   less than `anomaly_cooldown` seconds ago; otherwise publish a `Problem` and log
   `Anomalie gemeldet`.

Every detection is also logged as `Detected: <class>, Confidence: <x.xx>` before the
filters apply, which is useful to see what the model sees.

### Parameters

| Parameter | Type | Default | Meaning |
|---|---|---|---|
| `max_fps` | double | `2.0` | Upper bound on inference rate. The camera delivers ~30 Hz; YOLO on every frame starves localization and Nav2 of CPU. |
| `min_confidence` | double | `0.5` | Detections below this confidence are not reported |
| `anomaly_cooldown` | double | `60.0` | Minimum seconds between two reports of the same class. A decision takes up to two minutes; reporting faster only produces duplicates that the TADS node drops anyway. |

```bash
ros2 run operational_interface_layer anomaly_detector_node --ros-args -p max_fps:=1.0 -p anomaly_cooldown:=120.0
```

### Model

`MineDetector(weight_path=None, device=None, img_size=640)` loads
`yolo_mine_detector.pt` next to the module by default. To use other weights, pass a
path when constructing the detector in `anomaly_detector.py`. The two stock YOLO
checkpoints in the repository root (`yolov8n.pt`, `yolov10m.pt`) are not used.

## `action_interface`

| Direction | Name | Type |
|---|---|---|
| Subscribes | `/decision` | `tads_msgs/msg/Decision` |
| Action client | `/navigate_to_pose` | `nav2_msgs/action/NavigateToPose` |

Commands are placed in a FIFO queue and executed one at a time. A command is finished
when its handler releases the node (`_busy = False`), which for `navigateTo` happens
when Nav2 reports the goal as succeeded, aborted or cancelled. Unknown action names are
logged (`Unbekannte Aktion`) and ignored.

| Action | Behaviour |
|---|---|
| `navigateTo` | Extracts the first standalone letter `A`–`D` from `params` (case-insensitive), waits up to 2 s for the action server, sends a `NavigateToPose` goal to the matching point and logs acceptance and result |
| `continueMission` | Logs `aktuelle Route wird beibehalten` and immediately proceeds to the next queued command. The current Nav2 goal, if any, is not touched. |

Coordination points (frame `map`, yaw 0):

| Point | x | y |
|---|---|---|
| A | 0.0 | 0.0 |
| B | 0.0 | 10.0 |
| C | 10.0 | 10.0 |
| D | 10.0 | 0.0 |

A rejected goal (`NavigateTo-Goal abgelehnt`) is not retried; it means Nav2 is not
active yet (see [docs/operations.md](../../docs/operations.md)).

## Adding an action

1. Add a `@function_tool` in `tads/tads.py` and list it in `tools`.
2. Mention the action in `MISSION_CONTEXT` so the decision agent knows when to use it.
3. Add an entry to `self._handlers` in `action_interface.py` with a handler that
   eventually sets `self._busy = False` and calls `self._start_next_cmd()`.
4. If scripted drivers should react to it, extend `rover_square_nav`'s
   `_decision_cb`.

## Dependencies

ROS: `rclpy`, `sensor_msgs`, `cv_bridge`, `vision_msgs`, `tads_msgs`, `nav2_msgs`,
`geometry_msgs`. Python: `ultralytics`, `torch`, `opencv-python<4.12`, `numpy<2`
(see the workspace `requirements.txt`).
