#include "oled.h"

#include <stdio.h>

namespace {

const char* stateToLabel(SystemState state) {
  switch (state) {
    case SystemState::NORMAL:
      return "NORMAL";
    case SystemState::CANDIDATE:
      return "CANDIDATE";
    case SystemState::VERIFY:
      return "VERIFY";
    case SystemState::POSSIBLE_FALL:
      return "POSSIBLE FALL";
  }
  return "UNKNOWN";
}

const char* mqttToLabel(MqttStatus mqtt) {
  switch (mqtt) {
    case MqttStatus::OFFLINE:
      return "OFFLINE";
    case MqttStatus::PENDING:
      return "PENDING";
    case MqttStatus::CONNECTED:
      return "ONLINE";
  }
  return "OFFLINE";
}

}  // namespace

OledDisplay::OledDisplay()
    : display_(OLED_WIDTH, OLED_HEIGHT, &Wire, -1, I2C_CLOCK_HZ, I2C_CLOCK_HZ) {}

bool OledDisplay::begin(uint8_t i2cAddr) {
  // Pass periphBegin=false so Adafruit_SSD1306 does not call Wire.begin() and reset GPIO 4/5
  if (!display_.begin(SSD1306_SWITCHCAPVCC, i2cAddr, true, false)) {
    ready_ = false;
    return false;
  }

  display_.setTextSize(1);
  display_.setTextWrap(false);
  display_.setTextColor(SSD1306_WHITE);
  display_.clearDisplay();
  display_.display();
  ready_ = true;
  return true;
}

void OledDisplay::showMessage(const char* title, const char* line1, const char* line2) {
  if (!ready_) {
    return;
  }

  display_.clearDisplay();
  display_.setTextSize(1);
  display_.setTextColor(SSD1306_WHITE);

  display_.setCursor(0, 0);
  display_.print(title != nullptr ? title : "");
  display_.drawFastHLine(0, 10, OLED_WIDTH, SSD1306_WHITE);

  if (line1 != nullptr) {
    display_.setCursor(0, 20);
    display_.print(line1);
  }
  if (line2 != nullptr) {
    display_.setCursor(0, 34);
    display_.print(line2);
  }

  display_.display();
}

void OledDisplay::showStatus(
    const char* deviceId,
    float accelMagG,
    float gyroMagDps,
    SystemState state,
    MqttStatus mqtt,
    float measuredHz,
    float peakAccelG) {
  if (!ready_) {
    return;
  }

  char line[24];
  display_.clearDisplay();
  display_.setTextSize(1);
  display_.setTextColor(SSD1306_WHITE);

  // Header (max 21 chars at 6px/char on 128px screen)
  snprintf(line, sizeof(line), "FALL MONITOR / %s", deviceId != nullptr ? deviceId : "node");
  line[21] = '\0';
  display_.setCursor(0, 0);
  display_.print(line);
  display_.drawFastHLine(0, 10, OLED_WIDTH, SSD1306_WHITE);

  if (state == SystemState::POSSIBLE_FALL) {
    snprintf(line, sizeof(line), "Peak:  %.2f g", peakAccelG);
    display_.setCursor(0, 14);
    display_.print(line);

    display_.fillRect(0, 26, OLED_WIDTH, 14, SSD1306_WHITE);
    display_.setTextColor(SSD1306_BLACK);
    display_.setCursor(25, 29);
    display_.print("POSSIBLE FALL");
    display_.setTextColor(SSD1306_WHITE);

    snprintf(line, sizeof(line), "Gyro:  %.1f dps", gyroMagDps);
    display_.setCursor(0, 43);
    display_.print(line);
  } else {
    snprintf(line, sizeof(line), "Accel: %.2f g", accelMagG);
    display_.setCursor(0, 15);
    display_.print(line);

    snprintf(line, sizeof(line), "Gyro:  %.1f dps", gyroMagDps);
    display_.setCursor(0, 28);
    display_.print(line);

    snprintf(line, sizeof(line), "State: %s", stateToLabel(state));
    display_.setCursor(0, 41);
    display_.print(line);
  }

  snprintf(line, sizeof(line), "MQTT: %-7s %4.1fHz", mqttToLabel(mqtt), measuredHz);
  line[21] = '\0';
  display_.setCursor(0, 55);
  display_.print(line);

  display_.display();
}
