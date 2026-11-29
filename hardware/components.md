# Hardware Components

| Component | Role |
|---|---|
| Arduino UNO | Real-time controller for all sensors, actuators and the display |
| Raspberry Pi 4 Model B | Face detection and recognition, web dashboard |
| USB camera | Captures the face at the door (connected to the Raspberry Pi) |
| DHT11 | Temperature and humidity |
| HC-SR04 | Detects a person within 30 cm of the door |
| LDR (with divider resistor) | Ambient light level for automatic lighting |
| SG90 servo | Door lock (0° locked, 90° unlocked) |
| IR receiver + NEC remote | Manual control and game input |
| 4 × MAX7219 8×8 LED matrix (FC16 modules) | 32×8 display for status text and the Dino game |
| Buzzer | Confirmation beeps and alarm |
| LEDs | Room light and alarm indicators |
| Push button | Switches between autonomous and manual mode |
| Breadboard, jumper wires, USB A–B cable | Wiring and Arduino–Pi link |

Pin assignments are in [docs/pin-mapping.md](../docs/pin-mapping.md).
