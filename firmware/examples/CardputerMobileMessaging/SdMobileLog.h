#pragma once
#include "MobileLog.h"
#include <BenchPolicy.h>
#include <SD.h>
#include <SPI.h>

namespace mobile_log {
// Same SPI bus as SX1262, distinct CS. No SPI reconfiguration, no formatting
// or deletion; files opened once, synchronized after each written row.
class SdSink : public Sink {
 public:
  bool begin(uint32_t bootId,int resetReason) {
    if(!SD.begin(12,SPI,4000000)||SD.cardType()==CARD_NONE) return false;
    if(!SD.exists("/messaging")&&!SD.mkdir("/messaging")) return false;
    bool made=false;
    for(unsigned i=0;i<100;++i) {
      snprintf(dir_,sizeof dir_,"/messaging/%08lx-%02u",(unsigned long)bootId,i);
      if(!SD.exists(dir_)) {made=SD.mkdir(dir_);break;}
    }
    if(!made) return false;
    char path[80],meta[320];
    snprintf(path,sizeof path,"%s/session.json",dir_);
    File f=SD.open(path,FILE_WRITE);
    const int n=snprintf(meta,sizeof meta,
      "{\"firmware\":\"M01-006-Rev5\",\"boot_id\":%lu,\"reset_reason\":%d,\"frequency_mhz\":922.8,\"sf\":7,\"bw_khz\":125,\"power_dbm\":%d,\"gap_ms\":6000,\"max_burst_us\":200000,\"hour_reservations\":600,\"identity\":\"see IDENTITY event\",\"time\":\"monotonic ms since boot\",\"message_body\":false}\n",
      (unsigned long)bootId,resetReason,int(afp::sx1262::kTrialPowerDbm));
    if(!f||n<=0||size_t(n)>=sizeof meta||f.write((const uint8_t*)meta,size_t(n))!=size_t(n)) {if(f)f.close();return false;}
    f.flush();f.close();
    for(unsigned i=0;i<4;++i) {
      Stream s=Stream(i);snprintf(path,sizeof path,"%s/%s",dir_,filename(s));
      files_[i]=SD.open(path,FILE_WRITE);
      if(!append(s,header(s),strlen(header(s)))) return false;
    }
    return true;
  }
  bool append(Stream s,const char* data,size_t n) override {
    auto& f=files_[unsigned(s)];
    if(!f||f.write((const uint8_t*)data,n)!=n) return false;
    f.flush(); // ESP32 File::flush has no error result; not a power-loss guarantee.
    return true;
  }
  bool finish() {
    if(finished_)return false;
    for(auto& f:files_){if(!f)return false;f.flush();f.close();}
    finished_=true;
    char path[80];snprintf(path,sizeof path,"%s/complete.json",dir_);
    File f=SD.open(path,FILE_WRITE);
    const char marker[]="{\"clean_close\":true}\n";
    if(!f)return false;
    const bool ok=f.write((const uint8_t*)marker,sizeof(marker)-1)==sizeof(marker)-1;
    f.flush();f.close();return ok;
  }
  const char* path() const {return dir_;}
 private:
  char dir_[48]={};File files_[4];bool finished_=false;
};
}
