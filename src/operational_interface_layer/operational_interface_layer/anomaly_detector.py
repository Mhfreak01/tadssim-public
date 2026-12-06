# src/operational_interface_layer/operational_interface_layer/anomaly_detector_node.py
import rclpy
from rclpy.node import Node
from sensor_msgs.msg import Image
from cv_bridge import CvBridge
from rclpy.qos import QoSProfile, ReliabilityPolicy
import cv2

# >>> NEU: PyTorch‑Detektor statt TensorFlow
from operational_interface_layer.mine_detector import MineDetector
from tads_msgs.msg import Problem

import torch.multiprocessing as mp
mp.set_sharing_strategy('file_system')


class AnomalyDetectorNode(Node):
    def __init__(self):
        qos = QoSProfile(depth=10)
        qos.reliability = ReliabilityPolicy.BEST_EFFORT
        super().__init__('anomaly_detector_node')

        self.sub = self.create_subscription(
            Image, '/camera/image_raw', self.callback, qos_profile=qos)

        self.pub = self.create_publisher(Problem, '/anomaly', 10)
        self.bridge = CvBridge()

        # ---------- Drosselung ----------
        # max_fps:          höchstens so viele Kamerabilder pro Sekunde durch YOLO
        #                   (die Kamera liefert ~30 Hz; jede Inferenz kostet CPU,
        #                   die Lokalisierung und Nav2 brauchen)
        # min_confidence:   Detektionen darunter werden nicht gemeldet
        # anomaly_cooldown: pro Anomalietyp höchstens eine Meldung in diesem
        #                   Zeitraum [s]; eine Entscheidung der Agenten dauert
        #                   mit Reasoning-Modellen 1-2 Minuten
        self.declare_parameter('max_fps', 2.0)
        self.declare_parameter('min_confidence', 0.5)
        self.declare_parameter('anomaly_cooldown', 60.0)
        self._min_period = 1.0 / max(float(self.get_parameter('max_fps').value), 1e-3)
        self._min_conf = float(self.get_parameter('min_confidence').value)
        self._cooldown = float(self.get_parameter('anomaly_cooldown').value)
        self._last_inference = None          # Zeit [s] der letzten Inferenz
        self._last_report: dict[str, float] = {}  # Anomalietyp -> Zeit [s] der letzten Meldung

        # ---------- Modell laden ----------
        self.model = MineDetector()
        self.get_logger().info('PyTorch model loaded')

    # --------------------------------------------------------------
    def _now_s(self) -> float:
        return self.get_clock().now().nanoseconds * 1e-9

    def callback(self, msg: Image):
        # 0) Bildrate begrenzen
        now = self._now_s()
        if self._last_inference is not None and now - self._last_inference < self._min_period:
            return
        self._last_inference = now

        # 1) ROS → OpenCV‑RGB
        cv_img = self.bridge.imgmsg_to_cv2(msg, desired_encoding="bgr8")

        # 2) Detektionen erhalten
        detections = self.model.predict(cv_img)
        
        
        for detection in detections:
            class_name = detection['class_name']
            confidence = detection['confidence']
            self.get_logger().info(f"Detected: {class_name}, Confidence: {confidence:.2f}")
            
            # 4) Meldung veröffentlichen (nur bei Mine-Detektionen)
            if 'landmines' in class_name.lower() or class_name in ['person', 'vehicle']:  # Anpassung je nach Modell
                if confidence < self._min_conf:
                    continue
                last = self._last_report.get(class_name)
                if last is not None and now - last < self._cooldown:
                    continue  # derselbe Fund wurde vor kurzem schon gemeldet
                self._last_report[class_name] = now

                problem_msg = Problem()
                problem_msg.anomaly_type = class_name
                problem_msg.confidence   = confidence
                self.pub.publish(problem_msg)
                self.get_logger().info(
                    f"Anomalie gemeldet: {class_name} ({confidence:.2f}); "
                    f"nächste Meldung dieses Typs frühestens in {self._cooldown:.0f} s"
                )


def main():
    rclpy.init()
    node = AnomalyDetectorNode()
    rclpy.spin(node)
    node.destroy_node()
    rclpy.shutdown()


if __name__ == '__main__':
    main()
