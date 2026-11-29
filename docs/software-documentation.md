# Software Documentation

## 1. Overview

The software is split between two processors:

- **Arduino UNO** (`firmware/SmartHomeSystem/SmartHomeSystem.ino`): reads the sensors, drives the servo, buzzer, LEDs and LED matrix, handles the IR remote and the mode button, and runs the Dino game.
- **Raspberry Pi 4** (`raspberry-pi/`): runs face detection and recognition when the Arduino reports a person at the door, sends the verdict back, and serves a local web dashboard.

They communicate over USB serial; see [communication-protocol.md](communication-protocol.md).

## 2. Arduino firmware

### 2.1 Main loop

`loop()` never blocks during normal operation (the game-over screen is the exception, see section 2.5). Each pass calls:

1. `handleButton()`: debounced mode button (50 ms).
2. `handleSerialIncoming()`: commands from the Raspberry Pi.
3. `readSensorsPeriodically()`: DHT11 and LDR every 2 s, values sent as `DATA:` messages.
4. `runAutonomousLogic()` in autonomous mode, or `handleIRRemote()` in manual mode.
5. `updateSecurityStateMachine()`: timeouts for the security sequence.
6. `updateDisplay()`: scrolling text, forced values or the game frame.

All timing uses `millis()`.

### 2.2 Autonomous mode

- **Lighting:** the room LED turns on when the LDR reading is below `LDR_DARK_THRESHOLD` (60).
- **Presence:** the HC-SR04 is polled every 300 ms. A reading below 30 cm starts the security sequence.

### 2.3 Security state machine

| State | Entered when | Leaves when |
|---|---|---|
| `SEC_IDLE` | Start-up, or any timeout below | Distance < 30 cm → `SEC_WAITING_FOR_VERDICT` |
| `SEC_WAITING_FOR_VERDICT` | Person detected; `EVENT:PERSON_DETECTED` sent | `CMD:FACE_KNOWN` → `SEC_UNLOCKED`; `CMD:FACE_UNKNOWN` → `SEC_ALARM`; 10 s → `SEC_IDLE` |
| `SEC_UNLOCKED` | Servo at 90°, `WELCOME` shown | 3 s → servo back to 0°, `SEC_IDLE` |
| `SEC_ALARM` | 2.8 kHz tone, red LED flashing, `ALERT` shown | 5 s → alarm off, `SEC_IDLE` |

### 2.4 Manual mode

IR commands are decoded with the NEC protocol. Buttons 1–3 show a sensor value on the matrix for 4 s, 4–5 switch the room light, 6–7 lock and unlock the door, and 8 enters the Dino game.

### 2.5 Dino game

The 32×8 matrix is driven from a frame buffer (`gameDisplayBuffer`) that is rebuilt every frame: ground, dino sprite and cactus group. The dino uses simple gravity physics (`GRAVITY` 0.35, `JUMP_FORCE` −2.8). Five cactus patterns are chosen at random, collision is a bounding-box test, and the frame interval drops from 70 ms to 35 ms as the score grows. After a collision the sketch plays a scrolling `YOU LOST` animation, shows the score, and waits for the restart or exit button.

### 2.6 Display

Status text scrolls one column at a time using the MD_MAX72XX built-in font. In autonomous and manual mode the scrolling line shows the mode, temperature, humidity and light level, and is refreshed whenever new sensor data arrives.

## 3. Raspberry Pi software

| File | Purpose |
|---|---|
| `main.py` | Starts the serial bridge, the security controller and the dashboard |
| `serial_reader.py` | Background serial thread: finds the port, reconnects, parses messages, dispatches events |
| `security_controller.py` | Opens the camera on `EVENT:PERSON_DETECTED`, runs detection and recognition, sends the verdict |
| `face_detector.py` | YOLOv8 face detector (`best.pt`) returning padded bounding boxes |
| `face_recognizer.py` | FaceNet (InceptionResnetV1, VGGFace2) 512-D L2-normalised embeddings |
| `matcher.py` | Cosine similarity; a person's score is the mean of their top-3 matches |
| `database.py` | SQLite storage of people and embeddings |
| `enroll.py`, `delete_person.py` | Add, list and remove enrolled people |
| `dashboard.py` | Flask dashboard with sensor values, system state, camera stream and test buttons |
| `recognize.py` | Standalone recognition runner without the dashboard |
| `config.py` | Model, camera, threshold and serial settings |

### 3.1 Recognition pipeline

1. The camera thread keeps only the newest frame.
2. YOLOv8 detects faces at 320×320 input; exactly one face is required.
3. The face crop is resized to 160×160 and converted to a FaceNet embedding.
4. The embedding is compared with every enrolled person. A score at or above `RECOGNITION_THRESHOLD` counts as a match for that frame.
5. Three consecutive frames that agree on the same person give `CMD:FACE_KNOWN`; three consecutive unknown frames give `CMD:FACE_UNKNOWN`. Frames with no face or several faces do not count towards either verdict.
6. Without a verdict after 8 s the Pi closes the camera and the Arduino times out at 10 s.
