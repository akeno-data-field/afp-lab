#pragma once
#include <stdint.h>
namespace afp { namespace board {
// M5Stack Unit LoRa E220-900T22S(JP), Dragon Torch v1.2/v1.5 register tables.
// Do not apply an unverified table to another hardware or firmware revision.
inline bool jpPowerVersion(uint8_t v) { return v==0x12 || v==0x15; }
inline int jpPowerDbm(uint8_t version,uint8_t reg1) {
  if(!jpPowerVersion(version) || (reg1&0x1c))return -1;
  switch(reg1&3) {case 1:return 13;case 2:return 7;case 3:return 0;default:return -1;}
}
inline bool jpPower13(uint8_t version,uint8_t oldReg,uint8_t& nextReg) {
  if(!jpPowerVersion(version)||(oldReg&0x1c))return false;
  nextReg=uint8_t((oldReg&0xfc)|1);return true;
}
} }
