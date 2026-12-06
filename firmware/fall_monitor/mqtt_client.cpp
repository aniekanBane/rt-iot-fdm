#include "mqtt_client.h"

#include <ArduinoJson.h>
#include <stdio.h>
#include <string.h>

#if __has_include("secrets.h")
#include "secrets.h"
#endif

#ifndef WIFI_SSID
#define WIFI_SSID "CHANGE_ME"
#endif
#ifndef WIFI_PASSWORD
#define WIFI_PASSWORD "CHANGE_ME"
#endif
#ifndef MQTT_HOST
#define MQTT_HOST "CHANGE_ME"
#endif
#ifndef MQTT_PORT
#define MQTT_PORT 1883
#endif
#ifndef MQTT_USER
#define MQTT_USER "esp32_node"
#endif
#ifndef MQTT_PASS
#define MQTT_PASS "CHANGE_ME"
#endif

MqttManager::MqttManager() : mqtt_(MQTT_BUFFER_SIZE) {}

void MqttManager::begin(const char* deviceId, const char* fwVersion) {
  deviceId_ = (deviceId != nullptr) ? deviceId : DEVICE_ID;
  fwVersion_ = (fwVersion != nullptr) ? fwVersion : FIRMWARE_VERSION;

  snprintf(clientId_, sizeof(clientId_), "fallmon-%s", deviceId_);
  snprintf(telemetryTopic_, sizeof(telemetryTopic_), "%s/%s/telemetry", MQTT_TOPIC_PREFIX, deviceId_);
  snprintf(eventTopic_, sizeof(eventTopic_), "%s/%s/event", MQTT_TOPIC_PREFIX, deviceId_);
  snprintf(statusTopic_, sizeof(statusTopic_), "%s/%s/status", MQTT_TOPIC_PREFIX, deviceId_);

  credentialsConfigured_ =
      (strcmp(WIFI_SSID, "CHANGE_ME") != 0) &&
      (strcmp(WIFI_SSID, "<WIFI_SSID>") != 0) &&
      (strcmp(MQTT_HOST, "<MQTT_HOST>") != 0) &&
      (strcmp(MQTT_HOST, "CHANGE_ME") != 0) &&
      (strcmp(MQTT_PASS, "CHANGE_ME") != 0) &&
      (strcmp(MQTT_PASS, "<MQTT_ESP32_PASS>") != 0);

  if (!credentialsConfigured_) {
    Serial.println("# WARNING: Wi-Fi/MQTT credentials not set in secrets.h; running offline.");
    return;
  }

  JsonDocument willDoc;
  willDoc["schema_version"] = MQTT_SCHEMA_VERSION;
  willDoc["device_id"] = deviceId_;
  willDoc["status"] = "offline";
  willDoc["reason"] = "lwt";
  serializeJson(willDoc, willPayload_, sizeof(willPayload_));

  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  mqtt_.begin(MQTT_HOST, MQTT_PORT, netClient_);
  mqtt_.setOptions(MQTT_KEEPALIVE_SEC, true, MQTT_SOCKET_TIMEOUT_MS);
  mqtt_.setWill(statusTopic_, willPayload_, true, 1);

  // Trigger an immediate connection attempt once Wi-Fi associates
  lastConnectAttemptMs_ = millis() - MQTT_RECONNECT_MIN_MS;
  reconnectDelayMs_ = MQTT_RECONNECT_MIN_MS;

  Serial.print("# Wi-Fi connecting to ");
  Serial.print(WIFI_SSID);
  Serial.print(" | broker=");
  Serial.print(MQTT_HOST);
  Serial.print(":");
  Serial.println(MQTT_PORT);
}

void MqttManager::loop() {
  if (!credentialsConfigured_) {
    return;
  }

  if (WiFi.status() != WL_CONNECTED) {
    return;
  }

  if (!mqtt_.connected()) {
    const uint32_t nowMs = millis();
    if (static_cast<uint32_t>(nowMs - lastConnectAttemptMs_) < reconnectDelayMs_) {
      return;
    }
    lastConnectAttemptMs_ = nowMs;

    if (mqtt_.connect(clientId_, MQTT_USER, MQTT_PASS)) {
      reconnectDelayMs_ = MQTT_RECONNECT_MIN_MS;
      justConnected_ = true;
      publishStatusOnline();
      Serial.print("# MQTT connected (ip=");
      Serial.print(WiFi.localIP());
      Serial.print(", rssi=");
      Serial.print(WiFi.RSSI());
      Serial.println(" dBm)");
    } else {
      Serial.print("# MQTT connect failed (err=");
      Serial.print(static_cast<int>(mqtt_.lastError()));
      Serial.print(", rc=");
      Serial.print(static_cast<int>(mqtt_.returnCode()));
      Serial.print("); retry in ");
      Serial.print(reconnectDelayMs_);
      Serial.println(" ms");

      reconnectDelayMs_ = min(reconnectDelayMs_ * 2U, MQTT_RECONNECT_MAX_MS);
    }
    return;
  }

  mqtt_.loop();
}

MqttStatus MqttManager::status() const {
  if (!credentialsConfigured_ || WiFi.status() != WL_CONNECTED) {
    return MqttStatus::OFFLINE;
  }
  // MQTTClient::connected() is non-const in 256dpi/MQTT, so cast safely for status read
  if (const_cast<MQTTClient&>(mqtt_).connected()) {
    return MqttStatus::CONNECTED;
  }
  return MqttStatus::PENDING;
}

bool MqttManager::consumeJustConnected() {
  if (!justConnected_) {
    return false;
  }
  justConnected_ = false;
  return true;
}

bool MqttManager::publishStatusOnline() {
  JsonDocument doc;
  doc["schema_version"] = MQTT_SCHEMA_VERSION;
  doc["device_id"] = deviceId_;
  doc["status"] = "online";
  doc["reason"] = "connected";
  doc["fw_version"] = fwVersion_;
  doc["ip"] = WiFi.localIP().toString();
  doc["rssi_dbm"] = WiFi.RSSI();
  doc["device_uptime_ms"] = millis();

  char payload[256];
  const size_t len = serializeJson(doc, payload, sizeof(payload));
  return mqtt_.publish(statusTopic_, payload, static_cast<int>(len), true, 1);
}

bool MqttManager::publishTelemetry(const ImuSample& sample, const char* stateLabel) {
  if (!isConnected()) {
    return false;
  }

  ++telemetrySeq_;
  JsonDocument doc;
  doc["schema_version"] = MQTT_SCHEMA_VERSION;
  doc["device_id"] = deviceId_;
  doc["fw_version"] = fwVersion_;
  doc["seq"] = telemetrySeq_;
  doc["device_uptime_ms"] = sample.uptime_ms;
  doc["ax_g"] = sample.ax_g;
  doc["ay_g"] = sample.ay_g;
  doc["az_g"] = sample.az_g;
  doc["a_mag_g"] = sample.a_mag_g;
  doc["gx_dps"] = sample.gx_dps;
  doc["gy_dps"] = sample.gy_dps;
  doc["gz_dps"] = sample.gz_dps;
  doc["g_mag_dps"] = sample.g_mag_dps;
  doc["state"] = (stateLabel != nullptr) ? stateLabel : "NORMAL";
  doc["rssi_dbm"] = WiFi.RSSI();

  char payload[384];
  const size_t len = serializeJson(doc, payload, sizeof(payload));
  return mqtt_.publish(telemetryTopic_, payload, static_cast<int>(len), false, 0);
}

bool MqttManager::publishEvent(
    const char* type,
    const char* stateLabel,
    float accelPeakG,
    float postImpactMotionG,
    float gyroPeakDps,
    const char* detail) {
  if (!isConnected()) {
    return false;
  }

  ++eventSeq_;
  char eventId[40];
  snprintf(eventId, sizeof(eventId), "%s-%06lu", deviceId_, static_cast<unsigned long>(eventSeq_));

  JsonDocument doc;
  doc["schema_version"] = MQTT_SCHEMA_VERSION;
  doc["device_id"] = deviceId_;
  doc["event_id"] = eventId;
  doc["seq"] = eventSeq_;
  doc["device_uptime_ms"] = millis();
  doc["type"] = (type != nullptr) ? type : "event";
  doc["state"] = (stateLabel != nullptr) ? stateLabel : "NORMAL";
  doc["accel_peak_g"] = accelPeakG;
  doc["post_impact_motion_g"] = postImpactMotionG;
  doc["gyro_peak_dps"] = gyroPeakDps;
  doc["algorithm_version"] = ALGORITHM_VERSION;
  if (detail != nullptr) {
    doc["detail"] = detail;
  }

  char payload[384];
  const size_t len = serializeJson(doc, payload, sizeof(payload));
  return mqtt_.publish(eventTopic_, payload, static_cast<int>(len), false, 1);
}
