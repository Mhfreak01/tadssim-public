# detector.py
from ultralytics import YOLO
import cv2
import torch
from typing import List, Tuple
import os
class MineDetector:
    """
    Lädt ein YOLO‑Detektions‑Modell (.pt) und führt Inferenz auf OpenCV‑RGB‑Frames aus.
    Gibt Bounding‑Boxes, Klassen und Konfidenzen zurück.
    """
    def __init__(self,
                 weight_path: str = None,
                 device: str | None = None,
                 img_size: int = 640) -> None:
        self.device = device or ("cuda:0" if torch.cuda.is_available() else "cpu")
        if weight_path is None:
            # Use absolute path to the model file
            current_dir = os.path.dirname(os.path.abspath(__file__))
            weight_path = os.path.join(current_dir, "yolo_mine_detector.pt")
        self.model  = YOLO(weight_path)
        self.model.to(self.device)
        self.img_size = img_size        # für einheitliches Pre‑processing

    # --------------------------------------------------------------
    def predict(self, cv_img_bgr) -> list[dict]:
        """Konvertiert BGR→RGB, führt Inferenz durch, liefert Liste von Detections."""
        img_rgb = cv2.cvtColor(cv_img_bgr, cv2.COLOR_BGR2RGB)
        result = self.model.predict(img_rgb, imgsz=self.img_size, device=self.device, verbose=False)[0]

        # Check if any detections were found
        if result.boxes is None or len(result.boxes) == 0:
            return []
        
        detections = []
        for i in range(len(result.boxes)):
            cls_id = int(result.boxes.cls[i])
            conf = float(result.boxes.conf[i])
            detection = {
                "class_id": cls_id, 
                "class_name": self.model.names[cls_id], 
                "confidence": conf
            }
            detections.append(detection)
        
        return detections
