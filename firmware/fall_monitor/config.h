#pragma once

#include <Arduino.h>

// Device identification
constexpr char DEVICE_ID[] = "node01";
constexpr char FIRMWARE_VERSION[] = "stage1-0.1.0";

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
