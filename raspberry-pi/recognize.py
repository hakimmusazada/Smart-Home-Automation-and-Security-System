import argparse
import os
import sys
import time
from collections import deque
from typing import Dict, List

import cv2

from config import (
    ARDUINO_SERIAL_BAUDRATE,
    ARDUINO_SERIAL_PORT,
    ARDUINO_RECONNECT_INTERVAL,
    CAMERA_FLIP,
    CAMERA_HEIGHT,
    CAMERA_SOURCE,
    CAMERA_WIDTH,
    CONF_THRESHOLD,
    HEADLESS,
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
from security_controller import CameraStream
from serial_reader import ArduinoSerialReader


def load_db_embeddings():
    people = get_all_people()
    db = {}
    id_to_name = {}
    for pid, name, enabled, created_at in people:
        if not enabled:
            continue
        embs = get_embeddings_for_person(pid)
        db[pid] = embs
        id_to_name[pid] = name
    return db, id_to_name


def main():
    parser = argparse.ArgumentParser(description="Smart House Face Recognition with Arduino Security Link")
    parser.add_argument("--port", default=ARDUINO_SERIAL_PORT, help="Arduino serial port (e.g. /dev/ttyACM0, COM3, or AUTO)")
    parser.add_argument("--baudrate", type=int, default=ARDUINO_SERIAL_BAUDRATE, help="Arduino serial baud rate (default: 115200)")
    parser.add_argument("--no-arduino", action="store_true", help="Run without connecting to Arduino")
    parser.add_argument("--headless", action="store_true", help="Run without GUI window")
    parser.add_argument("--continuous", action="store_true", help="Keep camera continuously open instead of on-demand ultrasonic trigger")
    args = parser.parse_args()

    headless = args.headless
    if not headless and HEADLESS in ("true", "1", "yes"):
        headless = True
    if not headless and os.name != "nt" and not os.environ.get("DISPLAY"):
        print("No DISPLAY found; running in headless mode automatically.")
        headless = True

    # Arduino connection
    arduino = None
    if not args.no_arduino:
        print(f"Connecting to Arduino on {args.port} @ {args.baudrate} baud...")
        arduino = ArduinoSerialReader(
            port=args.port,
            baudrate=args.baudrate,
            reconnect_seconds=ARDUINO_RECONNECT_INTERVAL,
        )
        arduino.start()

    # Camera object (initialized but only opened if continuous or on trigger)
    cam = CameraStream(src=CAMERA_SOURCE, width=CAMERA_WIDTH, height=CAMERA_HEIGHT, flip=CAMERA_FLIP)

    scan_active = False
    scan_start_time = 0.0

    def start_scan():
        nonlocal scan_active, scan_start_time
        if scan_active:
            scan_start_time = time.time()
            return
        scan_active = True
        scan_start_time = time.time()
        recent.clear()
        if not cam.is_running():
            print(">>> Activating camera for scan... <<<")
            cam.start()

    def stop_scan():
        nonlocal scan_active
        scan_active = False
        recent.clear()
        if not args.continuous:
            cam.stop()
            if not headless:
                try:
                    cv2.destroyAllWindows()
                except Exception:
                    pass
            print("Camera closed. System in standby waiting for ultrasonic trigger.")

    def on_person_detected(ev, payload):
        print(">>> Arduino Ultrasonic Trigger: EVENT:PERSON_DETECTED! Starting face scan... <<<")
        start_scan()

    def on_security_timeout(ev, payload):
        print(">>> Arduino Security Event: SECURITY_TIMEOUT <<<")
        stop_scan()

    if arduino:
        arduino.register_handler("EVENT:PERSON_DETECTED", on_person_detected)
        arduino.register_handler("EVENT:SECURITY_TIMEOUT", on_security_timeout)

    print("Initializing AI models...")
    fd = FaceDetector(MODEL_PATH, device="cpu", conf_threshold=CONF_THRESHOLD, margin=MARGIN)
    fr = FaceRecognizer()

    print("Loading embeddings from DB...")
    db_embeddings, id_to_name = load_db_embeddings()
    print(f"Loaded embeddings for {len(db_embeddings)} people.")

    if args.continuous:
        print("Running in Continuous Mode: opening camera immediately...")
        if not cam.start():
            print(f"Failed to open camera: {CAMERA_SOURCE}")
            if arduino:
                arduino.stop()
            return
    else:
        print("Running in On-Demand Mode: camera will open when Arduino ultrasonic sensor detects a person.")

    recent = deque(maxlen=REQUIRED_MATCH_FRAMES)
    last_verdict_time = 0.0
    verdict_cooldown = 4.0

    print("\nSmart House Security System Active.")
    print("Commands:")
    print(" - Press 'q' to quit")
    print(" - Press 'r' to reload database")
    print(" - Press 's' to simulate ultrasonic detection / start face scan")
    print(" - Press 'p' to ping Arduino\n")

    try:
        while True:
            # If idle in on-demand mode, wait without consuming CPU
            if not scan_active and not args.continuous:
                time.sleep(0.05)
                continue

            frame, _ = cam.read_latest()
            if frame is None:
                time.sleep(0.01)
                continue

            dets = fd.detect(frame)
            status_text = "NO FACE"
            name_text = ""
            box_color = (0, 0, 255)
            frame_status = "NO_FACE"
            candidate_pid = None
            candidate_score = 0.0

            if len(dets) == 0:
                status_text = "NO FACE"
                frame_status = "NO_FACE"
            elif len(dets) > 1:
                status_text = "MULTIPLE FACES"
                frame_status = "MULTIPLE_FACES"
                for d in dets:
                    bx1, by1, bx2, by2 = d["bbox"]
                    cv2.rectangle(frame, (bx1, by1), (bx2, by2), (0, 165, 255), 2)
            else:
                status_text = "ONE FACE"
                bbox = dets[0]["bbox"]
                crop = fd.crop(frame, bbox)
                if crop is not None:
                    emb = fr.embedding(crop)
                    if emb is not None:
                        scores = match(emb, db_embeddings, top_k=TOP_K)
                        top_pid = None
                        top_score = 0.0
                        if len(scores) > 0:
                            top_pid, top_score = scores[0]

                        if top_pid is not None and top_score >= RECOGNITION_THRESHOLD:
                            candidate_pid = top_pid
                            candidate_score = top_score
                            name_text = id_to_name.get(top_pid, f"id:{top_pid}")
                            box_color = (0, 255, 0)
                            frame_status = "KNOWN"
                        else:
                            candidate_pid = None
                            candidate_score = top_score
                            name_text = "UNKNOWN"
                            box_color = (0, 0, 255)
                            frame_status = "UNKNOWN"

                x1, y1, x2, y2 = bbox
                cv2.rectangle(frame, (x1, y1), (x2, y2), box_color, 2)
                cv2.putText(frame, f"{name_text} ({candidate_score:.2f})", (x1, max(20, y1 - 10)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, box_color, 2)

            recent.append((frame_status, candidate_pid, candidate_score))
            now = time.time()

            # Check scan timeout
            if scan_active and (now - scan_start_time > SECURITY_SCAN_TIMEOUT):
                print("Scan timed out without confirmed face verdict.")
                stop_scan()
                continue

            # Evaluate verdict
            should_verify = scan_active or args.continuous
            if should_verify and len(recent) >= REQUIRED_MATCH_FRAMES and (now - last_verdict_time > verdict_cooldown):
                recent_list = list(recent)

                # 1. AUTHORIZED PERSON
                if all(item[0] == "KNOWN" and item[1] is not None for item in recent_list):
                    first_pid = recent_list[0][1]
                    if all(item[1] == first_pid for item in recent_list):
                        auth_name = id_to_name.get(first_pid, f"id:{first_pid}")
                        print(f"\n[ACCESS GRANTED] Verified: {auth_name} (id={first_pid})")
                        if arduino:
                            arduino.send_face_known()
                        last_verdict_time = now
                        time.sleep(1.5)
                        stop_scan()
                        continue

                # 2. CONFIRMED UNKNOWN PERSON
                elif all(item[0] == "UNKNOWN" for item in recent_list):
                    print("\n[ACCESS DENIED] Unknown person detected!")
                    if arduino:
                        arduino.send_face_unknown()
                    last_verdict_time = now

                    time.sleep(1.8)
                    stop_scan()
                    continue

            # HUD display
            hud_scan = "SCANNING" if scan_active else "IDLE"
            cv2.putText(frame, f"STATUS: {hud_scan} | {status_text}", (10, 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255) if scan_active else (255, 255, 255), 2)
            if arduino:
                snap = arduino.snapshot()
                sensor_hud = f"T:{snap.get('temperature', '-')}C H:{snap.get('humidity', '-')}% Door:{snap.get('door', '-')}"
                cv2.putText(frame, sensor_hud, (10, frame.shape[0] - 15),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.55, (200, 200, 200), 1)

            if not headless and (scan_active or args.continuous):
                cv2.imshow("Smart House Face Recognition", frame)
                key = cv2.waitKey(1) & 0xFF
                if key == ord('q'):
                    break
                elif key == ord('r'):
                    print("Reloading database embeddings...")
                    db_embeddings, id_to_name = load_db_embeddings()
                elif key == ord('s'):
                    print("Manual trigger: Starting face scan...")
                    start_scan()
                elif key == ord('p'):
                    if arduino:
                        arduino.send_ping()
            else:
                time.sleep(0.01)

    except KeyboardInterrupt:
        print("\nStopping...")
    finally:
        cam.stop()
        if not headless:
            cv2.destroyAllWindows()
        if arduino:
            arduino.stop()
        print("Smart House Face Recognition shutdown complete.")


if __name__ == '__main__':
    main()
