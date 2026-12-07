#pragma once

#include <Arduino.h>
#include <MQTT.h>
#include <WiFi.h>

#include "config.h"
#include "imu.h"

enum class MqttStatus {
  OFFLINE,
  PENDING,
  CONNECTED
};

class MqttManager {
 public:
  MqttManager();

  void begin(const char* deviceId, const char* fwVersion);
  void loop();

  MqttStatus status() const;
  bool isConnected() { return credentialsConfigured_ && WiFi.status() == WL_CONNECTED && mqtt_.connected(); }
  bool consumeJustConnected();

  bool publishTelemetry(const ImuSample& sample, const char* stateLabel);
  bool publishEvent(
      const char* type,
      const char* stateLabel,
      float accelPeakG,
      float postImpactMotionG,
      float gyroPeakDps,
      const char* detail = nullptr);

 private:
  bool publishStatusOnline();

  WiFiClient netClient_;
  MQTTClient mqtt_;

  const char* deviceId_ = DEVICE_ID;
  const char* fwVersion_ = FIRMWARE_VERSION;

  char clientId_[32]{};
  char telemetryTopic_[64]{};
  char eventTopic_[64]{};
  char statusTopic_[64]{};
  char willPayload_[128]{};

  bool credentialsConfigured_ = false;
  bool justConnected_ = false;
  uint32_t lastConnectAttemptMs_ = 0;
  uint32_t reconnectDelayMs_ = MQTT_RECONNECT_MIN_MS;
  uint32_t telemetrySeq_ = 0;
  uint32_t eventSeq_ = 0;
};
