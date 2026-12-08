#pragma once
#include <AFPBoard.h>
#include "E220PowerPolicy.h"
#include <string.h>
namespace afp { namespace board {
// Explicit, persistent maintenance mode; no normal radio traffic in this mode.
// Grove exposes neither mode pins nor AUX. Operator confirms DIP state.
inline bool maintenanceActive(){Preferences p;if(!p.begin("afp-e220-maint",true))return false;bool b=p.getBool("active",false);p.end();return b;}
inline bool setMaintenance(bool b){Preferences p;if(!p.begin("afp-e220-maint",false))return false;bool ok=p.putBool("active",b)==1;p.end();return ok;}
inline bool savePowerVersion(const e220::Profile& profile,uint8_t version){
  Preferences p;if(!p.begin("afp-e220-ver",false))return false;
  bool ok=p.putUChar("version",0)==1;
  ok=ok&&p.putBytes("regs",profile.raw,6)==6;
  if(ok)ok=p.putUChar("version",version)==1;p.end();return ok;
}
inline uint8_t loadPowerVersion(const e220::Profile& profile){
  if(!profile.known)return 0;Preferences p;if(!p.begin("afp-e220-ver",true))return 0;
  uint8_t r[6]={};uint8_t version=p.getUChar("version",0);
  bool ok=p.getBytesLength("regs")==6&&p.getBytes("regs",r,6)==6&&!memcmp(r,profile.raw,6);p.end();return ok?version:0;
}
inline void reportPowerProfile(Print& out,const e220::Profile& profile,uint8_t version){
  out.print("E220 VERSION=");if(version)out.print(version,HEX);else out.print("unknown");
  out.print(" TX_SETTING_DBM=");const int dbm=profile.known?jpPowerDbm(version,profile.raw[3]):-1;
  if(dbm<0)out.println("unknown");else out.println(dbm);
}
inline void rebootMaintenance(){Serial.flush();delay(50);ESP.restart();}
inline void enterMaintenance(){
  if(!setMaintenance(true)){Serial.println("E220 MAINT NVS ERROR");return;}
  Serial.println("E220 MAINT REBOOT; wait for MAINT READY before changing DIP");rebootMaintenance();
}
class E220Maintenance {
 public:
  explicit E220Maintenance(HardwareSerial& port):port_(port){}
  void begin(){port_.setRxBufferSize(256);port_.begin(9600,SERIAL_8N1,kRadioRx,kRadioTx);readyAt_=nowMs()+10000;Serial.println("E220 MAINT: normal traffic disabled; wait 10 seconds before DIP change");}
  void poll(){if(!announced_&&nowMs()>=readyAt_){announced_=true;Serial.println("MAINT READY: DIP CONFIG (M0=M1=1), wait >=1s, E READ");help();}}
  void command(const char* s){
    if(!strcmp(s,"?")||!strcmp(s,"E HELP")){help();return;}
    if(!announced_){Serial.println("WAIT MAINT READY");return;}
    if(!strcmp(s,"E READ")){verified_=false;readAndSave();return;}
    if(!strcmp(s,"E TX13")){
      if(!verified_){Serial.println("E READ required first (DIP CONFIG)");return;}
      e220::Profile before;uint8_t v=0,next=0;
      verified_=false;
      if(!readLive(before,v)||v!=version_||!before.matchesReadable(profile_)||!jpPower13(v,before.raw[3],next)){Serial.println("TX13 refused: unknown version, changed config or reserved bits; E READ");return;}
      if(next!=before.raw[3]){
        // Never modify the key, channel or other settings. Only REG1 bits 1:0.
        const uint8_t cmd[]={0xc0,0x03,0x01,next};uint8_t reply=0;
        if(!exchange(cmd,sizeof(cmd),0x03,1,&reply)||reply!=next){Serial.println("WRITE UNCONFIRMED; stay in CONFIG, E READ");return;}
        delay(100);
      }
      e220::Profile after;uint8_t v2=0;
      if(!readLive(after,v2)||v2!=v){Serial.println("VERIFY FAILED; E READ");return;}
      for(unsigned i=0;i<6;++i)if(after.raw[i]!=(i==3?next:before.raw[i])){Serial.println("VERIFY MISMATCH; E READ");return;}
      if(save(after,v2))Serial.println("TX13 VERIFIED (register setting, not measured RF output)");return;
    }
    if(!strcmp(s,"E EXIT")){
      if(!verified_){Serial.println("No verified current profile; E READ first, or E EXIT OFF to disable LoRa");return;}
      // The command explicitly confirms operator has restored NORMAL DIP.
      if(!setMaintenance(false)){Serial.println("MAINT NVS ERROR");return;}Serial.println("NORMAL / REBOOT");rebootMaintenance();return;
    }
    if(!strcmp(s,"E EXIT OFF")){
      // Caller handles LoRa disable before this command (see sketches).
      if(!setMaintenance(false)){Serial.println("MAINT NVS ERROR");return;}Serial.println("LORA OFF / REBOOT");rebootMaintenance();return;
    }
    Serial.println("Unknown maintenance command; E HELP");
  }
 private:
  HardwareSerial& port_;bool announced_=false,verified_=false;uint64_t readyAt_=0;
  e220::Profile profile_;uint8_t version_=0;
  void help(){Serial.println("E READ: read live config+version and save NVS; E TX13: supported JP v1.2/v1.5 only; E EXIT: AFTER NORMAL DIP; E EXIT OFF: exit with LoRa disabled");}
  bool exchange(const uint8_t* command,size_t n,uint8_t addr,uint8_t count,uint8_t* payload){
    // Discard stale bytes only on explicit maintenance operation; no unsolicited write.
    for(unsigned i=0;i<256&&port_.available();++i)port_.read();
    if(port_.available()||port_.availableForWrite()<int(n))return false;
    if(port_.write(command,n)!=n)return false;port_.flush();
    uint8_t buf[11]={};size_t got=0;const uint64_t start=nowMs();
    while(nowMs()-start<1500&&got<size_t(count+3)){
      if(port_.available()){int x=port_.read();if(x>=0)buf[got++]=uint8_t(x);}else delay(1);
    }
    delay(30);
    if(got!=size_t(count+3)||port_.available()||buf[0]!=0xc1||buf[1]!=addr||buf[2]!=count){Serial.println("E220 invalid/timeout reply; check CONFIG DIP, power, UART");return false;}
    memcpy(payload,buf+3,count);return true;
  }
  bool readLive(e220::Profile& p,uint8_t& version){
    const uint8_t rd[]={0xc1,0,8},vr[]={0xc1,8,1};uint8_t bytes[8]={};
    if(!exchange(rd,sizeof(rd),0,8,bytes)||!p.setRegisters(bytes)||!exchange(vr,sizeof(vr),8,1,&version)){Serial.println("E220 READ FAILED");return false;}return true;
  }
  bool save(const e220::Profile& p,uint8_t version){
    if(!saveProfile(p)||!savePowerVersion(p,version)){Serial.println("E220 NVS ERROR; stay in maintenance");return false;}
    profile_=p;version_=version;verified_=true;printProfile(Serial,p);reportPowerProfile(Serial,p,version);Serial.println("E220 LIVE READ SAVED");return true;
  }
  void readAndSave(){e220::Profile p;uint8_t v=0;if(readLive(p,v))save(p,v);}
};
} }
