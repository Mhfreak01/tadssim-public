from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description():
    # Der Node wartet selbst, bis Nav2 aktiv ist und map -> base_link steht;
    # eine feste Startverzögerung ist deshalb nicht nötig.
    square = Node(
        package="rover_square_nav",
        executable="square_nav",
        name="square_nav",
        parameters=[{
            "origin": [0.0, 0.0, 0.0],      # Ecke A [x, y, yaw] im map-Frame
            "side_len": 10.0,               # Kantenlänge [m] (wie das frühere fest kodierte Quadrat)
            "loops": 1,                     # Anzahl Runden
            # Zieltoleranzen wie in rover_navigation/params (0.5 m, 0.5 rad). Eine große
            # Toleranz relativ zur Kantenlänge lässt Ziele sofort als erreicht gelten.
            "xy_goal_tolerance": 0.5,       # [m]
            "yaw_goal_tolerance_deg": 30.0,
            "goal_retry_delay": 3.0,        # [s] nach abgelehntem Ziel
            "max_goal_retries": 20,
            "anomaly_cooldown": 30.0,       # [s] nach continueMission keine neue Pause
            "lifecycle_manager": "lifecycle_manager_navigation",
            "goal_checker": "goal_checker",  # Plugin-Name aus rover_navigation/params
            "use_sim_time": True,
        }],
        output="screen",
    )

    return LaunchDescription([square])
