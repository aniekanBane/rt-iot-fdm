#!/usr/bin/env bash
set -euo pipefail

# Stage 2 smoke tests for the Eclipse Mosquitto MQTT broker.
# Loads MQTT_ESP32_USER, MQTT_ESP32_PASS, MQTT_DASHBOARD_USER, MQTT_DASHBOARD_PASS from environment.

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

: "${MQTT_ESP32_USER:=esp32_node}"
: "${MQTT_DASHBOARD_USER:=dashboard}"
: "${MQTT_ESP32_PASS:?Set MQTT_ESP32_PASS in environment}"
: "${MQTT_DASHBOARD_PASS:?Set MQTT_DASHBOARD_PASS in environment}"

echo "1) Checking anonymous publish is rejected..."
if docker compose exec -T mosquitto mosquitto_pub -h localhost -p 1883 -t "fall/test/anon" -m "deny" >/dev/null 2>&1; then
  echo "FAIL: Anonymous publish succeeded"
  exit 1
fi
echo "PASS: Anonymous publish rejected"

echo "2) Checking invalid password is rejected..."
if docker compose exec -T mosquitto mosquitto_pub -h localhost -p 1883 -u "$MQTT_ESP32_USER" -P "invalid-password" -t "fall/test/badpass" -m "deny" >/dev/null 2>&1; then
  echo "FAIL: Invalid password succeeded"
  exit 1
fi
echo "PASS: Invalid password rejected"

echo "3) Checking authenticated pub/sub (esp32_node -> dashboard)..."
TMP_OUT="$(mktemp)"
trap 'rm -f "$TMP_OUT"' EXIT

docker compose exec -T mosquitto \
  mosquitto_sub -h localhost -p 1883 \
  -u "$MQTT_DASHBOARD_USER" -P "$MQTT_DASHBOARD_PASS" \
  -t "fall/test/smoke" -C 1 -W 5 > "$TMP_OUT" &
SUB_PID=$!

sleep 1
docker compose exec -T mosquitto \
  mosquitto_pub -h localhost -p 1883 \
  -u "$MQTT_ESP32_USER" -P "$MQTT_ESP32_PASS" \
  -t "fall/test/smoke" -m '{"device_id":"node01","status":"stage2_smoke_ok"}' -q 1

wait "$SUB_PID"
echo "PASS: Received $(cat "$TMP_OUT")"

echo "4) Checking retained QoS 1 persistence across broker restart..."
docker compose exec -T mosquitto mosquitto_pub -h localhost -p 1883 \
  -u "$MQTT_ESP32_USER" -P "$MQTT_ESP32_PASS" \
  -t "fall/test/persist" -m "persisted_payload_v1" -q 1 -r

PERSISTED=""
docker compose restart mosquitto >/dev/null
for _ in $(seq 1 15); do
  if PERSISTED="$(docker compose exec -T mosquitto mosquitto_sub -h localhost -p 1883 \
    -u "$MQTT_DASHBOARD_USER" -P "$MQTT_DASHBOARD_PASS" \
    -t "fall/test/persist" -C 1 -W 5 2>/dev/null)"; then
    break
  fi
  sleep 1
done

if [[ "$PERSISTED" != "persisted_payload_v1" ]]; then
  echo "FAIL: Expected 'persisted_payload_v1', got '$PERSISTED'"
  exit 1
fi

# Clear retained test message
docker compose exec -T mosquitto mosquitto_pub -h localhost -p 1883 \
  -u "$MQTT_ESP32_USER" -P "$MQTT_ESP32_PASS" \
  -t "fall/test/persist" -n -r

echo "PASS: Retained message persisted across restart"
echo "All Stage 2 broker checks passed."
