#pragma once
#include <Arduino.h>
#include <string>
#include <vector>
struct DrawCall { std::string text; int x,y,size; };
extern std::vector<DrawCall> fakeDraws;
extern bool fakeCanvasFailure;
class FakeDisplay {
 public:
  int brightness = 0;
  void setRotation(int) {}
  void setBrightness(int value) { brightness=value; }
  void fillScreen(int) {}
  void setTextSize(int) {}
  void setTextColor(int,int) {}
  void drawString(const char* text,int x,int y) { fakeDraws.push_back({text,x,y,1}); }
};
class M5Canvas {
 public:
  explicit M5Canvas(FakeDisplay*) : size_(1) {}
  void setColorDepth(int) {}
  void* createSprite(int,int) { return fakeCanvasFailure ? 0 : reinterpret_cast<void*>(1); }
  void setTextFont(int) {}
  void setTextSize(int n) { size_=n; }
  void setTextWrap(bool) {}
  void setTextColor(int,int) {}
  void drawString(const char* text,int x,int y) { fakeDraws.push_back({text,x,y,size_}); }
  void drawRightString(const char* text,int x,int y) { drawString(text,x-static_cast<int>(std::string(text).size())*6*size_,y); }
  void drawFastHLine(int,int,int,int) {}
  void drawFastVLine(int,int,int,int) {}
  void drawLine(int,int,int,int,int) {}
  void fillRect(int,int,int,int,int) {}
  void fillScreen(int) { fakeDraws.clear(); }
  void pushSprite(int,int) {}
 private:
  int size_;
};
class Keyboard_Class {
 public:
  struct KeysState { bool tab=false,enter=false,space=false,del=false; std::vector<char> word; };
  KeysState keys;
  KeysState& keysState() { return keys; }
};
class FakeSpeaker {
 public:
  std::vector<float> tones;
  unsigned stopped = 0;
  void setVolume(int) {}
  void stop() { ++stopped; }
  bool tone(float hz, uint32_t, int, bool) { tones.push_back(hz); return true; }
};
struct FakeCardputer {
  FakeDisplay Display;
  FakeSpeaker Speaker;
  Keyboard_Class Keyboard;
  void update() {}
};
extern FakeCardputer M5Cardputer;
