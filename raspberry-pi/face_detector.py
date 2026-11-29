import numpy as np
import cv2
from ultralytics import YOLO


class FaceDetector:
    """YOLOv8-based face detector that returns bounding boxes and crops.

    - Expects BGR OpenCV frames.
    - Uses a provided YOLOv8 .pt model trained for face detection.
    """

    def __init__(self, model_path: str = "best.pt", device: str = "auto", conf_threshold: float = 0.35, margin: float = 0.2, imgsz: int = 320):
        self.model_path = model_path
        self.conf_threshold = conf_threshold
        self.margin = margin
        self.imgsz = imgsz

        if device == "auto":
            try:
                import torch

                device = "cuda" if torch.cuda.is_available() else "cpu"
            except Exception:
                device = "cpu"

        self.device = device
        self.model = YOLO(self.model_path)
        try:
            self.model.to(self.device)
        except Exception:
            # .to may not be necessary or supported in some ultralytics versions
            pass

    def detect(self, frame: np.ndarray):
        """Run detection on a single BGR frame.

        Returns a list of detections: {'bbox': (x1,y1,x2,y2), 'confidence': float}
        Coordinates are already clamped to frame and expanded by `self.margin`.
        """
        if frame is None:
            return []

        results = self.model.predict(
            source=frame,
            conf=self.conf_threshold,
            imgsz=self.imgsz,
            device=self.device,
            verbose=False,
        )

        detections = []
        if len(results) == 0:
            return detections

        res = results[0]
        if not hasattr(res, "boxes") or res.boxes is None:
            return detections

        # extract tensors/arrays
        try:
            xyxy = res.boxes.xyxy.cpu().numpy()
            confs = res.boxes.conf.cpu().numpy()
        except Exception:
            # fallback if .cpu() not available
            xyxy = np.array(res.boxes.xyxy)
            confs = np.array(res.boxes.conf)

        h, w = frame.shape[:2]
        for i in range(len(xyxy)):
            x1, y1, x2, y2 = xyxy[i].astype(int)
            conf = float(confs[i])
            if conf < self.conf_threshold:
                continue

            bw = max(0, x2 - x1)
            bh = max(0, y2 - y1)
            mx = int(bw * self.margin)
            my = int(bh * self.margin)

            x1m = max(0, x1 - mx)
            y1m = max(0, y1 - my)
            x2m = min(w, x2 + mx)
            y2m = min(h, y2 + my)

            if x2m <= x1m or y2m <= y1m:
                continue

            detections.append({"bbox": (x1m, y1m, x2m, y2m), "confidence": conf})

        return detections

    def crop(self, frame: np.ndarray, bbox: tuple):
        """Crop and return the face region from the original BGR frame."""
        x1, y1, x2, y2 = bbox
        h, w = frame.shape[:2]
        x1 = max(0, min(w - 1, int(x1)))
        x2 = max(0, min(w, int(x2)))
        y1 = max(0, min(h - 1, int(y1)))
        y2 = max(0, min(h, int(y2)))
        if x2 <= x1 or y2 <= y1:
            return None
        return frame[y1:y2, x1:x2].copy()


if __name__ == "__main__":
    # quick local smoke test when run directly
    from config import MODEL_PATH, CAMERA_SOURCE

    fd = FaceDetector(MODEL_PATH)
    cap = cv2.VideoCapture(CAMERA_SOURCE)
    if not cap.isOpened():
        print("Failed to open camera")
        raise SystemExit(1)

    while True:
        ret, frame = cap.read()
        if not ret:
            break
        dets = fd.detect(frame)
        for d in dets:
            x1, y1, x2, y2 = d["bbox"]
            cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
            cv2.putText(frame, f"face {d['confidence']:.2f}", (x1, y1 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
            crop = fd.crop(frame, d["bbox"])
            if crop is not None:
                cv2.imshow("crop", crop)

        cv2.imshow("frame", frame)
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break

    cap.release()
    cv2.destroyAllWindows()
