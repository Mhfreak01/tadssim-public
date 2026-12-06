# tads_msgs

ROS 2 interface package (`ament_cmake`, `rosidl`) holding the two messages that connect
the perception, decision and actuation layers of TADS. It has no runtime code and no
dependencies beyond `rosidl_default_runtime` and `builtin_interfaces`.

## Messages

### `Problem.msg`

Published on `/anomaly` by `anomaly_detector` (or by hand), consumed by the TADS node
and by `rover_square_nav`.

| Field | Type | Description |
|---|---|---|
| `anomaly_type` | `string` | Class label of the detection, e.g. `landmines`, `person`, `vehicle`. Any string is accepted; the agents see it verbatim in the prompt. |
| `confidence` | `float32` | Detector confidence, `0.0`–`1.0`. The detector already filters below `min_confidence`. |

### `Decision.msg`

Published on `/decision` by the TADS node, consumed by `action_interface` and
`rover_square_nav`.

| Field | Type | Description |
|---|---|---|
| `action_name` | `string` | `navigateTo`, `continueMission`, or `No action taken` when the actuator agent returned nothing. Unknown names are logged and ignored by `action_interface`. |
| `params` | `string` | Argument string as produced by the actuator agent. For `navigateTo` it contains one of the letters `A`–`D`, possibly with surrounding text (`Point B`, `location='C'`); consumers extract the letter. Empty for `continueMission`. |

The comments inside the `.msg` files predate the current design and should not be
relied on.

## Usage

```bash
ros2 interface show tads_msgs/msg/Problem
ros2 topic pub -1 /anomaly tads_msgs/msg/Problem "{anomaly_type: landmines, confidence: 0.9}"
ros2 topic pub -1 /decision tads_msgs/msg/Decision "{action_name: navigateTo, params: 'A'}"
```

Python:

```python
from tads_msgs.msg import Problem, Decision
```

## Extending

Adding a field to either message is a breaking change for every node listed above.
Add the file to `msg_files` in `CMakeLists.txt` when introducing a new message, rebuild
with `colcon build --packages-select tads_msgs` and then rebuild the dependants, since
Python packages import the generated module at runtime.
