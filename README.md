# Smart Home Automation and Security System

An Arduino UNO and Raspberry Pi 4 prototype that combines environmental monitoring, automatic lighting, IR remote control, a camera-based door security sequence and a Dino mini-game on a 32×8 LED matrix.

The Arduino handles all sensors and actuators in real time. The Raspberry Pi runs face detection and recognition and a local web dashboard. The two talk over a USB serial link at 115200 baud using a simple text protocol.


Contributors:

Hakim Musazada ([@hakimmusazada](https://github.com/hakimmusazada),[Linkedin](https://www.linkedin.com/in/hakim-musazada))

Yusif Novruzlu ([@yusifnovruzlu](https://github.com/YUSIFN06),[Linkedin](https://www.linkedin.com/in/yusif-novruzlu-012200290))



![Prototype running the Dino game on the LED matrix](hardware/photos/dino-game-mode.jpg)

## How it works

**Autonomous mode (default)**
- The LDR switches the room light on when the room gets dark.
- When the HC-SR04 sees something closer than 30 cm, the Arduino shows `SCANNING` and sends `EVENT:PERSON_DETECTED` to the Raspberry Pi.
- The Pi opens the camera, detects the face with YOLOv8 and compares its FaceNet embedding with the enrolled faces in a local SQLite database.
- A face that matches in 3 consecutive frames → `CMD:FACE_KNOWN`: the servo unlocks the door for 3 s and the matrix shows `WELCOME`.
- A face that is unknown in 3 consecutive frames → `CMD:FACE_UNKNOWN`: buzzer alarm and flashing red LED for 5 s, matrix shows `ALERT`.
- With no verdict within 10 s the Arduino returns to idle.

**Manual mode** (toggled with the push button)

| IR button | Action |
|---|---|
| 1 / 2 / 3 | Show temperature / humidity / light level |
| 4 / 5 | Room light on / off |
| 6 / 7 | Lock / unlock door |
| 8 | Enter or leave the Dino game |

**Dino game** (inside manual mode): jump over randomly generated cacti; the game speeds up as the score grows. A score screen follows each game over.

## Hardware

Arduino UNO · Raspberry Pi 4 Model B · USB camera · DHT11 · HC-SR04 · LDR · SG90 servo · IR receiver and NEC remote · 4 × MAX7219 8×8 LED matrix (FC16) · buzzer · LEDs · push button.

Pin assignments: [docs/pin-mapping.md](docs/pin-mapping.md). Component list: [hardware/components.md](hardware/components.md).

## Repository structure

```text
├── firmware/SmartHomeSystem/   Arduino UNO sketch (sensors, actuators, display, game)
├── raspberry-pi/               Face detection/recognition, serial bridge, web dashboard
├── docs/                       Pin mapping, serial protocol, software notes, libraries, tests
└── hardware/                   Component list and photos
```

## Getting started

**Arduino**
1. Install the libraries listed in [docs/libraries.md](docs/libraries.md).
2. Open `firmware/SmartHomeSystem/SmartHomeSystem.ino` in the Arduino IDE and upload it to the UNO.

**Raspberry Pi**: follow [raspberry-pi/README.md](raspberry-pi/README.md) to install the Python packages, enroll faces and start the system with `python main.py`.

## Serial protocol

Message format is `TAG:KEY:VALUE`, one message per line. The full list is in [docs/communication-protocol.md](docs/communication-protocol.md).

## Known limitations

- The game-over animation and score screen use blocking delays; the rest of the system pauses until a remote button is pressed, and pressing 8 after a game over restarts the game instead of leaving it.
- The Arduino accepts `CMD:FACE_KNOWN` in any state, and the dashboard's test buttons send these commands without authentication. Keep the dashboard bound to `127.0.0.1` or a trusted network.
- The recognition threshold (`RECOGNITION_THRESHOLD` in `raspberry-pi/config.py`) is not calibrated; it should be tuned on real enrolled faces. There is no liveness check, so a photo of an enrolled person could pass.
- After a verdict the camera stays open for about 1.5 s, during which a second verdict can be sent.


## License

[MIT](LICENSE)
