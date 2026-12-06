import os
from glob import glob

from setuptools import setup

package_name = 'waypoint_navigator'

setup(
    name=package_name,
    version='1.0.0',
    packages=[package_name],
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        (os.path.join('share', package_name, 'launch'), glob('launch/*.launch.py')),
        (os.path.join('share', package_name, 'maps'), glob('maps/*')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='Justin Svrakic',
    maintainer_email='todo@todo.todo',
    description='Rover waypoint navigation package for 4 predefined waypoints',
    license='MIT',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
            'waypoint_navigator = waypoint_navigator.waypoint_navigator_node:main',
        ],
    },
)
