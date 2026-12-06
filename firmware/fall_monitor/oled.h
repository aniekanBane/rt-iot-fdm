#pragma once

#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include <Arduino.h>
#include <Wire.h>

#include "config.h"

enum class SystemState {
  NORMAL,
  CANDIDATE,
  VERIFY,
  POSSIBLE_FALL
};

enum class MqttStatus {
  OFFLINE,
  PENDING,
  CONNECTED
};

class OledDisplay {
 public:
  OledDisplay();
  bool begin(uint8_t i2cAddr = OLED_I2C_ADDR);
  void showMessage(const char* title, const char* line1, const char* line2 = nullptr);
  void showStatus(
    const char* deviceId,
    float accelMagG,
    float gyroMagDps,
    SystemState state,
    MqttStatus mqtt,
    float measuredHz,
    float peakAccelG = 0.0f
  );

 private:
  Adafruit_SSD1306 display_;
  bool ready_ = false;
};
