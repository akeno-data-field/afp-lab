#pragma once
#include <AFPCore.h>
#include <Arduino.h>
#include <WiFi.h>
#include <Preferences.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include <esp_timer.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include "SurveyRadioMode.h"

namespace afp { namespace multi {
// One ESP-NOW instance per board. Two independent AFP logical radio ports.
class EspNow {
 public:
  static constexpr uint8_t kChannel=1;
  bool begin();
  bool ready() const { return ready_ && !fault_; }
  bool fault() const { return fault_; }
  bool txBusy() const { return busy_; }
  bool capKnown() const { return capKnown_; }
  int8_t capQdbm() const { return cap_; }
  bool peerConfigured() const { return peerKnown_; }
  uint32_t dropped() const { return __atomic_load_n(&dropped_,__ATOMIC_RELAXED); }
  void report(Print& out) const;
  bool savePeer(const char* s);
  // status: -1 unknown, 0 MAC failure, 1 MAC ACK. Matched by mode and AFP seq.
  int macStatus(Mode m,uint32_t seq) const;
  RadioSendResult send(Mode mode,const uint8_t* data,size_t n,uint64_t now);
  void poll(uint64_t now,Node* normal,Node* lr);
 private:
  struct Rx { uint8_t data[kMaxFrameBytes]; size_t n; Mode mode; bool valid; int16_t rssi; uint64_t at; };
  static EspNow* instance_;
  static void receiveCb(const esp_now_recv_info_t*,const uint8_t*,int);
  static void sendCb(const esp_now_send_info_t*,esp_now_send_status_t);
  bool rate(Mode m);
  bool validPeer(const uint8_t* m) const;
  uint8_t own_[6]={},peer_[6]={};
  bool wifi_=false,peerKnown_=false,ready_=false,fault_=false,busy_=false,capKnown_=false;
  int8_t cap_=0;
  uint64_t submittedAt_=0;
  Mode sentMode_=Mode::Normal,lastMode_=Mode::Normal;
  uint32_t sentSeq_=0,lastSeq_=0;
  int lastStatus_=-1;
  uint32_t dropped_=0;
  QueueHandle_t rx_=nullptr,tx_=nullptr;
};
class Port : public Radio {
 public:
  Port(EspNow& owner,Mode m):owner_(owner),mode_(m){}
  size_t maxFrameBytes() const override { return kMaxFrameBytes; }
  RadioSendResult trySend(const uint8_t* p,size_t n,uint16_t,uint64_t now) override { return owner_.send(mode_,p,n,now); }
 private: EspNow& owner_; Mode mode_;
};
// Independent NVS namespace; do not change old E220 or ATOM survey settings.
uint32_t loadGnssBaud();
bool saveGnssBaud(uint32_t baud); // 0 = automatic
bool loadLoraEnabled();
bool saveLoraEnabled(bool enabled);
// Collect complete bounded serial command lines. Ignore overflow through newline.
class CommandLine {
 public:
  template<class Handler> void poll(Handler handler) { for(unsigned i=0;i<64&&Serial.available();++i){int c=Serial.read();if(c=='\r'||c=='\n'){if(n_&&!overflow_){line_[n_]=0;handler(line_);}n_=0;overflow_=false;}else if(n_<sizeof(line_)-1)line_[n_++]=char(c);else overflow_=true;} }
 private: char line_[64]={};size_t n_=0;bool overflow_=false;
};
} }
