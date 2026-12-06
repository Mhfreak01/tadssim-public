from setuptools import find_packages, setup
import os
from glob import glob
package_name = 'rover_square_nav'

setup(
    name=package_name,
    version='0.0.0',
    packages=[package_name],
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
    description='Scripted square test drive for the rover that waits for Nav2, retries rejected goals and follows TADS anomaly and decision topics.',
    license='TODO: License declaration',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
             'square_nav = rover_square_nav.square_nav:main'
        ],
    },
)
