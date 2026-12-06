from setuptools import find_packages, setup
import os
from glob import glob

package_name = 'tads'

setup(
    name=package_name,
    version='0.0.0',
    packages=find_packages(include= [package_name, f"{package_name}.*"], exclude=['test']),
    package_data={f"{package_name}.web": ["index.html"]},
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        (os.path.join('share', package_name, 'launch'), glob('launch/*.launch.py')),
    ],
    install_requires=[
        'setuptools',
        'numpy<2.0',
        'transformers>=4.41.0,<5.0.0',
        'sentence-transformers>=5.0.0',
        'chromadb>=1.0.0',
        'opencv-python<4.12.0',
    ],
    zip_safe=True,
    maintainer='Justin Svrakic',
    maintainer_email='todo@todo.todo',
    description='TADS decision layer: ROS 2 node that turns anomaly reports into verified, traceable actions using three OpenAI agents and ChromaDB knowledge bases.',
    license='TODO: License declaration',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
            'tads_node = tads.tads:main',
            'tads_web = tads.web.server:main',
        ],
    },
)
