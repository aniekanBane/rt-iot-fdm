#pragma once

#include <Arduino.h>

// Device identification
constexpr char DEVICE_ID[] = "node01";
constexpr char FIRMWARE_VERSION[] = "stage4-0.4.0";
constexpr char ALGORITHM_VERSION[] = "stage4-fsm-v1";

// NeuroBoard S3 (ESP32-S3) I2C pins (onboard pull-ups on GPIO 4 & GPIO 5)
constexpr int I2C_SDA_PIN = 4;
constexpr int I2C_SCL_PIN = 5;
constexpr uint32_t I2C_CLOCK_HZ = 400000;  // 400 kHz Fast Mode; fall back to 100000 if bus errors occur

// Verified Stage 1 I2C peripheral addresses
constexpr uint8_t MPU6050_I2C_ADDR = 0x68;
constexpr uint8_t OLED_I2C_ADDR = 0x3C;

// SSD1306 OLED geometry
constexpr uint8_t OLED_WIDTH = 128;
constexpr uint8_t OLED_HEIGHT = 64;

// Non-blocking sampling and UI timing
constexpr uint32_t IMU_SAMPLE_PERIOD_US = 20000;   // 50 Hz target sampling rate
constexpr uint32_t OLED_REFRESH_PERIOD_MS = 200;   // 5 Hz OLED refresh rate

// Startup resting calibration parameters
constexpr uint16_t CALIB_SAMPLES = 200;            // 200 * 10 ms = 2.0 s calibration window
constexpr uint16_t CALIB_SAMPLE_DELAY_MS = 10;
constexpr uint16_t VERIFY_SAMPLES = 50;            // 50 * 10 ms = 0.5 s post-cal verification
constexpr float CALIB_LEVEL_TOLERANCE_G = 0.25f;   // Max off-axis gravity component to consider level

// MQTT & Wi-Fi non-blocking transport parameters (Stage 3)
constexpr char MQTT_TOPIC_PREFIX[] = "fallmon";
constexpr uint8_t MQTT_SCHEMA_VERSION = 1;
constexpr uint32_t MQTT_TELEMETRY_PERIOD_MS = 100;   // 10 Hz telemetry (2-10 Hz target)
constexpr int MQTT_KEEPALIVE_SEC = 15;               // Broker LWT triggers after ~1.5x keepalive
constexpr int MQTT_SOCKET_TIMEOUT_MS = 1000;
constexpr int MQTT_BUFFER_SIZE = 512;
constexpr uint32_t MQTT_RECONNECT_MIN_MS = 2000;
constexpr uint32_t MQTT_RECONNECT_MAX_MS = 30000;

// Stage 4 temporal 4-state fall-detection parameters (50 Hz / 20 ms sampling)
constexpr float FALL_IMPACT_ACCEL_G = 2.50f;         // Impact spike threshold to enter CANDIDATE
constexpr uint32_t CANDIDATE_WINDOW_MS = 400;        // Impact ringing & peak capture window
constexpr uint32_t VERIFY_WINDOW_MS = 1800;          // Post-impact inactivity verification window
constexpr float VERIFY_MAX_ACCEL_DEV_G = 0.35f;      // Max |a_mag - 1g| allowed during VERIFY
constexpr float VERIFY_MAX_GYRO_DPS = 45.0f;         // Max gyro magnitude allowed during VERIFY
constexpr float VERIFY_MEAN_ACCEL_DEV_G = 0.15f;     // Max mean |a_mag - 1g| across VERIFY window
constexpr uint8_t VERIFY_REJECT_SAMPLES = 5;         // Consecutive active samples (100 ms) to reject
constexpr uint32_t ALERT_COOLDOWN_MS = 10000;        // Hold ALERT state before returning to NORMAL
