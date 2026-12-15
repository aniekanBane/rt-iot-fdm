# Controlled Fixture Trial Protocol

Operational protocol for executing controlled fixture trials, collecting strictly separated **tuning** and **held-out evaluation** datasets, and running **latency & resilience** checks on the `stage4-fsm-v1` fall-detection system.

> [NOTE]
> **Physical Safety:** All fall trials must be performed using a **controlled physical fixture** (e.g., padded drop/tilt rig, cushioned mat, or foam landing surface) rather than unsafe human falls.

---

## 1. System Pre-Flight Checklist

1. **Broker Running (choose one):**
   - **Docker Mosquitto (default):**

     ```bash
     docker compose up -d
     ```

     Ensure `.env` and `firmware/fall_monitor/secrets.h` point `MQTT_HOST` to your laptop's LAN IP.
   - **Portable ESP32-S3 Broker (`firmware/esp32_broker`):**
     - *SoftAP mode (`BROKER_USE_SOFTAP 1`):* Connect both `fall_monitor` (`secrets.h`) and your laptop (`.env`) to `FallMon-AP` and set `MQTT_HOST=192.168.4.1`.
     - *STA mode (`BROKER_USE_SOFTAP 0`):* Connect both to the same 2.4 GHz Wi-Fi and set `MQTT_HOST=mqtt-esp32.local` (or the broker's STA IP).
2. **Firmware Flashed:**
   - Flash `firmware/fall_monitor` (`fw_version: "stage4-0.4.0"`, `algorithm_version: "stage4-fsm-v1"`).
   - Confirm OLED shows `NORMAL` and `MQTT: OK`, and `dashboard/ingest_worker.py` receives `10 Hz` telemetry.
3. **Start Ingestion & Dashboard:**

   ```bash
   # Terminal 1
   .venv/bin/python dashboard/ingest_worker.py

   # Terminal 2 (optional live monitoring)
   .venv/bin/streamlit run dashboard/app.py
   ```

4. **Fixture & Sensor Mounting:**
   - Secure the NeuroBoard S3 + MPU6050 rigidly to the test fixture (avoid loose wires or rattling breadboard jumpers).
   - Place the fixture flat and still at startup (or send `c` over Serial) so resting calibration aligns gravity to `1.00 g`.

---

## 2. Strict Tuning vs. Held-Out Split

To avoid overfitting thresholds to the evaluation set:

1. **Phase A — Tuning Set (`experiments/data/tuning/`):**
   - Run **5–10 exploratory trials** (mix of controlled drops and brisk ADLs).
   - Inspect `a_mag_g`, `g_mag_dps`, and `fall_candidate` / `fall_detected` / `fall_cleared` behavior.
   - If needed, adjust Stage 4 constants in `firmware/fall_monitor/config.h`:
     - `FALL_IMPACT_ACCEL_G` (default `2.50f`)
     - `CANDIDATE_WINDOW_MS` (default `400`)
     - `VERIFY_WINDOW_MS` (default `1800`)
     - `VERIFY_MAX_ACCEL_DEV_G` (default `0.35f`)
     - `VERIFY_MAX_GYRO_DPS` (default `45.0f`)
     - `VERIFY_MEAN_ACCEL_DEV_G` (default `0.15f`)
     - `VERIFY_REJECT_SAMPLES` (default `5`)
     - `ALERT_COOLDOWN_MS` (default `10000`)
   - **Freeze `config.h`** and re-flash before starting Phase B. **Do not modify thresholds after Phase B begins.**

2. **Phase B — Held-Out Evaluation Set (`experiments/data/eval/`):**
   - Execute **40 trials total**: **20 Positive (Fall)** + **20 Negative (ADL / Hard-Negative)**.
   - Record every trial's exact window in `experiments/data/eval/eval_manifest.csv`.

---

## 3. Held-Out Trial Matrix (20 Falls + 20 ADLs)

### Positive Class (`label = 1`, 20 Trials)

Each fall trial consists of a controlled drop/tip onto a padded surface followed by **`≥ 3 s` of post-impact stillness** (longer than `CANDIDATE_WINDOW_MS + VERIFY_WINDOW_MS = 2.2 s`).

| Scenario Code | Description | Count |
| :--- | :--- | :---: |
| `fall_forward` | Forward drop onto padded mat + stillness | 7 |
| `fall_backward` | Backward drop onto padded mat + stillness | 7 |
| `fall_lateral` | Sideways (left/right) drop onto padded mat + stillness | 6 |
| **Total Positive** | | **20** |

### Negative Class (`label = 0`, 20 Trials)

Hard-negative activities of daily living (ADLs) and sharp transients that must **not** produce a sustained `fall_detected` alert.

| Scenario Code | Description | Count |
| :--- | :--- | :---: |
| `adl_brisk_motion` | Brisk shaking/walking motion for `4–5 s` (tests `VERIFY` rejection) | 5 |
| `adl_sit_down` | Rapid sit-down / placement onto chair/mat followed by normal micro-motion | 5 |
| `adl_pickup` | Bend/pick-up motion and return upright | 4 |
| `adl_slow_tilt` | Slow `90°` orientation change without high-g impact | 3 |
| `adl_desk_tap` | Sharp tap/knock near fixture followed by immediate small movement | 3 |
| **Total Negative** | | **20** |

---

## 4. Per-Trial Execution Procedure

1. Confirm the device state is `NORMAL` (wait for `10 s` `ALERT_COOLDOWN_MS` to expire, or send `r` over Serial to reset an active alert).
2. Record `start_epoch` (current UTC Unix timestamp in seconds) before starting the motion.
3. Perform the single trial action (fall + `≥ 3 s` stillness, or ADL motion).
4. Wait until the `CANDIDATE → VERIFY` window (`2.2 s`) completes (and if `ALERT` triggers, wait for `fall_cleared` or send `r`).
5. Record `end_epoch` (current UTC Unix timestamp in seconds) and append the row to `experiments/data/eval/eval_manifest.csv`.
6. Keep at least a **`5 s` quiet gap** between consecutive trials so event windows never overlap.

### Manifest Format (`eval_manifest.csv`)

```csv
trial_id,label,scenario,start_epoch,end_epoch,notes
T01,1,fall_forward,1765290000.0,1765290008.0,padded mat drop
T02,0,adl_brisk_motion,1765290015.0,1765290023.0,continuous shake 4s
```

- `label`: `1` = Fall (Positive), `0` = Non-Fall ADL (Negative).
- `start_epoch` / `end_epoch`: UTC epoch seconds matching `events.received_epoch` in `dashboard/data/fall_monitor.db`.

---

## 5. Latency & Resilience Test Scenarios

Execute after (or alongside) the held-out trials and record results with `experiments/test_resilience.py`:

1. **End-to-End Alert Latency:** Across `≥ 10` `fall_detected` events, compare the edge detection timestamp (`t_detected` from Serial) against `events.received_epoch` in SQLite; report **median**, **p95**, and **max** latency (`ms`).
2. **Broker Restart Recovery:** While streaming `10 Hz` telemetry, restart the broker (`docker compose restart mosquitto` or power-cycle `esp32_broker`). Verify `fall_monitor` reconnects automatically via exponential backoff (`2 s – 30 s`) and `device_status` returns to `online`.
3. **Unexpected Disconnect / LWT Offline Detection:** Power off or disconnect `fall_monitor` Wi-Fi. Measure elapsed time until `device_status.status == 'offline'` (`reason == 'lwt'`, expected `~15–23 s` with `MQTT_KEEPALIVE_SEC = 15`).
4. **Ingest Worker Restart & `QoS 1` Deduplication:** Stop and restart `dashboard/ingest_worker.py` while replaying/delivering `QoS 1` events. Verify `worker_heartbeat.events_deduplicated` increments on duplicate `event_id`s and `events` retains exactly one row per `event_id`.
