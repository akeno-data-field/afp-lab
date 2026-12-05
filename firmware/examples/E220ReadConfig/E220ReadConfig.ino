// Read-only setup for either ATOM Lite or Cardputer-Adv. It never changes E220
// registers. Manually put the unit in CONFIG mode (M0=M1=1) before pressing R.
#include <AFPBoard.h>

HardwareSerial RadioSerial(1);
afp::e220::HardwareSerialStream stream(RadioSerial);
afp::e220::ConfigReader reader(stream);
bool reported = true;
bool prompted = false;

void setup() {
  Serial.begin(115200);
  RadioSerial.setRxBufferSize(256);
  RadioSerial.begin(9600, SERIAL_8N1, afp::board::kRadioRx, afp::board::kRadioTx);
}

void loop() {
  const uint64_t now = afp::board::nowMs();
  if (!prompted && now >= 1500) {
    prompted = true;
    Serial.println("E220 read-only setup. Select CONFIG M0=M1=1, then press R. (? = help)");
  }
  if (Serial.available()) {
    const int key = Serial.read();
    if ((key == 'r' || key == 'R') && reader.status() != afp::e220::ReadStatus::Waiting) {
      Serial.println("Reading C1 00 08. CONFIG mode M0=M1=1 must already be selected.");
      reported = !reader.start(now, true);
      if (reported) {
        Serial.print("Read could not start: ");
        Serial.println(afp::e220::readStatusName(reader.status()));
        Serial.println("Check power, wiring and CONFIG mode; reset before retrying stale/invalid replies.");
      }
    } else if (key == '?' || key == 'h' || key == 'H') {
      Serial.println("1. Set E220 CONFIG mode M0=M1=1 (see unit markings).\n"
                     "2. Press R: read registers and save their copy to this ESP32.\n"
                     "3. Set NORMAL M0=M1=0. Upload the matching node sketch.\n"
                     "4. Do not select erase-all-flash, which removes this saved copy.\n"
                     "No radio register writes are performed.");
    }
  }
  reader.poll(now);
  if (!reported && reader.status() != afp::e220::ReadStatus::Waiting) {
    reported = true;
    afp::e220::Profile p;
    if (!reader.getProfile(p)) {
      Serial.print("Read failed: "); Serial.println(afp::e220::readStatusName(reader.status()));
    } else if (!afp::board::saveProfile(p)) {
      Serial.println("Profile storage failed.");
    } else {
      afp::board::printProfile(Serial, p);
      Serial.println("SAVED. Return M0=M1=0 before running a survey sketch.");
      if (!p.packetRssiEnabled()) {
        Serial.println("RSSI is OFF. Communication works, RSSI fields stay blank.\n"
                       "Use your established configuration procedure to enable it, then reread.");
      }
    }
  }
  delay(1);
}
