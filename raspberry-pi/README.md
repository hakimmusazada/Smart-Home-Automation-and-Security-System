# Raspberry Pi: Face Recognition and Dashboard

This part of the system runs on the Raspberry Pi 4. It waits for the Arduino to report a person at the door, recognises the face, sends the verdict back over serial, and serves a local web dashboard.

- **Detection:** YOLOv8 face detector (`best.pt`)
- **Recognition:** FaceNet (InceptionResnetV1, VGGFace2 weights) embeddings compared by cosine similarity
- **Storage:** enrolled faces in a local SQLite database (`database/faces.db`, created on first use and not tracked by Git)
- **Dashboard:** Flask page with sensor values, system state and the camera stream

How the pieces fit together is described in [../docs/software-documentation.md](../docs/software-documentation.md#3-raspberry-pi-software).

## Setup

### 1. Python environment

Use Python 3.11 or 3.12. On Raspberry Pi OS, install a PyTorch build that matches your OS and CPU first if `pip` cannot find one.

```bash
cd raspberry-pi
python3 -m venv venv
source venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

The first run downloads the FaceNet weights, so the Pi needs internet access once.

### 2. Serial access

Connect the Arduino with a USB A–B cable and give your user access to serial ports:

```bash
sudo usermod -a -G dialout $USER
```

Log out and back in for the change to apply.

### 3. Configuration

```bash
cp .env.example .env
```

| Setting | Default | Meaning |
|---|---|---|
| `ARDUINO_SERIAL_PORT` | `AUTO` | `AUTO` finds `/dev/ttyACM*`, `/dev/ttyUSB*` or `COM*`; or give a port explicitly |
| `ARDUINO_SERIAL_BAUDRATE` | `115200` | Must match the sketch |
| `SECURITY_SCAN_TIMEOUT` | `8.0` | Seconds the camera scans before giving up (the Arduino waits 10 s) |
| `DASHBOARD_HOST` | `127.0.0.1` | Use `0.0.0.0` only on a trusted local network |
| `DASHBOARD_PORT` | `5000` | Dashboard port |
| `HEADLESS` | `auto` | `true` disables the preview window |

Camera, model and recognition settings (`CAMERA_SOURCE`, `RECOGNITION_THRESHOLD`, `REQUIRED_MATCH_FRAMES`, …) are in `config.py`.

## Enrolling faces

```bash
python enroll.py --name "Your Name" --samples 15
```

Look at the camera and press `SPACE` to save a sample each time a single green box is shown; `Q` quits.

```bash
python delete_person.py --list
python delete_person.py --name "Your Name"
```

## Running

```bash
python main.py              # serial bridge + face recognition + dashboard
python main.py --headless   # no preview window (SSH / no monitor)
python main.py --continuous # keep the camera on instead of waiting for the ultrasonic trigger
```

Then open `http://127.0.0.1:5000` (or `http://<pi-ip>:5000` if the dashboard is shared on the LAN).

To try the dashboard without hardware:

```bash
python main.py --no-arduino --no-camera --headless
```

In the preview window, `S` starts a scan, `R` reloads the face database and `Q` quits.

## Notes

- `RECOGNITION_THRESHOLD` (0.30) has not been calibrated. Enroll the users, then check the scores printed on the preview window for enrolled and non-enrolled people and choose a value between them.
- The dashboard's unlock/alarm buttons send `CMD:FACE_KNOWN` / `CMD:FACE_UNKNOWN` directly and have no login, so do not expose the dashboard outside a trusted network.
- The dashboard page loads its fonts from Google Fonts; without internet it falls back to system fonts.
