#include "BenchPolicy.h"
#include <math.h>

namespace afp { namespace sx1262 {

const char* benchDecisionName(BenchDecision d) {
  switch (d) {
    case BenchDecision::NotRun: return "NOT_RUN";
    case BenchDecision::Warmup: return "WARMUP";
    case BenchDecision::Resting: return "RESTING";
    case BenchDecision::InvalidLength: return "LENGTH";
    case BenchDecision::Airtime: return "AIRTIME";
    case BenchDecision::SenseInvalid: return "SENSE_INVALID";
    case BenchDecision::ChannelBusy: return "CHANNEL_BUSY";
    case BenchDecision::CandidateClear: return "CANDIDATE_CLEAR";
    case BenchDecision::ClockFault: return "CLOCK_FAULT";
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
  const auto d = inspect(bytes, now);
  // For the real board even a candidate-clear result cannot authorize RF.
  if (mode_ != BenchMode::Simulation) return RadioSendResult::Error;
  if (d == BenchDecision::Warmup || d == BenchDecision::Resting ||
      d == BenchDecision::ChannelBusy) return RadioSendResult::Busy;
  if (d != BenchDecision::CandidateClear) return RadioSendResult::Error;
  // Reserve on admission, even if the radio subsequently fails. No refund.
  attempted_ = true;
  notBefore_ = now + kBenchGapMs;
  ++reserved_;
  return RadioSendResult::Accepted;
}
}}
