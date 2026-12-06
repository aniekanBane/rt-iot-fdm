# MQTT Topic & JSON Payload Specification (`schema_version: 1`)

Contract between the **ESP32-S3 Edge Node** (`firmware/fall_monitor`) and the **Python Ingestion / Dashboard** (Stage 5), routed through the **Eclipse Mosquitto** broker (Stage 2).

---

## 1. Topic Hierarchy & QoS Policy

All topics are rooted under `fallmon/<device_id>/` (default `device_id = "node01"`):

| Topic | QoS | Retained | Cadence | Direction | Purpose |
| :--- | :---: | :---: | :--- | :--- | :--- |
| `fallmon/<device_id>/telemetry` | `0` | `false` | `10 Hz` (`100 ms`) | Node → Broker | Periodic IMU summary (`2–10 Hz` target; local sampling remains `50 Hz`) |
| `fallmon/<device_id>/event` | `1` | `false` | Event-driven | Node → Broker | Lifecycle & fall-state transitions with unique `event_id` for deduplication |
| `fallmon/<device_id>/status` | `1` | `true` | On connect + LWT | Node → Broker | Retained device online/offline presence |

> [!NOTE]
> **Clock Limitation:** The ESP32-S3 does not maintain an NTP/RTC wall-clock in Stage 3. Payloads carry monotonic `device_uptime_ms`, and the Stage 5 Python ingestion worker records the authoritative `received_utc` timestamp on arrival.

---

## 2. JSON Schemas

### 2.1 Telemetry (`fallmon/<device_id>/telemetry`, `QoS 0`, `retain=false`)

Published at `10 Hz` (`100 ms`) while connected to MQTT:

```json
{
  "schema_version": 1,
  "device_id": "node01",
  "fw_version": "stage3-0.3.0",
  "seq": 421,
  "device_uptime_ms": 42150,
  "ax_g": 0.0012,
  "ay_g": -0.0008,
  "az_g": 1.0001,
  "a_mag_g": 1.0001,
  "gx_dps": 0.05,
  "gy_dps": -0.03,
  "gz_dps": 0.01,
  "g_mag_dps": 0.06,
  "state": "NORMAL",
  "rssi_dbm": -54
}
```

### 2.2 Event (`fallmon/<device_id>/event`, `QoS 1`, `retain=false`)

Published on significant events (`boot`, `recalibrate`, and Stage 4 `fall_candidate`, `fall_detected`, `fall_cleared`). Because `QoS 1` guarantees **at-least-once** delivery, consumers must deduplicate by `event_id` (`"<device_id>-<seq>"`, zero-padded 6-digit sequence).

```json
{
  "schema_version": 1,
  "device_id": "node01",
  "event_id": "node01-000001",
  "seq": 1,
  "device_uptime_ms": 3450,
  "type": "boot",
  "state": "NORMAL",
  "accel_peak_g": 1.00,
  "post_impact_motion_g": 0.00,
  "gyro_peak_dps": 0.10,
  "algorithm_version": "stage3-none",
  "detail": "mqtt_connected"
}
```

### 2.3 Status & LWT (`fallmon/<device_id>/status`, `QoS 1`, `retain=true`)

Registered as the MQTT **Last Will and Testament (LWT)** before `connect()`, and updated immediately upon successful connection:

**Online (published on connect):**

```json
{
  "schema_version": 1,
  "device_id": "node01",
  "status": "online",
  "reason": "connected",
  "fw_version": "stage3-0.3.0",
  "ip": "10.192.23.150",
  "rssi_dbm": -54,
  "device_uptime_ms": 3420
}
```

**Offline (broker LWT on unexpected disconnect after ~15–23 s keepalive timeout):**

```json
{
  "schema_version": 1,
  "device_id": "node01",
  "status": "offline",
  "reason": "lwt"
}
```
