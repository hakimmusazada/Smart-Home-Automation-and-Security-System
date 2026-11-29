import logging
import os
import threading
import time
from collections import deque
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from config import (
    CAMERA_FLIP,
    CAMERA_HEIGHT,
    CAMERA_SOURCE,
    CAMERA_WIDTH,
    CONF_THRESHOLD,
    DEVICE,
    INFERENCE_IMGSZ,
    MARGIN,
    MODEL_PATH,
    RECOGNITION_THRESHOLD,
    REQUIRED_MATCH_FRAMES,
    SECURITY_SCAN_TIMEOUT,
    TOP_K,
)
from database import get_all_people, get_embeddings_for_person
from face_detector import FaceDetector
from face_recognizer import FaceRecognizer
from matcher import match
from serial_reader import ArduinoSerialReader

logger = logging.getLogger("smart_house.security")


class CameraStream:
    """Dedicated background thread for camera frame acquisition.

    Reads frames continuously so the inference loop always works on the
    most recent frame instead of a stale one from OpenCV's internal buffer.
    Can be started and stopped for on-demand camera operation.
    """

    def __init__(self, src: Any = 0, width: int = 640, height: int = 480, flip: bool = False):
        self.src = src
        self.width = width
        self.height = height
        self.flip = flip

        self.cap: Optional[cv2.VideoCapture] = None
        self.frame: Optional[np.ndarray] = None
        self.frame_id: int = 0
        self.frame_time: float = 0.0

        self.lock = threading.Lock()
        self.stopped = True
        self.thread: Optional[threading.Thread] = None

    def is_running(self) -> bool:
        with self.lock:
            return not self.stopped and self.cap is not None and self.cap.isOpened()

    def start(self) -> bool:
        with self.lock:
            if not self.stopped and self.cap is not None and self.cap.isOpened():
                return True

        try:
            logger.info("Opening camera source: %s...", self.src)
            cap = cv2.VideoCapture(self.src)
            if not cap.isOpened():
                logger.error("Failed to open camera source: %s", self.src)
                return False

            if self.width and self.height:
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)

            # Warm-up grab
            ret, frame = cap.read()
            if ret and frame is not None:
                if self.flip:
                    frame = cv2.flip(frame, 1)
                with self.lock:
                    self.frame = frame
                    self.frame_time = time.time()
                    self.frame_id = 1

            self.cap = cap
            self.stopped = False
            self.thread = threading.Thread(target=self._capture_loop, name="camera-capture-thread", daemon=True)
            self.thread.start()
            logger.info("Camera capture stream started successfully (Resolution: %dx%d).", self.width, self.height)
            return True
        except Exception as exc:
            logger.error("Error starting camera stream: %s", exc)
            return False

    def _capture_loop(self) -> None:
        while not self.stopped:
            if self.cap is None or not self.cap.isOpened():
                time.sleep(0.05)
                continue

            ret, frame = self.cap.read()
            if not ret or frame is None:
                time.sleep(0.01)
                continue

            if self.flip:
                frame = cv2.flip(frame, 1)

            with self.lock:
                self.frame = frame
                self.frame_id += 1
                self.frame_time = time.time()

    def read_latest(self) -> Tuple[Optional[np.ndarray], int]:
        """Return a copy of the latest frame and its sequential ID."""
        with self.lock:
            if self.frame is None:
                return None, 0
            return self.frame.copy(), self.frame_id

    def stop(self) -> None:
        self.stopped = True
        if self.thread is not None:
            self.thread.join(timeout=1.5)
            self.thread = None
        if self.cap is not None:
            try:
                self.cap.release()
            except Exception:
                pass
            self.cap = None
        with self.lock:
            self.frame = None
        logger.info("Camera capture stream stopped.")


class SecurityController:
    """Face-verification controller for the door security sequence.

    - On-demand camera: the camera is opened when the Arduino reports
      EVENT:PERSON_DETECTED (or a scan is started from the dashboard) and is
      closed again after a verdict or a timeout.
    - Continuous mode (continuous=True) keeps the camera open.
    - YOLOv8 detects the face, FaceNet produces the embedding, and the result
      is sent to the Arduino as CMD:FACE_KNOWN or CMD:FACE_UNKNOWN.
    """

    def __init__(
        self,
        arduino: Optional[ArduinoSerialReader] = None,
        camera_source: Any = CAMERA_SOURCE,
        headless: bool = True,
        continuous: bool = False,
    ):
        self.arduino = arduino
        self.camera_source = camera_source
        self.headless = headless
        self.continuous = continuous

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._closing_thread: Optional[threading.Thread] = None

        # Camera stream
        self.camera_stream = CameraStream(
            src=self.camera_source,
            width=CAMERA_WIDTH,
            height=CAMERA_HEIGHT,
            flip=CAMERA_FLIP,
        )
        self._inference_thread: Optional[threading.Thread] = None
        self._render_thread: Optional[threading.Thread] = None

        # Live Web Stream cache
        self._latest_jpeg: Optional[bytes] = None
        self._latest_jpeg_time: float = 0.0
        self._standby_jpeg: Optional[bytes] = None

        # AI Models
        logger.info("Initializing FaceDetector (imgsz=%d) & FaceRecognizer...", INFERENCE_IMGSZ)
        self.detector = FaceDetector(
            model_path=MODEL_PATH,
            device=DEVICE,
            conf_threshold=CONF_THRESHOLD,
            margin=MARGIN,
            imgsz=INFERENCE_IMGSZ,
        )
        self.recognizer = FaceRecognizer()

        # Database embeddings cache
        self.db_embeddings: Dict[int, List[np.ndarray]] = {}
        self.id_to_name: Dict[int, str] = {}
        self.reload_database()

        # Detections Cache for smooth rendering
        self._detections_cache: List[Dict[str, Any]] = []
        self._detections_status: str = "IDLE"
        self._last_inference_time: float = 0.0

        # Security Scan State Machine
        self.is_scanning = False
        self.scan_started_at = 0.0
        self.current_status = "IDLE"
        self.last_recognized_name: Optional[str] = None
        self.recent_candidates: deque = deque(maxlen=REQUIRED_MATCH_FRAMES)

        # Register event handlers with Arduino bridge
        if self.arduino is not None:
            self.arduino.register_handler("EVENT:PERSON_DETECTED", self._on_person_detected)
            self.arduino.register_handler("EVENT:SECURITY_TIMEOUT", self._on_security_timeout)

    def reload_database(self) -> None:
        """Reload embeddings from the SQLite database."""
        with self._lock:
            people = get_all_people()
            db: Dict[int, List[np.ndarray]] = {}
            names: Dict[int, str] = {}
            for pid, name, enabled, _ in people:
                if not enabled:
                    continue
                embs = get_embeddings_for_person(pid)
                db[pid] = embs
                names[pid] = name
            self.db_embeddings = db
            self.id_to_name = names
            logger.info("Loaded embeddings for %d authorized individuals.", len(self.db_embeddings))

    def trigger_scan(self) -> None:
        """Trigger a security scan session, dynamically opening camera if on-demand."""
        with self._lock:
            if self.is_scanning:
                logger.info("Scan already active, resetting scan timer.")
                self.scan_started_at = time.time()
                return

            self.is_scanning = True
            self.scan_started_at = time.time()
            self.current_status = "SCANNING"
            self.recent_candidates.clear()

        # Activate camera if not running
        if not self.camera_stream.is_running():
            logger.info(">>> Ultrasonic Sensor Trigger: Activating camera for scan... <<<")
            success = self.camera_stream.start()
            if not success:
                logger.error("Failed to activate camera for security scan!")
                with self._lock:
                    self.is_scanning = False
                    self.current_status = "CAMERA ERROR"
                return
        else:
            logger.info(">>> Security Scan Activated! <<<")

    def _on_person_detected(self, event_type: str, payload: Dict) -> None:
        """Called automatically when Arduino's ultrasonic sensor detects a person (<30cm)."""
        logger.info("Received '%s' from Arduino ultrasonic sensor. Opening camera...", event_type)
        self.trigger_scan()

    def _on_security_timeout(self, event_type: str, payload: Dict) -> None:
        """Called if Arduino reported SECURITY_TIMEOUT."""
        with self._lock:
            if self.is_scanning:
                logger.info("Arduino reported SECURITY_TIMEOUT. Closing scan session.")
                self.current_status = "TIMEOUT"
        self._close_scan_immediately()

    def _schedule_scan_close(self, delay: float = 1.5) -> None:
        """Close camera after a short delay so the user/intruder sees verdict feedback."""
        def _delayed():
            time.sleep(delay)
            self._close_scan_immediately()

        self._closing_thread = threading.Thread(target=_delayed, name="scan-closer", daemon=True)
        self._closing_thread.start()

    def _close_scan_immediately(self) -> None:
        """Reset scan state, close GUI window, and shut down camera hardware if in on-demand mode."""
        with self._lock:
            self.is_scanning = False
            self.recent_candidates.clear()
            self._detections_cache.clear()
            self._detections_status = "STANDBY"

        if not self.continuous:
            self.camera_stream.stop()
            if not self.headless:
                try:
                    cv2.destroyAllWindows()
                except Exception:
                    pass
            logger.info("Camera closed. System in standby waiting for next ultrasonic trigger.")

    def start(self) -> bool:
        """Start worker threads. Camera starts immediately only if continuous=True."""
        self._stop_event.clear()

        if self.continuous:
            logger.info("SecurityController starting in Continuous Mode (camera always on).")
            if not self.camera_stream.start():
                logger.warning("Could not open camera stream immediately.")
        else:
            logger.info("SecurityController starting in On-Demand Mode (camera opens on ultrasonic detection).")

        # Thread 2: Background AI Inference Worker
        self._inference_thread = threading.Thread(
            target=self._inference_worker,
            name="ai-inference-worker",
            daemon=True,
        )
        self._inference_thread.start()

        # Thread 3: Video Stream & Rendering Worker
        self._render_thread = threading.Thread(
            target=self._render_loop,
            name="video-render-worker",
            daemon=True,
        )
        self._render_thread.start()

        logger.info("SecurityController started.")
        return True

    def stop(self) -> None:
        """Stop all workers and release camera resources."""
        self._stop_event.set()
        self.camera_stream.stop()

        if self._inference_thread is not None:
            self._inference_thread.join(timeout=2.0)
        if self._render_thread is not None:
            self._render_thread.join(timeout=2.0)

        if not self.headless:
            try:
                cv2.destroyAllWindows()
            except Exception:
                pass

        logger.info("SecurityController stopped.")

    def get_latest_jpeg(self) -> Optional[bytes]:
        """Return the latest camera frame as JPEG, or a standby image if the camera is off."""
        with self._lock:
            if self._latest_jpeg is not None and (self.is_scanning or self.continuous):
                return self._latest_jpeg

        return self._generate_standby_jpeg()

    def _generate_standby_jpeg(self) -> bytes:
        """Build the standby image shown on the dashboard while the camera is off."""
        if self._standby_jpeg is not None:
            return self._standby_jpeg

        img = np.zeros((480, 640, 3), dtype=np.uint8)
        # Background gradient tint
        img[:] = (20, 15, 11)  # dark slate

        # Header bar
        cv2.rectangle(img, (0, 0), (640, 60), (35, 26, 18), -1)
        cv2.putText(img, "SMART HOUSE IoT & SECURITY", (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (0, 242, 254), 2)

        # Standby Center Box
        cv2.rectangle(img, (120, 180), (520, 320), (45, 35, 25), -1)
        cv2.rectangle(img, (120, 180), (520, 320), (80, 65, 45), 2)
        cv2.putText(img, "CAMERA IN STANDBY", (190, 230), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (255, 255, 255), 2)
        cv2.putText(img, "Waiting for Ultrasonic Sensor (< 30cm)", (145, 275), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (160, 185, 200), 1)

        # Status footer
        cv2.putText(img, "Camera opens on ultrasonic trigger", (20, 455), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (100, 120, 140), 1)

        success, encoded = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])
        if success:
            self._standby_jpeg = encoded.tobytes()
            return self._standby_jpeg
        return b""

    def get_status_summary(self) -> Dict:
        """Return a snapshot of security controller state."""
        with self._lock:
            return {
                "is_scanning": self.is_scanning,
                "status": self.current_status,
                "last_recognized_name": self.last_recognized_name,
                "authorized_users_count": len(self.db_embeddings),
                "camera_active": self.camera_stream.is_running(),
            }

    # =========================================================================
    # THREAD 2: AI INFERENCE WORKER (YOLOv8 + FaceNet)
    # =========================================================================
    def _inference_worker(self) -> None:
        last_processed_id = -1

        while not self._stop_event.is_set():
            # If in on-demand mode and not currently scanning, conserve CPU
            if not self.is_scanning and not self.continuous:
                time.sleep(0.04)
                continue

            frame, frame_id = self.camera_stream.read_latest()
            if frame is None or frame_id == last_processed_id:
                time.sleep(0.01)
                continue

            last_processed_id = frame_id
            start_t = time.time()

            # Run YOLOv8 Face Detection
            dets = self.detector.detect(frame)

            detections_info = []
            candidate_pid: Optional[int] = None
            candidate_score = 0.0
            frame_status = "NO_FACE"

            with self._lock:
                db_copy = dict(self.db_embeddings)
                id_map = dict(self.id_to_name)
                scanning = self.is_scanning
                scan_time = self.scan_started_at

            if len(dets) == 1:
                bbox = dets[0]["bbox"]
                crop = self.detector.crop(frame, bbox)
                name_label = "UNKNOWN"
                box_color = (0, 0, 255)  # Red for unknown
                frame_status = "UNKNOWN"

                if crop is not None:
                    emb = self.recognizer.embedding(crop)
                    if emb is not None:
                        scores = match(emb, db_copy, top_k=TOP_K)
                        top_pid = None
                        top_score = 0.0
                        if scores:
                            top_pid, top_score = scores[0]

                        if top_pid is not None and top_score >= RECOGNITION_THRESHOLD:
                            candidate_pid = top_pid
                            candidate_score = top_score
                            name_label = id_map.get(top_pid, f"ID:{top_pid}")
                            box_color = (0, 255, 0)  # Green for known
                            frame_status = "KNOWN"
                        else:
                            candidate_pid = None
                            candidate_score = top_score
                            name_label = "UNKNOWN"
                            box_color = (0, 0, 255)
                            frame_status = "UNKNOWN"

                detections_info.append({
                    "bbox": bbox,
                    "label": f"{name_label} ({candidate_score:.2f})",
                    "color": box_color,
                })

            elif len(dets) > 1:
                frame_status = "MULTIPLE_FACES"
                for d in dets:
                    detections_info.append({
                        "bbox": d["bbox"],
                        "label": f"Face ({d['confidence']:.2f})",
                        "color": (0, 165, 255),
                    })

            # Update candidate buffer if actively scanning
            if scanning:
                self.recent_candidates.append((frame_status, candidate_pid, candidate_score))
                elapsed = time.time() - scan_time
                self._evaluate_scan_verdict(frame, elapsed)

            # Update cache for render thread
            status_text = "ONE FACE" if len(dets) == 1 else ("MULTIPLE FACES" if len(dets) > 1 else "NO FACE")
            with self._lock:
                self._detections_cache = detections_info
                self._detections_status = status_text
                self._last_inference_time = time.time()

            # Small breather for CPU
            proc_time = time.time() - start_t
            if proc_time < 0.04:
                time.sleep(0.04 - proc_time)

    def _evaluate_scan_verdict(self, frame: np.ndarray, elapsed: float) -> None:
        """Evaluate accumulated candidate matches against Arduino security requirements."""
        if len(self.recent_candidates) >= REQUIRED_MATCH_FRAMES:
            recent_list = list(self.recent_candidates)

            # 1. SUCCESS: All recent frames are confirmed KNOWN with the same PID
            if all(item[0] == "KNOWN" and item[1] is not None for item in recent_list):
                first_pid = recent_list[0][1]
                if all(item[1] == first_pid for item in recent_list):
                    auth_name = self.id_to_name.get(first_pid, f"ID:{first_pid}")
                    logger.info(">>> ACCESS GRANTED: %s (PID=%s) <<<", auth_name, first_pid)

                    with self._lock:
                        self.current_status = f"AUTHORIZED: {auth_name}"
                        self.last_recognized_name = auth_name
                        self.recent_candidates.clear()

                    # Notify Arduino to unlock door (CMD:FACE_KNOWN)
                    if self.arduino is not None:
                        self.arduino.send_face_known()

                    self._schedule_scan_close(delay=1.5)
                    return

            # 2. FAILURE: All recent frames are confirmed UNKNOWN
            if all(item[0] == "UNKNOWN" for item in recent_list):
                logger.warning(">>> ACCESS DENIED: UNKNOWN PERSON DETECTED <<<")

                with self._lock:
                    self.current_status = "ACCESS DENIED: UNKNOWN"
                    self.recent_candidates.clear()

                # Step A: Trigger Arduino ALARM immediately (CMD:FACE_UNKNOWN)
                # This activates the 2.8 kHz buzzer and flashes pin 13 Alarm LED
                if self.arduino is not None:
                    self.arduino.send_face_unknown()

                self._schedule_scan_close(delay=1.8)
                return

        # 3. TIMEOUT: Elapsed time exceeded SECURITY_SCAN_TIMEOUT
        if elapsed >= SECURITY_SCAN_TIMEOUT:
            logger.info("Security scan timed out after %.1fs without confirmed verdict.", elapsed)
            with self._lock:
                self.current_status = "TIMEOUT: NO VERDICT"
                self.recent_candidates.clear()

            self._close_scan_immediately()

    # =========================================================================
    # THREAD 3: RENDER & STREAM LOOP
    # =========================================================================
    def _render_loop(self) -> None:
        while not self._stop_event.is_set():
            if not self.is_scanning and not self.continuous:
                time.sleep(0.05)
                continue

            frame, _ = self.camera_stream.read_latest()
            if frame is None:
                time.sleep(0.02)
                continue

            with self._lock:
                detections = list(self._detections_cache)
                status_text = self._detections_status
                scanning = self.is_scanning
                last_name = self.last_recognized_name
                current_status = self.current_status

            # Draw latest bounding boxes
            for det in detections:
                x1, y1, x2, y2 = det["bbox"]
                color = det["color"]
                label = det["label"]
                cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
                cv2.putText(
                    frame,
                    label,
                    (x1, max(20, y1 - 10)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.55,
                    color,
                    2,
                )

            # Draw HUD
            hud_color = (0, 255, 255) if scanning else (255, 255, 255)
            overlay_text = f"MODE: {'SCANNING' if scanning else 'IDLE'} | {status_text}"
            cv2.putText(frame, overlay_text, (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.65, hud_color, 2)

            # Draw Verdict text if available
            if "AUTHORIZED" in current_status:
                cv2.putText(frame, current_status, (10, 55), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
            elif "DENIED" in current_status:
                cv2.putText(frame, current_status, (10, 55), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
            elif last_name:
                cv2.putText(frame, f"LAST ACCESS: {last_name}", (10, 55), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 0), 2)

            # Compress frame to JPEG for web streaming
            try:
                success, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 75])
                if success:
                    with self._lock:
                        self._latest_jpeg = encoded.tobytes()
                        self._latest_jpeg_time = time.time()
            except Exception:
                pass

            # Display GUI window if not headless
            if not self.headless and (scanning or self.continuous):
                try:
                    cv2.imshow("Smart House Security", frame)
                    key = cv2.waitKey(1) & 0xFF
                    if key == ord("q"):
                        self._stop_event.set()
                        break
                    elif key == ord("r"):
                        self.reload_database()
                    elif key == ord("s"):
                        self.trigger_scan()
                except Exception:
                    self.headless = True

            # Maintain ~25-30 FPS rendering
            time.sleep(0.033)
