from launch import LaunchDescription
from launch.actions import IncludeLaunchDescription, TimerAction
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch_ros.actions import Node
from ament_index_python.packages import get_package_share_directory
import os

def generate_launch_description():
    return LaunchDescription([
        Node(
            package="operational_interface_layer",
            executable="anomaly_detector_node",   # genau so wie in setup.py eingetragen
            name="anomaly_detector",
            output="screen"
        ),
        Node(
            package="operational_interface_layer",
            executable="action_interface_node",   # genau so wie in setup.py eingetragen
            name="action_interface",
            output="screen"
        )
    ])
