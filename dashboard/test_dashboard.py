"""Unit tests for Stage 5 schema validation, SQLite storage, and ingest worker."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from dashboard.ingest_worker import WorkerStats, process_message
from dashboard.schema import (
    ValidationError,
    parse_topic,
    validate_event,
    validate_status,
    validate_telemetry,
)
from dashboard.storage import Storage


def _sample_telemetry(seq: int = 1, state: str = "NORMAL") -> dict:
    return {
        "schema_version": 1,
        "device_id": "node01",
        "fw_version": "stage3-0.3.0",
        "seq": seq,
        "device_uptime_ms": 1000 + seq * 100,
        "ax_g": 0.001,
        "ay_g": -0.002,
        "az_g": 1.000,
        "a_mag_g": 1.000,
        "gx_dps": 0.05,
        "gy_dps": -0.02,
        "gz_dps": 0.01,
        "g_mag_dps": 0.05,
        "state": state,
        "rssi_dbm": -54,
    }


def _sample_event(seq: int = 1, event_type: str = "boot") -> dict:
    return {
        "schema_version": 1,
        "device_id": "node01",
        "event_id": f"node01-{seq:06d}",
        "seq": seq,
        "device_uptime_ms": 3450,
        "type": event_type,
        "state": "NORMAL",
        "accel_peak_g": 1.00,
        "post_impact_motion_g": 0.00,
        "gyro_peak_dps": 0.10,
        "algorithm_version": "stage3-none",
        "detail": "mqtt_connected",
    }


def test_parse_topic() -> None:
    assert parse_topic("fallmon/node01/telemetry") == ("node01", "telemetry")
    assert parse_topic("fallmon/node01/event") == ("node01", "event")
    assert parse_topic("fallmon/node01/status") == ("node01", "status")
    assert parse_topic("fallmon/node01/unknown") is None
    assert parse_topic("other/node01/telemetry") is None
    assert parse_topic("fallmon//telemetry") is None


def test_validate_telemetry_and_errors() -> None:
    ok = validate_telemetry(_sample_telemetry(), topic_device_id="node01")
    assert ok["device_id"] == "node01"
    assert ok["a_mag_g"] == pytest.approx(1.0)

    bad_ver = _sample_telemetry()
    bad_ver["schema_version"] = 2
    with pytest.raises(ValidationError):
        validate_telemetry(bad_ver)

    with pytest.raises(ValidationError):
        validate_telemetry(_sample_telemetry(), topic_device_id="node02")

    nan_payload = _sample_telemetry()
    nan_payload["ax_g"] = float("nan")
    with pytest.raises(ValidationError):
        validate_telemetry(nan_payload)


def test_validate_event_and_status() -> None:
    ev = validate_event(_sample_event(), topic_device_id="node01")
    assert ev["event_id"] == "node01-000001"

    online = validate_status(
        {
            "schema_version": 1,
            "device_id": "node01",
            "status": "online",
            "reason": "connected",
            "fw_version": "stage3-0.3.0",
            "ip": "10.0.0.15",
            "rssi_dbm": -52,
            "device_uptime_ms": 3420,
        },
        topic_device_id="node01",
    )
    assert online["status"] == "online"

    offline = validate_status(
        {"schema_version": 1, "device_id": "node01", "status": "offline", "reason": "lwt"},
        topic_device_id="node01",
    )
    assert offline["status"] == "offline"
    assert offline["ip"] is None


def test_storage_deduplication_and_status_coalesce(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "test.db")
    stats = WorkerStats()
    try:
        assert (
            process_message(
                storage,
                "fallmon/node01/telemetry",
                json.dumps(_sample_telemetry(seq=1)),
                stats=stats,
            )
            == "telemetry"
        )
        assert (
            process_message(
                storage,
                "fallmon/node01/event",
                json.dumps(_sample_event(seq=1)),
                stats=stats,
            )
            == "event"
        )
        # Duplicate QoS 1 delivery (same event_id & device_uptime_ms) must be deduplicated
        assert (
            process_message(
                storage,
                "fallmon/node01/event",
                json.dumps(_sample_event(seq=1)),
                stats=stats,
            )
            == "event_duplicate"
        )
        assert stats.events_deduplicated == 1
        assert len(storage.get_recent_events("node01")) == 1

        # Same event_id after a device reboot (different device_uptime_ms) must be stored
        reboot_ev = _sample_event(seq=1)
        reboot_ev["device_uptime_ms"] = 1200
        assert (
            process_message(
                storage,
                "fallmon/node01/event",
                json.dumps(reboot_ev),
                stats=stats,
            )
            == "event"
        )
        assert len(storage.get_recent_events("node01")) == 2

        # Online then LWT offline preserves fw_version & ip
        process_message(
            storage,
            "fallmon/node01/status",
            json.dumps(
                {
                    "schema_version": 1,
                    "device_id": "node01",
                    "status": "online",
                    "reason": "connected",
                    "fw_version": "stage3-0.3.0",
                    "ip": "192.168.1.42",
                    "rssi_dbm": -55,
                    "device_uptime_ms": 3000,
                }
            ),
            stats=stats,
        )
        process_message(
            storage,
            "fallmon/node01/status",
            json.dumps(
                {
                    "schema_version": 1,
                    "device_id": "node01",
                    "status": "offline",
                    "reason": "lwt",
                }
            ),
            stats=stats,
        )
        devices = storage.list_devices()
        assert len(devices) == 1
        assert devices[0]["status"] == "offline"
        assert devices[0]["fw_version"] == "stage3-0.3.0"
        assert devices[0]["ip"] == "192.168.1.42"
    finally:
        storage.close()
