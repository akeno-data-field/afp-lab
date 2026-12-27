// Implementation 001: SPI / Cap receiver diagnostic. No intentional RF TX.
#include <M5Cardputer.h>
#include <AFPCore.h>
#include <AFPRadioSX1262.h>
#include <CapLoRa1262.h>
#include <esp_timer.h>

using namespace afp;
using namespace afp::sx1262;

CapPhy phy;
Adapter radio(phy);  // No TxPolicy, physical driver also denies TX.
bool ready = false;

uint64_t nowMs() { return static_cast<uint64_t>(esp_timer_get_time()) / 1000ULL; }

void status() {
  Serial.printf("STATUS state=%s tx_policy=NONE tx_submitted=%lu tx_done=%lu tx_denied=%lu rx=%lu discarded=%lu error=%d\n",
                radio.state() == State::Receiving ? "RX" : "NOT_READY",
                (unsigned long)radio.stats().submitted, (unsigned long)radio.stats().txDone,
                (unsigned long)radio.stats().txDenied, (unsigned long)radio.stats().rxFrames,
                (unsigned long)radio.stats().rxDiscarded, phy.lastError());
}
void rxFrame(const uint8_t* bytes, size_t length, const Reception& rx,
             uint64_t at, void*) {
  Packet p;
  if (!Codec::decode(bytes, length, p)) return;
  Serial.printf("RX ms=%llu kind=%u src=%u dst=%u seq=%lu bytes=%u",
                (unsigned long long)at, unsigned(p.kind), unsigned(p.src),
                unsigned(p.dst), (unsigned long)p.seq, unsigned(length));
  if (rx.metricsValid) Serial.printf(" rssi=%.1f snr=%.2f", rx.rssiDbm, rx.snrDb);
  else Serial.print(" rssi=NA snr=NA");
  Serial.println(); // Never print text payload or positions.
}
void event(Event e, const Packet&, int error, uint64_t at, void*) {
  Serial.printf("RADIO_EVENT ms=%llu event=%u error=%d\n",
                (unsigned long long)at, unsigned(e), error);
  if (radio.state() == State::Fault) {
    M5Cardputer.Display.fillScreen(0);
    M5Cardputer.Display.setCursor(0, 0);
    M5Cardputer.Display.println("RADIO FAULT / TX LOCKED");
  }
}
void setup() {
  auto cfg = M5.config();
  M5Cardputer.begin(cfg, true);
  Serial.begin(115200);
  M5Cardputer.Display.setRotation(0);
  M5Cardputer.Display.fillScreen(0);
  M5Cardputer.Display.setTextSize(1);
  M5Cardputer.Display.setCursor(0, 0);
  M5Cardputer.Display.println("AFP SX1262 001");
  M5Cardputer.Display.println("TX LOCKED");
  ready = phy.beginDiagnostic() && radio.begin();
  M5Cardputer.Display.println(ready ? "SPI/RX READY" : "INIT FAILED");
  Serial.println("AFP SX1262 001: RX diagnostic; TX LOCKED");
  Serial.println("Commands: ? status; T verify TX rejection (no RF)");
  status();
}
void loop() {
  M5Cardputer.update();
  const uint64_t now = nowMs();
  if (ready) radio.poll(now, rxFrame, event);
  if (Serial.available()) {
    const int c = Serial.read();
    if (c == '?') status();
    if (c == 'T') {
      Packet p; p.src = 101; p.dst = 102; p.seq = 1;
      uint8_t bytes[kMaxFrameBytes]; size_t n = 0;
      Codec::encode(p, bytes, sizeof(bytes), n);
      const auto r = radio.trySend(bytes, n, kBroadcast, now);
      Serial.println(r == RadioSendResult::Error ? "TX BLOCKED" : "UNEXPECTED TX RESULT");
      status();
    }
  }
  delay(2);
}
