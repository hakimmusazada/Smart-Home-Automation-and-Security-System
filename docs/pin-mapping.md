# Hardware Pin Mapping

This document describes the connections between the Arduino UNO and the hardware components used in the system.

| Component | Arduino Pin | Description |
|---|---|---|
| IR Receiver | D2 | Receives infrared remote commands |
| DHT11 Sensor | D3 | Temperature and humidity monitoring |
| HC-SR04 Trig | D4 | Ultrasonic trigger signal |
| HC-SR04 Echo | D5 | Ultrasonic echo signal |
| Servo Motor | D6 | Door locking mechanism |
| Buzzer | D7 | Audio alerts |
| Mode Button | D8 | Switches operating modes |
| MAX7219 DIN | D9 | Matrix data input |
| MAX7219 CLK | D10 | Matrix clock |
| MAX7219 CS | D11 | Matrix chip select |
| Room LED | D12 | Room lighting indicator |
| Alarm LED | D13 | Security alarm indicator |
| LDR Sensor | A5 | Ambient light detection |

## Notes

- The four MAX7219 modules are daisy-chained into a 32×8 display and driven by software SPI on D9–D11.
- The mode button uses the internal pull-up (pressed = LOW).
- The Raspberry Pi 4 connects to the Arduino through the USB port (hardware serial on D0/D1, 115200 baud), so D0 and D1 are left free.
