# Serial Communication Protocol

The Arduino UNO and the Raspberry Pi are connected by USB. Both sides use 115200 baud, 8N1, and newline-terminated ASCII messages in the form `TAG:KEY:VALUE`.

## Arduino → Raspberry Pi

| Message | Sent when |
|---|---|
| `BOOT:ARDUINO_READY` | The sketch has started |
| `DATA:TEMP:<float>` | Every 2 s (°C, one decimal) |
| `DATA:HUM:<float>` | Every 2 s (%RH, one decimal) |
| `DATA:LIGHT:<int>` | Every 2 s (raw ADC value, 0–1023) |
| `MODE:AUTONOMOUS` / `MODE:MANUAL` | At boot and on every mode change |
| `STATUS:ROOM_LIGHT:ON` / `OFF` | The room light changes state |
| `STATUS:DOOR:LOCKED` / `UNLOCKED` | The servo moves |
| `STATUS:ALARM:TRIGGERED` | An unknown face triggered the alarm |
| `STATUS:DISPLAY:<text>` | A value is shown on the matrix in manual mode |
| `STATUS:GAME:STARTED` / `EXITED` | The Dino game is entered or left |
| `STATUS:PONG` | Reply to `CMD:PING` |
| `STATUS:UNKNOWN_CMD:<text>` | An unrecognised command was received |
| `EVENT:PERSON_DETECTED` | Ultrasonic distance < 30 cm in autonomous mode; the Arduino waits for a verdict |
| `EVENT:SECURITY_TIMEOUT` | No verdict arrived within 10 s; the Arduino returns to idle |

The sketch also prints a few lines outside this format (`DEBUG:BUTTON_RAW:<0|1>` once per second while `DEBUG_BUTTON` is `true`, `Score: <n>` and `GAME OVER!` during the game, and three `GAME:` help lines at boot). The Raspberry Pi does not act on them.

## Raspberry Pi → Arduino

| Command | Effect on the Arduino |
|---|---|
| `CMD:FACE_KNOWN` | Unlocks the door for 3 s, plays a two-tone beep, shows `WELCOME` |
| `CMD:FACE_UNKNOWN` | 2.8 kHz alarm and flashing red LED for 5 s, shows `ALERT` |
| `CMD:PING` | Replies with `STATUS:PONG` |

Commands are case-insensitive.

## Security sequence

```text
Arduino                                   Raspberry Pi
   | HC-SR04 < 30 cm                           |
   |-- EVENT:PERSON_DETECTED ----------------->| open camera, scan for up to 8 s
   |                                           | 3 matching frames → known
   |<-------------------------- CMD:FACE_KNOWN | 3 unknown frames → unknown
   |   (or CMD:FACE_UNKNOWN)                   |
   | no verdict in 10 s:                       |
   |-- EVENT:SECURITY_TIMEOUT ---------------->| close camera
```
