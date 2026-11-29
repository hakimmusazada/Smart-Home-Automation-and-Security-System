import atexit
import logging
import os
from typing import Optional

from dotenv import load_dotenv
from flask import Flask, Response, jsonify, render_template_string, request

from config import (
    ARDUINO_SERIAL_BAUDRATE,
    ARDUINO_SERIAL_PORT,
    ARDUINO_RECONNECT_INTERVAL,
    DASHBOARD_HOST,
    DASHBOARD_PORT,
)
from serial_reader import ArduinoSerialReader

load_dotenv()
logger = logging.getLogger("smart_house.dashboard")

# Global instances (can be injected when running via main.py)
reader: Optional[ArduinoSerialReader] = None
security_controller = None

app = Flask(__name__)

DASHBOARD_HTML = """
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Smart House IoT & Security Dashboard</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;500;600;700&family=JetBrains+Mono:wght@400;600&display=swap" rel="stylesheet">
  <style>
    :root {
      --bg-dark: #0b0f19;
      --card-bg: rgba(18, 26, 43, 0.75);
      --card-border: rgba(255, 255, 255, 0.08);
      --accent-cyan: #00f2fe;
      --accent-blue: #4facfe;
      --accent-emerald: #10b981;
      --accent-amber: #f59e0b;
      --accent-rose: #f43f5e;
      --text-main: #f8fafc;
      --text-muted: #94a3b8;
    }

    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: 'Outfit', -apple-system, BlinkMacSystemFont, sans-serif;
      background: radial-gradient(circle at top right, #131c31 0%, #0b0f19 100%);
      color: var(--text-main);
      min-height: 100vh;
      padding: 1.5rem;
    }

    .container {
      max-width: 1200px;
      margin: 0 auto;
    }

    header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 1rem;
      padding-bottom: 1.5rem;
      border-bottom: 1px solid var(--card-border);
      margin-bottom: 2rem;
    }

    .title-group h1 {
      font-size: 1.8rem;
      font-weight: 700;
      background: linear-gradient(135deg, #ffffff 0%, var(--accent-cyan) 100%);
      -webkit-background-clip: text;
      -webkit-text-fill-color: transparent;
    }

    .title-group p {
      color: var(--text-muted);
      font-size: 0.9rem;
      margin-top: 0.2rem;
    }

    .status-badge {
      display: inline-flex;
      align-items: center;
      gap: 0.5rem;
      padding: 0.5rem 1rem;
      background: rgba(16, 185, 129, 0.1);
      border: 1px solid rgba(16, 185, 129, 0.3);
      color: #34d399;
      border-radius: 9999px;
      font-size: 0.85rem;
      font-weight: 600;
    }

    .status-badge.offline {
      background: rgba(244, 63, 94, 0.1);
      border-color: rgba(244, 63, 94, 0.3);
      color: #fb7185;
    }

    .status-badge .dot {
      width: 8px;
      height: 8px;
      border-radius: 50%;
      background: currentColor;
      box-shadow: 0 0 8px currentColor;
    }

    .grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
      gap: 1.25rem;
      margin-bottom: 2rem;
    }

    .card {
      background: var(--card-bg);
      backdrop-filter: blur(12px);
      -webkit-backdrop-filter: blur(12px);
      border: 1px solid var(--card-border);
      border-radius: 16px;
      padding: 1.5rem;
      box-shadow: 0 8px 24px rgba(0,0,0,0.3);
      transition: transform 0.2s ease, border-color 0.2s ease;
    }

    .card:hover {
      transform: translateY(-2px);
      border-color: rgba(255, 255, 255, 0.18);
    }

    .card-header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 0.75rem;
    }

    .card-title {
      font-size: 0.85rem;
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--text-muted);
    }

    .card-icon {
      font-size: 1.2rem;
    }

    .card-val {
      font-size: 2.2rem;
      font-weight: 700;
      font-family: 'JetBrains Mono', monospace;
      color: var(--text-main);
    }

    .card-val span {
      font-size: 1.1rem;
      color: var(--text-muted);
      margin-left: 0.2rem;
    }

    .card-subtext {
      margin-top: 0.5rem;
      font-size: 0.85rem;
      color: var(--text-muted);
    }

    /* Status highlight tags */
    .tag {
      display: inline-block;
      padding: 0.25rem 0.6rem;
      border-radius: 6px;
      font-size: 0.8rem;
      font-weight: 600;
    }
    .tag-green { background: rgba(16, 185, 129, 0.15); color: #34d399; }
    .tag-amber { background: rgba(245, 158, 11, 0.15); color: #fbbf24; }
    .tag-rose { background: rgba(244, 63, 94, 0.15); color: #fb7185; }
    .tag-blue { background: rgba(79, 172, 254, 0.15); color: #38bdf8; }

    /* Controls Panel */
    .controls-panel {
      background: var(--card-bg);
      border: 1px solid var(--card-border);
      border-radius: 16px;
      padding: 1.5rem;
      margin-bottom: 2rem;
    }

    .controls-panel h2 {
      font-size: 1.1rem;
      font-weight: 600;
      margin-bottom: 1rem;
      color: var(--text-main);
    }

    .button-group {
      display: flex;
      flex-wrap: wrap;
      gap: 0.75rem;
    }

    .btn {
      appearance: none;
      border: none;
      outline: none;
      padding: 0.75rem 1.4rem;
      border-radius: 10px;
      font-family: 'Outfit', sans-serif;
      font-size: 0.9rem;
      font-weight: 600;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      gap: 0.5rem;
      transition: all 0.2s ease;
    }

    .btn:active { transform: scale(0.97); }

    .btn-unlock {
      background: linear-gradient(135deg, #10b981 0%, #059669 100%);
      color: white;
      box-shadow: 0 4px 12px rgba(16, 185, 129, 0.25);
    }
    .btn-unlock:hover { opacity: 0.92; box-shadow: 0 6px 16px rgba(16, 185, 129, 0.4); }

    .btn-alarm {
      background: linear-gradient(135deg, #f43f5e 0%, #e11d48 100%);
      color: white;
      box-shadow: 0 4px 12px rgba(244, 63, 94, 0.25);
    }
    .btn-alarm:hover { opacity: 0.92; box-shadow: 0 6px 16px rgba(244, 63, 94, 0.4); }

    .btn-scan {
      background: linear-gradient(135deg, #4facfe 0%, #00f2fe 100%);
      color: #0b0f19;
      font-weight: 700;
      box-shadow: 0 4px 12px rgba(79, 172, 254, 0.25);
    }
    .btn-scan:hover { opacity: 0.92; box-shadow: 0 6px 16px rgba(79, 172, 254, 0.4); }

    .btn-ping {
      background: rgba(255, 255, 255, 0.08);
      color: var(--text-main);
      border: 1px solid var(--card-border);
    }
    .btn-ping:hover { background: rgba(255, 255, 255, 0.12); }

    /* Video stream & System Info */
    .split-layout {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 1.5rem;
    }
    @media (max-width: 850px) {
      .split-layout { grid-template-columns: 1fr; }
    }

    .video-card {
      background: var(--card-bg);
      border: 1px solid var(--card-border);
      border-radius: 16px;
      padding: 1.5rem;
    }

    .video-stream-box {
      width: 100%;
      min-height: 280px;
      max-height: 400px;
      background: #000;
      border-radius: 12px;
      overflow: hidden;
      display: flex;
      align-items: center;
      justify-content: center;
      color: var(--text-muted);
      font-size: 0.9rem;
      position: relative;
    }

    .video-stream-box img {
      width: 100%;
      height: 100%;
      object-fit: cover;
      display: block;
    }

    .console-log {
      background: #070b14;
      border: 1px solid rgba(255,255,255,0.06);
      border-radius: 12px;
      padding: 1rem;
      font-family: 'JetBrains Mono', monospace;
      font-size: 0.8rem;
      color: #93c5fd;
      height: 280px;
      overflow-y: auto;
    }

    .console-line {
      margin-bottom: 0.35rem;
      line-height: 1.4;
    }
    .console-time { color: var(--text-muted); }
  </style>
</head>
<body>
<div class="container">
  <header>
    <div class="title-group">
      <h1>Smart House IoT & Security</h1>
      <p>Raspberry Pi Real-time Core & Arduino Uno Bridge</p>
    </div>
    <div id="conn-badge" class="status-badge offline">
      <span class="dot"></span>
      <span id="conn-text">Connecting...</span>
    </div>
  </header>

  <main>
    <!-- Sensor & State Cards Grid -->
    <section class="grid">
      <!-- Temperature -->
      <article class="card">
        <div class="card-header">
          <span class="card-title">Temperature</span>
          <span class="card-icon">🌡️</span>
        </div>
        <div class="card-val" id="val-temp">--<span>°C</span></div>
        <div class="card-subtext" id="sub-temp">Sensor: DHT11 (Pin D3)</div>
      </article>

      <!-- Humidity -->
      <article class="card">
        <div class="card-header">
          <span class="card-title">Humidity</span>
          <span class="card-icon">💧</span>
        </div>
        <div class="card-val" id="val-hum">--<span>%</span></div>
        <div class="card-subtext" id="sub-hum">Sensor: DHT11 (Pin D3)</div>
      </article>

      <!-- Light Level -->
      <article class="card">
        <div class="card-header">
          <span class="card-title">Ambient Light</span>
          <span class="card-icon">💡</span>
        </div>
        <div class="card-val" id="val-light">--</div>
        <div class="card-subtext" id="sub-light">Sensor: LDR (Pin A5)</div>
      </article>

      <!-- Door Status -->
      <article class="card">
        <div class="card-header">
          <span class="card-title">Door Lock</span>
          <span class="card-icon">🚪</span>
        </div>
        <div class="card-val" style="font-size: 1.8rem;" id="val-door">LOCKED</div>
        <div class="card-subtext">Actuator: SG90 Servo (Pin D6)</div>
      </article>

      <!-- Room Light -->
      <article class="card">
        <div class="card-header">
          <span class="card-title">Room Lighting</span>
          <span class="card-icon">🛋️</span>
        </div>
        <div class="card-val" style="font-size: 1.8rem;" id="val-room-light">OFF</div>
        <div class="card-subtext" id="sub-room-light">Autonomous auto-switching</div>
      </article>

      <!-- System Mode -->
      <article class="card">
        <div class="card-header">
          <span class="card-title">System Mode</span>
          <span class="card-icon">⚙️</span>
        </div>
        <div class="card-val" style="font-size: 1.8rem;" id="val-mode">AUTO</div>
        <div class="card-subtext">Toggle with D8 Button or IR Remote</div>
      </article>

      <!-- Security State -->
      <article class="card">
        <div class="card-header">
          <span class="card-title">Security Status</span>
          <span class="card-icon">🛡️</span>
        </div>
        <div class="card-val" style="font-size: 1.6rem;" id="val-security">IDLE</div>
        <div class="card-subtext" id="sub-security">Ultrasonic & FaceNet</div>
      </article>

      <!-- Matrix Display -->
      <article class="card">
        <div class="card-header">
          <span class="card-title">LED Matrix (32x8)</span>
          <span class="card-icon">📟</span>
        </div>
        <div class="card-val" style="font-size: 1.4rem; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;" id="val-matrix">READY</div>
        <div class="card-subtext">MAX7219 Scrolling Display</div>
      </article>
    </section>

    <!-- Controls Panel -->
    <section class="controls-panel">
      <h2>Hardware & Security Actions</h2>
      <div class="button-group">
        <button class="btn btn-unlock" onclick="sendCommand('face_known')">
          🔓 Unlock Door (CMD:FACE_KNOWN)
        </button>
        <button class="btn btn-alarm" onclick="sendCommand('face_unknown')">
          🚨 Trigger Alarm (CMD:FACE_UNKNOWN)
        </button>
        <button class="btn btn-scan" onclick="sendCommand('scan')">
          🔍 Trigger Camera Face Scan
        </button>
        <button class="btn btn-ping" onclick="sendCommand('ping')">
          📡 Ping Arduino (CMD:PING)
        </button>
      </div>
    </section>

    <!-- Video Stream and Activity Log -->
    <section class="split-layout">
      <div class="video-card">
        <div class="card-header">
          <span class="card-title">Live Security Camera Stream</span>
          <span class="tag tag-blue">OpenCV + YOLOv8</span>
        </div>
        <div class="video-stream-box" id="stream-box">
          <img src="/video_feed" alt="Camera Stream" onerror="this.style.display='none'; document.getElementById('cam-placeholder').style.display='block';">
          <div id="cam-placeholder" style="display:none; text-align: center; padding: 2rem;">
            📷 Camera stream offline or running headless.<br>
            <small style="color: var(--text-muted); margin-top: 0.5rem; display: block;">Video will automatically display when camera starts.</small>
          </div>
        </div>
      </div>

      <div class="video-card">
        <div class="card-header">
          <span class="card-title">Live Event Stream</span>
          <span class="tag tag-green">Real-time</span>
        </div>
        <div class="console-log" id="console-log">
          <div class="console-line"><span class="console-time">[System]</span> Dashboard initialized. Listening for Arduino events...</div>
        </div>
      </div>
    </section>
  </main>
</div>

<script>
let lastLoggedEvent = "";

function appendLog(msg) {
  const box = document.getElementById("console-log");
  const timeStr = new Date().toLocaleTimeString();
  const line = document.createElement("div");
  line.className = "console-line";
  line.innerHTML = `<span class="console-time">[${timeStr}]</span> ${msg}`;
  box.appendChild(line);
  box.scrollTop = box.scrollHeight;
}

async function sendCommand(action) {
  try {
    const res = await fetch('/api/command', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({action})
    });
    const result = await res.json();
    appendLog(`Command [${action}] -> ${result.message || result.status}`);
  } catch (err) {
    appendLog(`Failed to execute command: ${err}`);
  }
}

async function refresh() {
  try {
    const res = await fetch('/api/sensors', {cache: 'no-store'});
    const data = await res.json();

    const connBadge = document.getElementById('conn-badge');
    const connText = document.getElementById('conn-text');

    if (data.connected) {
      connBadge.className = 'status-badge';
      connText.textContent = `Arduino Connected (${data.port} @ ${data.baudrate || 115200})`;
    } else {
      connBadge.className = 'status-badge offline';
      connText.textContent = `Arduino Disconnected (${data.port || 'Auto-detecting...'})`;
    }

    // Sensors
    document.getElementById('val-temp').innerHTML = (data.temperature != null ? data.temperature.toFixed(1) : '--') + '<span>°C</span>';
    document.getElementById('val-hum').innerHTML = (data.humidity != null ? data.humidity.toFixed(1) : '--') + '<span>%</span>';
    document.getElementById('val-light').textContent = data.light != null ? data.light : '--';

    // States
    const doorEl = document.getElementById('val-door');
    doorEl.textContent = data.door || 'LOCKED';
    doorEl.style.color = data.door === 'UNLOCKED' ? '#34d399' : '#f8fafc';

    const lightEl = document.getElementById('val-room-light');
    lightEl.textContent = data.room_light || 'OFF';
    lightEl.style.color = data.room_light === 'ON' ? '#fbbf24' : '#94a3b8';

    document.getElementById('val-mode').textContent = data.mode || 'AUTONOMOUS';

    const secEl = document.getElementById('val-security');
    secEl.textContent = data.security_state || 'IDLE';
    if (data.security_state === 'SCANNING') secEl.style.color = '#38bdf8';
    else if (data.security_state === 'UNLOCKED') secEl.style.color = '#34d399';
    else if (data.security_state === 'ALARM') secEl.style.color = '#fb7185';
    else secEl.style.color = '#f8fafc';

    document.getElementById('val-matrix').textContent = data.display_text || 'READY';

    // Log events if changed
    if (data.last_event && data.last_event !== lastLoggedEvent) {
      lastLoggedEvent = data.last_event;
      appendLog(`Arduino Event: <b>${data.last_event}</b>`);
    }

  } catch (err) {
    document.getElementById('conn-badge').className = 'status-badge offline';
    document.getElementById('conn-text').textContent = 'Dashboard API Unavailable';
  }
}

refresh();
setInterval(refresh, 1000);
</script>
</body>
</html>
"""


@app.get("/")
def index():
    return render_template_string(DASHBOARD_HTML)


@app.get("/api/sensors")
def get_sensors():
    global reader
    if reader is None:
        return jsonify({"connected": False, "error": "Serial reader uninitialized"})
    snap = reader.snapshot()
    if security_controller is not None:
        sec_info = security_controller.get_status_summary()
        snap["security_controller"] = sec_info
        if sec_info.get("is_scanning") and snap.get("security_state") == "IDLE":
            snap["security_state"] = "SCANNING"
    return jsonify(snap)


@app.post("/api/command")
def execute_command():
    global reader, security_controller
    payload = request.get_json(silent=True) or {}
    action_value = payload.get("action")
    action = action_value.strip().lower() if isinstance(action_value, str) else ""

    if action == "face_known":
        if reader:
            success = reader.send_face_known()
            return jsonify({"status": "ok" if success else "failed", "message": "CMD:FACE_KNOWN sent to Arduino"})
        return jsonify({"status": "error", "message": "Arduino not connected"}), 503

    elif action == "face_unknown":
        if reader:
            success = reader.send_face_unknown()
            return jsonify({"status": "ok" if success else "failed", "message": "CMD:FACE_UNKNOWN sent to Arduino"})
        return jsonify({"status": "error", "message": "Arduino not connected"}), 503

    elif action == "ping":
        if reader:
            success = reader.send_ping()
            return jsonify({"status": "ok" if success else "failed", "message": "CMD:PING sent to Arduino"})
        return jsonify({"status": "error", "message": "Arduino not connected"}), 503

    elif action == "scan":
        if security_controller:
            security_controller.trigger_scan()
            return jsonify({"status": "ok", "message": "Camera face scan triggered"})
        return jsonify({"status": "error", "message": "Security controller not active"}), 503

    return jsonify({"status": "error", "message": f"Unknown action '{action}'"}), 400


@app.get("/video_feed")
def video_feed():
    """MJPEG stream endpoint for web browsers."""
    global security_controller

    def generate():
        while True:
            if security_controller is None:
                break
            frame_bytes = security_controller.get_latest_jpeg()
            if frame_bytes is not None:
                yield (b"--frame\r\n"
                       b"Content-Type: image/jpeg\r\n\r\n" + frame_bytes + b"\r\n")
            import time
            time.sleep(0.05)

    if security_controller is None:
        return ("Camera not available", 503)

    return Response(generate(), mimetype="multipart/x-mixed-replace; boundary=frame")


def set_shared_instances(shared_reader: ArduinoSerialReader, shared_security=None):
    """Allow main.py to share the active serial reader and security controller."""
    global reader, security_controller
    reader = shared_reader
    security_controller = shared_security


@atexit.register
def cleanup():
    global reader
    if reader is not None:
        try:
            reader.stop()
        except Exception:
            pass


if __name__ == "__main__":
    reader = ArduinoSerialReader(
        port=ARDUINO_SERIAL_PORT,
        baudrate=ARDUINO_SERIAL_BAUDRATE,
        reconnect_seconds=ARDUINO_RECONNECT_INTERVAL,
    )
    reader.start()
    app.run(host=DASHBOARD_HOST, port=DASHBOARD_PORT, debug=False)
