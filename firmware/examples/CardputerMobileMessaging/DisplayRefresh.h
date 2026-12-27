#pragma once
#include <stdint.h>
#include <stddef.h>

namespace mobile_display {
constexpr int kWidth=240, kHeight=135;
constexpr size_t kRowBytes=kWidth*2;
constexpr uint64_t kMinRenderMs=100;

// Only time-dependent *visible* values; no raw clock or source timestamp
// when it is not displayed. Event-driven changes also set dirty.
struct ClockKey {
  bool notice=false, position=false, ownValid=false, peerReceived=false;
  bool gnssInput=false, ownAltValid=false, ownTimeValid=false;
  uint32_t ownTime=0;
  uint64_t waitSeconds=0;uint8_t waitReason=0;
  int32_t lat=0, lon=0, altitude=0;
  uint16_t ownAge=0;
  uint64_t peerAge=0;
  uint8_t ownState=0, peerState=0;
  bool operator==(const ClockKey& rhs) const {
    return waitSeconds==rhs.waitSeconds && waitReason==rhs.waitReason && notice==rhs.notice && position==rhs.position &&
           ownValid==rhs.ownValid && peerReceived==rhs.peerReceived &&
           gnssInput==rhs.gnssInput && ownAltValid==rhs.ownAltValid &&
           ownTimeValid==rhs.ownTimeValid && ownTime==rhs.ownTime &&
           lat==rhs.lat && lon==rhs.lon && altitude==rhs.altitude &&
           ownAge==rhs.ownAge && peerAge==rhs.peerAge &&
           ownState==rhs.ownState && peerState==rhs.peerState;
  }
};

class RefreshGate {
 public:
  bool due(uint64_t now, bool dirty, bool transmitting, const ClockKey& key) const {
    if (transmitting) return false;
    if (!initialized_) return true;
    return now-last_>=kMinRenderMs && (dirty || !(key==key_));
  }
  void rendered(uint64_t now, const ClockKey& key) {
    last_=now; key_=key; initialized_=true;
  }
 private:
  bool initialized_=false;
  uint64_t last_=0;
  ClockKey key_;
};

// One 16-bit canvas, no second framebuffer. Fingerprint each completed
// scanline, then transfer only contiguous runs of changed scanlines.
// FNV-1a 64-bit is a display optimization, not an integrity/security check.
class RowDiff {
 public:
  template<class Push>
  void publish(const uint8_t* pixels, Push push) {
    if (!pixels) return;
    ++renders_;
    int first=-1;
    for (int y=0; y<kHeight; ++y) {
      const uint64_t h=hash(pixels+size_t(y)*kRowBytes);
      const bool changed=!initialized_ || h!=rows_[y];
      rows_[y]=h;
      if (changed && first<0) first=y;
      if (!changed && first>=0) {
        emit(first,y-first,push);
        first=-1;
      }
    }
    if (first>=0) emit(first,kHeight-first,push);
    initialized_=true;
  }
  uint32_t renders() const { return renders_; }
  uint32_t pushes() const { return pushes_; }
  uint32_t sentRows() const { return sentRows_; }
 private:
  bool initialized_=false;
  uint64_t rows_[kHeight]={};
  uint32_t renders_=0, pushes_=0, sentRows_=0;
  static uint64_t hash(const uint8_t* row) {
    uint64_t h=14695981039346656037ULL;
    for (size_t i=0;i<kRowBytes;++i) {
      h^=row[i]; h*=1099511628211ULL;
    }
    return h;
  }
  template<class Push>
  void emit(int y,int h,Push& push) {
    push(y,h);
    ++pushes_;
    sentRows_+=uint32_t(h);
  }
};
}
