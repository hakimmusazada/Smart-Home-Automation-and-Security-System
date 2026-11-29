import argparse
import logging
import os
import signal
import sys
import threading
import time

from config import (
    ARDUINO_SERIAL_BAUDRATE,
    ARDUINO_SERIAL_PORT,
    ARDUINO_RECONNECT_INTERVAL,
    CAMERA_SOURCE,
    DASHBOARD_HOST,
    DASHBOARD_PORT,
    HEADLESS,
)
from dashboard import app, set_shared_instances
from security_controller import SecurityController
from serial_reader import ArduinoSerialReader

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("smart_house.main")


def main():
    parser = argparse.ArgumentParser(
        description="Smart House IoT & Face Recognition Security Core for Raspberry Pi",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--port",
        default=ARDUINO_SERIAL_PORT,
        help="Arduino serial port (e.g. /dev/ttyACM0, /dev/ttyUSB0, COM3, or AUTO)",
    )
    parser.add_argument(
        "--baudrate",
        type=int,
        default=ARDUINO_SERIAL_BAUDRATE,
        help="Arduino baud rate (Arduino code uses 115200)",
    )
    parser.add_argument(
        "--no-arduino",
        action="store_true",
        help="Run without connecting to Arduino hardware",
    )
    parser.add_argument(
        "--no-camera",
        action="store_true",
        help="Run without starting camera and face recognition",
    )
    parser.add_argument(
        "--no-dashboard",
        action="store_true",
        help="Disable the Flask web dashboard",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Run without GUI display window (recommended for Raspberry Pi)",
    )
    parser.add_argument(
        "--camera-source",
        default=CAMERA_SOURCE,
        help="Camera device index or video stream source",
    )
    parser.add_argument(
        "--continuous",
        action="store_true",
        help="Keep camera running continuously instead of on-demand ultrasonic trigger",
    )
    args = parser.parse_args()

    # Determine headless mode
    headless = args.headless
    if not headless and HEADLESS in ("true", "1", "yes"):
        headless = True
    if not headless and os.name != "nt" and not os.environ.get("DISPLAY"):
        logger.info("No DISPLAY detected. Running in headless mode.")
        headless = True

    print("=" * 68)
    print("      SMART HOUSE EMBEDDED IoT & SECURITY SYSTEM (RASPBERRY PI)      ")
    print("=" * 68)

    # 1. Initialize Arduino Serial Bridge
    arduino = None
    if not args.no_arduino:
        logger.info("Initializing Arduino Serial Bridge on %s @ %d...", args.port, args.baudrate)
        arduino = ArduinoSerialReader(
            port=args.port,
            baudrate=args.baudrate,
            reconnect_seconds=ARDUINO_RECONNECT_INTERVAL,
        )
        arduino.start()
    else:
        logger.warning("Running with --no-arduino. Serial communication disabled.")

    # 2. Initialize Security Controller (Vision + Recognition)
    security = None
    if not args.no_camera:
        cam_mode_str = "Continuous Mode" if args.continuous else "On-Demand Mode (Opens on Ultrasonic Detection)"
        logger.info("Initializing Security Controller (%s, Camera Source: %s)...", cam_mode_str, args.camera_source)
        try:
            # Parse camera source as int if it's a digit
            cam_src = int(args.camera_source) if str(args.camera_source).isdigit() else args.camera_source
            security = SecurityController(
                arduino=arduino,
                camera_source=cam_src,
                headless=headless,
                continuous=args.continuous,
            )
            security.start()
        except Exception as exc:
            logger.error("Failed to start SecurityController: %s", exc, exc_info=True)
    else:
        logger.warning("Running with --no-camera. Face recognition disabled.")

    # 3. Initialize Flask Web Dashboard
    dashboard_thread = None
    if not args.no_dashboard:
        set_shared_instances(arduino, security)

        def run_flask():
            import logging
            log = logging.getLogger("werkzeug")
            log.setLevel(logging.ERROR)
            app.run(host=DASHBOARD_HOST, port=DASHBOARD_PORT, debug=False, use_reloader=False)

        dashboard_thread = threading.Thread(target=run_flask, name="flask-dashboard-thread", daemon=True)
        dashboard_thread.start()
        logger.info("Web Dashboard online at http://%s:%d", DASHBOARD_HOST, DASHBOARD_PORT)

    print("-" * 68)
    print("System active! Press Ctrl+C to terminate.")
    print("-" * 68)

    # Signal handlers for graceful exit
    shutdown_event = threading.Event()

    def signal_handler(signum, frame):
        logger.info("Termination signal received. Shutting down system...")
        shutdown_event.set()

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    try:
        while not shutdown_event.is_set():
            time.sleep(0.5)
    except KeyboardInterrupt:
        logger.info("KeyboardInterrupt received.")

    # Cleanup
    logger.info("Stopping services...")
    if security is not None:
        security.stop()
    if arduino is not None:
        arduino.stop()

    logger.info("Smart House system successfully stopped.")
    sys.exit(0)


if __name__ == "__main__":
    main()
