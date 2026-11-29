# Libraries and Dependencies

## Arduino firmware

Install these from the Arduino IDE Library Manager (Sketch → Include Library → Manage Libraries):

| Library | Header | Used for |
|---|---|---|
| DHT sensor library (Adafruit) | `DHT.h` | DHT11 temperature and humidity |
| IRremote (Armin Joachimsmeyer) | `IRremote.hpp` | NEC infrared remote |
| MD_MAX72XX (majicdesigns) | `MD_MAX72xx.h` | MAX7219 LED matrix |
| Servo (bundled with the IDE) | `Servo.h` | SG90 door servo |

The DHT library also asks for the Adafruit Unified Sensor library; accept it when prompted.

## Raspberry Pi software

Python 3.11 or 3.12. The packages are listed in [`raspberry-pi/requirements.txt`](../raspberry-pi/requirements.txt):

| Package | Used for |
|---|---|
| `ultralytics` | YOLOv8 face detection (`best.pt`) |
| `facenet-pytorch`, `torch`, `torchvision` | FaceNet (InceptionResnetV1, VGGFace2 weights) face embeddings |
| `opencv-python`, `numpy` | Camera capture and image processing |
| `pyserial` | Serial link to the Arduino |
| `flask` | Web dashboard and MJPEG video stream |
| `python-dotenv` | Settings from `.env` |
