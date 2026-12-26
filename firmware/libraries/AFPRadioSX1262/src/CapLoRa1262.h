#pragma once
#ifdef ARDUINO
#include <Arduino.h>
#include <SPI.h>
#include <RadioLib.h>
#include <M5Unified.h>
#include <utility/PI4IOE5V6408_Class.hpp>
#include <math.h>
#include <string.h>
#include "AFPRadioSX1262.h"

namespace afp { namespace sx1262 {
// Official Cap U214 pin map. SD shares SPI; deliberately not mounted in this test.
class CapPhy : public Phy {
 public:
  static constexpr int kNss = 5, kIrq = 4, kReset = 3, kBusy = 6;
  static constexpr int kSck = 40, kMosi = 14, kMiso = 39, kSdCs = 12;
  CapPhy() : module_(kNss, kIrq, kReset, kBusy, SPI), radio_(&module_),
             expander_(0x43, 400000, &m5::In_I2C) {}
  // Receive-only diagnostic profile, NOT a certified TX configuration.
  bool beginDiagnostic() {
    pinMode(kSdCs, OUTPUT); digitalWrite(kSdCs, HIGH);
    pinMode(kNss, OUTPUT); digitalWrite(kNss, HIGH);
    pinMode(kReset, OUTPUT); digitalWrite(kReset, LOW);
    SPI.begin(kSck, kMiso, kMosi, kNss);
    if (!m5::In_I2C.begin(I2C_NUM_0, 8, 9) || !expander_.begin() ||
        !expander_.setDirection(0, true) ||
        !expander_.digitalWrite(0, true) ||
        !expander_.setHighImpedance(0, false)) {
      error_ = -30001; stop(); return false;
    }
    digitalWrite(kReset, HIGH);
    // 3.0 V TCXO and LDO following M5Stack's Cap Arduino example.
    if (!ok(radio_.begin(922.8f, 125.0f, 7, 5, 0x12, -9, 8, 3.0f, true)) ||
        !ok(radio_.setCRC(2))) {
      stop(); return false;
    }
    initialized_ = true;
    return true;
  }
  bool startReceive() override {
    return initialized_ && ok(radio_.startReceive());
  }
  bool receivePending() override {
    return initialized_ && digitalRead(kIrq) == HIGH;
  }
  PollResult read(uint8_t* out, size_t capacity, Reception& rx) override {
    if (!receivePending()) return PollResult::None;
    const uint32_t irq = radio_.getIrqFlags();
    if (!(irq & RADIOLIB_SX126X_IRQ_RX_DONE) ||
        (irq & (RADIOLIB_SX126X_IRQ_CRC_ERR | RADIOLIB_SX126X_IRQ_HEADER_ERR))) {
      error_ = -30002; return PollResult::Discarded;
    }
    const size_t n = radio_.getPacketLength();
    if (!n || n > capacity || n > kMaxFrameBytes) {
      error_ = -30003; return PollResult::Discarded;
    }
    if (!ok(radio_.readData(out, n)))
      return error_ == RADIOLIB_ERR_CRC_MISMATCH ? PollResult::Discarded : PollResult::Error;
    rx.length = n;
    rx.rssiDbm = radio_.getRSSI();
    rx.snrDb = radio_.getSNR();
    rx.metricsValid = isfinite(rx.rssiDbm) && isfinite(rx.snrDb) && rx.rssiDbm < 0;
    return PollResult::Ready;
  }
  // TX lifecycle is implemented but locked independently of Adapter's null
  // policy. Do not enable before the approved profile and timing/carrier-sense
  // implementation are reviewed and independently tested.
  bool startTransmit(const uint8_t* bytes, size_t length) override {
    if (!initialized_ || !kPhysicalTxEnabled) {
      error_ = -30004; return false;
    }
    return ok(radio_.startTransmit(bytes, length));
  }
  PollResult txResult() override {
    if (!initialized_) return PollResult::Error;
    if (!digitalRead(kIrq)) return PollResult::None;
    const uint32_t irq = radio_.getIrqFlags();
    if (irq & RADIOLIB_SX126X_IRQ_TIMEOUT) {
      error_ = -30005; return PollResult::Error;
    }
    if (irq & RADIOLIB_SX126X_IRQ_TX_DONE) return PollResult::Ready;
    error_ = -30006; return PollResult::Error;
  }
  bool finishTransmit() override { return initialized_ && ok(radio_.finishTransmit()); }
  void stop() override {
    // Hold hardware in reset even if SPI commands fail. No automatic recovery.
    pinMode(kReset, OUTPUT); digitalWrite(kReset, LOW);
    initialized_ = false;
  }
  int lastError() const override { return error_; }
 private:
  static constexpr bool kPhysicalTxEnabled = false;
  Module module_;
  SX1262 radio_;
  m5::PI4IOE5V6408_Class expander_;
  bool initialized_ = false;
  int error_ = 0;
  bool ok(int code) { error_ = code; return code == RADIOLIB_ERR_NONE; }
};
}}  // namespace afp::sx1262
#endif
