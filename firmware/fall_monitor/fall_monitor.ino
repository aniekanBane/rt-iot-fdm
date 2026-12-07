#include <Wire.h>
#include <stdio.h>

#include "config.h"
#include "fall_detector.h"
#include "imu.h"
#include "mqtt_client.h"
#include "oled.h"

namespace {

ImuManager imu;
OledDisplay oled;
MqttManager mqtt;
FallDetector fallDetector;

ImuSample latestSample{};
bool hasLatestSample = false;
bool streamingEnabled = true;
bool bootEventSent = false;

uint32_t lastSampleUs = 0;
uint32_t lastOledMs = 0;
uint32_t lastTelemetryMs = 0;
uint32_t rateWindowStartMs = 0;
uint32_t rateSampleCount = 0;
float measuredHz = 0.0f;

void printCsvHeader() {
  Serial.println(
      "uptime_ms,device_id,fw_version,ax_g,ay_g,az_g,a_mag_g,gx_dps,gy_dps,gz_dps,g_mag_dps");
}

void emitFallEvent(const FallEvent& ev) {
  if (!ev.triggered) {
    return;
  }
  const char* stateLabel = stateToLabel(ev.state);
  Serial.print("# EVENT type=");
  Serial.print(ev.type);
  Serial.print(" state=");
  Serial.print(stateLabel);
  Serial.print(" accel_peak_g=");
  Serial.print(ev.accelPeakG, 2);
  Serial.print(" post_impact_motion_g=");
  Serial.print(ev.postImpactMotionG, 3);
  Serial.print(" gyro_peak_dps=");
  Serial.print(ev.gyroPeakDps, 1);
  if (ev.detail != nullptr) {
    Serial.print(" detail=");
    Serial.print(ev.detail);
  }
  Serial.println();

  mqtt.publishEvent(
      ev.type,
      stateLabel,
      ev.accelPeakG,
      ev.postImpactMotionG,
      ev.gyroPeakDps,
      ev.detail);
}

void runCalibrationAndBanner() {
  oled.showMessage("FALL MONITOR", "Calibrating IMU...", "Keep flat & still");

  const ImuCalibration cal = imu.calibrateAtRest();

  Serial.println();
  Serial.println("# ========================================");
  Serial.println("# NeuroBoard S3 Fall Monitor (Stage 4 Temporal FSM)");
  Serial.print("# device_id=");
  Serial.print(DEVICE_ID);
  Serial.print(" | fw_version=");
  Serial.println(FIRMWARE_VERSION);
  Serial.print("# i2c_sda=GPIO");
  Serial.print(I2C_SDA_PIN);
  Serial.print(" | i2c_scl=GPIO");
  Serial.print(I2C_SCL_PIN);
  Serial.print(" | i2c_clock_khz=");
  Serial.println(I2C_CLOCK_HZ / 1000);
  Serial.println("# accel_range=+/-8g | gyro_range=+/-500dps | dlpf=21Hz | target_hz=50");

  Serial.print("# raw_rest_mean_g: ax=");
  Serial.print(cal.raw_rest_ax_g, 4);
  Serial.print(" ay=");
  Serial.print(cal.raw_rest_ay_g, 4);
  Serial.print(" az=");
  Serial.print(cal.raw_rest_az_g, 4);
  Serial.print(" | raw_mag=");
  Serial.println(cal.raw_rest_mag_g, 4);

  Serial.print("# gyro_bias_dps: gx=");
  Serial.print(cal.gx_bias_dps, 3);
  Serial.print(" gy=");
  Serial.print(cal.gy_bias_dps, 3);
  Serial.print(" gz=");
  Serial.println(cal.gz_bias_dps, 3);

  Serial.print("# gravity_axis=");
  Serial.print(cal.gravity_sign >= 0 ? '+' : '-');
  Serial.print(cal.gravity_axis);
  Serial.print(" | accel_calibrated=");
  Serial.println(cal.accel_calibrated ? "true" : "false (board not level; accel bias=0)");

  Serial.print("# accel_bias_g: ax=");
  Serial.print(cal.ax_bias_g, 4);
  Serial.print(" ay=");
  Serial.print(cal.ay_bias_g, 4);
  Serial.print(" az=");
  Serial.println(cal.az_bias_g, 4);

  Serial.print("# verified_rest_a_mag_g: mean=");
  Serial.print(cal.cal_rest_mag_mean_g, 4);
  Serial.print(" std=");
  Serial.println(cal.cal_rest_mag_std_g, 4);

  Serial.println("# Serial cmds: 'c'=recalibrate, 'r'=reset alert, 'p'=pause/resume CSV, 'h'=reprint header");
  Serial.println("# ========================================");

  printCsvHeader();
  fallDetector.reset();

  // Reset timing windows after blocking calibration
  lastSampleUs = micros();
  lastOledMs = millis();
  lastTelemetryMs = lastOledMs;
  rateWindowStartMs = lastOledMs;
  rateSampleCount = 0;
}

void handleSerialCommands() {
  while (Serial.available() > 0) {
    const int ch = Serial.read();
    if (ch == 'c' || ch == 'C') {
      Serial.println("# Recalibrating...");
      runCalibrationAndBanner();
      mqtt.publishEvent("recalibrate", "NORMAL", 1.0f, 0.0f, 0.0f, "serial_cmd");
    } else if (ch == 'r' || ch == 'R') {
      const FallEvent ev = fallDetector.clearAlert("manual_reset");
      if (ev.triggered) {
        emitFallEvent(ev);
      } else {
        Serial.println("# State already NORMAL");
      }
    } else if (ch == 'p' || ch == 'P') {
      streamingEnabled = !streamingEnabled;
      Serial.print("# CSV streaming ");
      Serial.println(streamingEnabled ? "RESUMED" : "PAUSED");
    } else if (ch == 'h' || ch == 'H') {
      printCsvHeader();
    }
  }
}

}  // namespace

void setup() {
  Serial.begin(115200);
  // Bounded wait for native USB CDC enumeration on ESP32-S3
  const uint32_t serialWaitStart = millis();
  while (!Serial && (millis() - serialWaitStart) < 3000) {
    delay(10);
  }
  delay(200);

  Wire.begin(I2C_SDA_PIN, I2C_SCL_PIN);
  Wire.setClock(I2C_CLOCK_HZ);

  if (!oled.begin(OLED_I2C_ADDR)) {
    Serial.println("# WARNING: SSD1306 OLED init failed at 0x3C; continuing headless.");
  } else {
    oled.showMessage("FALL MONITOR", "Booting...", DEVICE_ID);
  }

  if (!imu.begin(&Wire, MPU6050_I2C_ADDR)) {
    Serial.println("# ERROR: MPU6050 init failed at 0x68! Check wiring and 3.3V power.");
    oled.showMessage("MPU6050 ERROR", "Init failed at 0x68", "Check SDA/SCL/3V3");
    while (true) {
      delay(1000);
    }
  }

  runCalibrationAndBanner();
  mqtt.begin(DEVICE_ID, FIRMWARE_VERSION);
}

void loop() {
  handleSerialCommands();
  mqtt.loop();

  if (mqtt.consumeJustConnected() && !bootEventSent) {
    bootEventSent = mqtt.publishEvent("boot", "NORMAL", 1.0f, 0.0f, 0.0f, "mqtt_connected");
  }

  const uint32_t nowUs = micros();
  if (static_cast<uint32_t>(nowUs - lastSampleUs) >= IMU_SAMPLE_PERIOD_US) {
    lastSampleUs += IMU_SAMPLE_PERIOD_US;
    // Prevent catch-up burst if a long operation delayed the loop
    if (static_cast<uint32_t>(nowUs - lastSampleUs) > (3U * IMU_SAMPLE_PERIOD_US)) {
      lastSampleUs = nowUs;
    }

    ImuSample sample{};
    if (imu.readSample(sample)) {
      latestSample = sample;
      hasLatestSample = true;
      ++rateSampleCount;

      const FallEvent ev = fallDetector.update(sample);
      if (ev.triggered) {
        emitFallEvent(ev);
      }

      if (streamingEnabled) {
        char csvRow[160];
        snprintf(
          csvRow,
          sizeof(csvRow),
          "%lu,%s,%s,%.4f,%.4f,%.4f,%.4f,%.2f,%.2f,%.2f,%.2f",
          static_cast<unsigned long>(sample.uptime_ms),
          DEVICE_ID,
          FIRMWARE_VERSION,
          sample.ax_g,
          sample.ay_g,
          sample.az_g,
          sample.a_mag_g,
          sample.gx_dps,
          sample.gy_dps,
          sample.gz_dps,
          sample.g_mag_dps
        );
        Serial.println(csvRow);
      }
    }
  }

  const uint32_t nowMs = millis();
  if (static_cast<uint32_t>(nowMs - lastTelemetryMs) >= MQTT_TELEMETRY_PERIOD_MS) {
    lastTelemetryMs = nowMs;
    if (hasLatestSample && mqtt.isConnected()) {
      mqtt.publishTelemetry(latestSample, stateToLabel(fallDetector.state()));
    }
  }

  const uint32_t rateElapsedMs = static_cast<uint32_t>(nowMs - rateWindowStartMs);
  if (rateElapsedMs >= 1000) {
    measuredHz = (static_cast<float>(rateSampleCount) * 1000.0f) / static_cast<float>(rateElapsedMs);
    rateSampleCount = 0;
    rateWindowStartMs = nowMs;
  }

  if (static_cast<uint32_t>(nowMs - lastOledMs) >= OLED_REFRESH_PERIOD_MS) {
    lastOledMs = nowMs;
    if (hasLatestSample) {
      oled.showStatus(
        DEVICE_ID,
        latestSample.a_mag_g,
        latestSample.g_mag_dps,
        fallDetector.state(),
        mqtt.status(),
        measuredHz,
        fallDetector.accelPeakG()
      );
    }
  }
}
