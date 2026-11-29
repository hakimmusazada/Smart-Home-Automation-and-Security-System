# Verification Checklist

Steps for checking each subsystem on the assembled prototype. Open the Arduino IDE Serial Monitor at 115200 baud, or run the Raspberry Pi software, to watch the messages listed in [communication-protocol.md](communication-protocol.md).

| ID | Subsystem | Procedure | Expected result |
|---|---|---|---|
| T01 | DHT11 | Power up and wait 2 s | `DATA:TEMP` and `DATA:HUM` lines with plausible values |
| T02 | LDR / lighting | Autonomous mode, cover the LDR | Room LED turns on, `STATUS:ROOM_LIGHT:ON` |
| T03 | Ultrasonic | Autonomous mode, hand within 30 cm | `EVENT:PERSON_DETECTED`, matrix shows `SCANNING` |
| T04 | Security timeout | Repeat T03 with the Pi disconnected | `EVENT:SECURITY_TIMEOUT` after 10 s |
| T05 | Known face | Enrolled person in front of the camera | `CMD:FACE_KNOWN`, door opens for 3 s, `WELCOME` |
| T06 | Unknown face | Non-enrolled person in front of the camera | `CMD:FACE_UNKNOWN`, alarm for 5 s, `ALERT` |
| T07 | Serial link | Send `CMD:PING` | `STATUS:PONG` |
| T08 | Mode button | Press the button | `MODE:MANUAL`, press again → `MODE:AUTONOMOUS` |
| T09 | IR display | Manual mode, buttons 1–3 | Temperature, humidity and light value on the matrix |
| T10 | IR actuators | Manual mode, buttons 4–7 | Room LED on/off, servo lock/unlock |
| T11 | Dino game | Button 8, then jump button | Game starts, dino jumps, score increases, `YOU LOST` on collision |
| T12 | Dashboard | `python main.py`, open `http://127.0.0.1:5000` | Live sensor values, state and camera stream |

Known limitations found during code review are listed in the main [README](../README.md#known-limitations).
