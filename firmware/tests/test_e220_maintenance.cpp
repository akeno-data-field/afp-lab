// g++ -std=c++11 -Ifirmware/tests/e220_maintenance_mock firmware/tests/test_e220_maintenance.cpp -o test_maint
#include "../libraries/AFPBoard/src/E220Maintenance.h"
#include <cassert>
using namespace afp::board;
int main(){
  HardwareSerial radio;E220Maintenance maint(radio);enterMaintenance();assert(maintenanceActive()&&ESP.restarted);ESP.restarted=false;
  maint.begin();maint.command("E READ");assert(radio.requests==0);mockMs+=10000;maint.poll();
  maint.command("E TX13");assert(radio.requests==0);
  maint.command("E READ");assert(radio.requests==2&&radio.writes==0);assert(loadPowerVersion(savedProfile)==0x15);
  maint.command("E TX13");assert(radio.writes==1&&radio.regs[3]==0x21);assert(savedProfile.raw[3]==0x21);assert(loadPowerVersion(savedProfile)==0x15);assert(Serial.log.find("TX13 VERIFIED")!=std::string::npos);
  maint.command("E TX13");assert(radio.writes==1); // idempotent
  maint.command("E EXIT");assert(!maintenanceActive()&&ESP.restarted);
  // Unknown version must never write; failed post-write verification must not exit.
  ESP.restarted=false;setMaintenance(true);HardwareSerial unknown;unknown.regs[8]=0x99;E220Maintenance m2(unknown);m2.begin();mockMs+=10000;m2.poll();m2.command("E READ");m2.command("E TX13");assert(unknown.writes==0);m2.command("E EXIT");assert(maintenanceActive()&&!ESP.restarted);
  HardwareSerial corrupt;corrupt.corruptWrite=true;E220Maintenance m3(corrupt);m3.begin();mockMs+=10000;m3.poll();m3.command("E READ");m3.command("E TX13");assert(corrupt.writes==1);m3.command("E EXIT");assert(maintenanceActive()&&!ESP.restarted);assert(Serial.log.find("VERIFY MISMATCH")!=std::string::npos);
  HardwareSerial absent;absent.config=false;E220Maintenance m4(absent);m4.begin();mockMs+=10000;m4.poll();m4.command("E READ");m4.command("E TX13");assert(absent.writes==0);m4.command("E EXIT");assert(maintenanceActive()&&!ESP.restarted);
}
