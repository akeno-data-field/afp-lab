#pragma once
struct SPIClass {
  int sck=-1, miso=-1, mosi=-1, cs=-1;
  void begin(int s, int i, int o, int c) { sck=s; miso=i; mosi=o; cs=c; }
};
extern SPIClass SPI;
