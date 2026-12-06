#!/usr/bin/env python3

import rclpy
from rclpy.node import Node
from nav2_simple_commander.robot_navigator import BasicNavigator
from geometry_msgs.msg import PoseStamped
from rclpy.duration import Duration
import time


class WaypointNavigator(Node):
    def __init__(self):
        super().__init__('waypoint_navigator')
        
        self.navigator = BasicNavigator()
        
        # Predefined waypoints for forest environment (based on forest.world initial pose)
        self.waypoints = [
            {'x': 0.0, 'y': 0.0, 'z': 0.0, 'yaw': 0.0},     # Start position
            {'x': 5.0, 'y': 5.0, 'z': 0.0, 'yaw': 1.57},    # Waypoint 1
            {'x': -5.0, 'y': 5.0, 'z': 0.0, 'yaw': 3.14},   # Waypoint 2
            {'x': -5.0, 'y': -5.0, 'z': 0.0, 'yaw': -1.57}, # Waypoint 3
            {'x': 0.0, 'y': 0.0, 'z': 0.0, 'yaw': 0.0}      # Return to start
        ]
        
        self.current_waypoint_index = 0
        
        # Wait for navigation to be ready
        self.navigator.waitUntilNav2Active()
        self.get_logger().info('Navigation system is ready')
        
        # Timer to check navigation status
        self.timer = self.create_timer(1.0, self.navigation_timer_callback)
        
        # Start navigation
        self.start_waypoint_navigation()
    
    def create_pose_stamped(self, x, y, z, yaw):
        """Create a PoseStamped message with given coordinates"""
        pose = PoseStamped()
        pose.header.frame_id = 'map'
        pose.header.stamp = self.navigator.get_clock().now().to_msg()
        
        pose.pose.position.x = x
        pose.pose.position.y = y
        pose.pose.position.z = z
        
        # Convert yaw to quaternion
        from math import sin, cos
        pose.pose.orientation.z = sin(yaw / 2.0)
        pose.pose.orientation.w = cos(yaw / 2.0)
        
        return pose
    
    def start_waypoint_navigation(self):
        """Start navigation through all waypoints"""
        self.get_logger().info(f'Starting waypoint navigation with {len(self.waypoints)} waypoints')
        
        # Create list of pose goals
        waypoint_poses = []
        for i, wp in enumerate(self.waypoints):
            pose = self.create_pose_stamped(wp['x'], wp['y'], wp['z'], wp['yaw'])
            waypoint_poses.append(pose)
            self.get_logger().info(f'Waypoint {i}: ({wp["x"]}, {wp["y"]}, {wp["yaw"]})')
        
        # Start following waypoints
        self.navigator.followWaypoints(waypoint_poses)
        self.get_logger().info('Waypoint navigation started')
    
    def navigation_timer_callback(self):
        """Timer callback to check navigation status"""
        if not self.navigator.isTaskComplete():
            # Navigation is still in progress
            feedback = self.navigator.getFeedback()
            if feedback:
                self.get_logger().info(f'Current waypoint index: {feedback.current_waypoint}')
        else:
            # Navigation completed
            result = self.navigator.getResult()
            if result == self.navigator.TaskResult.SUCCEEDED:
                self.get_logger().info('All waypoints reached successfully!')
            elif result == self.navigator.TaskResult.CANCELED:
                self.get_logger().warn('Waypoint navigation was canceled')
            elif result == self.navigator.TaskResult.FAILED:
                self.get_logger().error('Waypoint navigation failed')
            
            # Stop the timer
            self.timer.cancel()
    
    def cancel_navigation(self):
        """Cancel current navigation"""
        self.navigator.cancelTask()
        self.get_logger().info('Navigation canceled')


def main(args=None):
    rclpy.init(args=args)
    
    try:
        waypoint_navigator = WaypointNavigator()
        rclpy.spin(waypoint_navigator)
    except KeyboardInterrupt:
        waypoint_navigator.get_logger().info('Shutting down waypoint navigator')
        waypoint_navigator.cancel_navigation()
    finally:
        if rclpy.ok():
            waypoint_navigator.destroy_node()
            rclpy.shutdown()


if __name__ == '__main__':
    main()