#include "BenchPolicy.h"
#include <math.h>

namespace afp { namespace sx1262 {

const char* benchDecisionName(BenchDecision d) {
  switch (d) {
    case BenchDecision::NotRun: return "NOT_RUN";
    case BenchDecision::Warmup: return "WARMUP";
    case BenchDecision::Resting: return "RESTING";
    case BenchDecision::InFlight: return "IN_FLIGHT";
    case BenchDecision::InvalidLength: return "LENGTH";
    case BenchDecision::Airtime: return "AIRTIME";
    case BenchDecision::SenseInvalid: return "SENSE_INVALID";
    case BenchDecision::ChannelBusy: return "CHANNEL_BUSY";
    case BenchDecision::CandidateClear: return "CANDIDATE_CLEAR";
    case BenchDecision::ClockFault: return "CLOCK_FAULT";
    case BenchDecision::NotArmed: return "NOT_ARMED";
    case BenchDecision::TrialLimit: return "TRIAL_LIMIT";
    case BenchDecision::HourLimit: return "HOUR_LIMIT";
  }
  return "UNKNOWN";
}
bool BenchPolicy::begin(uint64_t now) {
  if (started_ || now > UINT64_MAX - kBenchGapMs) return false;
  started_ = true;
  lastNow_ = now;
  notBefore_ = now + kBenchGapMs;
  return true;
}
bool BenchPolicy::armTrial(uint64_t now) {
  if ((mode_ != BenchMode::Trial && mode_ != BenchMode::FieldTrial) || !started_ || fault_ || inFlight_ ||
      now < lastNow_ || now > UINT64_MAX-kTrialDurationMs ||
      (mode_ == BenchMode::Trial && reserved_ >= kTrialMaxAttempts)) return false;
  lastNow_ = now;
  armedUntil_ = mode_ == BenchMode::FieldTrial ? UINT64_MAX : now+kTrialDurationMs;
  return true;
}
BenchDecision BenchPolicy::inspect(size_t bytes, uint64_t now) {
  observation_ = SenseObservation();
  airtimeUs_ = 0;
  if (!started_ || fault_ || now < lastNow_ || now > UINT64_MAX - kBenchGapMs) {
    fault_ = true;
    return decision_ = BenchDecision::ClockFault;
  }
  lastNow_ = now;
  if (bytes < kHeaderBytes || bytes > kBenchFrameBytes)
    return decision_ = BenchDecision::InvalidLength;
  if (inFlight_) return decision_ = BenchDecision::InFlight;
  if (now < notBefore_)
    return decision_ = attempted_ ? BenchDecision::Resting : BenchDecision::Warmup;
  airtimeUs_ = probe_.estimatedAirtimeUs(bytes);
  if (!airtimeUs_ || airtimeUs_ > kBenchAirtimeUs)
    return decision_ = BenchDecision::Airtime;
  observation_ = probe_.sense();
  // Busy observed at any instant vetoes the attempt, even before full dwell.
  if (observation_.state == SenseState::Busy)
    return decision_ = BenchDecision::ChannelBusy;
  if (observation_.state != SenseState::Clear ||
      !isfinite(observation_.peakDbm) || observation_.peakDbm >= 0 ||
      observation_.durationUs < kBenchSenseUs || observation_.samples < 2 ||
      !observation_.maxGapUs || observation_.maxGapUs > kBenchMaxSampleGapUs)
    return decision_ = BenchDecision::SenseInvalid;
  if (observation_.peakDbm >= kBenchSenseDbm)
    return decision_ = BenchDecision::ChannelBusy;
  return decision_ = BenchDecision::CandidateClear;
}
RadioSendResult BenchPolicy::authorize(size_t bytes, uint64_t now) {
  if (mode_ == BenchMode::Trial || mode_ == BenchMode::FieldTrial) {
    if (now < lastNow_) {
      fault_ = true; decision_ = BenchDecision::ClockFault; return RadioSendResult::Error;
    }
    if (mode_ == BenchMode::Trial && reserved_ >= kTrialMaxAttempts) {
      decision_ = BenchDecision::TrialLimit; return RadioSendResult::Error;
    }
    if (!trialArmed(now)) {
      decision_ = BenchDecision::NotArmed; return RadioSendResult::Error;
    }
  }
  if (mode_ == BenchMode::FieldTrial) {
    while(hourCount_ && now>=hour_[hourFirst_] && now-hour_[hourFirst_]>=kFieldWindowMs) {
      hourFirst_=(hourFirst_+1)%kFieldMaxAttempts;--hourCount_;
    }
    if(hourCount_>=kFieldMaxAttempts) {decision_=BenchDecision::HourLimit;return RadioSendResult::Busy;}
  }
  const auto d = inspect(bytes, now);
  if (mode_ == BenchMode::Locked) return RadioSendResult::Error;
  if (d == BenchDecision::Warmup || d == BenchDecision::Resting ||
      d == BenchDecision::ChannelBusy || d == BenchDecision::InFlight) return RadioSendResult::Busy;
  if (d != BenchDecision::CandidateClear) return RadioSendResult::Error;
  // Reserve on admission, even if the radio subsequently fails. No refund.
  if (reserved_ == UINT32_MAX) { fault_ = true; return RadioSendResult::Error; }
  attempted_ = true;
  inFlight_ = true;
  notBefore_ = now + kBenchGapMs;
  ++reserved_;
  if(mode_==BenchMode::FieldTrial) {
    hour_[(hourFirst_+hourCount_)%kFieldMaxAttempts]=now;++hourCount_;
  }
  return RadioSendResult::Accepted;
}
void BenchPolicy::attemptEnded(AttemptOutcome outcome, uint64_t now) {
  if (!inFlight_ || now < lastNow_ || now > UINT64_MAX - kBenchGapMs) {
    fault_ = true; decision_ = BenchDecision::ClockFault; return;
  }
  lastNow_ = now;
  inFlight_ = false;
  // A whole worst-case burst is charged, even if cancelled before RF.
  // Start the quiet period from observed completion/cancellation, not admission.
  notBefore_ = now + kBenchGapMs;
  switch (outcome) {
    case AttemptOutcome::Cancelled: ++cancelled_; break;
    case AttemptOutcome::Completed: ++completed_; break;
    case AttemptOutcome::Fault: ++faults_; fault_ = true; break;
  }
}
}}
