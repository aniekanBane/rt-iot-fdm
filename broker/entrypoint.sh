#!/bin/sh
set -eu

PASSWD_FILE="/mosquitto/config/passwd"

: "${MQTT_ESP32_USER:?MQTT_ESP32_USER must be set}"
: "${MQTT_ESP32_PASS:?MQTT_ESP32_PASS must be set}"
: "${MQTT_DASHBOARD_USER:?MQTT_DASHBOARD_USER must be set}"
: "${MQTT_DASHBOARD_PASS:?MQTT_DASHBOARD_PASS must be set}"

rm -f "$PASSWD_FILE"
mosquitto_passwd -b -c "$PASSWD_FILE" "$MQTT_ESP32_USER" "$MQTT_ESP32_PASS"
mosquitto_passwd -b "$PASSWD_FILE" "$MQTT_DASHBOARD_USER" "$MQTT_DASHBOARD_PASS"
chown 1883:1883 "$PASSWD_FILE"
chmod 0700 "$PASSWD_FILE"

exec /docker-entrypoint.sh "$@"
