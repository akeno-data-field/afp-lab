#include <BenchPolicy.h>
#include <cassert>
#include <iostream>
using namespace afp;
using namespace afp::sx1262;
#ifndef ARDUINO
#error This test must compile the embedded policy branch
#endif
struct ClearProbe : BenchProbe {
  uint32_t estimatedAirtimeUs(size_t) override { return 51456; }
  SenseObservation sense() override {
    SenseObservation o;
    o.state=SenseState::Clear; o.peakDbm=-96; o.durationUs=10200;
    o.samples=19; o.maxGapUs=570;
    return o;
  }
};
int main() {
  ClearProbe probe;
  // Even explicitly requesting the simulation mode on an Arduino build
  // cannot authorize a single packet.
  BenchPolicy policy(probe,BenchMode::Simulation);
  assert(policy.begin(0));
  assert(policy.authorize(17,6000)==RadioSendResult::Error);
  assert(policy.decision()==BenchDecision::CandidateClear);
  assert(!policy.inFlight() && policy.reservedAirtimeUs()==0);
  std::cout<<"PASS Arduino policy forced locked even if simulation requested\n";
  BenchPolicy trial(probe,BenchMode::Trial);
  assert(trial.begin(0) && trial.authorize(17,6000)==RadioSendResult::Error);
  assert(trial.armTrial(6000));
  assert(trial.authorize(17,6000)==RadioSendResult::Accepted);
  trial.attemptEnded(AttemptOutcome::Completed,6200);
  trial.disarmTrial();
  assert(trial.authorize(17,12200)==RadioSendResult::Error);
  std::cout<<"PASS Arduino trial needs explicit arm, disarm denies subsequent TX\n";
  BenchPolicy field(probe,BenchMode::FieldTrial);
  assert(field.begin(0)&&!field.trialArmed(0)&&field.armTrial(0));
  assert(field.trialArmed(360000));
  assert(field.authorize(17,360000)==RadioSendResult::Accepted);
  field.attemptEnded(AttemptOutcome::Completed,360200);
  field.disarmTrial();assert(field.authorize(17,366200)==RadioSendResult::Error);
  std::cout<<"PASS Arduino field trial remains explicitly armed, manual stop denies TX\n";
}
