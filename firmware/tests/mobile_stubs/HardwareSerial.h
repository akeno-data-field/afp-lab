#pragma once
#include <Arduino.h>
#include <deque>
class HardwareSerial {
 public:
  std::deque<uint8_t> input;
  int rx = -1, tx = -1;
  uint32_t baud = 0;
  size_t bufferSize = 0;
  void setRxBufferSize(size_t size) { bufferSize = size; }
  void begin(uint32_t b, int, int r, int t) { baud=b; rx=r; tx=t; }
  int available() { return static_cast<int>(input.size()); }
  int read() { if (input.empty()) return -1; int b=input.front(); input.pop_front(); return b; }
  void feed(const std::string& s) { for (unsigned char c:s) input.push_back(c); }
};
