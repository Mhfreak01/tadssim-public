#!/usr/bin/env python3

# MIT License

import os
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription, TimerAction
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    """
    Launch description for waypoint navigation in forest environment
    """
    
    # Package directories
    rover_gazebo_pkg = get_package_share_directory("rover_gazebo")
    rover_navigation_pkg = get_package_share_directory("rover_navigation")
    rover_description_pkg = get_package_share_directory("rover_description")
    rover_localization_pkg = get_package_share_directory("rover_localization")
    waypoint_navigator_pkg = get_package_share_directory("waypoint_navigator")

    # Launch arguments
    use_sim_time = LaunchConfiguration("use_sim_time")
    autostart = LaunchConfiguration("autostart")
    use_rviz = LaunchConfiguration("use_rviz")
    map_yaml = LaunchConfiguration("map")

    declare_map_cmd = DeclareLaunchArgument(
        "map",
        default_value=os.path.join(waypoint_navigator_pkg, "maps", "my_forest_map.yaml"),
        description="Full path to the map yaml file used by the map server"
    )

    declare_use_sim_time_cmd = DeclareLaunchArgument(
        "use_sim_time",
        default_value="true",
        description="Use simulation (Gazebo) clock if true"
    )
    
    declare_autostart_cmd = DeclareLaunchArgument(
        "autostart",
        default_value="true",
        description="Automatically startup the nav2 stack"
    )
    
    declare_use_rviz_cmd = DeclareLaunchArgument(
        "use_rviz",
        default_value="true",
        description="Start RViz for visualization"
    )
    
    # 1. Launch Gazebo with forest world
    gazebo_cmd = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            os.path.join(rover_gazebo_pkg, "launch", "forest.launch.py")
        )
    )
    
    # 2. Launch robot state publisher
    robot_state_publisher_cmd = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            os.path.join(rover_description_pkg, "launch", "robot_state_publisher.launch.py")
        ),
        launch_arguments={
            "use_sim_time": use_sim_time,
        }.items()
    )
    
    # 3. Launch map server with your saved map
    map_server_cmd = Node(
        package='nav2_map_server',
        executable='map_server',
        name='map_server',
        output='screen',
        parameters=[
            {'use_sim_time': use_sim_time},
            {'yaml_filename': map_yaml}
        ]
    )
    
    # 4. Launch AMCL for localization with saved map
    amcl_cmd = Node(
        package='nav2_amcl',
        executable='amcl',
        name='amcl',
        output='screen',
        parameters=[
            {'use_sim_time': use_sim_time},
            {'initial_pose.x': 0.0},
            {'initial_pose.y': 0.0},
            {'initial_pose.z': 0.0},
            {'initial_pose.yaw': 0.0}
        ]
    )
    
    # 5. Launch lifecycle manager for map server and AMCL
    lifecycle_manager_cmd = Node(
        package='nav2_lifecycle_manager',
        executable='lifecycle_manager',
        name='lifecycle_manager_localization',
        output='screen',
        parameters=[
            {'use_sim_time': use_sim_time},
            {'autostart': True},
            {'node_names': ['map_server', 'amcl']}
        ]
    )
    
    # 6. Launch EKF for sensor fusion only
    ekf_cmd = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            os.path.join(rover_localization_pkg, "launch", "ekf.launch.py")
        ),
        launch_arguments={
            "use_sim_time": use_sim_time,
        }.items()
    )
    
    # 7. Launch Navigation2 with custom params
    navigation_cmd = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            os.path.join(rover_navigation_pkg, "launch", "navigation.launch.py")
        ),
        launch_arguments={
            "use_sim_time": use_sim_time,
            "autostart": autostart,
            "params_file": os.path.join(rover_navigation_pkg, "params", "SmacHybrid_RPP.yaml")
        }.items()
    )
    
    # 8. Launch RViz with default config
    rviz_cmd = Node(
        condition=IfCondition(use_rviz),
        package="rviz2",
        executable="rviz2",
        name="rviz2",
        arguments=["-d", os.path.join(rover_gazebo_pkg, "rviz", "default.rviz")],
        parameters=[{"use_sim_time": use_sim_time}],
        output="screen"
    )
    
    # 9. Launch waypoint navigator (delayed to ensure nav2 is ready)
    waypoint_navigator_cmd = TimerAction(
        period=10.0,  # Wait 10 seconds for all systems to be ready
        actions=[
            Node(
                package="waypoint_navigator",
                executable="waypoint_navigator",
                name="waypoint_navigator",
                parameters=[{"use_sim_time": use_sim_time}],
                output="screen"
            )
        ]
    )
    
    # Create the launch description
    ld = LaunchDescription()
    
    # Add launch arguments
    ld.add_action(declare_use_sim_time_cmd)
    ld.add_action(declare_autostart_cmd)
    ld.add_action(declare_use_rviz_cmd)
    ld.add_action(declare_map_cmd)
    
    # Add launch actions in order
    ld.add_action(gazebo_cmd)
    ld.add_action(robot_state_publisher_cmd)
    ld.add_action(map_server_cmd)
    ld.add_action(amcl_cmd)
    ld.add_action(lifecycle_manager_cmd)
    ld.add_action(ekf_cmd)
    ld.add_action(navigation_cmd)
    ld.add_action(rviz_cmd)
    ld.add_action(waypoint_navigator_cmd)
    
    return ld