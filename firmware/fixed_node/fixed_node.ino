#include <AFPBoard.h>

HardwareSerial RadioSerial(1);
afp::e220::HardwareSerialStream radioStream(RadioSerial);
afp::e220::Adapter radio(radioStream, afp::e220::Profile(),
                        afp::board::kTxGapMs, afp::board::kRxTurnaroundMs);
afp::Node* node = nullptr;
bool ready = false;
uint64_t readyAtMs = 0;

class Diagnostics : public afp::NodeListener {
 public:
  void onData(const afp::Packet&, const afp::RxMetadata&) override {}
  void onNodeEvent(const afp::NodeEvent& e) override {
    Serial.printf("%llu,%s,%u,%u,%u,%lu\n",
      static_cast<unsigned long long>(e.atMs), afp::nodeEventName(e.type),
      e.kind, e.src, e.dst, static_cast<unsigned long>(e.seq));
  }
} diagnostics;

void received(const uint8_t* bytes, size_t length, bool valid,
              int16_t rssi, uint64_t at, void*) {
  if (node) node->receive(bytes, length, valid, rssi, at);
}

void setup() {
  Serial.begin(115200);
  afp::e220::Profile profile;
  if (!afp::board::loadProfile(profile)) {
    Serial.println("E220 CONFIG REQUIRED: run examples/E220ReadConfig first.");
    return;
  }
  afp::board::printProfile(Serial, profile);
  RadioSerial.setRxBufferSize(512);
  RadioSerial.begin(profile.baud(), SERIAL_8N1,
                    afp::board::kRadioRx, afp::board::kRadioTx);
  radio.setProfile(profile);
  static afp::Node fixed(radio, afp::board::nodeConfig(afp::board::kFixedId));
  static afp::survey::Responder responder(fixed, afp::board::kMobileId, &diagnostics);
  node = &fixed;
  ready = true;
  readyAtMs = afp::board::nowMs() + 1000;
  Serial.println("TFN-01 READY: legacy/compact responder; M0=M1=0; no automatic module configuration.");
  Serial.println("ms,event,kind,source,destination,seq");
}

void loop() {
  if (ready) {
    const uint64_t now = afp::board::nowMs();
    if (now >= readyAtMs) {
      radio.poll(now, received);
      node->update(now);
    }
  }
  delay(1);
}
