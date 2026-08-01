from cv_bridge import CvBridge
from ultralytics import YOLO

from reasoning import DetectFn


def make_yolo_detector(model_path: str = "yolov8n.pt", conf_threshold: float = 0.5) -> DetectFn:
    model = YOLO(model_path)
    bridge = CvBridge()

    def detect(frame) -> list:
        image = bridge.imgmsg_to_cv2(frame, desired_encoding="bgr8")
        results = model(image, conf=conf_threshold, verbose=False)[0]

        detections = []
        for box in results.boxes:
            x1, y1, x2, y2 = box.xyxy[0].tolist()
            detections.append(
                {
                    "class": results.names[int(box.cls[0])],
                    "confidence": float(box.conf[0]),
                    "bbox": [x1, y1, x2, y2],
                }
            )
        return detections

    return detect
