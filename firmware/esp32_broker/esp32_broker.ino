#include <Arduino.h>
#include <ESPmDNS.h>
#include <PicoMQTT.h>
#include <WiFi.h>
#include <string.h>

#if __has_include("secrets.h")
#include "secrets.h"
#endif

#ifndef BROKER_USE_SOFTAP
#define BROKER_USE_SOFTAP 1
#endif
#ifndef AP_SSID
#define AP_SSID "FallMon-AP"
#endif
#ifndef AP_PASSWORD
#define AP_PASSWORD "fallmon1234"
#endif
#ifndef WIFI_SSID
#define WIFI_SSID "CHANGE_ME"
#endif
#ifndef WIFI_PASSWORD
#define WIFI_PASSWORD "CHANGE_ME"
#endif
#ifndef MQTT_PORT
#define MQTT_PORT 1883
#endif
#ifndef MQTT_ESP32_USER
#define MQTT_ESP32_USER "esp32_node"
#endif
#ifndef MQTT_ESP32_PASS
#define MQTT_ESP32_PASS "CHANGE_ME"
#endif
#ifndef MQTT_DASHBOARD_USER
#define MQTT_DASHBOARD_USER "dashboard"
#endif
#ifndef MQTT_DASHBOARD_PASS
#define MQTT_DASHBOARD_PASS "CHANGE_ME"
#endif

namespace {

class FallMonBroker : public PicoMQTT::Server {
 public:
  explicit FallMonBroker(uint16_t port) : PicoMQTT::Server(port) {}

 protected:
  PicoMQTT::ConnectReturnCode auth(
      const char* client_id,
      const char* username,
      const char* password) override {
    if (username == nullptr || password == nullptr) {
      Serial.printf(
          "# Auth rejected (anonymous): client_id=%s\n",
          client_id != nullptr ? client_id : "");
      return PicoMQTT::CRC_BAD_USERNAME_OR_PASSWORD;
    }

    const bool isEsp32 =
        (strcmp(username, MQTT_ESP32_USER) == 0) && (strcmp(password, MQTT_ESP32_PASS) == 0);
    const bool isDash =
        (strcmp(username, MQTT_DASHBOARD_USER) == 0) && (strcmp(password, MQTT_DASHBOARD_PASS) == 0);

    if (isEsp32 || isDash) {
      Serial.printf("# Auth accepted: user=%s client_id=%s\n",
                    username,
                    client_id != nullptr ? client_id : "");
      return PicoMQTT::CRC_ACCEPTED;
    }

    Serial.printf("# Auth rejected (bad credentials): user=%s client_id=%s\n",
                  username,
                  client_id != nullptr ? client_id : "");
    return PicoMQTT::CRC_BAD_USERNAME_OR_PASSWORD;
  }

  void on_connected(const char* client_id) override {
    Serial.printf("# Client connected: %s\n", client_id != nullptr ? client_id : "");
  }

  void on_disconnected(const char* client_id) override {
    Serial.printf("# Client disconnected: %s\n", client_id != nullptr ? client_id : "");
  }
};

FallMonBroker broker(MQTT_PORT);

}  // namespace

void setup() {
  Serial.begin(115200);
  const uint32_t waitStart = millis();
  while (!Serial && (millis() - waitStart) < 3000) {
    delay(10);
  }
  delay(200);

  Serial.println();
  Serial.println("# ========================================");
  Serial.println("# ESP32-S3 MQTT Broker (PicoMQTT)");

#if BROKER_USE_SOFTAP
  WiFi.mode(WIFI_AP);
  if (!WiFi.softAP(AP_SSID, AP_PASSWORD)) {
    Serial.println("# ERROR: Failed to start SoftAP!");
    while (true) {
      delay(1000);
    }
  }
  Serial.print("# SoftAP SSID=");
  Serial.print(AP_SSID);
  Serial.print(" | Broker IP=");
  Serial.print(WiFi.softAPIP());
  Serial.print(":");
  Serial.println(MQTT_PORT);
#else
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  Serial.print("# Connecting to Wi-Fi ");
  Serial.print(WIFI_SSID);
  while (WiFi.status() != WL_CONNECTED) {
    delay(250);
    Serial.print(".");
  }
  Serial.println();
  if (MDNS.begin("mqtt-esp32")) {
    Serial.println("# mDNS active: mqtt-esp32.local");
  }
  Serial.print("# STA Broker IP=");
  Serial.print(WiFi.localIP());
  Serial.print(":");
  Serial.println(MQTT_PORT);
#endif

  broker.begin();
  Serial.println("# PicoMQTT broker listening...");
  Serial.println("# ========================================");
}

void loop() {
  broker.loop();
}
