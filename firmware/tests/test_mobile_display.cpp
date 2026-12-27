#include "../examples/CardputerMobileMessaging/DisplayRefresh.h"
#include <cassert>
#include <iostream>
#include <vector>
#include <utility>
using namespace mobile_display;

int main() {
  // No periodic unconditional render; a visible change survives transmit
  // exclusion and minimum cadence. Expiry of a notice is itself a change.
  RefreshGate g;
  ClockKey k;
  assert(!g.due(0,true,true,k));
  assert(g.due(0,true,false,k)); g.rendered(0,k);
  for(uint64_t t=1;t<=120000;t+=17) assert(!g.due(t,false,false,k));
  assert(!g.due(99,true,false,k));
  assert(g.due(100,true,false,k)); g.rendered(100,k);
  k.notice=true;
  assert(!g.due(200,true,true,k));
  assert(g.due(200,true,false,k)); g.rendered(200,k);
  assert(!g.due(3100,false,false,k));
  k.notice=false;
  assert(g.due(3200,false,false,k)); g.rendered(3200,k);
  k.position=true; k.ownValid=true; k.lat=350000000;
  assert(g.due(3300,false,false,k)); g.rendered(3300,k);
  assert(!g.due(4300,false,false,k)); // no peer, static own position
  k.peerReceived=true; k.peerAge=1;
  assert(g.due(4400,false,false,k)); g.rendered(4400,k);
  k.peerAge=30; k.peerState=2;
  assert(!g.due(4500,false,true,k));
  assert(g.due(4600,false,false,k));g.rendered(4600,k);
  k.lat+=100; // moving simulation
  assert(g.due(4700,false,false,k)); g.rendered(4700,k);
  ++k.ownAge; // frozen fix
  assert(g.due(4800,false,false,k));
  g.rendered(4800,k);k.ownTime=1798243200;k.ownTimeValid=true;
  assert(g.due(4900,false,false,k));g.rendered(4900,k);
  k.ownAltValid=true;assert(g.due(5000,false,false,k));g.rendered(5000,k);
  k.gnssInput=true;assert(g.due(5100,false,false,k));
  std::cout<<"PASS display idle 120s, event cadence, notice expiry, position clock, TX deferral\n";

  RowDiff diff;
  std::vector<uint8_t> pixels(kRowBytes*kHeight,0);
  using Run=std::pair<int,int>;
  std::vector<Run> runs;
  auto push=[&](int y,int h) { assert(y>=0&&h>0&&y+h<=kHeight); runs.emplace_back(y,h); };
  diff.publish(pixels.data(),push);
  assert((runs==std::vector<Run>{{0,kHeight}}));
  runs.clear();
  for(int i=0;i<20;++i) diff.publish(pixels.data(),push);
  assert(runs.empty()&&diff.pushes()==1&&diff.sentRows()==kHeight);
  // Draft edit: transmit only changed rows, including adjacent rows grouped.
  pixels[kRowBytes*88+1]=1;
  pixels[kRowBytes*89+2]=2;
  pixels[kRowBytes*101+3]=3;
  diff.publish(pixels.data(),push);
  assert((runs==std::vector<Run>{{88,2},{101,1}}));
  assert(diff.sentRows()==kHeight+3);
  runs.clear();
  // Partial deletion restores background rather than leaving old text.
  pixels[kRowBytes*89+2]=0;
  diff.publish(pixels.data(),push);
  assert((runs==std::vector<Run>{{89,1}}));
  runs.clear();
  // Endpoints, notice/age updates, and bottom edge are included.
  pixels[0]=4; pixels[kRowBytes*45+7]=5;
  pixels.back()=6;
  diff.publish(pixels.data(),push);
  assert((runs==std::vector<Run>{{0,1},{45,1},{kHeight-1,1}}));
  runs.clear();
  // A complete view replacement can transfer the full frame directly.
  for(auto& p:pixels) p=0xff;
  diff.publish(pixels.data(),push);
  assert((runs==std::vector<Run>{{0,kHeight}}));
  runs.clear();
  diff.publish(pixels.data(),push);
  assert(runs.empty());
  std::cout<<"PASS display first frame, unchanged frames, partial runs, erased pixels, edges, view replacement\n";
}
