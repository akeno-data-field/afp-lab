// 001C preflight: on-device receive-only bench candidate. No command enables RF TX.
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
BenchPolicy policy(phy); // Locked mode, even when sense reports candidate-clear.
Adapter radio(phy, &policy, 250);
BenchExchange* exchange = nullptr;
bool ready = false;
uint64_t lastDraw = 0;
bool dirty = true;
bool keysDown[4] = {};
uint64_t nowMs() { return static_cast<uint64_t>(esp_timer_get_time()) / 1000ULL; }

void status() {
  const auto& o = policy.observation();
  Serial.printf("BENCH state=%s TX_LOCKED=1 decision=%s airtime_us=%lu samples=%u sense_us=%lu max_gap_us=%lu",
    radio.state() == State::Receiving ? "RX" : "NOT_READY",
    benchDecisionName(policy.decision()), (unsigned long)policy.airtimeUs(),
    unsigned(o.samples), (unsigned long)o.durationUs, (unsigned long)o.maxGapUs);
  if (o.samples) Serial.printf(" peak_dbm=%.1f", o.peakDbm);
  else Serial.print(" peak_dbm=NA");
  Serial.printf(" tx_submitted=%lu tx_done=%lu tx_denied=%lu rx=%lu error=%d\n",
    (unsigned long)radio.stats().submitted, (unsigned long)radio.stats().txDone,
    (unsigned long)radio.stats().txDenied, (unsigned long)radio.stats().rxFrames, phy.lastError());
  Serial.printf("AUDIT gate=PROFILE_UNVERIFIED reserved=%lu completed=%lu cancelled=%lu faults=%lu reserved_us=%llu in_flight=%u next_ms=%llu\n",
    (unsigned long)policy.reservedAttempts(), (unsigned long)policy.completedAttempts(),
    (unsigned long)policy.cancelledAttempts(), (unsigned long)policy.faultedAttempts(),
    (unsigned long long)policy.reservedAirtimeUs(), unsigned(policy.inFlight()),
    (unsigned long long)policy.nextAdmissionMs());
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
  d.println("AFP 001C / TX LOCKED");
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
  d.println("S:Sense T:Probe ?:Status");
  dirty = false;
}
void handle(char c) {
  if (c == '?') { status(); return; }
  if (!ready || radio.state() != State::Receiving) { Serial.println("RADIO NOT READY"); return; }
  if ((c == '1' || c == '2') && !exchange) {
    const uint16_t local = c == '1' ? 101 : 102;
    exchange = new (std::nothrow) BenchExchange(radio,local,local == 101 ? 102 : 101, esp_random());
    if (!exchange) Serial.println("ALLOC ERROR TX LOCKED");
    dirty = true; status(); return;
  }
  if (c == 's' || c == 'S') {
    policy.inspect(kHeaderBytes+4, nowMs());
    dirty = true; status(); return;
  }
  if (c == 't' || c == 'T') {
    if (!exchange) { Serial.println("SELECT NODE FIRST"); return; }
    if (!exchange->request(nowMs())) Serial.println("PROBE NOT QUEUED");
    dirty = true;
  }
}
void onFrame(const uint8_t* b, size_t n, const Reception& rx, uint64_t now, void*) {
  if (exchange) exchange->receive(b,n,rx,now);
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
  ready = phy.beginDiagnostic() && radio.begin() && policy.begin(nowMs());
  Serial.println("AFP 001C preflight RX-only; no RF transmit; 1/2 select, S sense, T probe, ? status");
  draw(); status();
}
void loop() {
  M5Cardputer.update();
  // Rising edge per command; a held key cannot generate repeated probe attempts.
  bool current[4] = {};
  if (M5Cardputer.Keyboard.isPressed()) {
    const auto& keys = M5Cardputer.Keyboard.keysState();
    for (char c: keys.word) {
      if (c == '1') current[0] = true;
      if (c == '2') current[1] = true;
      if (c == 's' || c == 'S') current[2] = true;
      if (c == 't' || c == 'T') current[3] = true;
    }
  }
  const char commands[] = {'1','2','S','T'};
  for (size_t i=0;i<4;++i) {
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
  if (dirty && now-lastDraw>=100) { lastDraw=now; draw(); }
  delay(2);
}
