# Engineering Report: Real-Time IoT Fall Detection & Monitoring

**Project:** Real-Time IoT Fall Detection and Monitoring (`stage4-0.4.0` / `stage4-fsm-v1`)  
**Disclaimer:** *Educational IoT prototype only — not a certified medical or emergency alert device.*

---

## 1. System Architecture Summary

The system implements a decoupled 3-tier IoT architecture:

```mermaid
flowchart LR
    subgraph Edge["Tier 1: Edge Node (ESP32-S3)"]
        IMU["MPU6050 IMU (50 Hz)"] --> FSM["Stage 4 FSM (stage4-fsm-v1)"]
        FSM --> OLED["SSD1306 OLED (5 Hz)"]
        FSM --> MQTT_TX["Non-blocking MQTT Client"]
    end

    subgraph Broker["Tier 2: MQTT Broker (TCP 1883)"]
        BRK["Eclipse Mosquitto / ESP32 PicoMQTT"]
    end

    subgraph Station["Tier 3: Monitoring Station"]
        W["ingest_worker.py (paho-mqtt 2.x)"] --> DB["SQLite WAL (fall_monitor.db)"]
        DB --> UI["Streamlit + Plotly (app.py)"]
    end

    MQTT_TX -->|"telemetry (QoS 0), event & status (QoS 1)"| BRK
    BRK -->|"Authenticated Subscribe"| W
```

1. **Edge Node (`firmware/fall_monitor/`):** ECE NeuroBoard S3 (ESP32-S3) + MPU6050 6-axis IMU (`0x68`, `±8 g`, `±500 °/s`, `21 Hz` DLPF) + SSD1306 128×64 OLED (`0x3C`). Samples at `50 Hz`, runs the local temporal fall-detection state machine (`stage4-fsm-v1`) even when offline, refreshes the OLED at `5 Hz`, and publishes `10 Hz` telemetry (`QoS 0`), lifecycle/fall events (`QoS 1`), and LWT status (`QoS 1`, retained).
2. **MQTT Broker (`broker/` & `firmware/esp32_broker/`):**
   - *Docker / Raspberry Pi Broker:* Authenticated Eclipse Mosquitto (`2.1.4-alpine`, TCP `1883`, `persistence true`, `allow_anonymous false`).
   - *Portable Field Broker:* Second ESP32-S3 running `PicoMQTT::Server` (`esp32_broker.ino`) in SoftAP (`FallMon-AP`, `192.168.4.1`) or STA (`mqtt-esp32.local`) mode with `esp32_node` / `dashboard` credential checks.
3. **Monitoring Station (`dashboard/`):** Decoupled `paho-mqtt` 2.x ingestion worker (`ingest_worker.py`) writing to SQLite WAL (`dashboard/data/fall_monitor.db`) with `event_id` deduplication, paired with a live Streamlit + Plotly dashboard (`app.py`).

![I2C Sensor & OLED Bring-Up](images/mpu_oled_detect.png)
*Figure 1: I²C bus detection of MPU6050 (`0x68`) and SSD1306 OLED (`0x3C`) on NeuroBoard S3.*

![Portable ESP32-S3 MQTT Broker](images/esp32_broker.png)
*Figure 2: Portable ESP32-S3 `PicoMQTT` broker (`esp32_broker.ino`) authenticating `esp32_node` and `dashboard` clients.*

![Streamlit Live Monitoring Dashboard](images/streamlit-python-dashboard.png)
*Figure 3: Live Streamlit + Plotly monitoring dashboard displaying real-time IMU telemetry, device status, and fall events.*

---

## 2. Calibration & Frozen Stage 4 Parameters

### Startup Resting Calibration (Stage 1)

From the Stage 6 baseline capture (`20261209_213628_tune_rest_summary.txt`), startup calibration removed factory accelerometer bias (`ax = 0.0398 g`, `ay = -0.0233 g`, `az = 0.2274 g`; raw resting magnitude `1.2282 g`) and gyroscope zero-rate bias (`gx = -1.441 °/s`, `gy = 3.115 °/s`, `gz = -0.235 °/s`), yielding verified resting `a_mag_g = 0.9998 ± 0.0019 g` (`+Z` gravity-aligned).

### Stage 4 Temporal State Machine (`config.h`, Frozen)

`NORMAL → CANDIDATE → VERIFY → ALERT` with `10 s` cooldown:

```mermaid
stateDiagram-v2
    [*] --> NORMAL
    NORMAL --> CANDIDATE: a_mag_g >= 2.20 g (fall_candidate)
    CANDIDATE --> VERIFY: 400 ms window elapsed
    VERIFY --> NORMAL: 5 active samples or mean dev > 0.15 g (fall_cleared)
    VERIFY --> ALERT: 1800 ms inactivity confirmed (fall_detected)
    ALERT --> NORMAL: 10000 ms cooldown or serial 'r' (fall_cleared)
```

| Parameter | Value | Purpose |
| :--- | :--- | :--- |
| `FALL_IMPACT_ACCEL_G` | `2.20 g` | Impact threshold to enter `CANDIDATE` (tuned from `2.50 g` baseline) |
| `CANDIDATE_WINDOW_MS` | `400 ms` | Impact ringing & peak capture window |
| `VERIFY_WINDOW_MS` | `1800 ms` | Post-impact inactivity verification window |
| `VERIFY_MAX_ACCEL_DEV_G` | `0.35 g` | Max `\|a_mag_g - 1.0\|` allowed per sample |
| `VERIFY_MAX_GYRO_DPS` | `45.0 °/s` | Max `g_mag_dps` allowed per sample |
| `VERIFY_MEAN_ACCEL_DEV_G` | `0.15 g` | Max mean `\|a_mag_g - 1.0\|` across `VERIFY` |
| `VERIFY_REJECT_SAMPLES` | `5` (`100 ms`) | Consecutive active samples to reject back to `NORMAL` |
| `ALERT_COOLDOWN_MS` | `10000 ms` | Hold `ALERT` before auto-clearing |

| Normal State (`NORMAL`) | Fall Alert State (`ALERT`) |
| :---: | :---: |
| ![OLED Normal State](images/normal_state.jpg) | ![OLED Fall Alert](images/fall_alert.jpg) |

---

## 3. Tuning Set Observations & Threshold Calibration

1. **Initial Baseline (`2.50 g`):** Confirmed `tune_fall_02` (`3.34 g`) and `tune_fall_04` (`3.77 g`) and rejected 5/5 ADLs, but missed `2.35–2.498 g` padded-mat falls in the initial `2.50 g` held-out run (`TP=4, FP=3, FN=16, TN=17`, `F1=29.63%`).
2. **Re-Tuning (`N = 4` controlled falls + `5` ADLs):** `tune_drop` (`7.91 g`, `729.8 °/s`), `tune_fall_forward` (`2.64 g`, `417.5 °/s`), `tune_fall_backward` (`2.73 g`, `519.5 °/s`), and `tune_fall_lateral` (`4.29 g`, `747.9 °/s`) all confirmed `fall_detected` (`4/4`) with `0` ADL false alerts. Because forward/backward drops peaked just above `2.50 g`, `FALL_IMPACT_ACCEL_G` was lowered to **`2.20 g`** in `config.h` and frozen before the final `N = 40` held-out evaluation.

---

## 4. Held-Out Evaluation Results (`N = 40`: 20 Falls, 20 ADLs)

Scored via [evaluate.py](../experiments/evaluate.py) against `experiments/data/eval/eval_manifest.csv` and `dashboard/data/fall_monitor.db`:

### Confusion Matrix & Summary Metrics (`2.20 g` Frozen Firmware)

| | Predicted: Non-Fall (`0`) | Predicted: Fall (`1`) |
| :--- | :---: | :---: |
| **Actual: Non-Fall (`0`)** | **TN = 20** | **FP = 0** |
| **Actual: Fall (`1`)** | **FN = 12** | **TP = 8** |

- **Accuracy:** `70.00%` *(up from `52.50%` at `2.50 g`)*
- **Precision:** `100.00%` *(up from `57.14%`)*
- **Recall (Sensitivity):** `40.00%` *(up from `20.00%`)*
- **Specificity:** `100.00%` *(up from `85.00%`)*
- **F1-Score:** `57.14%` *(up from `29.63%`)*

![Confusion Matrix](../experiments/data/eval/confusion_matrix.png)
*Figure 4: Held-out confusion matrix (`N = 40`: 20 controlled falls, 20 hard-negative ADLs, `FALL_IMPACT_ACCEL_G = 2.20 g`).*

### Per-Scenario Breakdown

| Scenario | Class | Total | TP | FP | FN | TN | Candidates |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `fall_forward` | Fall (`1`) | 7 | 4 | 0 | 3 | 0 | 6 |
| `fall_backward` | Fall (`1`) | 7 | 3 | 0 | 4 | 0 | 6 |
| `fall_lateral` | Fall (`1`) | 6 | 1 | 0 | 5 | 0 | 2 |
| `adl_brisk_motion` | ADL (`0`) | 5 | 0 | 0 | 0 | 5 | 0 |
| `adl_sit_down` | ADL (`0`) | 5 | 0 | 0 | 0 | 5 | 0 |
| `adl_pickup` | ADL (`0`) | 4 | 0 | 0 | 0 | 4 | 0 |
| `adl_slow_tilt` | ADL (`0`) | 3 | 0 | 0 | 0 | 3 | 0 |
| `adl_desk_tap` | ADL (`0`) | 3 | 0 | 0 | 0 | 3 | 0 |

### Root-Cause Analysis

1. **Zero False Positives (`20 / 20` TN, `100%` Specificity):** All five ADL categories passed with `0` false alerts.
2. **Candidate Detection vs. `VERIFY` Rejections (`14 / 20` Candidates → `8 / 20` TP):** `6/7` forward falls and `6/7` backward falls triggered `fall_candidate`, but `6` total candidates (`2` forward, `3` backward, `1` lateral) were cleared in `VERIFY` due to post-impact mat bounce/settling extending past `CANDIDATE_WINDOW_MS = 400 ms`. Lateral drops mostly stayed below `2.20 g` (`2/6` candidates).
3. **Recommended Algorithm Improvement (Future Work):** Widen `CANDIDATE_WINDOW_MS` slightly (`400 → 600 ms`) for soft mats and pair a lower impact/free-fall threshold with a **gyroscope / orientation-change gate** (`gyro_peak_dps >= 150 °/s`) to recover lateral cushioned falls without admitting desk taps.

---

## 5. Latency & Resilience Test Results

Tested against the portable ESP32-S3 broker (`mqtt-esp32.local:1883`, `PicoMQTT`) and `dashboard/ingest_worker.py`:

| Test | Command | Result | Measured Details |
| :--- | :--- | :---: | :--- |
| **FSM & Transport Latency** | `test_resilience.py latency --limit 20` | **Measured** | Edge `CANDIDATE → ALERT` window: `median = 2670.5 ms`, `p95 = 4358.2 ms`, `max = 4665.0 ms`. MQTT/Worker delta: `median = +104.5 ms`, `p95 = +291.2 ms`, `max = 707.6 ms`. |
| **QoS 1 Deduplication** | `test_resilience.py dedup` | **PASS** | Replayed `node01-000042`; `events` row count stayed `94`, `events_deduplicated` incremented `0 → 1`. |
| **Broker Restart Recovery** | `test_resilience.py broker-restart` | **PASS** | Worker and `node01` automatically reconnected and returned `online` in `17.69 s`. |
| **LWT Offline Detection** | `test_resilience.py lwt` | **FAIL (Broker Limitation)** | `node01` did not transition to `offline` within `45 s` on `esp32_broker` (`PicoMQTT`). Unlike Eclipse Mosquitto (which triggers keepalive LWT at `~15–23 s`), `PicoMQTT` did not emit the keepalive LWT message. |

---

## 6. Known Limitations & Next Steps

- **Clock Model:** The ESP32-S3 has no NTP/RTC; `received_utc` / `received_epoch` at the Python ingest worker is the authoritative wall-clock timestamp.
- **Broker Choice for LWT & Persistence:** Use **Eclipse Mosquitto** (`docker-compose.yml` or Raspberry Pi 4/5) when guaranteed LWT offline detection and disk-backed `QoS 1` persistence across broker restarts are required; use `firmware/esp32_broker` for portable demos.
- **Next Firmware Iteration:** Add a gyroscope/orientation-change gate to `FallDetector` to improve cushioned-fall recall and reject stationary desk taps.
