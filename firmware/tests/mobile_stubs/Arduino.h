#pragma once
#include <cstddef>
#include <cstdint>
#include <cmath>
#include <string>
#include <map>

typedef uint8_t byte;
static const int SERIAL_8N1 = 0, OUTPUT = 1, HIGH = 1;
static const double TWO_PI = 6.2831853071795864769;
extern uint32_t fakeMillis;
extern std::map<int,int> fakePins;
inline unsigned long millis() { return fakeMillis; }
inline void pinMode(int, int) {}
inline void digitalWrite(int pin, int value) { fakePins[pin] = value; }
inline double radians(double x) { return x * TWO_PI / 360; }
inline double degrees(double x) { return x * 360 / TWO_PI; }
inline double sq(double x) { return x * x; }
struct SerialConsole {
  std::string output;
  void print(const char* text) { output += text; }
  void println(const char* text) { output += text; output += '\n'; }
};
extern SerialConsole Serial;
