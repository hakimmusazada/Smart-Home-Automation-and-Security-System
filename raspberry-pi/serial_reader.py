import json
import logging
import re
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

import serial
import serial.tools.list_ports
from serial import SerialException

logger = logging.getLogger("smart_house.serial")
if not logger.handlers:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")


def auto_detect_serial_port() -> Optional[str]:
    """Scan and return the most likely Arduino Uno or USB serial port."""
    ports = list(serial.tools.list_ports.comports())
    if not ports:
        return None

    # Priority 1: Match known Arduino Uno / CH340 / FTDI hardware IDs or names
    for p in ports:
        desc = (p.description or "").lower()
        mfg = (p.manufacturer or "").lower()
        name = (p.name or "").lower()
        hwid = (p.hwid or "").lower()

        if any(term in desc or term in mfg or term in name or term in hwid for term in ["arduino", "uno", "ch340", "cp210", "ftdi", "usb serial"]):
            logger.info("Auto-detected Arduino port: %s (%s)", p.device, p.description)
            return p.device

    # Priority 2: Linux / Raspberry Pi typical USB/ACM devices
    for p in ports:
        if "ttyacm" in p.device.lower() or "ttyusb" in p.device.lower():
            logger.info("Auto-detected Linux serial port: %s", p.device)
            return p.device

    # Fallback: first available COM port or device
    first = ports[0].device
    logger.info("Using first available port: %s (%s)", first, ports[0].description)
    return first


class ArduinoSerialReader:
    """Thread-safe bidirectional serial bridge to the Arduino Uno.

    Features:
    - Auto-detects serial port on Raspberry Pi / Linux (/dev/ttyACM*, /dev/ttyUSB*)
      and Windows (COM*).
    - Protocol parsing for Arduino's TAG:KEY:VALUE and TAG:VALUE format.
    - Bidirectional communication: send commands (CMD:FACE_KNOWN, CMD:FACE_UNKNOWN, CMD:PING).
    - Event subscription: register callbacks for EVENT:PERSON_DETECTED and state updates.
    """

    def __init__(self, port: Optional[str] = "AUTO", baudrate: int = 115200, reconnect_seconds: float = 3.0):
        self.requested_port = port or "AUTO"
        self.port: Optional[str] = None
        self.baudrate = baudrate
        self.reconnect_seconds = reconnect_seconds

        self._lock = threading.Lock()
        self._write_lock = threading.Lock()
        self._serial_connection: Optional[serial.Serial] = None

        self._data: Dict[str, Any] = {
            "connected": False,
            "port": self.requested_port,
            "baudrate": self.baudrate,
            "last_update": None,
            "error": None,
            # Sensors
            "temperature": None,
            "humidity": None,
            "light": None,
            # Hardware state
            "mode": "AUTONOMOUS",
            "room_light": "OFF",
            "door": "LOCKED",
            "security_state": "IDLE",  # IDLE, SCANNING, UNLOCKED, ALARM
            "game_status": None,
            "display_text": "SYSTEM READY",
            "last_event": None,
            "last_event_time": None,
        }

        self._event_handlers: Dict[str, List[Callable[[str, Dict[str, Any]], None]]] = {}
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def register_handler(self, event_type: str, callback: Callable[[str, Dict[str, Any]], None]) -> None:
        """Register a callback for specific events (e.g. 'EVENT:PERSON_DETECTED', 'DATA:UPDATE', or '*')."""
        with self._lock:
            if event_type not in self._event_handlers:
                self._event_handlers[event_type] = []
            if callback not in self._event_handlers[event_type]:
                self._event_handlers[event_type].append(callback)

    def unregister_handler(self, event_type: str, callback: Callable[[str, Dict[str, Any]], None]) -> None:
        """Unregister a previously registered callback."""
        with self._lock:
            if event_type in self._event_handlers:
                if callback in self._event_handlers[event_type]:
                    self._event_handlers[event_type].remove(callback)

    def _dispatch_event(self, event_type: str, payload: Dict[str, Any]) -> None:
        """Invoke registered listeners for an event without blocking the serial reader."""
        handlers_to_call = []
        with self._lock:
            if event_type in self._event_handlers:
                handlers_to_call.extend(self._event_handlers[event_type])
            if "*" in self._event_handlers:
                handlers_to_call.extend(self._event_handlers["*"])

        for handler in handlers_to_call:
            try:
                handler(event_type, payload)
            except Exception as exc:
                logger.error("Error in event handler for %s: %s", event_type, exc, exc_info=True)

    def start(self) -> None:
        """Start the background serial listener thread."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, name="arduino-serial-bridge", daemon=True)
        self._thread.start()
        logger.info("Arduino serial bridge thread started.")

    def stop(self) -> None:
        """Stop background worker and close serial connection."""
        self._stop_event.set()
        with self._write_lock:
            if self._serial_connection and self._serial_connection.is_open:
                try:
                    self._serial_connection.close()
                except Exception:
                    pass
                self._serial_connection = None

        if self._thread is not None:
            self._thread.join(timeout=2.5)

        with self._lock:
            self._data["connected"] = False

        logger.info("Arduino serial bridge stopped.")

    def snapshot(self) -> Dict[str, Any]:
        """Return a thread-safe copy of the latest system state."""
        with self._lock:
            return dict(self._data)

    def send_command(self, cmd: str) -> bool:
        """Send a newline-terminated command string to the Arduino."""
        cmd_clean = cmd.strip()
        if not cmd_clean:
            return False

        with self._write_lock:
            if not self._serial_connection or not self._serial_connection.is_open:
                logger.warning("Cannot send command '%s': Serial port is not connected.", cmd_clean)
                return False

            try:
                line_to_send = f"{cmd_clean}\n".encode("utf-8")
                self._serial_connection.write(line_to_send)
                self._serial_connection.flush()
                logger.info("TX -> Arduino: %s", cmd_clean)
                return True
            except (SerialException, OSError) as exc:
                logger.error("Failed to send command '%s': %s", cmd_clean, exc)
                return False

    def send_face_known(self) -> bool:
        """Notify Arduino that face recognition succeeded (unlocks door)."""
        return self.send_command("CMD:FACE_KNOWN")

    def send_face_unknown(self) -> bool:
        """Notify Arduino that face recognition failed (triggers alarm)."""
        return self.send_command("CMD:FACE_UNKNOWN")

    def send_ping(self) -> bool:
        """Send ping to Arduino to check connection and trigger STATUS:PONG."""
        return self.send_command("CMD:PING")

    def _resolve_port(self) -> Optional[str]:
        if self.requested_port and self.requested_port.upper() != "AUTO":
            available_ports = [p.device.upper() for p in serial.tools.list_ports.comports()]
            if self.requested_port.upper() in available_ports:
                return self.requested_port
            # If specified port doesn't exist, try auto-detection as fallback
            auto_port = auto_detect_serial_port()
            if auto_port:
                logger.warning(
                    "Configured port '%s' not found. Auto-detected Arduino on '%s'.",
                    self.requested_port,
                    auto_port,
                )
                return auto_port
            return None
        return auto_detect_serial_port()

    def _run(self) -> None:
        while not self._stop_event.is_set():
            resolved_port = self._resolve_port()
            if not resolved_port:
                with self._lock:
                    self._data["connected"] = False
                    self._data["error"] = "No serial port found (searching...)"
                self._stop_event.wait(self.reconnect_seconds)
                continue

            self.port = resolved_port
            logger.info("Connecting to Arduino on %s @ %d baud...", self.port, self.baudrate)

            try:
                ser = serial.Serial(self.port, self.baudrate, timeout=1)
                # Brief pause for Arduino Uno DTR reset
                time.sleep(1.5)
                ser.reset_input_buffer()

                with self._write_lock:
                    self._serial_connection = ser

                with self._lock:
                    self._data["connected"] = True
                    self._data["port"] = self.port
                    self._data["error"] = None

                logger.info("Connected to Arduino on %s", self.port)

                while not self._stop_event.is_set():
                    try:
                        raw_line = ser.readline()
                    except (SerialException, OSError) as exc:
                        logger.warning("Serial read error on %s: %s", self.port, exc)
                        break

                    if not raw_line:
                        continue

                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if line:
                        self._handle_line(line)

            except (SerialException, OSError) as exc:
                with self._lock:
                    self._data["connected"] = False
                    self._data["error"] = str(exc)
                logger.warning("Serial connection error on %s: %s", self.port, exc)
            finally:
                with self._write_lock:
                    if self._serial_connection:
                        try:
                            self._serial_connection.close()
                        except Exception:
                            pass
                        self._serial_connection = None

                with self._lock:
                    self._data["connected"] = False

            if not self._stop_event.is_set():
                self._stop_event.wait(self.reconnect_seconds)

    def _handle_line(self, line: str) -> None:
        """Parse raw incoming line from Arduino according to protocol."""
        now_iso = datetime.now(timezone.utc).isoformat()
        logger.debug("RX <- Arduino: %s", line)

        event_to_dispatch: Optional[str] = None
        event_payload: Dict[str, Any] = {}

        with self._lock:
            self._data["last_update"] = now_iso
            self._data["error"] = None

            # 1. BOOT
            if line.startswith("BOOT:"):
                logger.info("Arduino booted: %s", line)
                self._data["display_text"] = "SYSTEM READY"
                event_to_dispatch = "BOOT"
                event_payload = {"raw": line}

            # 2. MODE: <AUTONOMOUS|MANUAL>
            elif line.startswith("MODE:"):
                mode = line.split(":", 1)[1].strip()
                self._data["mode"] = mode
                logger.info("Arduino mode updated: %s", mode)
                event_to_dispatch = "MODE:CHANGE"
                event_payload = {"mode": mode}

            # 3. SENSOR DATA
            # e.g. DATA:TEMP:24.5, DATA:HUM:50.0, DATA:LIGHT:450
            elif line.startswith("DATA:"):
                parts = line.split(":")
                if len(parts) >= 3:
                    dtype = parts[1].upper()
                    val_str = parts[2]
                    try:
                        if dtype == "TEMP":
                            self._data["temperature"] = float(val_str)
                        elif dtype == "HUM":
                            self._data["humidity"] = float(val_str)
                        elif dtype == "LIGHT":
                            self._data["light"] = int(val_str)
                    except ValueError:
                        pass
                event_to_dispatch = "DATA:UPDATE"
                event_payload = {
                    "temperature": self._data["temperature"],
                    "humidity": self._data["humidity"],
                    "light": self._data["light"],
                }

            # 4. STATUS UPDATES
            elif line.startswith("STATUS:"):
                parts = line.split(":", 2)
                substatus = parts[1].upper() if len(parts) > 1 else ""
                subval = parts[2] if len(parts) > 2 else ""

                if substatus == "ROOM_LIGHT":
                    self._data["room_light"] = subval.upper()
                elif substatus == "DOOR":
                    self._data["door"] = subval.upper()
                    if subval.upper() == "UNLOCKED":
                        self._data["security_state"] = "UNLOCKED"
                    elif subval.upper() == "LOCKED" and self._data["security_state"] == "UNLOCKED":
                        self._data["security_state"] = "IDLE"
                elif substatus == "ALARM":
                    if subval.upper() == "TRIGGERED":
                        self._data["security_state"] = "ALARM"
                elif substatus == "GAME":
                    self._data["game_status"] = subval.upper()
                elif substatus == "DISPLAY":
                    self._data["display_text"] = subval
                elif substatus == "PONG":
                    logger.info("Arduino PONG received")

                event_to_dispatch = f"STATUS:{substatus}"
                event_payload = {"status": substatus, "value": subval}

            # 5. EVENTS (Ultrasonic trigger, timeout)
            elif line.startswith("EVENT:"):
                raw_ev = line.split(":", 1)[1].strip().upper()
                ev = raw_ev.split(":")[0].strip()
                self._data["last_event"] = ev
                self._data["last_event_time"] = now_iso

                if ev == "PERSON_DETECTED":
                    self._data["security_state"] = "SCANNING"
                    self._data["display_text"] = "SCANNING"
                    logger.info(">>> Security Event: PERSON_DETECTED! Waiting for face recognition verdict <<<")
                elif ev == "SECURITY_TIMEOUT":
                    self._data["security_state"] = "IDLE"
                    logger.info("Security Event: SECURITY_TIMEOUT. Arduino returned to IDLE.")

                event_to_dispatch = f"EVENT:{ev}"
                event_payload = {"event": ev, "raw": raw_ev, "timestamp": now_iso}

            # 6. Fallback JSON / key=value lines (backward compatibility)
            elif line.startswith("{"):
                try:
                    values = json.loads(line)
                    if isinstance(values, dict):
                        self._data.update(values)
                        event_to_dispatch = "DATA:UPDATE"
                        event_payload = values
                except Exception:
                    pass
            elif "=" in line:
                try:
                    values = self._parse_key_value_line(line)
                    self._data.update(values)
                    event_to_dispatch = "DATA:UPDATE"
                    event_payload = values
                except Exception:
                    pass

        # Dispatch outside the lock to prevent deadlock in callback handlers
        if event_to_dispatch:
            self._dispatch_event(event_to_dispatch, event_payload)

    @staticmethod
    def _parse_key_value_line(line: str) -> Dict[str, Any]:
        values: Dict[str, Any] = {}
        for item in line.split(","):
            if "=" not in item:
                continue
            key, value = item.split("=", 1)
            key = key.strip()
            value = value.strip()
            if not key:
                continue
            try:
                values[key] = float(value) if "." in value else int(value)
            except ValueError:
                values[key] = value
        return values


# Backwards compatibility alias
ArduinoBridge = ArduinoSerialReader
