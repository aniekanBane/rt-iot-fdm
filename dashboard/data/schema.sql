-- Table schema for the telemetry and events tables

CREATE TABLE IF NOT EXISTS telemetry (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    received_utc TEXT NOT NULL,
    received_epoch REAL NOT NULL,
    device_id TEXT NOT NULL,
    fw_version TEXT NOT NULL,
    seq INTEGER NOT NULL,
    device_uptime_ms INTEGER NOT NULL,
    ax_g REAL NOT NULL,
    ay_g REAL NOT NULL,
    az_g REAL NOT NULL,
    a_mag_g REAL NOT NULL,
    gx_dps REAL NOT NULL,
    gy_dps REAL NOT NULL,
    gz_dps REAL NOT NULL,
    g_mag_dps REAL NOT NULL,
    state TEXT NOT NULL,
    rssi_dbm INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL,
    received_utc TEXT NOT NULL,
    received_epoch REAL NOT NULL,
    device_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    device_uptime_ms INTEGER NOT NULL,
    event_type TEXT NOT NULL,
    state TEXT NOT NULL,
    accel_peak_g REAL NOT NULL,
    post_impact_motion_g REAL NOT NULL,
    gyro_peak_dps REAL NOT NULL,
    algorithm_version TEXT NOT NULL,
    detail TEXT NOT NULL,
    UNIQUE(event_id, device_uptime_ms)
);

CREATE TABLE IF NOT EXISTS device_status (
    device_id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    reason TEXT NOT NULL,
    fw_version TEXT,
    ip TEXT,
    rssi_dbm INTEGER,
    device_uptime_ms INTEGER,
    updated_utc TEXT NOT NULL,
    updated_epoch REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS worker_heartbeat (
    worker_id TEXT PRIMARY KEY,
    connected INTEGER NOT NULL,
    broker_host TEXT NOT NULL,
    broker_port INTEGER NOT NULL,
    messages_received INTEGER NOT NULL,
    events_deduplicated INTEGER NOT NULL,
    validation_errors INTEGER NOT NULL,
    updated_utc TEXT NOT NULL,
    updated_epoch REAL NOT NULL
);

-- indexes for faster queries
CREATE INDEX IF NOT EXISTS idx_telemetry_device_time
    ON telemetry (device_id, received_epoch DESC);

CREATE INDEX IF NOT EXISTS idx_events_device_time
    ON events (device_id, received_epoch DESC);