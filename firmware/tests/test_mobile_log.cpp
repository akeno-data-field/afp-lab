#include "../examples/CardputerMobileMessaging/MobileLog.h"
#include <cassert>
#include <iostream>
#include <vector>
#include <string>
using namespace mobile_log;
struct Mock : Sink {
  bool fail=false;std::vector<std::string> rows;std::vector<Stream> streams;
  bool append(Stream s,const char* b,size_t n) override {
    if(fail)return false;
    rows.emplace_back(b,n);streams.push_back(s);return true;
  }
};
int main() {
  Queue q;Mock m;
  assert(q.push(Stream::Events,"100,BOOT\n"));
  assert(q.push(Stream::Radio,"101,ACK_RECEIVED\n"));
  assert(!q.drain(m,true)&&m.rows.empty());
  assert(q.drain(m,false)&&q.drain(m,false)&&!q.drain(m,false));
  assert(m.rows[0]=="100,BOOT\n"&&m.streams[1]==Stream::Radio);
  afp::mobilemsg::Position p;p.simulated=false;p.valid=true;p.timestampValid=true;p.timestampSec=1798243200;
  p.latE7=-350000000;p.lonE7=1380000000;p.altitudeValid=true;p.altitudeM=-5;
  position(q,Stream::Track,200,p,31,true,9);assert(q.drain(m,false));
  assert(m.rows.back()=="200,GPS,1,1,31,1798243200,-350000000,1380000000,-5,9\n");
  p.valid=false;position(q,Stream::Peer,201,p,0);assert(q.drain(m,false));
  assert(m.rows.back()=="201,GPS,0,0,0,,,,,\n");
  for(size_t i=0;i<Queue::capacity;++i)assert(q.push(Stream::Events,"%zu,ROW\n",i));
  assert(!q.push(Stream::Events,"overflow\n")&&!q.healthy()&&q.lost()==1);
  for(size_t i=0;i<Queue::capacity;++i)assert(q.drain(m,false));
  assert(!q.healthy()&&q.pending()==0);
  Queue a;assert(a.push(Stream::Radio,"test\n"));m.fail=true;
  assert(!a.drain(m,false)&&!a.healthy()&&a.pending()==1);
  m.fail=false;assert(!a.drain(m,false)); // no blind retry; preserve prefix
  Queue b;std::string tooLong(Queue::rowBytes,'X');assert(!b.push(Stream::Radio,"%s\n",tooLong.c_str())&&!b.healthy());
  std::cout<<"PASS SD log buffering, stream ordering, TX exclusion, missing fields, overflow/write-failure latch\n";
}
