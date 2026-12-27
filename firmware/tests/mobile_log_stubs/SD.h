#pragma once
#include "SPI.h"
#include <stdint.h>
#include <stddef.h>
#include <string>
#include <map>
#include <set>
#define CARD_NONE 0
#define FILE_WRITE "w"
struct File {
  std::string* data=nullptr;bool* fail=nullptr;
  explicit operator bool() const {return data!=nullptr;}
  size_t write(const uint8_t* b,size_t n) {
    if(!data||*fail)return 0;
    data->append(reinterpret_cast<const char*>(b),n);return n;
  }
  void flush() {}
  void close(){data=nullptr;}
};
struct FakeSD {
  bool present=true,fail=false;
  std::map<std::string,std::string> files;
  std::set<std::string> dirs;
  bool begin(int cs,SPIClass&,unsigned hz) {return present&&cs==12&&hz==4000000;}
  unsigned cardType() {return present?1:0;}
  bool exists(const char* p){return dirs.count(p)||files.count(p);}
  bool mkdir(const char* p){return !fail&&dirs.insert(p).second;}
  File open(const char* p,const char*) {
    File f;if(!fail){f.data=&files[p];f.fail=&fail;}return f;
  }
};
extern FakeSD SD;
