#include <AFPBoard.h>
#include <esp32-hal-rgb-led.h>
#include <esp_system.h>

HardwareSerial RadioSerial(1);
afp::e220::HardwareSerialStream radioStream(RadioSerial);
afp::e220::Adapter radio(radioStream, afp::e220::Profile(),
                        afp::board::kTxGapMs, afp::board::kRxTurnaroundMs);
afp::Node* node = nullptr;
bool ready = false;
uint64_t readyAtMs = 0;
// Diagnostic load pulse only. Neither the TailBat IP5303 nor an external
// power bank exposes an always-on control to the ATOM. Default OFF.
static const int kLedPin = 27;
static const uint32_t kKeepPeriodMs = 10000, kKeepOnMs = 2000;
bool keepAlive = false, ledOn = false;
uint32_t bootId = 0;
uint64_t keepStartMs = 0, nextHeartbeatMs = 0;
afp::survey::Responder* statusResponder = nullptr;

void reportPower() {
  Serial.printf("POWER boot_id=%lu uptime_s=%llu keepalive=%s battery_mv=unknown\n",
      static_cast<unsigned long>(bootId),
      static_cast<unsigned long long>(afp::board::nowMs()/1000ULL),
      keepAlive ? "on" : "off");
}
void setKeepAlive(bool enabled, uint64_t now) {
  if (enabled != keepAlive) {
    Preferences prefs;
    if (!prefs.begin("afp-power", false)) { Serial.println("POWER NVS open failed"); return; }
    const bool saved = prefs.putBool("keepalive", enabled) == 1;
    prefs.end();
    if (!saved) { Serial.println("POWER NVS write failed"); return; }
    keepAlive = enabled; keepStartMs = now;
  }
  if (statusResponder) statusResponder->setStatus(bootId, keepAlive);
  reportPower();
}
void powerUpdate(uint64_t now) {
  for (unsigned count=0; count<32 && Serial.available(); ++count) {
    int key = Serial.read();
    if (key == 'K') setKeepAlive(true, now);
    else if (key == 'O') setKeepAlive(false, now);
    else if (key == '?') { Serial.println("K: enable LED load pulses; O: disable; ?: status"); reportPower(); }
  }
  const bool on = keepAlive && (now-keepStartMs)%kKeepPeriodMs < kKeepOnMs;
  if (on != ledOn) {
    rgbLedWrite(kLedPin, on?255:0, on?255:0, on?255:0);
    ledOn = on;
  }
  if (now >= nextHeartbeatMs) { reportPower(); nextHeartbeatMs = now + 30000; }
}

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
  bootId = afp::board::randomId();
  rgbLedWrite(kLedPin, 0, 0, 0);
  Preferences power;
  if (power.begin("afp-power", true)) { keepAlive = power.getBool("keepalive", false); power.end(); }
  keepStartMs = afp::board::nowMs();
  Serial.printf("BOOT reset_reason=%d\n", static_cast<int>(esp_reset_reason()));
  Serial.println("K: enable LED load pulses; O: disable; ?: status");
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
  statusResponder = &responder;
  responder.setStatus(bootId, keepAlive);
  ready = true;
  readyAtMs = afp::board::nowMs() + 1000;
  Serial.println("TFN-01 READY: legacy/compact/status responder; M0=M1=0; no automatic module configuration.");
  Serial.println("ms,event,kind,source,destination,seq");
}

void loop() {
  const uint64_t now = afp::board::nowMs();
  powerUpdate(now);
  if (ready) {
    if (now >= readyAtMs) {
      radio.poll(now, received);
      node->update(now);
    }
  }
  delay(1);
}
