"""Payload validation and topic parsing for Stage 3/5 MQTT schema_version=1."""

from __future__ import annotations

import math
from typing import Any

SUPPORTED_SCHEMA_VERSION = 1
TOPIC_PREFIX = "fallmon"
VALID_CHANNELS = frozenset({"telemetry", "event", "status"})
VALID_STATUS_VALUES = frozenset({"online", "offline"})


class ValidationError(ValueError):
    """Raised when an MQTT topic or JSON payload violates the contract."""


def parse_topic(topic: str) -> tuple[str, str] | None:
    """Parse ``fallmon/<device_id>/<channel>`` into ``(device_id, channel)``.

    Returns ``None`` if the topic does not match the expected 3-segment hierarchy.
    """
    parts = topic.split("/")
    if len(parts) != 3:
        return None
    prefix, device_id, channel = parts
    if prefix != TOPIC_PREFIX or not device_id or channel not in VALID_CHANNELS:
        return None
    return device_id, channel


def _require_common(payload: Any, topic_device_id: str | None) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValidationError("Payload must be a JSON object")

    version = payload.get("schema_version")
    if isinstance(version, bool) or version != SUPPORTED_SCHEMA_VERSION:
        raise ValidationError(
            f"Unsupported schema_version: {version!r} (expected {SUPPORTED_SCHEMA_VERSION})"
        )

    device_id = _require_non_empty_str(payload, "device_id")
    if topic_device_id is not None and device_id != topic_device_id:
        raise ValidationError(
            f"device_id mismatch: topic={topic_device_id!r}, payload={device_id!r}"
        )
    return payload


def _require_non_empty_str(payload: dict[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"Field {key!r} must be a non-empty string")
    return value.strip()


def _require_str(payload: dict[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str):
        raise ValidationError(f"Field {key!r} must be a string")
    return value


def _require_int(
    payload: dict[str, Any], key: str, *, min_value: int | None = None
) -> int:
    value = payload.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"Field {key!r} must be an integer")
    if min_value is not None and value < min_value:
        raise ValidationError(f"Field {key!r} must be >= {min_value}")
    return value


def _require_finite_float(payload: dict[str, Any], key: str) -> float:
    value = payload.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(f"Field {key!r} must be a number")
    result = float(value)
    if not math.isfinite(result):
        raise ValidationError(f"Field {key!r} must be finite")
    return result


def validate_telemetry(
    payload: Any, topic_device_id: str | None = None
) -> dict[str, Any]:
    """Validate and normalize a ``fallmon/<device_id>/telemetry`` JSON payload."""
    data = _require_common(payload, topic_device_id)
    return {
        "schema_version": SUPPORTED_SCHEMA_VERSION,
        "device_id": _require_non_empty_str(data, "device_id"),
        "fw_version": _require_non_empty_str(data, "fw_version"),
        "seq": _require_int(data, "seq", min_value=0),
        "device_uptime_ms": _require_int(data, "device_uptime_ms", min_value=0),
        "ax_g": _require_finite_float(data, "ax_g"),
        "ay_g": _require_finite_float(data, "ay_g"),
        "az_g": _require_finite_float(data, "az_g"),
        "a_mag_g": _require_finite_float(data, "a_mag_g"),
        "gx_dps": _require_finite_float(data, "gx_dps"),
        "gy_dps": _require_finite_float(data, "gy_dps"),
        "gz_dps": _require_finite_float(data, "gz_dps"),
        "g_mag_dps": _require_finite_float(data, "g_mag_dps"),
        "state": _require_non_empty_str(data, "state"),
        "rssi_dbm": _require_int(data, "rssi_dbm"),
    }


def validate_event(payload: Any, topic_device_id: str | None = None) -> dict[str, Any]:
    """Validate and normalize a ``fallmon/<device_id>/event`` JSON payload."""
    data = _require_common(payload, topic_device_id)
    return {
        "schema_version": SUPPORTED_SCHEMA_VERSION,
        "device_id": _require_non_empty_str(data, "device_id"),
        "event_id": _require_non_empty_str(data, "event_id"),
        "seq": _require_int(data, "seq", min_value=0),
        "device_uptime_ms": _require_int(data, "device_uptime_ms", min_value=0),
        "type": _require_non_empty_str(data, "type"),
        "state": _require_non_empty_str(data, "state"),
        "accel_peak_g": _require_finite_float(data, "accel_peak_g"),
        "post_impact_motion_g": _require_finite_float(data, "post_impact_motion_g"),
        "gyro_peak_dps": _require_finite_float(data, "gyro_peak_dps"),
        "algorithm_version": _require_non_empty_str(data, "algorithm_version"),
        "detail": _require_str(data, "detail"),
    }


def validate_status(payload: Any, topic_device_id: str | None = None) -> dict[str, Any]:
    """Validate and normalize a ``fallmon/<device_id>/status`` JSON payload."""
    data = _require_common(payload, topic_device_id)
    status = _require_non_empty_str(data, "status").lower()
    if status not in VALID_STATUS_VALUES:
        raise ValidationError(f"Invalid status: {status!r}")

    normalized: dict[str, Any] = {
        "schema_version": SUPPORTED_SCHEMA_VERSION,
        "device_id": _require_non_empty_str(data, "device_id"),
        "status": status,
        "reason": _require_non_empty_str(data, "reason"),
        "fw_version": _require_non_empty_str(data, "fw_version")
        if "fw_version" in data
        else None,
        "ip": _require_non_empty_str(data, "ip") if "ip" in data else None,
        "rssi_dbm": _require_int(data, "rssi_dbm") if "rssi_dbm" in data else None,
        "device_uptime_ms": (
            _require_int(data, "device_uptime_ms", min_value=0)
            if "device_uptime_ms" in data
            else None
        ),
    }
    return normalized
