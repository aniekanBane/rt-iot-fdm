# Real-Time IoT Fall Detection and Monitoring

An 3-tier IoT fall-detection prototype (*not* a certified medical or emergency alert device) with separated responsibilities across edge sensing, MQTT routing, and ingestion/visualization:

1. **Edge Node (ECE NeuroBoard S3 / ESP32-S3 + MPU6050 + SSD1306 OLED):** Samples 6-axis IMU motion over I²C, calibrates resting offsets, renders live local status on the OLED (even offline), runs fall-detection logic, and acts strictly as an **MQTT publisher/client**.
2. **MQTT Broker (Eclipse Mosquitto):** Authenticates clients, enforces session/persistence rules, and routes telemetry, events, and LWT status over the local LAN (TCP `1883`; starting on **Docker** until a **Raspberry Pi 4/5** is available) or experimental **esp32 PicoMQTT**.
3. **Monitoring Station (Python Ingestion Worker + Storage + Dashboard):** Subscribes to MQTT topics, validates and deduplicates JSON payloads, persists history, and renders live charts and event timelines.

---

## Project Roadmap & Current Status

| Stage | Scope | Status |
| :--- | :--- | :--- |
| **Stage 1** | Edge hardware bring-up (`i2c_scanner`), MPU6050 calibration, 128×64 OLED UI, 50 Hz CSV logging & Python plotting | **Completed** |
| **Stage 2** | Authenticated Eclipse Mosquitto MQTT broker (**Docker** interim setup → **Raspberry Pi 4/5** migration when available) | **Completed** |
| **Stage 3** | Topic/JSON schema spec, ESP32-S3 Wi-Fi & non-blocking MQTT client (`QoS 0` telemetry, `QoS 1` events, LWT status) | **Completed** |
| **Stage 4** | Edge temporal 4-state fall-detection state machine (`NORMAL → CANDIDATE → VERIFY → ALERT`) + cooldown | **Completed** |
| **Stage 5** | Decoupled Python MQTT ingestion worker (`paho-mqtt` 2.x), deduplicated SQLite/CSV storage, Streamlit/Plotly dashboard | **Completed** |
| **Stage 6** | Controlled fixture trials (separate tuning & held-out evaluation sets), confusion matrix, latency & resilience tests, final report | **Completed** |

---

## Hardware & Wiring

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
├── docker-compose.yml              # Eclipse Mosquitto broker container (port 1883)
├── broker/
│   ├── config/
│   │   └── mosquitto.conf          # Authenticated listener, persistence, stdout logging
│   ├── entrypoint.sh               # Auto-generates /mosquitto/config/passwd from .env on init
│   └── verify_broker.sh            # Broker smoke tests (auth, pub/sub, persistence)
├── dashboard/
│   ├── data/
│   │   └── schema.sql              # SQLite WAL schema (telemetry, events, device_status, worker_heartbeat)
│   ├── app.py                      # Streamlit + Plotly live dashboard UI
│   ├── ingest_worker.py            # Decoupled paho-mqtt 2.x ingestion worker -> SQLite WAL
│   ├── requirements.txt            # paho-mqtt, streamlit, plotly, pandas, python-dotenv, pytest
│   ├── schema.py                   # Topic parsing & schema_version=1 payload validation
│   ├── simulate_node.py            # Optional ESP32-S3 MQTT simulator for UI/ingest testing
│   ├── storage.py                  # Thread-safe SQLite WAL persistence & QoS 1 deduplication
│   └── test_dashboard.py           # Unit tests for validation, deduplication & LWT coalescing
├── firmware/
│   ├── esp32_broker/               # (Optional) Experimental ESP32-S3 PicoMQTT broker (SoftAP/STA)
│   │   ├── esp32_broker.ino        # Portable RAM-only broker on port 1883 (auth: esp32_node/dashboard)
│   │   └── secrets.h.example       # Template for secrets.h (SoftAP/STA + MQTT)
│   ├── i2c_scanner/
│   │   └── i2c_scanner.ino         # I2C address + MPU6050 WHO_AM_I scanner
│   └── fall_monitor/
│       ├── config.h                # Device ID, GPIO 4/5, timing, cal, MQTT & FSM constants
│       ├── fall_detector.h / .cpp  # Temporal 4-state FSM (NORMAL->CANDIDATE->VERIFY->ALERT)
│       ├── fall_monitor.ino        # 50 Hz IMU, FSM, 5 Hz OLED, 10 Hz MQTT telemetry & CSV
│       ├── imu.h / imu.cpp         # +/-8g, +/-500dps, 21Hz DLPF, resting gravity-preserving cal
│       ├── mqtt_client.h / .cpp    # Non-blocking Wi-Fi + MQTT (QoS 0/1, LWT, backoff)
│       ├── oled.h / oled.cpp       # 128x64 SSD1306 UI (periphBegin=false to keep GPIO 4/5)
│       └── secrets.h.example       # Template for secrets.h (Wi-Fi + MQTT)
├── experiments/
│   ├── capture_and_plot.py         # Serial capture (dtr=True, rts=False), summary, 3-panel plot
│   ├── config.py                   # Shared data/manifest path constants
│   ├── evaluate.py                 # Held-out confusion matrix & per-scenario evaluator
│   ├── protocol.md                 # Controlled fixture trial protocol
│   ├── test_resilience.py          # Latency, LWT, broker-restart & QoS 1 dedup checks
│   ├── requirements.txt            # pyserial, numpy, pandas, matplotlib
│   ├── data/                       # Tuning & held-out evaluation CSVs, summaries & plots
│   └── stage1_data/                # Verified rest, tilt, and motion CSVs, summaries, and PNG plots
└── specs/
    ├── bom.md                      # Hardware & software bill of materials
    └── mqtt_schema.md              # MQTT topics, QoS policy & JSON schemas
```

---

## Setup, Usage & Verified Results

### 1. Firmware Build & Upload (`arduino-cli`)

Verify wiring first with `i2c_scanner`, then flash `fall_monitor` (or open either `.ino` in Arduino IDE with the settings above):

replace `<com-port>` with the device serial port

```bash
# Compile & upload I2C scanner
arduino-cli compile --upload -p <com-port> \
  --fqbn esp32:esp32:esp32s3:CDCOnBoot=cdc --warnings all \
  firmware/i2c_scanner

# Compile & upload I2C offline monitor
arduino-cli compile --upload -p <com-port> \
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
./experiments/capture_and_plot.py --label rest --duration 8 --recalibrate

# Slow orientation / tilt test (no recalibration)
./experiments/capture_and_plot.py --label tilt --duration 10

# Dynamic motion / shake test (no recalibration)
./experiments/capture_and_plot.py --label motion --duration 10

# Re-plot an existing CSV offline
./experiments/capture_and_plot.py --input experiments/stage1_data/20261204_225533_rest.csv --label rest
```

### 3. Measured Verification Data

| Trial | Samples / Span | Measured Rate | `a_mag_g` (mean ± std) | `a_mag_g` Range | `g_mag_dps` Max | Artifacts |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Rest** (flat) | 400 / 8.008 s | `49.83 Hz` | `0.9987 ± 0.0017 g` | `0.9938 – 1.0033 g` | `0.12 °/s` | [CSV](experiments/stage1_data/20261204_225533_rest.csv) · [Summary](experiments/stage1_data/20261204_225533_rest_summary.txt) · [Plot](experiments/stage1_data/20261204_225533_rest_plot.png) |
| **Tilt** (slow) | 503 / 10.041 s | `50.00 Hz` | `0.9980 ± 0.0406 g` | `0.8377 – 1.1768 g` | `106.86 °/s` | [CSV](experiments/stage1_data/20261204_225723_tilt.csv) · [Summary](experiments/stage1_data/20261204_225723_tilt_summary.txt) · [Plot](experiments/stage1_data/20261204_225723_tilt_plot.png) |
| **Motion** (shake) | 502 / 10.042 s | `49.89 Hz` | `1.0320 ± 0.3355 g` | `0.2670 – 3.2028 g` | `408.53 °/s` | [CSV](experiments/stage1_data/20261204_230000_motion.csv) · [Summary](experiments/stage1_data/20261204_230000_motion_summary.txt) · [Plot](experiments/stage1_data/20261204_230000_motion_plot.png) |

**Key takeaways:**

- Calibration removed a `+0.2298 g` factory offset on `+Z` (`raw_rest_mean_g`: `ax=0.0356`, `ay=0.0019`, `az=1.2298 g`, `raw_mag=1.2304 g`), bringing verified resting `a_mag_g` to `0.9999 ± 0.0018 g`.
- Dynamic hand motion reached `3.2028 g` and `408.53 °/s` without saturating `±8 g` / `±500 °/s`, confirming both adequate sensor headroom and why a naive `2.5 g` threshold needs the temporal verifier.

---

## Continuous Integration

[.github/workflows/ci.yml](.github/workflows/ci.yml) runs on pushes to `main` and pull requests targeting `main` or `dev`:

- **`firmware-check`:** Cross-compiles `firmware/fall_monitor` for `esp32:esp32:esp32s3:CDCOnBoot=cdc` with `--warnings all` (no physical board needed).
- **`python-check`:** Installs `experiments/requirements.txt`, checks syntax/`--help`, and runs `capture_and_plot.py --input` against a synthetic CSV to verify summary + PNG generation.
- **`broker-check`:** Validates `docker-compose.yml` and broker shell scripts, starts Mosquitto with ephemeral CI credentials, and runs [`broker/verify_broker.sh`](broker/verify_broker.sh).
- **`dashboard-check`:** Installs `dashboard/requirements.txt`, checks `dashboard/app.py` syntax and worker/simulator `--help`, and runs `pytest -v dashboard/test_dashboard.py`.

---

## MQTT Broker (Docker Interim → Raspberry Pi Migration)

Because a **Raspberry Pi 4/5** is not yet available, Stage 2 runs an authenticated **Eclipse Mosquitto** (`eclipse-mosquitto:2.1.4-alpine`) broker via **Docker** on the development machine on the same local Wi-Fi LAN, ready to migrate cleanly to a Raspberry Pi later.

### 1. Broker Configuration & Credentials

- [`docker-compose.yml`](docker-compose.yml) exposes TCP `1883` and persists data/logs in Docker named volumes (`mosquitto-data`, `mosquitto-log`).
- [`broker/config/mosquitto.conf`](broker/config/mosquitto.conf) configures:
  - `listener 1883 0.0.0.0` (trusted lab LAN; ensure the host firewall allows TCP `1883` from the ESP32-S3 subnet)
  - `allow_anonymous false` with `password_file /mosquitto/config/passwd`
  - `persistence true` (`persistence_location /mosquitto/data/`)
  - `connection_messages true` and timestamped `stdout` logging

Create a `.env` file with the `esp32_node` and `dashboard` credentials, then start the broker—[`broker/entrypoint.sh`](broker/entrypoint.sh) automatically generates `/mosquitto/config/passwd` on container startup before handing off to `/docker-entrypoint.sh`:

```txt
MQTT_HOST=localhost
MQTT_PORT=1883
MQTT_ESP32_USER=esp32_node
MQTT_ESP32_PASS=<strong-esp32-password>
MQTT_DASHBOARD_USER=dashboard
MQTT_DASHBOARD_PASS=<strong-dashboard-password>
```

```bash
docker compose up -d
```

### 2. Verified Smoke Tests

Run [`broker/verify_broker.sh`](broker/verify_broker.sh) to verify authentication, pub/sub, and restart persistence:

```bash
./broker/verify_broker.sh
```

**Verified checks:**

- Anonymous `mosquitto_pub` rejected (`Connection Refused: not authorised`).
- Invalid password rejected (`Connection Refused: not authorised`).
- Authenticated `esp32_node` → `dashboard` pub/sub (`QoS 1`) succeeds over TCP `1883`.
- Retained `QoS 1` message survives `docker compose restart mosquitto` (`Restored 1 base messages`, `Restored 1 retained messages`).

### 3. Migration Plan When the Raspberry Pi Arrives

- Keep the exact same Mosquitto configuration ([`broker/config/mosquitto.conf`](broker/config/mosquitto.conf)), credential separation (`esp32_node` / `dashboard`), topic hierarchy, and JSON schema contract.
- Install `mosquitto` and `mosquitto-clients` natively on Raspberry Pi OS (or run the same Docker Compose stack on the Pi), copy over the configuration and generate `/etc/mosquitto/passwd`, reserve a stable LAN IP / hostname (e.g., `mqtt-pi.local`), and update only `MQTT_HOST` in `.env` / `secrets.h`—no protocol or application code changes required.

### 4. Optional Experimental ESP32-S3 Broker (`firmware/esp32_broker`)

> **Note:** Eclipse Mosquitto cannot run on an ESP32. Use [`firmware/esp32_broker`](firmware/esp32_broker/esp32_broker.ino) only for portable/offline field demos when neither Docker nor a Raspberry Pi is available.

- **Library:** `PicoMQTT` (`1.3.0`, RAM-only retained/session state; no disk persistence).
- **Setup:** Copy [`firmware/esp32_broker/secrets.h.example`](firmware/esp32_broker/secrets.h.example) to `firmware/esp32_broker/secrets.h`, set `BROKER_USE_SOFTAP` (`1` = standalone `FallMon-AP` at `192.168.4.1`, `0` = join `2.4 GHz` Wi-Fi as `mqtt-esp32.local`), and flash to a second ESP32-S3:

  ```bash
  arduino-cli compile --upload -p <com-port> \
    --fqbn esp32:esp32:esp32s3:CDCOnBoot=cdc --warnings all \
    firmware/esp32_broker
  ```

- **Connect clients:** Point `MQTT_HOST` in `firmware/fall_monitor/secrets.h` to `192.168.4.1` (SoftAP) or `mqtt-esp32.local` / the broker's STA IP, and run `python dashboard/ingest_worker.py --host <broker-ip>` without modifying any Python or node application code.

---

## Python Ingest Worker & Dashboard

Decouples MQTT ingestion from visualization using **SQLite WAL mode** (`dashboard/data/fall_monitor.db`) so the background worker writes continuously while the Streamlit UI queries concurrently.

### 1. Install Dependencies

```bash
uv pip install --python .venv/bin/python -r dashboard/requirements.txt
```

### 2. Run the Ingest Worker & Live UI

Ensure the Mosquitto broker is running (`docker compose up -d`) and `.env` is configured, then start the worker and dashboard in separate terminals:

```bash
# Terminal 1: Decoupled MQTT ingest worker (reads MQTT_* from .env)
python dashboard/ingest_worker.py

# Terminal 2: Streamlit + Plotly live dashboard (http://localhost:8501)
streamlit run dashboard/app.py
```

Optional node simulator (publishes `status`, `10 Hz` telemetry, and a simulated fall sequence if no ESP32-S3 is connected):

```bash
python dashboard/simulate_node.py --duration 20 --trigger-fall-at 4
```

### 3. Run Dashboard Unit Tests

```bash
pytest -v dashboard/test_dashboard.py
```

## Edge Temporal Fall-Detection State Machine

Implemented in [`firmware/fall_monitor/fall_detector.h`](firmware/fall_monitor/fall_detector.h) and [`firmware/fall_monitor/fall_detector.cpp`](firmware/fall_monitor/fall_detector.cpp) (`algorithm_version: "stage4-fsm-v1"`, `fw_version: "stage4-0.4.0"`), running locally on every `50 Hz` IMU sample regardless of Wi-Fi/MQTT connectivity:

1. **`NORMAL → CANDIDATE`**: Triggers when `a_mag_g >= 2.20 g` (`FALL_IMPACT_ACCEL_G`) and emits `fall_candidate` (`detail: "impact_threshold_exceeded"`).
2. **`CANDIDATE → VERIFY`**: Captures peak `accel_peak_g` and `gyro_peak_dps` across a `400 ms` (`CANDIDATE_WINDOW_MS`) impact window before entering post-impact verification.
3. **`VERIFY → ALERT` / `NORMAL`**: Evaluates post-impact inactivity over `1800 ms` (`VERIFY_WINDOW_MS`):
   - Rejects back to `NORMAL` (`fall_cleared`, `"post_impact_motion_resumed"`) if `5` consecutive samples (`100 ms`) exceed `|a_mag_g - 1.0| > 0.35 g` or `g_mag_dps > 45.0 °/s`, or if the window mean `|a_mag_g - 1.0| > 0.15 g` (`"post_impact_motion_exceeded"`).
   - Otherwise confirms `ALERT` and emits `fall_detected` (`"post_impact_inactivity_confirmed"`).
4. **`ALERT` Cooldown**: Displays an inverted `FALL ALERT` banner with the impact peak on the OLED, holds `ALERT` for `10000 ms` (`ALERT_COOLDOWN_MS`), and then clears to `NORMAL` (`fall_cleared`, `"cooldown_expired"`). Serial command `r` manually resets an active alert (`"manual_reset"`).

---

## Evaluation & Final Report

- **Protocol & Scripts:** [`experiments/protocol.md`](experiments/protocol.md), [`evaluate.py`](experiments/evaluate.py), and [`test_resilience.py`](experiments/test_resilience.py).
- **Final Report:** [`docs/report.md`](docs/report.md) summarizes the `N = 40` held-out confusion matrix (`TP=8, FP=0, FN=12, TN=20`, `Precision=100.0%`, `Recall=40.0%`, `Specificity=100.0%`, `F1=57.14%`), latency (`median +104.5 ms` MQTT/worker delta), and resilience tests (`dedup` PASS, `broker-restart` PASS in `17.69 s`, `PicoMQTT` LWT limitation documented).
