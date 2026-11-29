from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent

MODEL_PATH = str(PROJECT_ROOT / "best.pt")
CAMERA_ID = 0  # legacy: default USB camera index
# CAMERA_SOURCE may be an int (device index) or a string (e.g. RTSP/HTTP URL).
# Use this when deploying to Raspberry Pi with an external camera.
CAMERA_SOURCE = CAMERA_ID
CONF_THRESHOLD = 0.35
MARGIN = 0.2

# Camera capture settings (640x480 recommended for Raspberry Pi CPU real-time performance)
CAMERA_WIDTH = 640
CAMERA_HEIGHT = 480
CAMERA_FLIP = False  # set True to horizontally flip frames if camera is mirrored
INFERENCE_IMGSZ = 320  # 320x320 input size for fast YOLOv8 inference on CPU


# DEVICE can be 'auto', 'cpu', or 'cuda'. FaceDetector decides actual device when 'auto'.
DEVICE = "cpu"
DATABASE_DIR = str(PROJECT_ROOT / "database")
DB_PATH = str(PROJECT_ROOT / "database" / "faces.db")

# Recognition parameters (calibrate these with your dataset)
# RECOGNITION_THRESHOLD: cosine similarity threshold for accepting a match
RECOGNITION_THRESHOLD = 0.30
# TOP_K: number of best embeddings per person to average when scoring
TOP_K = 3
# REQUIRED_MATCH_FRAMES: consecutive frames required to confirm identity
REQUIRED_MATCH_FRAMES = 3

# Arduino Serial Configuration
import os
from dotenv import load_dotenv

load_dotenv()

ARDUINO_SERIAL_PORT = os.getenv("ARDUINO_SERIAL_PORT", "AUTO")  # "AUTO" or e.g. "/dev/ttyACM0", "COM3"
ARDUINO_SERIAL_BAUDRATE = int(os.getenv("ARDUINO_SERIAL_BAUDRATE", "115200"))
ARDUINO_RECONNECT_INTERVAL = float(os.getenv("ARDUINO_RECONNECT_INTERVAL", "3.0"))

# Security Scan Settings
# The Arduino waits 10s (SECURITY_TIMEOUT_MS) before timing out.
# Raspberry Pi will actively scan for faces for up to 8s upon receiving EVENT:PERSON_DETECTED.
SECURITY_SCAN_TIMEOUT = float(os.getenv("SECURITY_SCAN_TIMEOUT", "8.0"))

# Dashboard Server Configuration
DASHBOARD_HOST = os.getenv("DASHBOARD_HOST", "127.0.0.1")
DASHBOARD_PORT = int(os.getenv("DASHBOARD_PORT", "5000"))

# Headless / GUI Mode (False = headless by default on Pi if DISPLAY is missing)
HEADLESS = os.getenv("HEADLESS", "auto").lower()
