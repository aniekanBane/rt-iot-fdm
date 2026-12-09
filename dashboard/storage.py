"""SQLite WAL storage for telemetry, deduplicated events, and device status."""

from __future__ import annotations

import sqlite3
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parent / "data"
DEFAULT_DB_PATH = DATA_DIR / "fall_monitor.db"
SCHEMA_PATH = DATA_DIR / "schema.sql"


def utc_now() -> tuple[str, float]:
    """Return ``(iso_utc_timestamp, unix_epoch_seconds)``."""
    epoch = time.time()
    iso = datetime.fromtimestamp(epoch, tz=UTC).isoformat(timespec="milliseconds")
    return iso, epoch


class Storage:
    """Thread-safe SQLite persistence layer using WAL mode for concurrent reads."""

    def __init__(self, db_path: str | Path = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(
            str(self.db_path),
            timeout=10.0,
            check_same_thread=False,
        )
        self._conn.row_factory = sqlite3.Row
        self._init_db()

    def _init_db(self) -> None:
        schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.execute("PRAGMA synchronous=NORMAL;")
            self._conn.execute("PRAGMA busy_timeout=5000;")
            self._conn.executescript(schema_sql)
            self._conn.commit()

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        with self._lock:
            self._conn.close()

    def insert_telemetry(
        self,
        data: dict[str, Any],
        received_utc: str | None = None,
        received_epoch: float | None = None,
    ) -> int:
        """Insert a validated telemetry sample and return its row id."""
        if received_utc is None or received_epoch is None:
            received_utc, received_epoch = utc_now()
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO telemetry (
                    received_utc, received_epoch, device_id, fw_version, seq,
                    device_uptime_ms, ax_g, ay_g, az_g, a_mag_g,
                    gx_dps, gy_dps, gz_dps, g_mag_dps, state, rssi_dbm
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    received_utc,
                    received_epoch,
                    data["device_id"],
                    data["fw_version"],
                    data["seq"],
                    data["device_uptime_ms"],
                    data["ax_g"],
                    data["ay_g"],
                    data["az_g"],
                    data["a_mag_g"],
                    data["gx_dps"],
                    data["gy_dps"],
                    data["gz_dps"],
                    data["g_mag_dps"],
                    data["state"],
                    data["rssi_dbm"],
                ),
            )
            self._conn.commit()
            return int(cur.lastrowid or 0)

    def insert_event(
        self,
        data: dict[str, Any],
        received_utc: str | None = None,
        received_epoch: float | None = None,
    ) -> bool:
        """Insert a validated event, deduplicating on ``event_id``.

        Returns ``True`` if inserted, ``False`` if ``event_id`` already existed.
        """
        if received_utc is None or received_epoch is None:
            received_utc, received_epoch = utc_now()
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT OR IGNORE INTO events (
                    event_id, received_utc, received_epoch, device_id, seq,
                    device_uptime_ms, event_type, state, accel_peak_g,
                    post_impact_motion_g, gyro_peak_dps, algorithm_version, detail
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data["event_id"],
                    received_utc,
                    received_epoch,
                    data["device_id"],
                    data["seq"],
                    data["device_uptime_ms"],
                    data["type"],
                    data["state"],
                    data["accel_peak_g"],
                    data["post_impact_motion_g"],
                    data["gyro_peak_dps"],
                    data["algorithm_version"],
                    data["detail"],
                ),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def upsert_status(
        self,
        data: dict[str, Any],
        updated_utc: str | None = None,
        updated_epoch: float | None = None,
    ) -> None:
        """Upsert retained device presence/status."""
        if updated_utc is None or updated_epoch is None:
            updated_utc, updated_epoch = utc_now()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO device_status (
                    device_id, status, reason, fw_version, ip, rssi_dbm,
                    device_uptime_ms, updated_utc, updated_epoch
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(device_id) DO UPDATE SET
                    status = excluded.status,
                    reason = excluded.reason,
                    fw_version = COALESCE(excluded.fw_version, device_status.fw_version),
                    ip = COALESCE(excluded.ip, device_status.ip),
                    rssi_dbm = COALESCE(excluded.rssi_dbm, device_status.rssi_dbm),
                    device_uptime_ms = COALESCE(excluded.device_uptime_ms, device_status.device_uptime_ms),
                    updated_utc = excluded.updated_utc,
                    updated_epoch = excluded.updated_epoch
                """,
                (
                    data["device_id"],
                    data["status"],
                    data["reason"],
                    data.get("fw_version"),
                    data.get("ip"),
                    data.get("rssi_dbm"),
                    data.get("device_uptime_ms"),
                    updated_utc,
                    updated_epoch,
                ),
            )
            self._conn.commit()

    def upsert_worker_heartbeat(
        self,
        *,
        worker_id: str = "default",
        connected: bool,
        broker_host: str,
        broker_port: int,
        messages_received: int,
        events_deduplicated: int,
        validation_errors: int,
    ) -> None:
        """Record ingest worker connection state and counters."""
        updated_utc, updated_epoch = utc_now()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO worker_heartbeat (
                    worker_id, connected, broker_host, broker_port,
                    messages_received, events_deduplicated, validation_errors,
                    updated_utc, updated_epoch
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(worker_id) DO UPDATE SET
                    connected = excluded.connected,
                    broker_host = excluded.broker_host,
                    broker_port = excluded.broker_port,
                    messages_received = excluded.messages_received,
                    events_deduplicated = excluded.events_deduplicated,
                    validation_errors = excluded.validation_errors,
                    updated_utc = excluded.updated_utc,
                    updated_epoch = excluded.updated_epoch
                """,
                (
                    worker_id,
                    1 if connected else 0,
                    broker_host,
                    broker_port,
                    messages_received,
                    events_deduplicated,
                    validation_errors,
                    updated_utc,
                    updated_epoch,
                ),
            )
            self._conn.commit()

    def list_devices(self) -> list[dict[str, Any]]:
        """Return known devices merged from ``device_status`` and ``telemetry``."""
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT
                    d.device_id,
                    COALESCE(s.status, 'unknown') AS status,
                    COALESCE(s.reason, '') AS reason,
                    s.fw_version,
                    s.ip,
                    s.rssi_dbm,
                    s.device_uptime_ms,
                    s.updated_utc,
                    s.updated_epoch
                FROM (
                    SELECT device_id FROM device_status
                    UNION
                    SELECT DISTINCT device_id FROM telemetry
                    UNION
                    SELECT DISTINCT device_id FROM events
                ) d
                LEFT JOIN device_status s ON s.device_id = d.device_id
                ORDER BY d.device_id ASC
                """
            ).fetchall()
        return [dict(r) for r in rows]

    def get_recent_telemetry(
        self,
        device_id: str,
        *,
        window_seconds: float = 60.0,
        limit: int = 2000,
    ) -> list[dict[str, Any]]:
        """Return recent telemetry rows ordered chronologically (oldest first)."""
        cutoff = time.time() - window_seconds
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM (
                    SELECT *
                    FROM telemetry
                    WHERE device_id = ? AND received_epoch >= ?
                    ORDER BY received_epoch DESC, id DESC
                    LIMIT ?
                )
                ORDER BY received_epoch ASC, id ASC
                """,
                (device_id, cutoff, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_recent_events(
        self,
        device_id: str | None = None,
        *,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        """Return deduplicated events ordered newest first."""
        with self._lock:
            if device_id:
                rows = self._conn.execute(
                    """
                    SELECT * FROM events
                    WHERE device_id = ?
                    ORDER BY received_epoch DESC, seq DESC
                    LIMIT ?
                    """,
                    (device_id, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT * FROM events
                    ORDER BY received_epoch DESC, seq DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
        return [dict(r) for r in rows]

    def get_worker_heartbeat(self, worker_id: str = "default") -> dict[str, Any] | None:
        """Return the latest worker heartbeat record, or ``None``."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM worker_heartbeat WHERE worker_id = ?",
                (worker_id,),
            ).fetchone()
        return dict(row) if row else None
