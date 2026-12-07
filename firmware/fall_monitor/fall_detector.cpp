#include "fall_detector.h"

#include <math.h>

const char* stateToLabel(SystemState state) {
  switch (state) {
    case SystemState::NORMAL:
      return "NORMAL";
    case SystemState::CANDIDATE:
      return "CANDIDATE";
    case SystemState::VERIFY:
      return "VERIFY";
    case SystemState::ALERT:
      return "ALERT";
  }
  return "UNKNOWN";
}

void FallDetector::reset() {
  state_ = SystemState::NORMAL;
  stateEnteredMs_ = 0;
  accelPeakG_ = 0.0f;
  gyroPeakDps_ = 0.0f;
  postImpactMotionG_ = 0.0f;
  resetVerifyStats();
}

void FallDetector::resetVerifyStats() {
  verifyAccelDevSum_ = 0.0;
  verifyCount_ = 0;
  consecutiveActiveSamples_ = 0;
}

FallEvent FallDetector::makeEvent(const char* type, SystemState state, const char* detail) const {
  FallEvent ev;
  ev.triggered = true;
  ev.type = type;
  ev.state = state;
  ev.accelPeakG = accelPeakG_;
  ev.postImpactMotionG = postImpactMotionG_;
  ev.gyroPeakDps = gyroPeakDps_;
  ev.detail = detail;
  return ev;
}

FallEvent FallDetector::clearAlert(const char* detail) {
  if (state_ == SystemState::NORMAL) {
    return FallEvent{};
  }
  const FallEvent ev = makeEvent("fall_cleared", SystemState::NORMAL, detail);
  reset();
  return ev;
}

FallEvent FallDetector::update(const ImuSample& sample) {
  const uint32_t elapsedMs = static_cast<uint32_t>(sample.uptime_ms - stateEnteredMs_);

  switch (state_) {
    case SystemState::NORMAL: {
      if (sample.a_mag_g >= FALL_IMPACT_ACCEL_G) {
        state_ = SystemState::CANDIDATE;
        stateEnteredMs_ = sample.uptime_ms;
        accelPeakG_ = sample.a_mag_g;
        gyroPeakDps_ = sample.g_mag_dps;
        postImpactMotionG_ = 0.0f;
        resetVerifyStats();
        return makeEvent("fall_candidate", SystemState::CANDIDATE, "impact_threshold_exceeded");
      }
      return FallEvent{};
    }

    case SystemState::CANDIDATE: {
      if (sample.a_mag_g > accelPeakG_) {
        accelPeakG_ = sample.a_mag_g;
      }
      if (sample.g_mag_dps > gyroPeakDps_) {
        gyroPeakDps_ = sample.g_mag_dps;
      }

      if (elapsedMs >= CANDIDATE_WINDOW_MS) {
        state_ = SystemState::VERIFY;
        stateEnteredMs_ = sample.uptime_ms;
        resetVerifyStats();
      }
      return FallEvent{};
    }

    case SystemState::VERIFY: {
      const float accelDevG = fabsf(sample.a_mag_g - 1.0f);
      verifyAccelDevSum_ += static_cast<double>(accelDevG);
      ++verifyCount_;
      postImpactMotionG_ = static_cast<float>(verifyAccelDevSum_ / static_cast<double>(verifyCount_));

      if (accelDevG > VERIFY_MAX_ACCEL_DEV_G || sample.g_mag_dps > VERIFY_MAX_GYRO_DPS) {
        ++consecutiveActiveSamples_;
      } else {
        consecutiveActiveSamples_ = 0;
      }

      if (consecutiveActiveSamples_ >= VERIFY_REJECT_SAMPLES) {
        const FallEvent ev = makeEvent("fall_cleared", SystemState::NORMAL, "post_impact_motion_resumed");
        reset();
        return ev;
      }

      if (elapsedMs >= VERIFY_WINDOW_MS) {
        if (postImpactMotionG_ <= VERIFY_MEAN_ACCEL_DEV_G) {
          state_ = SystemState::ALERT;
          stateEnteredMs_ = sample.uptime_ms;
          return makeEvent("fall_detected", SystemState::ALERT, "post_impact_inactivity_confirmed");
        }
        const FallEvent ev = makeEvent("fall_cleared", SystemState::NORMAL, "post_impact_motion_exceeded");
        reset();
        return ev;
      }
      return FallEvent{};
    }

    case SystemState::ALERT: {
      if (elapsedMs >= ALERT_COOLDOWN_MS) {
        const FallEvent ev = makeEvent("fall_cleared", SystemState::NORMAL, "cooldown_expired");
        reset();
        return ev;
      }
      return FallEvent{};
    }
  }

  return FallEvent{};
}
