# Real-Time IoT Fall Detection and Monitoring

An 3-tier IoT fall-detection prototype (*not* a certified medical or emergency alert device) with separated responsibilities across edge sensing, MQTT routing, and ingestion/visualization:

1. **Edge Node (ECE NeuroBoard S3 / ESP32-S3 + MPU6050 + SSD1306 OLED):** Samples 6-axis IMU motion over I²C, calibrates resting offsets, renders live local status on the OLED (even offline), runs fall-detection logic, and acts strictly as an **MQTT publisher/client**.
2. **MQTT Broker (Eclipse Mosquitto):** Authenticates clients, enforces session/persistence rules, and routes telemetry, events, and LWT status over the local LAN (TCP `1883`; starting on **Docker** until a **Raspberry Pi 4/5** is available).
3. **Monitoring Station (Python Ingestion Worker + Storage + Dashboard):** Subscribes to MQTT topics, validates and deduplicates JSON payloads, persists history, and renders live charts and event timelines.

---

## Project Roadmap & Current Status

| Stage | Scope | Status |
| :--- | :--- | :--- |
| **Stage 1** | Edge hardware bring-up (`i2c_scanner`), MPU6050 calibration, 128×64 OLED UI, 50 Hz CSV logging & Python plotting | **Completed** |
| **Stage 2** | Authenticated Eclipse Mosquitto MQTT broker (**Docker** interim setup → **Raspberry Pi 4/5** migration when available) | **Next** |
| **Stage 3** | Topic/JSON schema spec, ESP32-S3 Wi-Fi & non-blocking MQTT client (`QoS 0` telemetry, `QoS 1` events, LWT status) | Planned |
| **Stage 4** | Edge temporal 4-state fall-detection state machine (`NORMAL → CANDIDATE → VERIFY → ALERT`) + cooldown | Planned |
| **Stage 5** | Decoupled Python MQTT ingestion worker (`paho-mqtt` 2.x), deduplicated SQLite/CSV storage, Streamlit/Plotly dashboard | Planned |
| **Stage 6** | Controlled fixture trials (separate tuning & held-out evaluation sets), confusion matrix, latency & resilience tests, final report | Planned |

---

## Hardware & Wiring (Stage 1)

### Verified Edge Components

- **MCU:** ECE **NeuroBoard S3** (ESP32-S3 with native USB-C / USB-Serial/JTAG)
- **IMU:** **MPU6050** 6-axis accelerometer + gyroscope (`0x68`, `WHO_AM_I = 0x68`)
- **Display:** **SSD1306** 128×64 monochrome I²C OLED (`0x3C`)

### Shared I²C Bus Pin Map (`3.3 V` logic)

| Signal | NeuroBoard S3 | MPU6050 | SSD1306 OLED | Notes |
| :--- | :--- | :--- | :--- | :--- |
| Power | `3V3` | `VCC` | `VCC` | `3.3 V` regulated output (`1 A` max) |
| Ground | `GND` | `GND` | `GND` | Common ground required |
| Data | `GPIO 4` | `SDA` | `SDA` | `CAM_SIOD` (onboard pull-up on NeuroBoard S3) |
| Clock | `GPIO 5` | `SCL` | `SCL` | `CAM_SIOC` (onboard pull-up on NeuroBoard S3) |

### Arduino IDE / `arduino-cli` Board Settings

- **Board / FQBN:** `ESP32S3 Dev Module` (`esp32:esp32:esp32s3:CDCOnBoot=cdc`)
- **USB CDC On Boot:** **`Enabled`** *(required for `Serial` output over native USB-C)*
- **Serial Monitor Baud:** `115200`
- **Libraries:** `Adafruit MPU6050`, `Adafruit SSD1306` (+ `Adafruit GFX Library`, `Adafruit Unified Sensor`, `Adafruit BusIO`), `ArduinoJson`, `MQTT` *(Joel Gaehwiler, for Stage 3 QoS 1 publishing)*

---

## Repository Structure

```text
real-time-iot-fall-detection-and-monitoring/
├── .github/workflows/.             # CI workflows
├── .gitignore                      # Git ignore
├── .python-version                 # Python 3.11
├── README.md
├── firmware/
│   ├── i2c_scanner/
│   │   └── i2c_scanner.ino         # Stage 1 I2C address + MPU6050 WHO_AM_I scanner
│   └── fall_monitor/
│       ├── config.h                # Device ID, NeuroBoard S3 GPIO 4/5, timing & cal constants
│       ├── fall_monitor.ino        # Non-blocking 50 Hz IMU sampler, 5 Hz OLED loop, CSV output
│       ├── imu.h / imu.cpp         # +/-8g, +/-500dps, 21Hz DLPF, resting gravity-preserving cal
│       └── oled.h / oled.cpp       # 128x64 SSD1306 UI (periphBegin=false to keep GPIO 4/5)
├── experiments/
│   ├── capture_and_plot_stage1.py  # Serial capture (dtr=True, rts=False), summary, 3-panel plot
│   ├── requirements.txt            # pyserial, numpy, pandas, matplotlib
│   └── stage1_data/                # Verified rest, tilt, and motion CSVs, summaries, and PNG plots
└── specs/                          # Topic & JSON schema specifications (Stage 3)
```

---

## Stage 1: Setup, Usage & Verified Results

### 1. Firmware Build & Upload (`arduino-cli`)

Verify wiring first with `i2c_scanner`, then flash `fall_monitor` (or open either `.ino` in Arduino IDE with the settings above):

```bash
# Compile & upload I2C scanner
arduino-cli compile --upload -p /dev/cu.usbmodem101 \
  --fqbn esp32:esp32:esp32s3:CDCOnBoot=cdc --warnings all \
  firmware/i2c_scanner

# Compile & upload Stage 1 offline monitor
arduino-cli compile --upload -p /dev/cu.usbmodem101 \
  --fqbn esp32:esp32:esp32s3:CDCOnBoot=cdc --warnings all \
  firmware/fall_monitor
```

**Firmware features verified:**

- Configures MPU6050 to `±8 g` accelerometer range, `±500 °/s` gyroscope range, and `21 Hz` DLPF.
- Runs a 2-second startup resting calibration (`200` samples) that removes gyro zero-rate bias and aligns the dominant resting gravity axis to `±1.0 g` (rather than zeroing out gravity).
- Samples non-blockingly at `50 Hz` (`micros()`), refreshes the 128×64 OLED at `5 Hz` (`periphBegin=false` preserves `Wire.begin(4, 5)`), and streams timestamped CSV over USB CDC.
- Supports interactive Serial commands: `c` (recalibrate flat), `p` (pause/resume CSV), `h` (reprint CSV header).

### 2. Python Environment & Capture/Plot Script

Set up a workspace virtual environment (Python `3.11` per `.python-version`):

```bash
uv venv .venv --python "$(cat .python-version)"
uv pip install --python .venv/bin/python -r experiments/requirements.txt
source .venv/bin/activate
```

Capture and plot trials *(close Arduino IDE Serial Monitor before capturing)*:

```bash
# Flat resting baseline + recalibration header
./experiments/capture_and_plot_stage1.py --label rest --duration 8 --recalibrate

# Slow orientation / tilt test (no recalibration)
./experiments/capture_and_plot_stage1.py --label tilt --duration 10

# Dynamic motion / shake test (no recalibration)
./experiments/capture_and_plot_stage1.py --label motion --duration 10

# Re-plot an existing CSV offline
./experiments/capture_and_plot_stage1.py --input experiments/stage1_data/20261204_225533_rest.csv --label rest
```

### 3. Measured Stage 1 Verification Data

| Trial | Samples / Span | Measured Rate | `a_mag_g` (mean ± std) | `a_mag_g` Range | `g_mag_dps` Max | Artifacts |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Rest** (flat) | 400 / 8.008 s | `49.83 Hz` | `0.9987 ± 0.0017 g` | `0.9938 – 1.0033 g` | `0.12 °/s` | [CSV](experiments/stage1_data/20261204_225533_rest.csv) · [Summary](experiments/stage1_data/20261204_225533_rest_summary.txt) · [Plot](experiments/stage1_data/20261204_225533_rest_plot.png) |
| **Tilt** (slow) | 503 / 10.041 s | `50.00 Hz` | `0.9980 ± 0.0406 g` | `0.8377 – 1.1768 g` | `106.86 °/s` | [CSV](experiments/stage1_data/20261204_225723_tilt.csv) · [Summary](experiments/stage1_data/20261204_225723_tilt_summary.txt) · [Plot](experiments/stage1_data/20261204_225723_tilt_plot.png) |
| **Motion** (shake) | 502 / 10.042 s | `49.89 Hz` | `1.0320 ± 0.3355 g` | `0.2670 – 3.2028 g` | `408.53 °/s` | [CSV](experiments/stage1_data/20261204_230000_motion.csv) · [Summary](experiments/stage1_data/20261204_230000_motion_summary.txt) · [Plot](experiments/stage1_data/20261204_230000_motion_plot.png) |

**Key Stage 1 takeaways:**

- Calibration removed a `+0.2298 g` factory offset on `+Z` (`raw_rest_mean_g`: `ax=0.0356`, `ay=0.0019`, `az=1.2298 g`, `raw_mag=1.2304 g`), bringing verified resting `a_mag_g` to `0.9999 ± 0.0018 g`.
- Dynamic hand motion reached `3.2028 g` and `408.53 °/s` without saturating `±8 g` / `±500 °/s`, confirming both adequate sensor headroom and why a naive `2.5 g` threshold needs the Stage 4 temporal verifier.

---

## Continuous Integration

[.github/workflows/ci.yml](.github/workflows/ci.yml) runs on pushes to `main` and pull requests targeting `main` or `dev`:

- **`firmware-check`:** Cross-compiles `firmware/fall_monitor` for `esp32:esp32:esp32s3:CDCOnBoot=cdc` with `--warnings all` (no physical board needed).
- **`python-check`:** Installs `experiments/requirements.txt`, checks syntax/`--help`, and runs `capture_and_plot_stage1.py --input` against a synthetic CSV to verify summary + PNG generation.

---

## Next Stage: Stage 2 — MQTT Broker (Docker Interim → Raspberry Pi Migration)

Because a **Raspberry Pi 4/5 is not currently available**, Stage 2 will deploy an authenticated **Eclipse Mosquitto** broker via **Docker** on the development machine on the same local Wi-Fi LAN, then switch cleanly to the Raspberry Pi once hardware is available.

### Stage 2 Plan (Docker Now)

- Add `broker/` with a `docker-compose.yml` (`eclipse-mosquitto:2`), sanitized `iot-lab.conf.template`, and setup/verification instructions:
  - Listener on port `1883` (`0.0.0.0`) for trusted lab LAN use (ensure host firewall allows TCP `1883` from the ESP32-S3's subnet).
  - Authentication enforced (`allow_anonymous false`) with separate `esp32_node` and `dashboard` accounts in a gitignored `passwd` file.
  - Message/session persistence enabled (`persistence true`).
- Run two-terminal smoke tests (`mosquitto_sub` / `mosquitto_pub`), verify anonymous connections are rejected, and verify broker restart recovery.

### Migration Plan When the Raspberry Pi Arrives

- Keep the exact same Mosquitto configuration (`iot-lab.conf.template`), credential separation (`esp32_node` / `dashboard`), topic hierarchy, and JSON schema contract.
- Install `mosquitto` and `mosquitto-clients` natively on Raspberry Pi OS (or run the same Docker setup on the Pi), copy over the configuration and generate `/etc/mosquitto/passwd`, reserve a stable LAN IP / hostname (e.g., `mqtt-pi.local`), and update only the broker host (`MQTT_HOST` / `secrets.h`) on the ESP32-S3 and Python worker—no protocol or application code changes required.
