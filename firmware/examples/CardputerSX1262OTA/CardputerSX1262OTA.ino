// 001C OTA: fixed-profile bench trial. Boots disarmed; A explicitly arms.
#include <M5Cardputer.h>
#include <AFPCore.h>
#include <AFPRadioSX1262.h>
#include <CapLoRa1262.h>
#include <BenchPolicy.h>
#include <BenchExchange.h>
#include <esp_timer.h>
#include <esp_system.h>
#include <new>

using namespace afp;
using namespace afp::sx1262;

CapPhy phy;
BenchPolicy policy(phy, BenchMode::Trial);
Adapter radio(phy, &policy, 250);
BenchExchange* exchange = nullptr;
bool ready = false;
uint64_t lastDraw = 0;
bool dirty = true;
bool keysDown[6] = {};
bool wasArmed = false;
uint64_t nowMs() { return static_cast<uint64_t>(esp_timer_get_time()) / 1000ULL; }

void status() {
  const auto& o = policy.observation();
  Serial.printf("BENCH state=%s TX_LOCKED=%u decision=%s airtime_us=%lu samples=%u sense_us=%lu max_gap_us=%lu",
    radio.state() == State::Receiving ? "RX" : "NOT_READY",
    unsigned(!policy.trialArmed(nowMs())), benchDecisionName(policy.decision()), (unsigned long)policy.airtimeUs(),
    unsigned(o.samples), (unsigned long)o.durationUs, (unsigned long)o.maxGapUs);
  if (o.samples) Serial.printf(" peak_dbm=%.1f", o.peakDbm);
  else Serial.print(" peak_dbm=NA");
  Serial.printf(" tx_submitted=%lu tx_done=%lu tx_denied=%lu rx=%lu error=%d\n",
    (unsigned long)radio.stats().submitted, (unsigned long)radio.stats().txDone,
    (unsigned long)radio.stats().txDenied, (unsigned long)radio.stats().rxFrames, phy.lastError());
  Serial.printf("AUDIT armed=%u reserved=%lu completed=%lu cancelled=%lu faults=%lu reserved_us=%llu in_flight=%u next_ms=%llu\n",
    unsigned(policy.trialArmed(nowMs())), (unsigned long)policy.reservedAttempts(), (unsigned long)policy.completedAttempts(),
    (unsigned long)policy.cancelledAttempts(), (unsigned long)policy.faultedAttempts(),
    (unsigned long long)policy.reservedAirtimeUs(), unsigned(policy.inFlight()),
    (unsigned long long)policy.nextAdmissionMs());
  const auto& w = phy.wideObservation();
  Serial.printf("WIDE bw_khz=250 state=%u samples=%u sense_us=%lu gap_us=%lu",
    unsigned(w.state), unsigned(w.samples), (unsigned long)w.durationUs, (unsigned long)w.maxGapUs);
  if (w.samples) Serial.printf(" peak_dbm=%.1f\n", w.peakDbm);
  else Serial.println(" peak_dbm=NA");
  if (exchange) {
    const auto& s = exchange->stats();
    Serial.printf("AFP local=%u peer=%u seq=%lu status=%s attempts=%lu confirmed=%lu received=%lu unconfirmed=%lu rejected=%lu ack_tx=%lu ack_done=%lu invalid=%lu",
      unsigned(exchange->local()), unsigned(exchange->peer()), (unsigned long)exchange->sequence(),
      exchangeStateName(exchange->state()), (unsigned long)s.attempts, (unsigned long)s.confirmed,
      (unsigned long)s.received, (unsigned long)s.unconfirmed, (unsigned long)s.rejected,
      (unsigned long)s.ackSubmitted, (unsigned long)s.ackDone, (unsigned long)s.invalid);
    if (s.rttValid) Serial.printf(" rtt_ms=%llu", (unsigned long long)s.rttMs);
    else Serial.print(" rtt_ms=NA");
    if (s.metricsValid) Serial.printf(" rssi_dbm=%.1f snr_db=%.2f", s.rssiDbm,s.snrDb);
    else Serial.print(" rssi_dbm=NA snr_db=NA");
    Serial.println();
  }
}
void draw() {
  auto& d = M5Cardputer.Display;
  d.fillScreen(0); d.setCursor(1, 1); d.setTextSize(1);
  d.setTextColor(0xffff);
  d.println(policy.trialArmed(nowMs()) ? "AFP OTA / ARMED" : "AFP OTA / DISARMED");
  d.println(ready && radio.state() == State::Receiving ? "RADIO RX READY" : "RADIO NOT READY");
  if (exchange) {
    const auto& s = exchange->stats();
    d.printf("NODE %u > %u\n", unsigned(exchange->local()), unsigned(exchange->peer()));
    d.println(exchangeStateName(exchange->state()));
    d.printf("TRY:%lu ACK:%lu RX:%lu\n", (unsigned long)s.attempts,
      (unsigned long)s.confirmed,(unsigned long)s.received);
    if (s.rttValid) d.printf("RTT %llu ms\n",(unsigned long long)s.rttMs); else d.println("RTT --");
    if (s.metricsValid) d.printf("RX %.1f dBm %.1f dB\n",s.rssiDbm,s.snrDb); else d.println("RX RSSI/SNR --");
  } else d.println("Select node: 1 or 2");
  const auto& o = policy.observation();
  d.printf("SENSE %s\n",benchDecisionName(policy.decision()));
  if (o.samples) d.printf("Peak %.1f dBm n=%u\n",o.peakDbm,unsigned(o.samples));
  else d.println("Peak --");
  d.println("A:Arm X:Off S:Sense T:TX");
  dirty = false;
}
void handle(char c) {
  if (c == '?') { status(); return; }
  if (c == 'x' || c == 'X') {
    policy.disarmTrial(); phy.disarmTrial(); dirty=true; status(); return;
  }
  if (!ready || radio.state() != State::Receiving) { Serial.println("RADIO NOT READY"); return; }
  if ((c == '1' || c == '2') && !exchange) {
    const uint16_t local = c == '1' ? 101 : 102;
    exchange = new (std::nothrow) BenchExchange(radio,local,local == 101 ? 102 : 101, esp_random());
    if (!exchange) Serial.println("ALLOC ERROR TX LOCKED");
    dirty = true; status(); return;
  }
  if (c == 'a' || c == 'A') {
    if (!exchange) { Serial.println("SELECT NODE FIRST"); return; }
    if (!policy.armTrial(nowMs()) || !phy.armTrial()) {
      policy.disarmTrial(); phy.disarmTrial(); Serial.println("ARM FAILED");
    } else Serial.println("ARMED: 5 minutes, max 20 reservations since boot");
    dirty = true; status(); return;
  }
  if (c == 's' || c == 'S') {
    policy.inspect(kHeaderBytes+4, nowMs());
    dirty = true; status(); return;
  }
  if (c == 't' || c == 'T') {
    if (!exchange) { Serial.println("SELECT NODE FIRST"); return; }
    if (!policy.trialArmed(nowMs())) { Serial.println("NOT ARMED"); return; }
    if (!exchange->request(nowMs())) Serial.println("PROBE NOT QUEUED");
    dirty = true;
  }
}
void onFrame(const uint8_t* b, size_t n, const Reception& rx, uint64_t now, void*) {
  if (exchange && policy.trialArmed(now)) exchange->receive(b,n,rx,now);
  dirty = true; status();
}
void onRadio(Event e, const Packet& p, int error, uint64_t now, void*) {
  if (exchange) exchange->radioEvent(e,p,now);
  Serial.printf("RADIO_EVENT %u error=%d\n",unsigned(e),error);
  dirty = true; status();
}
void setup() {
  auto cfg = M5.config(); M5Cardputer.begin(cfg,true);
  Serial.begin(115200); M5Cardputer.Display.setRotation(0);
  ready = phy.beginOtaTrial() && radio.begin() && policy.begin(nowMs());
  Serial.printf("AFP 001C OTA fixed 922.8 MHz BW125 SF7 CR4/5 nominal %d dBm; boots disarmed; 1/2 select A arm X off S sense T probe ? status\n",int(kTrialPowerDbm));
  draw(); status();
}
void loop() {
  M5Cardputer.update();
  // Rising edge per command; a held key cannot generate repeated probe attempts.
  bool current[6] = {};
  if (M5Cardputer.Keyboard.isPressed()) {
    const auto& keys = M5Cardputer.Keyboard.keysState();
    for (char c: keys.word) {
      if (c == '1') current[0] = true;
      if (c == '2') current[1] = true;
      if (c == 's' || c == 'S') current[2] = true;
      if (c == 't' || c == 'T') current[3] = true;
      if (c == 'a' || c == 'A') current[4] = true;
      if (c == 'x' || c == 'X') current[5] = true;
    }
  }
  const char commands[] = {'1','2','S','T','A','X'};
  for (size_t i=0;i<6;++i) {
    if (current[i] && !keysDown[i]) handle(commands[i]);
    keysDown[i] = current[i];
  }
  if (Serial.available()) handle(static_cast<char>(Serial.read()));
  const uint64_t now = nowMs();
  if (ready) radio.poll(now,onFrame,onRadio);
  if (exchange) {
    const auto before = exchange->state();
    const uint32_t denied = radio.stats().txDenied;
    exchange->update(nowMs());
    if (exchange->state()!=before || radio.stats().txDenied!=denied) {
      dirty=true; status();
    }
  }
  const bool armed = policy.trialArmed(nowMs());
  if (armed != wasArmed) { wasArmed=armed; dirty=true; if (!armed) phy.disarmTrial(); }
  if (dirty && now-lastDraw>=100) { lastDraw=now; draw(); }
  delay(2);
}
