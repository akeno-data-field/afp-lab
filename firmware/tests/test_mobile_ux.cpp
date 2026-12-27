#include "../examples/CardputerMobileMessaging/MobileScreen.h"
#include "../examples/CardputerMobileMessaging/MobileNotice.h"
#include <cassert>
#include <iostream>
#include <string>
#include <vector>
#include <algorithm>
#include <cstring>
using namespace mobile_ux;
using namespace afp::mobilemsg;

// Conservative host font model, not a claim of exact M5GFX font metrics.
// Validate text bounds/overlap and exercise the exact sketch renderer. The
// optional trace generates a source-driven preview using a host font.
struct TextBox { int x,y,w,h; std::string value; };
struct FakeCanvas {
  int scale=1; uint16_t color=0; bool trace=false;
  std::vector<TextBox> boxes;
  void begin(const char* title) {
    if(trace) std::cout<<"FRAME\t"<<title<<"\n";
  }
  void rect(const char* type,int x,int y,int w,int h,uint16_t c,int r=0) {
    assert(w>0&&h>0&&x>=0&&y>=0&&x+w<=240&&y+h<=135);
    if(trace) std::cout<<type<<"\t"<<x<<"\t"<<y<<"\t"<<w<<"\t"<<h<<"\t"<<c<<"\t"<<r<<"\n";
  }
  void fillScreen(uint16_t c){boxes.clear();rect("R",0,0,240,135,c);}
  void fillRect(int x,int y,int w,int h,uint16_t c){rect("R",x,y,w,h,c);}
  void fillRoundRect(int x,int y,int w,int h,int r,uint16_t c){rect("B",x,y,w,h,c,r);}
  void drawCircle(int x,int y,int r,uint16_t c){rect("O",x-r,y-r,2*r+1,2*r+1,c);}
  void fillCircle(int x,int y,int r,uint16_t c){rect("C",x-r,y-r,2*r+1,2*r+1,c);}
  void point(int x,int y) { assert(x>=0&&y>=0&&x<240&&y<135); }
  void drawLine(int x,int y,int a,int b,uint16_t c) {
    point(x,y);point(a,b);
    if(trace)std::cout<<"L\t"<<x<<"\t"<<y<<"\t"<<a<<"\t"<<b<<"\t"<<c<<"\n";
  }
  void fillTriangle(int x,int y,int a,int b,int u,int v,uint16_t c) {
    point(x,y);point(a,b);point(u,v);
    if(trace)std::cout<<"P\t"<<x<<"\t"<<y<<"\t"<<a<<"\t"<<b<<"\t"<<u<<"\t"<<v<<"\t"<<c<<"\n";
  }
  void setTextSize(int s){scale=s;}
  void setTextColor(uint16_t c){color=c;}
  int textWidth(const char* s) {
    int n=0;
    for(size_t i=0;s[i];) {
      size_t k=utf8Span(s+i); n+=(k==1?(s[i]==' '?4:8):12); i+=k;
    }
    return n*scale;
  }
  void drawString(const char* s,int x,int y) {
    const int w=textWidth(s),h=12*scale;
    assert(x>=0&&y>=0&&x+w<=240&&y+h<=135);
    for(const TextBox& t:boxes) {
      if(!(x+w<=t.x||t.x+t.w<=x||y+h<=t.y||t.y+t.h<=y)) {
        std::cerr<<"overlap: "<<s<<" / "<<t.value<<"\n"; assert(false);
      }
    }
    boxes.push_back(TextBox{x,y,w,h,s});
    if(trace)std::cout<<"T\t"<<x<<"\t"<<y<<"\t"<<scale<<"\t"<<color<<"\t"<<s<<"\n";
  }
  bool has(const char* s) const {
    for(const auto& b:boxes) if(b.value==s) return true;
    return false;
  }
  bool contains(const char* s) const {
    for(const auto& b:boxes) if(b.value.find(s)!=std::string::npos) return true;
    return false;
  }
};
void stateTests() {
  // Boot-default helper invokes the existing arm gate once; denial does not
  // enable sharing, and the helper has no periodic rearm behavior.
  unsigned arms=0,shares=0;bool sharing=false;
  assert(!startDefaults([&](){++arms;return false;},[&](bool v){++shares;sharing=v;}));
  assert(arms==1&&shares==0&&!sharing);
  assert(startDefaults([&](){++arms;return true;},[&](bool v){++shares;sharing=v;}));
  assert(arms==2&&shares==1&&sharing);
  std::cout<<"PASS one-shot boot defaults, failed arm leaves sharing off\n";
  Composer draft; assert(draft.toggle()); // same initialization as sketch
  MessageUi ui;
  assert(ui.page()==MessagePage::Inbox&&!ui.sendPage());
  assert(ui.key('1',false,draft,0)==KeyResult::Changed&&!ui.sendPage());
  assert(ui.page()==MessagePage::Presets);
  assert(ui.key('4',false,draft,0)==KeyResult::Changed&&ui.sendPage()&&ui.selected()==3);
  assert(ui.key('0',false,draft,0)==KeyResult::Changed&&!ui.sendPage());
  assert(ui.key('0',false,draft,0)==KeyResult::Changed&&ui.page()==MessagePage::Inbox);
  assert(ui.key('3',false,draft,0)==KeyResult::Changed&&ui.sendPage());
  for(const char* p="konnichiha";*p;++p) assert(ui.key(*p,false,draft,0)==KeyResult::Changed);
  assert(strcmp(draft.text(),"こんにちは")==0);
  assert(ui.key('b',true,draft,0)==KeyResult::Changed&&!ui.sendPage());
  assert(ui.key('1',false,draft,0)==KeyResult::Changed);
  assert(ui.key('1',false,draft,0)==KeyResult::Changed&&ui.selected()==0);
  ui.sent(); // preset confirmation returned to inbox, free draft preserved
  assert(strcmp(draft.text(),"こんにちは")==0);
  assert(ui.key('3',false,draft,0)==KeyResult::Changed);
  ui.received(31);
  assert(ui.sendPage()&&ui.unread()&&strcmp(draft.text(),"こんにちは")==0);
  Message incoming; incoming.incoming=true;incoming.id=31;
  ui.shown(&incoming); assert(ui.unread()); // preview/editor does not read
  ui.leave();
  Message outgoing; outgoing.id=31;
  ui.shown(&outgoing); assert(ui.unread());
  ui.shown(&incoming); assert(!ui.unread());
  assert(ui.key('4',false,draft,2)==KeyResult::Changed&&ui.history()==1);
  assert(ui.key('4',false,draft,2)==KeyResult::Changed&&ui.history()==0);
  assert(ui.key('4',false,draft,0)==KeyResult::Changed&&ui.history()==0);
  assert(ui.key('3',false,draft,0)==KeyResult::Changed);
  assert(ui.erase(draft)==KeyResult::Changed&&strcmp(draft.text(),"こんにち")==0);
  assert(ui.key('j',true,draft,0)==KeyResult::Changed&&!draft.japanese());
  assert(ui.key('1',false,draft,0)==KeyResult::Changed&&ui.page()==MessagePage::Compose);
  assert(sendIntent(View::Position,MessagePage::Compose)==SendIntent::Position);
  assert(sendIntent(View::Message,MessagePage::Compose)==SendIntent::Text);
  assert(sendIntent(View::Message,MessagePage::Preview)==SendIntent::Preset);
  assert(sendIntent(View::Message,MessagePage::Inbox)==SendIntent::None);
  assert(sendIntent(View::Settings,MessagePage::Compose)==SendIntent::None);
  assert(confirmKey(true,false,false,false,false));
  assert(!confirmKey(false,false,false,false,false));
  assert(!confirmKey(true,true,false,false,false));
  assert(!confirmKey(true,false,true,false,false));
  assert(!confirmKey(true,false,false,true,false));
  assert(!confirmKey(true,false,false,false,true));
  assert(strcmp(displayText(presetText(0)),presetLabel(0))==0);
  assert(strcmp(displayText("こんにちは"),"こんにちは")==0);
  assert(strcmp(deliveryLabel(Delivery::Delivered),deliveryLabel(Delivery::Unconfirmed))!=0);
  assert(strcmp(deliveryLabel(Delivery::Rejected),deliveryLabel(Delivery::Unconfirmed))!=0);
  assert(deliveryColor(Delivery::Delivered)!=deliveryColor(Delivery::Unconfirmed));
  assert(deliveryColor(Delivery::Rejected)!=deliveryColor(Delivery::Unconfirmed));
  std::cout<<"PASS UX explicit preview, draft preservation, romaji input, unread/history, ambiguous confirm blocked\n";
}
void radarTests(){
  mobile_radar::AutoPosition a,b;
  assert(!a.due(0,true,101,true)&&!b.due(0,true,102,true));
  assert(a.due(1000,true,101,true)&&!b.due(1000,true,102,true));
  assert(b.due(8500,true,102,true)&&!a.due(16000,true,101,false));
  assert(a.due(17000,true,101,true)&&!a.due(17001,true,101,true));
  a.manual(50000);assert(!a.due(64999,true,101,true)&&a.due(65000,true,101,true));
  assert(!a.due(110000,false,101,true)&&!a.due(110001,true,101,true));
  SimPositionProvider sim(101);auto p=sim.sample(0);mobile_radar::Trail t;
  assert(t.add(p,0));assert(!t.add(p,1));auto q=p;q.latE7+=900;
  assert(t.add(q,1000)&&t.at(1).join);
  auto pixel=mobile_radar::project(p,q,25,34);assert(pixel.valid&&pixel.y<0);
  q.valid=false;assert(!t.add(q,2000));q.valid=true;q.latE7+=900;
  assert(t.add(q,3000)&&!t.at(2).join);
  assert(t.prune(302000)&&t.count()==1&&!t.at(0).join);
  using namespace mobile_radar;
  RangeController rc;
  assert(rc.update(0,0,false,false)==ScaleChange::None&&rc.radius()==10);
  assert(rc.update(1,350,true,true)==ScaleChange::Initial&&rc.radius()==500);
  assert(rc.update(2,426,true,true)==ScaleChange::Expand&&rc.radius()==1000);
  assert(rc.update(3,100,true,false)==ScaleChange::None&&rc.radius()==1000);
  assert(rc.update(4,100,true,true)==ScaleChange::Shrink&&rc.radius()==200);
  assert(rc.update(5,75,true,true)==ScaleChange::Shrink&&rc.radius()==100);
  assert(rc.update(6,85,true,true)==ScaleChange::None);
  assert(rc.update(7,86,true,true)==ScaleChange::Expand&&rc.radius()==200);
  assert(rc.update(8,76,true,true)==ScaleChange::None);
  assert(rc.update(9,75,true,true)==ScaleChange::Shrink&&rc.radius()==100);
  assert(rc.update(10,4,true,true)==ScaleChange::Shrink&&rc.radius()==10);
  assert(rc.update(11,9,true,true)==ScaleChange::Expand&&rc.radius()==20);
  rc.reset();assert(rc.radius()==10);
  assert(rc.update(56000,4000,true,true)==ScaleChange::Initial&&rc.radius()==5000);
  // Stale or invalid inputs never trigger shrink. Stale outer points can
  // still enlarge the radius to keep the last known peer visible.
  assert(rc.update(57000,4500,true,false)==ScaleChange::Expand&&rc.radius()==10000);
  assert(rc.update(68000,0,false,false)==ScaleChange::None&&rc.radius()==10000);
  auto rcv=ReceivedPosition();rcv.received=true;rcv.fix=p;rcv.fix.simulated=!p.simulated;
  assert(rc.update(69000,p,rcv)==ScaleChange::None&&rc.radius()==10000);
  PlotPoint x,y;x.valid=y.valid=true;x.x=-100;y.x=100;
  Pixel ca,cb;assert(clip(x,y,34,ca,cb)&&ca.x==-34&&cb.x==34);
  x.y=y.y=40;assert(!clip(x,y,34,ca,cb));
  x.y=y.y=0;x.x=0;assert(clip(x,y,34,ca,cb)&&ca.x==0&&cb.x==34);
  y.valid=false;assert(!clip(x,y,34,ca,cb));
  std::cout<<"PASS radar bidirectional scaling, 85/75% hysteresis, immediate shrink, stale/mixed-source hold, segment clipping\n";
  std::cout<<"PASS auto share staggering, no catch-up, manual defer, trail jitter, gap, expiry and north-up projection\n";
}
void kanaTests(){
  Composer d;MessageUi ui;
  assert(ui.key('2',false,d,0)==KeyResult::Changed&&ui.page()==MessagePage::Kana);
  assert(sendIntent(View::Message,ui.page())==SendIntent::None);
  ui.key('2',false,d,0);ui.kanaEnter(d);assert(strcmp(d.text(),"か")==0);
  ui.key('.',false,d,0);ui.kanaEnter(d);assert(strcmp(d.text(),"かき")==0);
  ui.key('1',false,d,0);ui.key(';',false,d,0);ui.key(';',false,d,0);ui.kanaEnter(d);
  assert(strcmp(d.text(),"かぎ")==0);
  ui.key(',',false,d,0);ui.kanaEnter(d);
  assert(ui.page()==MessagePage::KanaPreview&&sendIntent(View::Message,ui.page())==SendIntent::Text);
  ui.key('0',false,d,0);assert(ui.page()==MessagePage::Kana);
  ui.erase(d);assert(strcmp(d.text(),"か")==0);
  d.clear();mobile_kana::Keyboard kb;
  assert(d.insertLiteral("つ"));kb.key(';',d);kb.key('/',d);assert(kb.enter(d)==mobile_kana::Result::Changed&&strcmp(d.text(),"っ")==0);
  kb.key('0',d);assert(kb.col()==9&&kb.row()==0);kb.key('.',d);assert(kb.row()==2);
  kb.enter(d);assert(strcmp(d.text(),"っを")==0);
  d.clear();for(int i=0;i<16;++i)assert(d.insertLiteral("あ"));
  assert(d.size()==48&&!d.insertLiteral("あ")&&d.size()==48);
  assert(d.replaceLast("ぁ")&&d.size()==48);
  assert(!d.insertLiteral("\xff")&&d.size()==48);
  std::cout<<"PASS 50-on keyboard, skip blanks, voiced/small kana, explicit preview, delete, UTF-8 capacity\n";
}
void noticeTests(){
  using namespace mobile_notice;Notices n;Tone t;Kind k;int events=0;
  auto record=[&](Kind,bool queued){assert(queued);++events;};
  n.observe(1,0,0,record);n.observe(1,0,0,record);assert(events==1);
  assert(!n.next(0,false,t,k));assert(n.next(0,true,t,k)&&k==Kind::Received&&t.hz==1050);
  assert(!n.next(174,true,t,k));assert(n.next(175,true,t,k)&&t.hz==1570);
  assert(!n.next(390,true,t,k));
  n.observe(1,1,1,record);assert(events==3);
  assert(n.next(390,true,t,k)&&k==Kind::Delivered);
  assert(n.next(555,true,t,k)&&k==Kind::Failed);assert(n.next(720,true,t,k)&&k==Kind::Failed);
  n.setEnabled(false);n.observe(2,1,1,[&](Kind,bool queued){assert(!queued);});
  n.setEnabled(true);n.observe(2,1,1,record);assert(!n.next(1000,true,t,k));
  for(int i=0;i<8;++i){assert(n.push(Kind::Received));}assert(!n.push(Kind::Received));
  n.setEnabled(false);n.setEnabled(true);assert(!n.next(1000,true,t,k));
  std::cout<<"PASS nonblocking notification sequence, duplicate/mute suppression, queue bound and busy deferral\n";
}
void renderTests(bool preview) {
  FakeCanvas f; f.trace=preview;
  Screen<FakeCanvas> renderer(f);
  ScreenData s;
  auto draw=[&](const char* title){f.begin(title);renderer.draw(s);assert(f.has("SIM"));};
  draw("radio error"); assert(f.has("つうしん エラー"));
  s.ready=true;s.logHealthy=false;draw("SD error");assert(f.has("SD エラー")&&f.has("SD!"));s.logHealthy=true;draw("select node");assert(f.has("101")&&f.has("102"));
  s.identityReady=true; s.armed=true; s.sharing=true;
  SimPositionProvider a(101),b(102);
  s.now=5000;s.own=a.sample(s.now);
  draw("position before receipt"); assert(f.has("-- m"));
  s.remote.received=true;s.remote.fix=b.sample(0);s.remote.arrivalMs=0;s.unread=true;s.radarRadius=500;
  draw("position"); assert((f.has("213 m")||f.has("214 m"))&&f.has("N")&&f.has("れんしゅうの きょり")&&f.has("!"));
  s.unread=false;
  // Old trail extends beyond the smaller radius: renderer clips the line,
  // never changes the range, and retains the current marker.
  mobile_radar::Trail farTrail;auto distant=s.own;distant.latE7+=100000;
  farTrail.add(distant,0);farTrail.add(s.own,1000);s.ownTrail=&farTrail;
  s.radarRadius=10;draw("close radius with distant history");assert(f.has("10m"));
  s.ownTrail=nullptr;s.radarRadius=500;
  s.detail=true; draw("position detail");assert(f.contains("35.00000")&&f.contains("138.00200")&&f.contains("+20m"));
  s.detail=false; s.now=32000;draw("stale position");assert(f.contains("ふるい"));
  s.remote.fix.valid=false;draw("no fix");assert(f.has("-- m")&&f.has("ばしょ なし"));
  s.simMode=false;s.own=Position();s.own.simulated=false;s.remote.received=false;
  f.begin("GPS waiting");renderer.draw(s);assert(f.has("GPS")&&f.contains("まち")&&f.has("-- m"));
  s.gnssInput=true;renderer.draw(s);assert(f.contains("なし")&&!f.contains("まち"));
  s.own=a.sample(0);s.own.simulated=false;s.own.timestampSec=1798243200;
  s.remote.received=true;s.remote.fix=b.sample(0);s.now=5000;
  renderer.draw(s);assert(f.has("-- m")&&f.contains("GPS / SIM"));
  s.remote.fix.simulated=false;s.remote.fix.timestampSec=1798243200;
  renderer.draw(s);assert((f.has("213 m")||f.has("214 m"))&&f.has("あいてまで"));
  s.detail=true;renderer.draw(s);assert(f.contains("Z")&&f.contains("UTC")&&f.contains("+20m"));
  s.detail=false;s.own.ageSec=35;renderer.draw(s);assert(f.contains("ふるい"));
  s.view=View::Settings;renderer.draw(s);assert(f.contains("G GPS/SIM")&&!f.contains("M とまる"));
  s.simMode=true;s.view=View::Message;s.now=5000;
  draw("message empty"); assert(f.has("1 えらぶ")&&f.has("2 かな")&&f.has("3 ABC")&&f.has("4 りれき"));
  s.messagePage=MessagePage::Presets;draw("presets");
  for(size_t i=0;i<kPresetCount;++i)assert(f.has(presetLabel(i)));
  s.messagePage=MessagePage::Preview;s.selected=0;draw("preview");
  assert(f.has(presetLabel(0))&&f.has("Enter おくる")&&f.has("0 もどる"));
  s.messagePage=MessagePage::Kana;s.draft="こんにちは";s.draftBytes=15;draw("kana");
  assert(f.has("あ")&&f.has("ん")&&f.has("おくる")&&f.has("もどる"));
  s.messagePage=MessagePage::KanaPreview;draw("kana preview");assert(f.has("こんにちは")&&f.has("Enter おくる"));
  s.messagePage=MessagePage::Compose; s.draft="こんにちは";s.draftBytes=15; s.pending="k";
  draw("compose"); assert(f.has("こんにちは")&&f.contains("ローマじ: k"));
  s.draft="WWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWW";s.draftBytes=48;
  draw("max draft");assert(f.contains("WWWW"));
  s.messagePage=MessagePage::Inbox;s.pending="";s.historyCount=1;
  Message m;m.incoming=true;m.id=5;m.delivery=Delivery::Delivered;
  strncpy(m.text,presetText(0),sizeof(m.text)-1);
  s.message=&m;s.unread=false;draw("received");assert(f.has(presetLabel(0))&&!f.has("!"));
  s.unread=false;m.incoming=false;m.delivery=Delivery::Unconfirmed;
  strncpy(m.text,s.draft,sizeof(m.text)-1);
  s.outgoingType=kTextTag;s.delivery=Delivery::Unconfirmed;s.ack=1;s.fragments=4;
  draw("unconfirmed");assert(f.contains("とどいたか わからない")&&f.contains("R もういちど")&&!f.has("とどいた"));
  std::string joined;
  for(const auto& t:f.boxes) if(t.value.find_first_not_of("W")==std::string::npos)joined+=t.value;
  assert(joined.size()==48);
  s.busy=true;s.wait.reason=WaitReason::Rest;s.wait.ms=5500;draw("wait rest");assert(f.contains("でんぱを やすめる")&&f.contains("6s"));
  s.wait.reason=WaitReason::Ack;s.wait.ms=19300;draw("wait ack");assert(f.contains("かくにんちゅう")&&f.contains("20s"));
  s.busy=false;s.logFinished=true;draw("closed");assert(f.has("ログ おわり")&&f.has("でんげん OFF OK"));s.logFinished=false;
  s.view=View::Settings;s.detail=false;s.reserved=4;draw("settings");
  assert(f.has("A ON")&&f.has("X OFF")&&f.contains("16/20"));
  s.detail=true;draw("settings detail");assert(f.contains("922.8MHz"));
  s.detail=false;s.armed=false; s.notice="つうしん OFF";draw("settings off");assert(f.has("OFF")&&f.has("つうしん OFF"));
  if(!preview)std::cout<<"PASS color renderer all views, large distance, stale/no-fix, delivery labels, 48-byte wrap, text bounds/overlap\n";
}
int main(int argc,char** argv) {
  const bool preview=argc>1&&strcmp(argv[1],"--preview")==0;
  if(!preview){stateTests();radarTests();kanaTests();noticeTests();}
  renderTests(preview);
}
