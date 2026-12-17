#!/usr/bin/env python3

"""Stage 6 latency & resilience test suite against SQLite + MQTT."""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import time
from pathlib import Path
from typing import Any

import numpy as np
import paho.mqtt.client as mqtt
from dotenv import load_dotenv

try:
    from .config import DEFAULT_DB
except ImportError:
    from config import DEFAULT_DB


def _connect_ro(db_path: Path) -> sqlite3.Connection:
    if not db_path.is_file():
        raise FileNotFoundError(f"SQLite database not found: {db_path}")
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def cmd_latency(db_path: Path, device_id: str, limit: int) -> int:
    """Report FSM verification duration (CANDIDATE -> ALERT) from recent events."""
    conn = _connect_ro(db_path)
    try:
        rows = conn.execute(
            """
            SELECT event_id, received_epoch, device_uptime_ms, event_type, accel_peak_g, detail
            FROM events
            WHERE device_id = ? AND event_type IN ('fall_candidate', 'fall_detected')
            ORDER BY received_epoch ASC
            """,
            (device_id,),
        ).fetchall()
    finally:
        conn.close()

    pairs: list[dict[str, Any]] = []
    last_cand: sqlite3.Row | None = None
    for row in rows:
        if row["event_type"] == "fall_candidate":
            last_cand = row
        elif row["event_type"] == "fall_detected" and last_cand is not None:
            edge_fsm_ms = row["device_uptime_ms"] - last_cand["device_uptime_ms"]
            rx_delta_ms = (row["received_epoch"] - last_cand["received_epoch"]) * 1000.0
            if 0 <= edge_fsm_ms <= 10000:
                pairs.append(
                    {
                        "event_id": row["event_id"],
                        "edge_fsm_ms": edge_fsm_ms,
                        "rx_delta_ms": rx_delta_ms,
                        "transport_jitter_ms": rx_delta_ms - edge_fsm_ms,
                        "accel_peak_g": row["accel_peak_g"],
                    }
                )
            last_cand = None

    if limit > 0:
        pairs = pairs[-limit:]

    if not pairs:
        print("No paired fall_candidate -> fall_detected events found.")
        return 1

    fsm_arr = np.array([p["edge_fsm_ms"] for p in pairs], dtype=float)
    jit_arr = np.array([p["transport_jitter_ms"] for p in pairs], dtype=float)
    print(
        f"Analyzed {len(pairs)} fall_candidate -> fall_detected transitions for {device_id}:"
    )
    print(
        f"  Edge FSM window (ms) : median={np.median(fsm_arr):.1f}, "
        f"p95={np.percentile(fsm_arr, 95):.1f}, max={np.max(fsm_arr):.1f}"
    )
    print(
        f"  MQTT/Worker delta(ms): median={np.median(jit_arr):+.1f}, "
        f"p95={np.percentile(jit_arr, 95):+.1f}, max={np.max(np.abs(jit_arr)):.1f}"
    )
    return 0


def cmd_lwt(db_path: Path, device_id: str, timeout_s: float) -> int:
    """Wait for device_status to transition to offline (reason=lwt) and time it."""
    print(
        f"Watching {device_id} in {db_path} for LWT offline (timeout={timeout_s:.0f}s)..."
    )
    print("Disconnect Wi-Fi or power off the ESP32-S3 node now.")
    t0 = time.monotonic()
    deadline = t0 + timeout_s
    saw_online = False

    while time.monotonic() < deadline:
        conn = _connect_ro(db_path)
        try:
            row = conn.execute(
                "SELECT status, reason, updated_utc FROM device_status WHERE device_id = ?",
                (device_id,),
            ).fetchone()
        finally:
            conn.close()

        if row:
            if row["status"] == "online":
                saw_online = True
            elif row["status"] == "offline":
                elapsed = time.monotonic() - t0
                print(
                    f"PASS: {device_id} marked offline (reason={row['reason']}) "
                    f"at {row['updated_utc']} in {elapsed:.2f} s "
                    f"(saw_online_first={saw_online})."
                )
                return 0
        time.sleep(0.5)

    print(f"FAIL: {device_id} did not transition to offline within {timeout_s:.0f} s.")
    return 1


def cmd_broker_restart(db_path: Path, device_id: str, timeout_s: float) -> int:
    """Verify worker and device_status recover to connected/online after broker restart."""
    print(
        "Restart your broker now (`docker compose restart mosquitto` or power-cycle esp32_broker)."
    )
    print(f"Monitoring recovery for up to {timeout_s:.0f} s...")
    t0 = time.monotonic()
    deadline = t0 + timeout_s
    saw_disconnect = False

    while time.monotonic() < deadline:
        conn = _connect_ro(db_path)
        try:
            hb = conn.execute(
                "SELECT connected, updated_utc FROM worker_heartbeat LIMIT 1"
            ).fetchone()
            dev = conn.execute(
                "SELECT status, reason, updated_utc FROM device_status WHERE device_id = ?",
                (device_id,),
            ).fetchone()
        finally:
            conn.close()

        hb_conn = bool(hb["connected"]) if hb else False
        dev_online = (dev["status"] == "online") if dev else False

        if not hb_conn or not dev_online:
            saw_disconnect = True
        elif saw_disconnect and hb_conn and dev_online:
            elapsed = time.monotonic() - t0
            print(
                f"PASS: Worker connected and {device_id} online after {elapsed:.2f} s "
                f"(updated_utc={dev['updated_utc']})."
            )
            return 0
        time.sleep(0.5)

    print(
        f"Timed out after {timeout_s:.0f} s (saw_disconnect={saw_disconnect}). "
        "Ensure both broker and ESP32-S3 reconnected."
    )
    return 1


def cmd_dedup(db_path: Path, device_id: str) -> int:
    """Replay an existing event_id via QoS 1 and verify SQLite deduplication."""
    load_dotenv()
    host = os.getenv("MQTT_HOST", "localhost")
    port = int(os.getenv("MQTT_PORT", "1883"))
    user = os.getenv("MQTT_ESP32_USER", "esp32_node")
    password = os.getenv("MQTT_ESP32_PASS", "")

    conn = _connect_ro(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM events WHERE device_id = ? ORDER BY received_epoch DESC LIMIT 1",
            (device_id,),
        ).fetchone()
        hb_before = conn.execute(
            "SELECT events_deduplicated FROM worker_heartbeat LIMIT 1"
        ).fetchone()
        count_before = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    finally:
        conn.close()

    if not row:
        print(f"No existing events for {device_id} in {db_path} to replay.")
        return 1

    dedup_before = hb_before["events_deduplicated"] if hb_before else 0
    payload = {
        "schema_version": 1,
        "device_id": row["device_id"],
        "event_id": row["event_id"],
        "seq": row["seq"],
        "device_uptime_ms": row["device_uptime_ms"],
        "type": row["event_type"],
        "state": row["state"],
        "accel_peak_g": row["accel_peak_g"],
        "post_impact_motion_g": row["post_impact_motion_g"],
        "gyro_peak_dps": row["gyro_peak_dps"],
        "algorithm_version": row["algorithm_version"],
        "detail": row["detail"],
    }

    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2, client_id="stage6_dedup_test"
    )
    if user:
        client.username_pw_set(user, password)
    client.connect(host, port, keepalive=15)
    client.loop_start()
    info = client.publish(
        f"fallmon/{device_id}/event", json.dumps(payload), qos=1, retain=False
    )
    info.wait_for_publish(timeout=5.0)
    client.loop_stop()
    client.disconnect()

    time.sleep(2.0)
    conn = _connect_ro(db_path)
    try:
        hb_after = conn.execute(
            "SELECT events_deduplicated FROM worker_heartbeat LIMIT 1"
        ).fetchone()
        count_after = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    finally:
        conn.close()

    dedup_after = hb_after["events_deduplicated"] if hb_after else 0
    if count_after == count_before and dedup_after > dedup_before:
        print(
            f"PASS: Replayed {row['event_id']}; events count stayed {count_after}, "
            f"events_deduplicated incremented {dedup_before} -> {dedup_after}."
        )
        return 0

    print(
        f"FAIL: count {count_before}->{count_after}, "
        f"events_deduplicated {dedup_before}->{dedup_after}."
    )
    return 1


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Stage 6 Latency & Resilience Suite")
    parser.add_argument(
        "--db", type=Path, default=DEFAULT_DB, help="Path to fall_monitor.db"
    )
    parser.add_argument(
        "--device-id", default="node01", help="Target device_id (default: node01)"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_lat = sub.add_parser(
        "latency", help="Measure CANDIDATE -> ALERT timing & transport jitter"
    )
    p_lat.add_argument(
        "--limit", type=int, default=20, help="Max recent pairs to include"
    )

    p_lwt = sub.add_parser(
        "lwt", help="Time LWT offline detection after node disconnect"
    )
    p_lwt.add_argument("--timeout", type=float, default=45.0, help="Timeout in seconds")

    p_brk = sub.add_parser(
        "broker-restart", help="Verify recovery after broker restart"
    )
    p_brk.add_argument("--timeout", type=float, default=60.0, help="Timeout in seconds")

    sub.add_parser(
        "dedup", help="Replay latest event_id via QoS 1 to verify deduplication"
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.command == "latency":
        return cmd_latency(args.db, args.device_id, args.limit)
    if args.command == "lwt":
        return cmd_lwt(args.db, args.device_id, args.timeout)
    if args.command == "broker-restart":
        return cmd_broker_restart(args.db, args.device_id, args.timeout)
    if args.command == "dedup":
        return cmd_dedup(args.db, args.device_id)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
