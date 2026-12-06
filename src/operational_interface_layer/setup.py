from setuptools import find_packages, setup
import os
from glob import glob

package_name = 'operational_interface_layer'

setup(
    name=package_name,
    version='0.0.0',
    packages=find_packages(exclude=['test']),
    package_data={                       # wird in site‑packages abgelegt
        package_name: ['yolo_mine_detector.pt'],
    },
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        (os.path.join('share', package_name, 'launch'), glob('launch/*.launch.py')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='Justin Svrakic',
    maintainer_email='todo@todo.todo',
    description='Operational Interface Layer of TADS: YOLO anomaly detector (camera to /anomaly) and Nav2 action interface (/decision to NavigateToPose).',
    license='TODO: License declaration',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
            'anomaly_detector_node = operational_interface_layer.anomaly_detector:main',
            'action_interface_node = operational_interface_layer.action_interface:main',
        ],
    },
)
