#include "imu.h"

#include <math.h>

bool ImuManager::begin(TwoWire* wire, uint8_t i2cAddr) {
  if (!mpu_.begin(i2cAddr, wire)) {
    initialized_ = false;
    return false;
  }

  // +/-8 g prevents clipping during fall impacts; 21 Hz DLPF suppresses high-freq vibration
  mpu_.setAccelerometerRange(MPU6050_RANGE_8_G);
  mpu_.setGyroRange(MPU6050_RANGE_500_DEG);
  mpu_.setFilterBandwidth(MPU6050_BAND_21_HZ);

  cal_ = ImuCalibration{};
  cal_.gravity_axis = '?';
  initialized_ = true;
  return true;
}

ImuCalibration ImuManager::calibrateAtRest() {
  ImuCalibration result{};
  result.gravity_axis = '?';

  if (!initialized_) {
    cal_ = result;
    return cal_;
  }

  // Clear existing biases before collecting raw resting baseline
  cal_ = ImuCalibration{};
  cal_.gravity_axis = '?';

  double sumAx = 0.0;
  double sumAy = 0.0;
  double sumAz = 0.0;
  double sumGx = 0.0;
  double sumGy = 0.0;
  double sumGz = 0.0;
  uint16_t count = 0;

  for (uint16_t i = 0; i < CALIB_SAMPLES; ++i) {
    sensors_event_t a, g, temp;
    if (mpu_.getEvent(&a, &g, &temp)) {
      sumAx += a.acceleration.x / GRAVITY_MPS2;
      sumAy += a.acceleration.y / GRAVITY_MPS2;
      sumAz += a.acceleration.z / GRAVITY_MPS2;
      sumGx += g.gyro.x * RAD_TO_DEG_F;
      sumGy += g.gyro.y * RAD_TO_DEG_F;
      sumGz += g.gyro.z * RAD_TO_DEG_F;
      ++count;
    }
    delay(CALIB_SAMPLE_DELAY_MS);
  }

  if (count == 0) {
    cal_ = result;
    return cal_;
  }

  const float meanAx = static_cast<float>(sumAx / count);
  const float meanAy = static_cast<float>(sumAy / count);
  const float meanAz = static_cast<float>(sumAz / count);

  result.raw_rest_ax_g = meanAx;
  result.raw_rest_ay_g = meanAy;
  result.raw_rest_az_g = meanAz;
  result.raw_rest_mag_g = sqrtf(meanAx * meanAx + meanAy * meanAy + meanAz * meanAz);

  // Gyro zero-rate offset is always safe to subtract when stationary
  result.gx_bias_dps = static_cast<float>(sumGx / count);
  result.gy_bias_dps = static_cast<float>(sumGy / count);
  result.gz_bias_dps = static_cast<float>(sumGz / count);
  result.gyro_calibrated = true;

  // Identify dominant axis so 1 g gravity is preserved rather than zeroed out
  const float absX = fabsf(meanAx);
  const float absY = fabsf(meanAy);
  const float absZ = fabsf(meanAz);

  float dominantVal = meanAz;
  float off1 = absX;
  float off2 = absY;
  char axis = 'Z';

  if (absX >= absY && absX >= absZ) {
    dominantVal = meanAx;
    off1 = absY;
    off2 = absZ;
    axis = 'X';
  } else if (absY >= absX && absY >= absZ) {
    dominantVal = meanAy;
    off1 = absX;
    off2 = absZ;
    axis = 'Y';
  }

  result.gravity_axis = axis;
  result.gravity_sign = (dominantVal >= 0.0f) ? 1 : -1;

  // Only apply accel bias correction if the board is resting reasonably flat on one axis
  if (fabsf(dominantVal) > 0.7f && off1 < CALIB_LEVEL_TOLERANCE_G &&
      off2 < CALIB_LEVEL_TOLERANCE_G) {
    const float expectedDominant = static_cast<float>(result.gravity_sign) * 1.0f;
    result.ax_bias_g = (axis == 'X') ? (meanAx - expectedDominant) : meanAx;
    result.ay_bias_g = (axis == 'Y') ? (meanAy - expectedDominant) : meanAy;
    result.az_bias_g = (axis == 'Z') ? (meanAz - expectedDominant) : meanAz;
    result.accel_calibrated = true;
  } else {
    result.ax_bias_g = 0.0f;
    result.ay_bias_g = 0.0f;
    result.az_bias_g = 0.0f;
    result.accel_calibrated = false;
  }

  // Commit biases so readSample() uses them during verification pass
  cal_ = result;

  // Verification pass to measure resting a_mag mean and std dev
  double verifySum = 0.0;
  double verifySumSq = 0.0;
  uint16_t verifyCount = 0;

  for (uint16_t i = 0; i < VERIFY_SAMPLES; ++i) {
    ImuSample s{};
    if (readSample(s)) {
      verifySum += s.a_mag_g;
      verifySumSq += static_cast<double>(s.a_mag_g) * static_cast<double>(s.a_mag_g);
      ++verifyCount;
    }
    delay(CALIB_SAMPLE_DELAY_MS);
  }

  if (verifyCount > 0) {
    const double mean = verifySum / verifyCount;
    double variance = (verifySumSq / verifyCount) - (mean * mean);
    if (variance < 0.0) {
      variance = 0.0;
    }
    cal_.cal_rest_mag_mean_g = static_cast<float>(mean);
    cal_.cal_rest_mag_std_g = static_cast<float>(sqrt(variance));
  }

  return cal_;
}

bool ImuManager::readSample(ImuSample& out) {
  if (!initialized_) {
    return false;
  }

  sensors_event_t a, g, temp;
  if (!mpu_.getEvent(&a, &g, &temp)) {
    return false;
  }

  out.uptime_ms = millis();
  out.ax_g = (a.acceleration.x / GRAVITY_MPS2) - cal_.ax_bias_g;
  out.ay_g = (a.acceleration.y / GRAVITY_MPS2) - cal_.ay_bias_g;
  out.az_g = (a.acceleration.z / GRAVITY_MPS2) - cal_.az_bias_g;
  out.a_mag_g = sqrtf(out.ax_g * out.ax_g + out.ay_g * out.ay_g + out.az_g * out.az_g);

  out.gx_dps = (g.gyro.x * RAD_TO_DEG_F) - cal_.gx_bias_dps;
  out.gy_dps = (g.gyro.y * RAD_TO_DEG_F) - cal_.gy_bias_dps;
  out.gz_dps = (g.gyro.z * RAD_TO_DEG_F) - cal_.gz_bias_dps;
  out.g_mag_dps = sqrtf(out.gx_dps * out.gx_dps + out.gy_dps * out.gy_dps + out.gz_dps * out.gz_dps);

  out.temp_c = temp.temperature;
  return true;
}
