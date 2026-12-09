#pragma once

#include <Arduino.h>

#include "config.h"
#include "imu.h"

enum class SystemState {
  NORMAL,
  CANDIDATE,
  VERIFY,
  ALERT
};

const char* stateToLabel(SystemState state);

struct FallEvent {
  bool triggered = false;
  const char* type = nullptr;
  SystemState state = SystemState::NORMAL;
  float accelPeakG = 0.0f;
  float postImpactMotionG = 0.0f;
  float gyroPeakDps = 0.0f;
  const char* detail = nullptr;
};

class FallDetector {
 public:
  void reset();
  FallEvent update(const ImuSample& sample);
  FallEvent clearAlert(const char* detail = "manual_reset");

  SystemState state() const { return state_; }
  float accelPeakG() const { return accelPeakG_; }
  float gyroPeakDps() const { return gyroPeakDps_; }
  float postImpactMotionG() const { return postImpactMotionG_; }

 private:
  void resetVerifyStats();
  FallEvent makeEvent(const char* type, SystemState state, const char* detail) const;

  SystemState state_ = SystemState::NORMAL;
  uint32_t stateEnteredMs_ = 0;

  float accelPeakG_ = 0.0f;
  float gyroPeakDps_ = 0.0f;
  float postImpactMotionG_ = 0.0f;

  double verifyAccelDevSum_ = 0.0;
  uint32_t verifyCount_ = 0;
  uint8_t consecutiveActiveSamples_ = 0;
};
