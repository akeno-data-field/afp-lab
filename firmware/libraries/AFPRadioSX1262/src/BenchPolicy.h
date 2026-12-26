#pragma once
#include "AFPRadioSX1262.h"

namespace afp { namespace sx1262 {

// Candidate laboratory guard for a fixed channel, not regulatory approval.
// 32 bytes is a bench cap; it is NOT the AFP format limit.
constexpr size_t kBenchFrameBytes = 32;
constexpr uint32_t kBenchAirtimeUs = 200000;
constexpr uint64_t kBenchGapMs = 6000;
constexpr uint32_t kBenchSenseUs = 10000;
constexpr uint32_t kBenchMaxSampleGapUs = 2000;
constexpr float kBenchSenseDbm = -85.0f; // conservative diagnostic threshold, NOT calibrated

enum class SenseState : uint8_t { Clear, Busy, Invalid };
struct SenseObservation {
  SenseState state = SenseState::Invalid;
  float peakDbm = 0;
  uint32_t durationUs = 0;
  uint16_t samples = 0;
  uint32_t maxGapUs = 0;
};
class BenchProbe {
 public:
  virtual ~BenchProbe() {}
  // Must return zero on unknown/invalid estimate.
  virtual uint32_t estimatedAirtimeUs(size_t bytes) = 0;
  virtual SenseObservation sense() = 0;
};
enum class BenchDecision : uint8_t {
  NotRun, Warmup, Resting, InFlight, InvalidLength, Airtime, SenseInvalid, ChannelBusy,
  CandidateClear, ClockFault
};
const char* benchDecisionName(BenchDecision decision);

// Mode::Simulation is for a fake PHY, never for RF use. No RF-permit mode exists.
enum class BenchMode : uint8_t { Locked, Simulation };
class BenchPolicy : public TxPolicy {
 public:
  explicit BenchPolicy(BenchProbe& probe, BenchMode mode = BenchMode::Locked)
      : probe_(probe), mode_(
#ifdef ARDUINO
          BenchMode::Locked
#else
          mode
#endif
        ) { (void)mode; }
  bool begin(uint64_t nowMs);
  BenchDecision inspect(size_t frameBytes, uint64_t nowMs);
  RadioSendResult authorize(size_t frameBytes, uint64_t nowMs) override;
  void attemptEnded(AttemptOutcome, uint64_t nowMs) override;
  bool inFlight() const { return inFlight_; }
  uint32_t completedAttempts() const { return completed_; }
  uint32_t cancelledAttempts() const { return cancelled_; }
  uint32_t faultedAttempts() const { return faults_; }
  uint64_t reservedAirtimeUs() const { return uint64_t(reserved_) * kBenchAirtimeUs; }
  uint64_t nextAdmissionMs() const { return notBefore_; }
  BenchDecision decision() const { return decision_; }
  const SenseObservation& observation() const { return observation_; }
  uint32_t airtimeUs() const { return airtimeUs_; }
  uint32_t reservedAttempts() const { return reserved_; }
 private:
  BenchProbe& probe_;
  const BenchMode mode_;
  bool started_ = false, fault_ = false, attempted_ = false, inFlight_ = false;
  uint64_t lastNow_ = 0, notBefore_ = 0;
  uint32_t reserved_ = 0, airtimeUs_ = 0;
  uint32_t completed_ = 0, cancelled_ = 0, faults_ = 0;
  BenchDecision decision_ = BenchDecision::NotRun;
  SenseObservation observation_;
};
}}  // namespace afp::sx1262
