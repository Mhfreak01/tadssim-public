#!/usr/bin/env python3

# MIT License

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    """
    Launch only the waypoint navigator node (assumes nav2 stack is already running)
    """
    
    # Launch arguments
    use_sim_time = LaunchConfiguration("use_sim_time")
    
    declare_use_sim_time_cmd = DeclareLaunchArgument(
        "use_sim_time",
        default_value="true",
        description="Use simulation (Gazebo) clock if true"
    )
    
    # Waypoint navigator node
    waypoint_navigator_cmd = Node(
        package="waypoint_navigator",
        executable="waypoint_navigator",
        name="waypoint_navigator",
        parameters=[{"use_sim_time": use_sim_time}],
        output="screen"
    )
    
    # Create the launch description
    ld = LaunchDescription()
    
    # Add launch arguments
    ld.add_action(declare_use_sim_time_cmd)
    
    # Add waypoint navigator
    ld.add_action(waypoint_navigator_cmd)
    
    return ld