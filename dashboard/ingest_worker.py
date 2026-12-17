#!/usr/bin/env python3
"""Decoupled Python MQTT ingestion worker (Stage 5) using paho-mqtt 2.x."""

from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import paho.mqtt.client as mqtt
from dotenv import load_dotenv

# Allow running either as `python -m dashboard.ingest_worker` or `python dashboard/ingest_worker.py`
if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dashboard.schema import (
    ValidationError,
    parse_topic,
    validate_event,
    validate_status,
    validate_telemetry,
)
from dashboard.storage import DEFAULT_DB_PATH, Storage

logger = logging.getLogger("fallmon.ingest")


@dataclass
class WorkerStats:
    """Mutable counters for the ingestion worker."""

    connected: bool = False
    messages_received: int = 0
    events_deduplicated: int = 0
    validation_errors: int = 0


def process_message(
    storage: Storage,
    topic: str,
    payload: bytes | str,
    stats: WorkerStats | None = None,
) -> str:
    """Parse, validate, and persist a single MQTT message.

    Returns one of: ``"telemetry"``, ``"event"``, ``"event_duplicate"``,
    ``"status"``, ``"ignored"``, or ``"error"``.
    """
    parsed = parse_topic(topic)
    if parsed is None:
        return "ignored"
    device_id, channel = parsed

    try:
        raw_text = (
            payload.decode("utf-8")
            if isinstance(payload, (bytes, bytearray))
            else payload
        )
        data = json.loads(raw_text)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        if stats is not None:
            stats.validation_errors += 1
        logger.warning("Invalid JSON on %s: %s", topic, exc)
        return "error"

    try:
        if channel == "telemetry":
            normalized = validate_telemetry(data, topic_device_id=device_id)
            storage.insert_telemetry(normalized)
            if stats is not None:
                stats.messages_received += 1
            return "telemetry"

        if channel == "event":
            normalized = validate_event(data, topic_device_id=device_id)
            inserted = storage.insert_event(normalized)
            if stats is not None:
                stats.messages_received += 1
                if not inserted:
                    stats.events_deduplicated += 1
            return "event" if inserted else "event_duplicate"

        if channel == "status":
            normalized = validate_status(data, topic_device_id=device_id)
            storage.upsert_status(normalized)
            if stats is not None:
                stats.messages_received += 1
            return "status"
    except ValidationError as exc:
        if stats is not None:
            stats.validation_errors += 1
        logger.warning("Schema validation failed on %s: %s", topic, exc)
        return "error"

    return "ignored"


class IngestWorker:
    """MQTT-to-SQLite ingestion worker with automatic reconnect and heartbeats."""

    def __init__(
        self,
        *,
        host: str,
        port: int,
        username: str,
        password: str,
        db_path: str | Path = DEFAULT_DB_PATH,
        client_id: str = "fallmon-ingest-worker",
        topic_prefix: str = "fallmon",
    ) -> None:
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.topic_prefix = topic_prefix
        self.storage = Storage(db_path)
        self.stats = WorkerStats()
        self._stop_event = threading.Event()

        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=client_id,
            clean_session=True,
        )
        if self.username:
            self.client.username_pw_set(self.username, self.password)
        self.client.reconnect_delay_set(min_delay=1, max_delay=30)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message

    def _on_connect(
        self,
        client: mqtt.Client,
        userdata: Any,
        flags: mqtt.ConnectFlags,
        reason_code: mqtt.ReasonCode,
        properties: mqtt.Properties | None,
    ) -> None:
        if reason_code.is_failure:
            logger.error("MQTT connection failed: %s", reason_code)
            self.stats.connected = False
            self._write_heartbeat()
            return

        self.stats.connected = True
        logger.info("Connected to MQTT broker %s:%d", self.host, self.port)
        subscriptions = [
            (f"{self.topic_prefix}/+/telemetry", 0),
            (f"{self.topic_prefix}/+/event", 1),
            (f"{self.topic_prefix}/+/status", 1),
        ]
        client.subscribe(subscriptions)
        logger.info("Subscribed to %s", [t for t, _ in subscriptions])
        self._write_heartbeat()

    def _on_disconnect(
        self,
        client: mqtt.Client,
        userdata: Any,
        disconnect_flags: mqtt.DisconnectFlags,
        reason_code: mqtt.ReasonCode,
        properties: mqtt.Properties | None,
    ) -> None:
        self.stats.connected = False
        logger.warning("Disconnected from MQTT broker (reason=%s)", reason_code)
        self._write_heartbeat()

    def _on_message(
        self,
        client: mqtt.Client,
        userdata: Any,
        msg: mqtt.MQTTMessage,
    ) -> None:
        outcome = process_message(
            self.storage, msg.topic, msg.payload, stats=self.stats
        )
        if outcome == "event":
            logger.info("Stored new event on %s", msg.topic)
        elif outcome == "event_duplicate":
            logger.info("Deduplicated QoS 1 event on %s", msg.topic)

    def _write_heartbeat(self) -> None:
        try:
            self.storage.upsert_worker_heartbeat(
                connected=self.stats.connected,
                broker_host=self.host,
                broker_port=self.port,
                messages_received=self.stats.messages_received,
                events_deduplicated=self.stats.events_deduplicated,
                validation_errors=self.stats.validation_errors,
            )
        except Exception as exc:  # pragma: no cover - defensive logging  # noqa: BLE001
            logger.error("Failed to write worker heartbeat: %s", exc)

    def stop(self) -> None:
        """Signal the worker loop to exit cleanly."""
        self._stop_event.set()

    def run(self) -> None:
        """Connect to the broker and run until stopped."""
        logger.info("Starting ingest worker -> SQLite %s", self.storage.db_path)
        self._write_heartbeat()
        self.client.connect_async(self.host, self.port, keepalive=30)
        self.client.loop_start()
        try:
            while not self._stop_event.is_set():
                self._write_heartbeat()
                self._stop_event.wait(timeout=2.0)
        finally:
            self.stats.connected = False
            self._write_heartbeat()
            self.client.loop_stop()
            self.client.disconnect()
            self.storage.close()
            logger.info("Ingest worker stopped cleanly.")


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Stage 5 Python MQTT ingestion worker -> SQLite WAL storage"
    )
    parser.add_argument("--host", default=os.getenv("MQTT_HOST", "localhost"))
    parser.add_argument("--port", type=int, default=int(os.getenv("MQTT_PORT", "1883")))
    parser.add_argument(
        "--username", default=os.getenv("MQTT_DASHBOARD_USER", "dashboard")
    )
    parser.add_argument("--password", default=os.getenv("MQTT_DASHBOARD_PASS", ""))
    parser.add_argument(
        "--db", default=str(DEFAULT_DB_PATH), help="Path to SQLite database"
    )
    parser.add_argument("--verbose", action="store_true", help="Enable debug logging")
    return parser


def main() -> int:
    load_dotenv(override=True)
    args = build_arg_parser().parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    worker = IngestWorker(
        host=args.host,
        port=args.port,
        username=args.username,
        password=args.password,
        db_path=args.db,
    )

    def _handle_signal(signum: int, _frame: Any) -> None:
        logger.info("Received signal %d, shutting down...", signum)
        worker.stop()

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    worker.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
