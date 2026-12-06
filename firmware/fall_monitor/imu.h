#pragma once

#include <Adafruit_MPU6050.h>
#include <Adafruit_Sensor.h>
#include <Arduino.h>
#include <Wire.h>

#include "config.h"

constexpr float GRAVITY_MPS2 = 9.80665f;
constexpr float RAD_TO_DEG_F = 57.2957795f;

struct ImuSample {
  uint32_t uptime_ms;
  float ax_g;
  float ay_g;
  float az_g;
  float a_mag_g;
  float gx_dps;
  float gy_dps;
  float gz_dps;
  float g_mag_dps;
  float temp_c;
};

struct ImuCalibration {
  float ax_bias_g;
  float ay_bias_g;
  float az_bias_g;
  float gx_bias_dps;
  float gy_bias_dps;
  float gz_bias_dps;

  float raw_rest_ax_g;
  float raw_rest_ay_g;
  float raw_rest_az_g;
  float raw_rest_mag_g;

  float cal_rest_mag_mean_g;
  float cal_rest_mag_std_g;

  char gravity_axis;
  int8_t gravity_sign;
  bool accel_calibrated;
  bool gyro_calibrated;
};

class ImuManager {
 public:
  bool begin(TwoWire* wire = &Wire, uint8_t i2cAddr = MPU6050_I2C_ADDR);
  ImuCalibration calibrateAtRest();
  bool readSample(ImuSample& out);
  const ImuCalibration& calibration() const { return cal_; }

 private:
  Adafruit_MPU6050 mpu_;
  ImuCalibration cal_{};
  bool initialized_ = false;
};
