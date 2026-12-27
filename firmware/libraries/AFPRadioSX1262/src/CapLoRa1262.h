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
#include "BenchPolicy.h"
#include <esp_timer.h>

namespace afp { namespace sx1262 {
// RadioLib 7.6.0's normal launchMode uses no chip TX timeout. Candidate
// bounded path uses the protected SX126x command, with the DIO2 RF switch
// configured by begin(). A fresh sensing deadline is checked before SetTx.
class TimedSX1262 : public SX1262 {
 public:
  explicit TimedSX1262(Module* module) : SX1262(module) {}
  int16_t startBounded(const uint8_t* bytes, size_t length, int64_t deadlineUs) {
    int16_t rc = standby();
    if (rc != RADIOLIB_ERR_NONE) return rc;
    RadioModeConfig_t config = {};
    config.transmit.data = bytes;
    config.transmit.len = length;
    config.transmit.addr = 0;
    rc = stageMode(RADIOLIB_RADIO_MODE_TX, &config);
    if (rc != RADIOLIB_ERR_NONE) return rc;
    const uint16_t flags = RADIOLIB_SX126X_IRQ_TX_DONE | RADIOLIB_SX126X_IRQ_TIMEOUT;
    rc = setDioIrqParams(flags, flags);
    if (rc != RADIOLIB_ERR_NONE) return rc;
    getMod()->setRfSwitchState(Module::MODE_TX);
    if (esp_timer_get_time() >= deadlineUs || digitalRead(getMod()->getGpio()) != LOW)
      return -30009; // stale sensing or BUSY before issuing SetTx

    // SX126x RTC ticks are 15.625 us: 12800 ticks = 200 ms.
    return setTx(12800);
  }
};
// Official Cap U214 pin map. SD shares SPI; deliberately not mounted in this test.
class CapPhy : public Phy, public BenchProbe {
 public:
  static constexpr int kNss = 5, kIrq = 4, kReset = 3, kBusy = 6;
  static constexpr int kSck = 40, kMosi = 14, kMiso = 39, kSdCs = 12;
  CapPhy() : module_(kNss, kIrq, kReset, kBusy, SPI), radio_(&module_),
             expander_(0x43, 400000, &m5::In_I2C) {}
  // Receive-only diagnostic profile, NOT a certified TX configuration.
  bool beginDiagnostic() { return beginProfile(false); }
  bool beginOtaTrial() { return beginProfile(true); }
  bool armTrial(bool continuous=false) {
    if (!initialized_ || !ota_) return false;
    armedUntilUs_ = continuous ? INT64_MAX : esp_timer_get_time() + int64_t(kTrialDurationMs)*1000;
    clearUntilUs_ = 0;
    return true;
  }
  void disarmTrial() { armedUntilUs_ = 0; clearUntilUs_ = 0; }
  const SenseObservation& wideObservation() const { return wide_; }
 private:
  bool beginProfile(bool ota) {
    if (initialized_) return false;
    ota_ = ota;
    disarmTrial();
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
    if (!ok(radio_.begin(kTrialTxMHz, kTrialTxBandwidth, 7, 5, 0x12, ota ? kTrialPowerDbm : -9, 8, 3.0f, true)) ||
        !ok(radio_.setCRC(2))) {
      stop(); return false;
    }
    initialized_ = true;
    return true;
  }
 public:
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
  uint32_t estimatedAirtimeUs(size_t bytes) override {
    if (!initialized_ || bytes < kHeaderBytes || bytes > kBenchFrameBytes) return 0;
    const auto us = radio_.getTimeOnAir(bytes);
    return us > 0 && us <= kBenchAirtimeUs ? static_cast<uint32_t>(us) : 0;
  }
  // Diagnostic keeps the original LoRa RX bandwidth. OTA uses a 250 kHz
  // observation over the nominal 200 kHz channel, then restores 125 kHz and
  // repeats immediately. A busy or invalid observation never permits TX.
  SenseObservation sense() override {
    clearUntilUs_ = 0;
    wide_ = SenseObservation();
    if (!ota_) return sampleRssi();
    if (!initialized_) return wide_;
    if (receivePending()) { wide_.state = SenseState::Busy; return wide_; }
    if (!switchBandwidth(kTrialSenseBandwidth)) { stop(); return wide_; }
    wide_ = sampleRssi();
    const int64_t wideEnd = esp_timer_get_time();
    // Always restore RX profile, including after busy/invalid wide sensing.
    if (!switchBandwidth(kTrialTxBandwidth)) {
      wide_.state = SenseState::Invalid; stop(); return wide_;
    }
    if (wide_.state != SenseState::Clear) return wide_;
    auto narrow = sampleRssi();
    if (narrow.state != SenseState::Clear) return narrow;
    if (wide_.peakDbm > narrow.peakDbm) narrow.peakDbm = wide_.peakDbm;
    const int64_t narrowEnd = esp_timer_get_time();
    // Enforce a short upper bound from both measurements to SetTx. These
    // margins are engineering choices, not certified RF timing measurements.
    const int64_t wideDeadline = wideEnd + 30000;
    const int64_t narrowDeadline = narrowEnd + 5000;
    clearUntilUs_ = wideDeadline < narrowDeadline ? wideDeadline : narrowDeadline;
    if (clearUntilUs_ > armedUntilUs_) clearUntilUs_ = armedUntilUs_;
    return narrow;
  }
 private:
  bool switchBandwidth(float bandwidth) {
    if (!ok(radio_.standby()) || !ok(radio_.setBandwidth(bandwidth)) ||
        !ok(radio_.startReceive())) return false;
    // Allow receiver / RSSI settling, then sample for the full dwell.
    delayMicroseconds(2000);
    return true;
  }
  SenseObservation sampleRssi() {
    SenseObservation o;
    if (!initialized_) return o;
    const int64_t start = esp_timer_get_time();
    int64_t prior = start;
    o.peakDbm = -128.0f;
    while (true) {
      if (receivePending()) { o.state = SenseState::Busy; return o; }
      uint8_t raw = 0;
      if (!ok(module_.SPIreadStream(RADIOLIB_SX126X_CMD_GET_RSSI_INST, &raw, 1)) ||
          raw == 0 || raw == 255) return o;
      const float value = -0.5f * raw;
      const int64_t now = esp_timer_get_time();
      if (now < prior || now - prior > kBenchMaxSampleGapUs ||
          now - start > 30000 || !isfinite(value) ||
          value >= 0 || value < -127.5f) return o;
      const uint32_t gap = static_cast<uint32_t>(now - prior);
      if (gap > o.maxGapUs) o.maxGapUs = gap;
      prior = now;
      ++o.samples;
      o.durationUs = static_cast<uint32_t>(now - start);
      if (value > o.peakDbm) o.peakDbm = value;
      if (value >= kBenchSenseDbm || receivePending()) {
        o.state = SenseState::Busy; return o;
      }
      if (o.durationUs >= kBenchSenseUs) {
        o.state = SenseState::Clear; return o;
      }
      delayMicroseconds(500);
    }
  }
 public:
  // The diagnostic constructor still cannot transmit. The trial path requires
  // explicit arming and a fresh, one-use wide+narrow sensing result.
  bool startTransmit(const uint8_t* bytes, size_t length) override {
    const int64_t deadline = clearUntilUs_;
    clearUntilUs_ = 0;
    const int64_t now = esp_timer_get_time();
    if (!initialized_ || !ota_ || now >= armedUntilUs_ || now >= deadline) {
      error_ = -30004; return false;
    }
    if (!estimatedAirtimeUs(length)) { error_ = -30007; return false; }
    return ok(radio_.startBounded(bytes, length, deadline));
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
    disarmTrial();
  }
  int lastError() const override { return error_; }
  bool healthy() const override { return initialized_; }
 private:
  bool ota_ = false;
  int64_t armedUntilUs_ = 0, clearUntilUs_ = 0;
  SenseObservation wide_;
  Module module_;
  TimedSX1262 radio_;
  m5::PI4IOE5V6408_Class expander_;
  bool initialized_ = false;
  int error_ = 0;
  bool ok(int code) { error_ = code; return code == RADIOLIB_ERR_NONE; }
};
}}  // namespace afp::sx1262
#endif
