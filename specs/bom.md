# Bill of Materials & Pin Map

Bill of materials, verified pin mapping, software dependencies, and electrical/safety constraints for the **Real-Time IoT Fall Detection and Monitoring** prototype.

---

## 1. Hardware Bill of Materials

| Component | Qty | Role / Specifications | Status |
| :--- | :---: | :--- | :--- |
| **ECE NeuroBoard S3** | 1 | ESP32-S3 MCU (`3.3 V` logic, `Vout 3.3 V / 1 A`, Wi-Fi 2.4 GHz, native USB-C, onboard I²C pull-ups on `GPIO 4`/`5`) | In use (Stage 1 verified) |
| **MPU6050 IMU Breakout** | 1 | 6-axis accelerometer & gyroscope (`I²C 0x68`, `WHO_AM_I = 0x68`, configured at `±8 g` / `±500 °/s`, `3.3 V`) | In use (Stage 1 verified) |
| **SSD1306 OLED Display** | 1 | Monochrome `128×64` I²C OLED (`0x3C`, `3.3 V`) | In use (Stage 1 verified) |
| **Breadboard & Jumper Wires** | 1 set | Solderless prototyping board and male-to-male / male-to-female jumpers | In use |
| **USB-C Data Cable** | 1 | Power, flashing, and `115200` baud USB CDC serial telemetry | In use |
| **Development Workstation** | 1 | macOS host running Arduino IDE / `arduino-cli`, Python `3.11`, and interim Docker Mosquitto broker | In use |
| **Wi-Fi Router / Trusted LAN** | 1 | `2.4 GHz` local network connecting ESP32-S3, broker, and monitoring station (TCP `1883`) | Required (Stage 2+) |
| **Raspberry Pi 4 or 5** | 1 | Target dedicated MQTT broker (with PSU + microSD/SSD); Docker Mosquitto used until hardware arrives | Pending hardware |
| **Padded Test Fixture / Enclosure** | 1 | Repeatable mounting fixture and padded impact surface for controlled drop trials | Planned (Stage 6) |

---

## 2. Pin Map (`3.3 V` Shared I²C Bus)

Both I²C peripherals share a single bus on the NeuroBoard S3 (`GPIO 4` and `GPIO 5` include onboard pull-up resistors):

| Signal | NeuroBoard S3 | MPU6050 | SSD1306 OLED | Notes |
| :--- | :--- | :--- | :--- | :--- |
| Power | `3V3` | `VCC` | `VCC` | `3.3 V` regulated output (`1 A` max) |
| Ground | `GND` | `GND` | `GND` | Common ground required across all modules |
| I²C Data | `GPIO 4` | `SDA` | `SDA` | Labeled `CAM_SIOD (Pull-Up)` on board |
| I²C Clock | `GPIO 5` | `SCL` | `SCL` | Labeled `CAM_SIOC (Pull-Up)` on board |

---

## 3. Software & Library Bill of Materials

### Firmware (ESP32-S3)

- **Toolchain:** Arduino IDE / `arduino-cli` (`1.6.0`)
- **Board Core:** `esp32:esp32` (`4.0.0`) — FQBN `esp32:esp32:esp32s3:CDCOnBoot=cdc` (`USB CDC On Boot: Enabled`)
- **Stage 1 Libraries (active):**
  - `Adafruit MPU6050` (`2.2.9`)
  - `Adafruit Unified Sensor` (`1.1.15`)
  - `Adafruit BusIO` (`1.17.4`)
  - `Adafruit SSD1306` (`2.5.18`)
  - `Adafruit GFX Library` (`2.0.0`)
- **Stage 3+ Libraries (installed, ready for MQTT):**
  - `ArduinoJson` (`7.4.3`)
  - `MQTT` by Joel Gaehwiler (`2.6.0`) — supports `QoS 1` publishing for fall events and status

### MQTT Broker

- **Interim (Stage 2–5 without Pi):** Docker (`eclipse-mosquitto:2`) on the development workstation
- **Target Deployment:** Raspberry Pi OS running `mosquitto` and `mosquitto-clients` with identical configuration and credentials

### Python (`3.11`)

- **Stage 1 (`experiments/requirements.txt`):** `pyserial>=3.5`, `numpy>=1.24`, `pandas>=2.0`, `matplotlib>=3.8`
- **Stage 5 (planned for ingestion & dashboard):** `paho-mqtt>=2.0`, `streamlit`, `plotly`, plus Python standard library `sqlite3`

---

## 4. Electrical, Network & Safety Constraints

- **3.3 V Logic Only:** Verify all breakout boards support `3.3 V` power and logic levels; never drive ESP32-S3 GPIOs with `5 V` signals.
- **Common Ground:** Ensure `GND` is shared between the NeuroBoard S3, MPU6050, and SSD1306 OLED to prevent floating I²C references.
- **Trusted Lab LAN:** Unencrypted MQTT on TCP port `1883` is restricted to a trusted, isolated local network.
- **Prototype Disclaimer:** This is an educational prototype, not a certified medical or emergency alert device. All Stage 6 impact trials would use a repeatable padded fixture or dummy — **never test on people**.
