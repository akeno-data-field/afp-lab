#pragma once
#include <stdint.h>
#include <stddef.h>
#include <cstring>
#include <deque>
#include <string>
#include <vector>
#include <map>
#include <cstdio>
#include <cassert>
#define HEX 16
#define SERIAL_8N1 0
static uint64_t mockMs=0;
static void delay(unsigned ms){mockMs+=ms;}
class Print {
 public:
  std::string log;
  void print(const char* s){log+=s;}
  void print(int v,int base=10){char b[32];if(base==16)snprintf(b,sizeof b,"%X",unsigned(v));else snprintf(b,sizeof b,"%d",v);log+=b;}
  void println(const char* s){print(s);log+='\n';}
  void println(int v){print(v);log+='\n';}
  void flush(){}
};
static Print Serial;
struct MockESP {bool restarted=false;void restart(){restarted=true;}};
static MockESP ESP;
static std::map<std::string,std::vector<uint8_t>> memory;
class Preferences {
 public:
  bool begin(const char* ns,bool){ns_=ns;return true;}
  void end(){}
  bool getBool(const char* k,bool d){return getUChar(k,d)!=0;}
  size_t putBool(const char* k,bool b){return putUChar(k,b);}
  uint8_t getUChar(const char* k,uint8_t d){auto it=memory.find(key(k));return it==memory.end()?d:it->second[0];}
  size_t putUChar(const char* k,uint8_t b){memory[key(k)]={b};return 1;}
  size_t putBytes(const char* k,const void* b,size_t n){const auto* p=static_cast<const uint8_t*>(b);memory[key(k)]={p,p+n};return n;}
  size_t getBytesLength(const char* k){auto it=memory.find(key(k));return it==memory.end()?0:it->second.size();}
  size_t getBytes(const char* k,void* b,size_t n){if(getBytesLength(k)!=n)return 0;memcpy(b,memory[key(k)].data(),n);return n;}
 private: std::string ns_;std::string key(const char* k){return ns_+":"+k;}
};
class HardwareSerial {
 public:
  uint8_t regs[9]={0,0,0x70,0x20,0,0xc3,0,0,0x15};
  bool config=true,corruptWrite=false,dropWriteReply=false;
  unsigned writes=0,requests=0;
  std::deque<uint8_t> pending;
  void setRxBufferSize(size_t){}
  void begin(unsigned,int,int,int){}
  int available(){return int(pending.size());}
  int read(){if(pending.empty())return -1;int x=pending.front();pending.pop_front();return x;}
  int availableForWrite(){return 128;}
  void flush(){}
  size_t write(const uint8_t* cmd,size_t n){
    ++requests;if(!config)return n;
    assert(n>=3);const unsigned addr=cmd[1],len=cmd[2];assert(addr+len<=9);
    if(cmd[0]==0xc0){assert(n==4&&addr==3&&len==1);++writes;regs[3]=cmd[3];if(corruptWrite)regs[4]=1;if(dropWriteReply)return n;}
    else assert(cmd[0]==0xc1&&n==3);
    pending.push_back(0xc1);pending.push_back(addr);pending.push_back(len);
    for(unsigned i=0;i<len;++i)pending.push_back(regs[addr+i]);return n;
  }
};
namespace afp {namespace e220 {
struct Profile {bool known=false;uint8_t raw[8]={};bool setRegisters(const uint8_t* r){memcpy(raw,r,8);known=true;return true;}bool matchesReadable(const Profile& p)const{return known&&p.known&&!memcmp(raw,p.raw,6);}};
} namespace board {
static const int kRadioRx=1,kRadioTx=2;
static uint64_t nowMs(){return mockMs;}
static e220::Profile savedProfile;
static bool saveProfile(const e220::Profile& p){savedProfile=p;return true;}
static void printProfile(Print&,const e220::Profile&){}
}}
