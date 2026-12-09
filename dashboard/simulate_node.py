#!/usr/bin/env python3
"""Simulated ESP32-S3 edge node for testing the Stage 5 ingest worker & UI."""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import time

import paho.mqtt.client as mqtt
from dotenv import load_dotenv


def main() -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(
        description="Simulate ESP32-S3 MQTT telemetry & fall events"
    )
    parser.add_argument("--host", default=os.getenv("MQTT_HOST", "localhost"))
    parser.add_argument("--port", type=int, default=int(os.getenv("MQTT_PORT", "1883")))
    parser.add_argument(
        "--username", default=os.getenv("MQTT_ESP32_USER", "esp32_node")
    )
    parser.add_argument("--password", default=os.getenv("MQTT_ESP32_PASS", ""))
    parser.add_argument("--device-id", default="node01")
    parser.add_argument(
        "--duration",
        type=float,
        default=30.0,
        help="Run duration in seconds (0 = forever)",
    )
    parser.add_argument(
        "--trigger-fall-at",
        type=float,
        default=5.0,
        help="Seconds after start to simulate a fall",
    )
    args = parser.parse_args()

    prefix = f"fallmon/{args.device_id}"
    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2, client_id=f"{args.device_id}-sim"
    )
    if args.username:
        client.username_pw_set(args.username, args.password)

    lwt_payload = json.dumps(
        {
            "schema_version": 1,
            "device_id": args.device_id,
            "status": "offline",
            "reason": "lwt",
        }
    )
    client.will_set(f"{prefix}/status", payload=lwt_payload, qos=1, retain=True)
    client.connect(args.host, args.port, keepalive=15)
    client.loop_start()

    start_time = time.monotonic()
    telemetry_seq = 0
    event_seq = 1

    def publish_event(
        event_type: str,
        state: str,
        accel_peak: float,
        gyro_peak: float,
        post_motion: float,
        detail: str,
    ) -> None:
        nonlocal event_seq
        uptime_ms = int((time.monotonic() - start_time) * 1000) + 3000
        payload = {
            "schema_version": 1,
            "device_id": args.device_id,
            "event_id": f"{args.device_id}-{event_seq:06d}",
            "seq": event_seq,
            "device_uptime_ms": uptime_ms,
            "type": event_type,
            "state": state,
            "accel_peak_g": round(accel_peak, 2),
            "post_impact_motion_g": round(post_motion, 2),
            "gyro_peak_dps": round(gyro_peak, 2),
            "algorithm_version": "stage5-sim",
            "detail": detail,
        }
        client.publish(f"{prefix}/event", json.dumps(payload), qos=1, retain=False)
        event_seq += 1

    online_payload = {
        "schema_version": 1,
        "device_id": args.device_id,
        "status": "online",
        "reason": "connected",
        "fw_version": "stage3-0.3.0-sim",
        "ip": "127.0.0.1",
        "rssi_dbm": -49,
        "device_uptime_ms": 3000,
    }
    client.publish(f"{prefix}/status", json.dumps(online_payload), qos=1, retain=True)
    publish_event("boot", "NORMAL", 1.00, 0.10, 0.00, "mqtt_connected")

    fall_stage = 0
    try:
        while True:
            elapsed = time.monotonic() - start_time
            if args.duration > 0 and elapsed >= args.duration:
                break

            state = "NORMAL"
            ax = random.gauss(0.005, 0.004)
            ay = random.gauss(-0.003, 0.004)
            az = random.gauss(1.000, 0.005)
            gx = random.gauss(0.0, 0.4)
            gy = random.gauss(0.0, 0.4)
            gz = random.gauss(0.0, 0.3)

            if args.trigger_fall_at > 0:
                dt_fall = elapsed - args.trigger_fall_at
                if 0.0 <= dt_fall < 0.4:
                    state = "CANDIDATE"
                    az = 3.15
                    ax = 1.40
                    gy = 245.0
                    if fall_stage < 1:
                        publish_event(
                            "fall_candidate",
                            "CANDIDATE",
                            3.45,
                            245.0,
                            0.0,
                            "impact_threshold_exceeded",
                        )
                        fall_stage = 1
                elif 0.4 <= dt_fall < 2.2:
                    state = "VERIFY"
                    az = random.gauss(0.15, 0.02)
                    ax = random.gauss(0.98, 0.02)
                elif 2.2 <= dt_fall < 6.0:
                    state = "ALERT"
                    az = random.gauss(0.12, 0.01)
                    ax = random.gauss(0.99, 0.01)
                    if fall_stage < 2:
                        publish_event(
                            "fall_detected",
                            "ALERT",
                            3.45,
                            245.0,
                            0.02,
                            "post_impact_inactivity_confirmed",
                        )
                        fall_stage = 2
                elif dt_fall >= 6.0 and fall_stage == 2:
                    publish_event(
                        "fall_cleared", "NORMAL", 1.05, 18.0, 0.03, "cooldown_expired"
                    )
                    fall_stage = 3

            a_mag = math.sqrt(ax * ax + ay * ay + az * az)
            g_mag = math.sqrt(gx * gx + gy * gy + gz * gz)
            telemetry_seq += 1
            telemetry = {
                "schema_version": 1,
                "device_id": args.device_id,
                "fw_version": "stage3-0.3.0-sim",
                "seq": telemetry_seq,
                "device_uptime_ms": int(elapsed * 1000) + 3000,
                "ax_g": round(ax, 4),
                "ay_g": round(ay, 4),
                "az_g": round(az, 4),
                "a_mag_g": round(a_mag, 4),
                "gx_dps": round(gx, 2),
                "gy_dps": round(gy, 2),
                "gz_dps": round(gz, 2),
                "g_mag_dps": round(g_mag, 2),
                "state": state,
                "rssi_dbm": -49,
            }
            client.publish(
                f"{prefix}/telemetry", json.dumps(telemetry), qos=0, retain=False
            )
            time.sleep(0.1)
    finally:
        client.publish(f"{prefix}/status", lwt_payload, qos=1, retain=True)
        client.loop_stop()
        client.disconnect()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
