// Use a SECOND Atom+E220 as the mobile sender while fixed_node runs on the first.
// This is a two-node test, not an electrical UART loopback. GNSS stays unknown.
#include <AFPBoard.h>

HardwareSerial RadioSerial(1);
afp::e220::HardwareSerialStream stream(RadioSerial);
afp::e220::Adapter radio(stream, afp::e220::Profile(),
                        afp::board::kTxGapMs, afp::board::kRxTurnaroundMs);
afp::Node* node = nullptr;
afp::survey::SurveyEngine* engine = nullptr;
bool ready = false, started = false;
uint64_t readyAtMs = 0;

class Results : public afp::survey::SurveyListener {
 public:
  void onSample(const afp::survey::Sample& s) override {
    Serial.printf("%llu,%lu,%s,", static_cast<unsigned long long>(s.startedMs),
                  static_cast<unsigned long>(s.seq), afp::survey::resultName(s.result));
    if (s.uplinkRssiValid) Serial.print(s.uplinkRssiDbm);
    Serial.print(',');
    if (s.downlinkRssiValid) Serial.print(s.downlinkRssiDbm);
    Serial.print(',');
    if (s.rttValid) Serial.print(s.rttMs);
    Serial.print(','); Serial.println(s.pingAcked ? 1 : 0);
  }
} results;

void received(const uint8_t* bytes, size_t length, bool valid,
              int16_t rssi, uint64_t at, void*) {
  if (node) node->receive(bytes, length, valid, rssi, at);
}

void setup() {
  Serial.begin(115200);
  afp::e220::Profile profile;
  if (!afp::board::loadProfile(profile)) {
    Serial.println("E220 CONFIG REQUIRED: run E220ReadConfig on this Atom first.");
    return;
  }
  afp::board::printProfile(Serial, profile);
  RadioSerial.setRxBufferSize(512);
  RadioSerial.begin(profile.baud(), SERIAL_8N1,
                    afp::board::kRadioRx, afp::board::kRadioTx);
  radio.setProfile(profile);
  static afp::Node mobile(radio, afp::board::nodeConfig(afp::board::kMobileId));
  static afp::survey::SurveyEngine survey(mobile, afp::board::surveyConfig(), results);
  node = &mobile; engine = &survey;
  readyAtMs = afp::board::nowMs() + 1000;
  ready = true;
  Serial.println("ms,seq,result,uplink_rssi_dbm,downlink_rssi_dbm,rtt_ms,ping_acked");
  Serial.println(afp::board::kCompactSurvey ? "COMPACT ACK (2 packets)" : "LEGACY (4 packets)");
  Serial.println("Automatic two-node test; S stops, R starts another session.");
}

void loop() {
  if (ready) {
    const uint64_t now = afp::board::nowMs();
    if (now >= readyAtMs) {
      if (!started) { engine->start(now, afp::board::randomId()); started = true; }
      if (Serial.available()) {
        const int key = Serial.read();
        if (key == 's' || key == 'S') engine->requestStop();
        if ((key == 'r' || key == 'R') && engine->stopped())
          engine->start(now, afp::board::randomId());
      }
      radio.poll(now, received);
      engine->update(now, afp::survey::GnssFix());
      node->update(now);
    }
  }
  delay(1);
}
