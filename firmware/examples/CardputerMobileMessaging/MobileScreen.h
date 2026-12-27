#pragma once
#include "MobileUx.h"
#include "GnssPosition.h"
#include "MobileRadar.h"
#include <math.h>
#include <stdio.h>

namespace mobile_ux {
using namespace afp::mobilemsg;
constexpr uint16_t rgb(uint8_t r,uint8_t g,uint8_t b) {
  return uint16_t((uint16_t(r&0xf8)<<8)|(uint16_t(g&0xfc)<<3)|(b>>3));
}
// Palette: self=blue, peer=gold, confirmation=green, uncertainty=amber,
// rejection=coral, simulation=lavender. Every color also has a text label.
constexpr uint16_t bg=rgb(10,19,32), surface=rgb(26,42,60), surface2=rgb(34,54,74),
  fg=rgb(244,248,252), dim=rgb(173,194,210), self=rgb(101,201,248),
  peer=rgb(255,190,114), good=rgb(89,224,156), warn=rgb(255,209,103),
  bad=rgb(255,133,139), sim=rgb(207,177,255), ink=rgb(10,19,32);

inline uint16_t deliveryColor(Delivery d) {
  switch(d) {
    case Delivery::Delivered:return good;
    case Delivery::Rejected:return bad;
    case Delivery::Unconfirmed:return warn;
    case Delivery::Queued:case Delivery::Submitted:case Delivery::TxDone:return self;
    default:return dim;
  }
}
inline uint16_t fixColor(FixState f) {
  return f==FixState::Fresh?good:f==FixState::Stale?warn:dim;
}

struct ScreenData {
  View view=View::Position;
  MessagePage messagePage=MessagePage::Inbox;
  bool ready=false, identityReady=false, armed=false, sharing=false, unread=false, detail=false;
  bool simMode=true,gnssInput=false,logHealthy=true,busy=false,logFinished=false,logFinishing=false;
  Wait wait;const mobile_radar::Trail* ownTrail=nullptr;const mobile_radar::Trail* peerTrail=nullptr;
  uint16_t local=101,remoteId=102;
  uint32_t radarRadius=mobile_radar::kMinRadius;
  Position own;
  ReceivedPosition remote;
  uint64_t now=0;
  Scenario scenario=Scenario::Static;
  Delivery delivery=Delivery::Idle;
  uint8_t outgoingType=0, ack=0, fragments=0;
  uint32_t reserved=0,maxAttempts=20,tx=0,rx=0,fault=0;
  bool japanese=true,soundEnabled=true;
  unsigned kanaRow=0,kanaCol=0;
  size_t history=0,historyCount=0,selected=0,draftBytes=0;
  const Message* message=nullptr;
  const char* draft="";
  const char* pending="";
  const char* notice="";
};

// Templated renderer is testable with a bounded fake canvas. No owning
// framebuffer, dynamic allocation, direct LCD access or radio operations.
template<class Canvas>
class Screen {
 public:
  explicit Screen(Canvas& canvas):d_(canvas) {}
  void draw(const ScreenData& s) {
    d_.fillScreen(bg);
    top(s);
    if(s.logFinished||s.logFinishing){
      text(12,41,215,s.logFinished?"ログ おわり":"ログ ほぞんちゅう",good);
      text(12,63,215,s.logFinished?"でんげん OFF OK":"まってね",fg);footer(s,"つうしん OFF");return;
    }
    if (!s.ready||!s.logHealthy) {
      panel(5,30,230,75,surface);
      text(12,41,215,s.logHealthy?"つうしん エラー":"SD エラー",bad);
      text(12,63,215,"おとなに きいてね",fg);
      footer(s,"ログを かくにん"); return;
    }
    if (!s.identityReady) {
      text(6,29,228,"どちらの たんまつ？",fg);
      panel(6,50,111,47,self); panel(123,50,111,47,peer);
      text(16,57,90,"1",ink,2); text(46,62,65,"101",ink);
      text(133,57,90,"2",ink,2); text(163,62,65,"102",ink);
      text(6,100,228,"2だいで べつのばんごう",dim);
      footer(s,"1 / 2 で つうしん・ばしょ ON"); return;
    }
    if(s.view==View::Position) position(s);
    else if(s.view==View::Message) message(s);
    else settings(s);
  }
 private:
  Canvas& d_;
  void panel(int x,int y,int w,int h,uint16_t c) { d_.fillRoundRect(x,y,w,h,4,c); }
  // Pixel-width fitting at the actual font size; never split UTF-8 codepoints.
  void text(int x,int y,int w,const char* str,uint16_t color=fg,int scale=1) {
    if(!str||!*str||w<=0) return;
    d_.setTextSize(scale); d_.setTextColor(color);
    if(scale>1&&d_.textWidth(str)>w) d_.setTextSize(1);
    if(d_.textWidth(str)<=w) { d_.drawString(str,x,y); d_.setTextSize(1); return; }
    char b[96]={};
    size_t used=0;
    for(size_t i=0;str[i];) {
      const size_t n=utf8Span(str+i);
      if(!n||used+n+4>sizeof(b)) break;
      memcpy(b+used,str+i,n); memcpy(b+used+n,"...",4);
      if(d_.textWidth(b)>w) { b[used]=0; break; }
      used+=n; i+=n;
    }
    if(used) { memcpy(b+used,"...",4); d_.drawString(b,x,y); }
    d_.setTextSize(1);
  }
  void wrapped(int x,int y,int w,const char* str,uint16_t color,int maxLines=3) {
    if(!str) return;
    d_.setTextSize(1);
    char b[96]={}; size_t used=0; int row=0;
    for(size_t i=0;str[i];) {
      const size_t n=utf8Span(str+i);
      if(!n||used+n>=sizeof(b)) break;
      memcpy(b+used,str+i,n); b[used+n]=0;
      if(used&&d_.textWidth(b)>w) {
        b[used]=0; text(x,y+row*13,w,b,color);
        if(++row>=maxLines) return;
        used=0; continue;
      }
      used+=n; i+=n;
    }
    if(used&&row<maxLines) text(x,y+row*13,w,b,color);
  }
  void key(int x,int y,int w,const char* label,uint16_t c=surface2,uint16_t tc=fg) {
    panel(x,y,w,17,c); text(x+4,y+2,w-8,label,tc);
  }
  void top(const ScreenData& s) {
    d_.fillRect(0,0,240,24,surface);
    const int x[]={1,55,142},w[]={53,86,60};
    const char* labels[]={"ばしょ","メッセージ","せってい"};
    const uint16_t colors[]={self,peer,sim};
    for(int i=0;i<3;++i) {
      const bool selected=int(s.view)==i;
      if(selected) panel(x[i],1,w[i],22,colors[i]);
      text(x[i]+4,6,w[i]-8-(i==1&&s.unread?9:0),labels[i],selected?ink:fg);
      if(i==1&&s.unread) text(x[i]+w[i]-10,5,9,"!",selected?ink:peer);
    }
    text(205,0,34,s.simMode?"SIM":"GPS",s.simMode?sim:self);
    text(205,12,34,!s.logHealthy?"SD!":s.armed?"ON":"OFF",s.armed&&s.logHealthy?good:warn);
  }
  void footer(const ScreenData& s,const char* label) {
    const bool notice=s.notice&&*s.notice;
    d_.fillRect(0,117,240,18,notice?surface2:surface);
    text(4,120,232,notice?s.notice:label,notice?warn:fg);
  }
  void radar(const ScreenData& s,const Relative& r,bool stale) {
    const int cx=48,cy=66,rad=34;
    d_.drawCircle(cx,cy,rad,dim);d_.drawCircle(cx,cy,rad/2,surface2);
    text(44,24,12,"N",dim);
    const double scale=s.radarRadius;
    const mobile_radar::Trail* tracks[]={s.ownTrail,s.peerTrail};
    if(fixState(s.own)==FixState::Fresh){
      for(int i=0;i<2;++i)if(tracks[i]){
        mobile_radar::PlotPoint prev;
        for(size_t j=0;j<tracks[i]->count();++j){
          const auto& pt=tracks[i]->at(j);auto q=mobile_radar::plot(s.own,pt.fix,scale,rad);
          mobile_radar::Pixel a,b;
          if(pt.join&&mobile_radar::clip(prev,q,rad,a,b)){
            if(i==0)d_.drawLine(cx+a.x,cy+a.y,cx+b.x,cy+b.y,self);
            else for(int k=0;k<8;k+=2)d_.drawLine(cx+a.x+(b.x-a.x)*k/8,cy+a.y+(b.y-a.y)*k/8,cx+a.x+(b.x-a.x)*(k+1)/8,cy+a.y+(b.y-a.y)*(k+1)/8,peer);
          }
          if(mobile_radar::inside(q,rad))d_.fillCircle(cx+int(lround(q.x)),cy+int(lround(q.y)),1,i?peer:self);
          prev=q;
        }
      }
      if(r.valid){auto q=mobile_radar::project(s.own,s.remote.fix,scale,rad);
        if(q.valid)d_.fillCircle(cx+q.x,cy+q.y,3,stale?warn:peer);}
      d_.fillCircle(cx,cy,3,self);
    }
    char b[24];if(scale<1000)snprintf(b,sizeof b,"%.0fm",scale);else snprintf(b,sizeof b,"%.1fkm",scale/1000);
    text(4,101,87,b,dim);
  }
  void position(const ScreenData& s) {
    char b[96],c[64];
    const FixState os=afp::mobilemsg::fixState(s.own),rs=s.remote.state(s.now);
    const bool stale=os==FixState::Stale||rs==FixState::Stale;
    const Relative rel=s.remote.received?relativePosition(s.own,s.remote.fix):Relative();
    const bool mixed=s.remote.received&&s.own.simulated!=s.remote.fix.simulated;
    const bool valid=rel.valid; // stale values are retained but clearly marked
    const unsigned long long age=static_cast<unsigned long long>(s.remote.received?s.remote.ageMs(s.now)/1000:0);
    if(s.detail) {
      mobile_gnss::timeLabel(s.own,c,sizeof(c));
      snprintf(b,sizeof(b),"じぶん %s %s %us %s",mobile_gnss::sourceLabel(s.own),
        !s.simMode&&!s.gnssInput?"まち":fixLabel(os),unsigned(s.own.ageSec),c);
      text(5,24,230,b,self);
      if(s.own.valid) snprintf(b,sizeof(b),"%.5f  %.5f",s.own.latE7*1e-7,s.own.lonE7*1e-7);
      else snprintf(b,sizeof(b),"--");
      text(5,37,230,b);
      mobile_gnss::timeLabel(s.remote.fix,c,sizeof(c));
      if(s.remote.received) snprintf(b,sizeof(b),"あいて %s %s %llus %s",mobile_gnss::sourceLabel(s.remote.fix),fixLabel(rs),age,c);
      else snprintf(b,sizeof(b),"あいて %u  まだ",unsigned(s.remoteId));
      text(5,50,230,b,peer);
      if(s.remote.received&&s.remote.fix.valid) snprintf(b,sizeof(b),"%.5f  %.5f",s.remote.fix.latE7*1e-7,s.remote.fix.lonE7*1e-7);
      else snprintf(b,sizeof(b),"--");
      text(5,63,230,b);
      if(valid&&rel.bearingValid) snprintf(c,sizeof(c),"ほうい %03u deg",unsigned(lround(rel.bearingDeg))%360);
      else snprintf(c,sizeof(c),"ほうい --");
      if(valid&&rel.altitudeValid) snprintf(b,sizeof(b),"%s  たかさのさ %+ldm",c,(long)rel.altitudeDiffM);
      else snprintf(b,sizeof(b),"%s  たかさのさ --",c);
      text(5,76,230,b,stale?warn:fg);
      if(s.remote.received&&mixed) snprintf(b,sizeof(b),"GPS / SIM べつのモード");
      else if(!s.simMode) {
        char ownDate[16],peerDate[16];
        mobile_gnss::dateLabel(s.own,ownDate,sizeof(ownDate));
        mobile_gnss::dateLabel(s.remote.fix,peerDate,sizeof(peerDate));
        // Dates ordered self / peer; Z in each time means UTC.
        snprintf(b,sizeof(b),"UTC %s / %s",ownDate,peerDate);
      } else snprintf(b,sizeof(b),"SIM: れんしゅう");
      text(5,89,230,b,dim);
    } else {
      radar(s,rel,stale);
      text(95,25,140,s.simMode?"れんしゅうの きょり":"あいてまで",dim);
      if(valid) {
        if(rel.distanceM<1000)snprintf(b,sizeof b,"%.0f m",rel.distanceM);
        else snprintf(b,sizeof b,"%.1f km",rel.distanceM/1000);
        text(95,38,140,b,stale?warn:fg,2);
      } else text(95,38,140,"-- m",dim,2);
      if(!s.remote.received)snprintf(b,sizeof b,"あいて まだ");
      else if(mixed)snprintf(b,sizeof b,"GPS / SIM べつ");
      else if(rs==FixState::Unavailable)snprintf(b,sizeof b,"ばしょ なし");
      else snprintf(b,sizeof b,"あいて %llus %s",age,fixLabel(rs));
      text(95,63,140,b,stale?warn:peer);
      if(os==FixState::Unavailable)snprintf(b,sizeof b,"じぶん %s",!s.simMode&&!s.gnssInput?"まち":"なし");
      else snprintf(b,sizeof b,"じぶん %us %s",unsigned(s.own.ageSec),fixLabel(os));
      text(95,76,140,b,os==FixState::Stale?warn:self);
      text(95,89,140,s.sharing?"S ON / 15s":"S ばしょOFF",s.sharing?good:dim);
      text(95,102,140,s.outgoingType==kPositionTag?deliveryLabel(s.delivery):"N = きた",s.outgoingType==kPositionTag?deliveryColor(s.delivery):dim);
      footer(s,"Enter おくる D くわしく Tab");return;
    }
    // Keep send status separate from the sharing permission.
    panel(4,100,87,15,s.sharing?good:surface2);
    text(8,101,79,s.sharing?"S ばしょON":"S ばしょOFF",s.sharing?ink:fg);
    if(s.outgoingType==kPositionTag) text(96,101,140,deliveryLabel(s.delivery),deliveryColor(s.delivery));
    else text(96,101,140,"ばしょの きょうゆう",dim);
    footer(s,s.busy?"おくりおわるまで まってね":s.detail?"D もどる Enter おくる Tab":"Enter おくる D くわしく Tab");
  }
  const char* waitLabel(WaitReason w){
    return w==WaitReason::Rest?"でんぱを やすめる":w==WaitReason::Ack?"かくにんちゅう":w==WaitReason::Send?"おくっています":"じゅんびちゅう";
  }
  void waitText(const ScreenData& s,char* b,size_t n){
    snprintf(b,n,"%s %u/%u %llus",waitLabel(s.wait.reason),unsigned(s.ack),unsigned(s.fragments),(unsigned long long)((s.wait.ms+999)/1000));
  }
  void message(const ScreenData& s) {
    char b[96];
    if(s.messagePage==MessagePage::Presets) {
      for(size_t i=0;i<kPresetCount;++i) {
        const int y=24+int(i)*15;
        panel(5,y,20,14,peer);
        snprintf(b,sizeof(b),"%u",unsigned(i+1)); text(11,y+1,12,b,ink);
        text(31,y+1,203,presetLabel(i),fg);
      }
      footer(s,"1-6 えらぶ  0 もどる"); return;
    }
    if(s.messagePage==MessagePage::Preview) {
      snprintf(b,sizeof(b),"あいて %u に おくる",unsigned(s.remoteId));
      text(6,27,228,b,peer);
      panel(5,44,230,43,surface);
      const char* phrase=presetLabel(s.selected);
      wrapped(11,51,218,phrase?phrase:"--",fg,2);
      key(5,96,141,s.busy?"まってね":"Enter おくる",s.armed&&!s.busy?self:warn,ink);
      key(151,96,84,"0 もどる");
      if(s.busy){waitText(s,b,sizeof b);footer(s,b);}else footer(s,"これで いいかな？"); return;
    }
    if(s.messagePage==MessagePage::Kana) {
      // 240x135: one draft row, 5x10 kana rows and one action row.
      const char* tail=s.draft;
      d_.setTextSize(1);while(*tail&&d_.textWidth(tail)>211)tail+=utf8Span(tail);
      text(4,24,211,*tail?tail:"ひらがなで かく",*tail?fg:dim);
      snprintf(b,sizeof(b),"%u",unsigned(s.draftBytes));text(219,24,21,b,dim);
      for(unsigned y=0;y<6;++y){
        const unsigned cols=y==5?6:10;
        const int w=y==5?40:24;
        for(unsigned x=0;x<cols;++x){
          const char* k=mobile_kana::cell(y,x);
          if(!*k)continue;
          const bool chosen=y==s.kanaRow&&x==s.kanaCol;
          const int left=int(x)*w,top=37+int(y)*13;
          d_.fillRect(left+1,top,w-2,13,chosen?self:surface);
          const int tw=d_.textWidth(k);
          const int offset=tw<w-2?(w-tw)/2:1;
          text(left+offset,top,w-offset-1,k,chosen?ink:fg);
        }
      }
      footer(s,*s.pending?"Del ローマじ けす":"↑↓←→  Enter えらぶ  Del けす");
      return;
    }
    if(s.messagePage==MessagePage::KanaPreview){
      snprintf(b,sizeof(b),"あいて %u に おくる",unsigned(s.remoteId));
      text(6,27,228,b,peer);
      panel(5,44,230,43,surface);
      wrapped(11,47,218,s.draft,fg,3);
      key(5,96,141,s.busy?"まってね":"Enter おくる",s.armed&&!s.busy?self:warn,ink);
      key(151,96,84,"0 もどる");
      if(s.busy){waitText(s,b,sizeof b);footer(s,b);}else footer(s,"これで いいかな？");return;
    }
    if(s.messagePage==MessagePage::Compose) {
      snprintf(b,sizeof(b),"あいて %u  %s  %u/48 B",unsigned(s.remoteId),s.japanese?"ローマじ":"ABC",unsigned(s.draftBytes));
      text(6,26,228,b,peer);
      panel(5,41,230,54,surface);
      if(!*s.draft&&!*s.pending) text(11,45,218,s.japanese?"ai = あい":"Type ABC",dim);
      else wrapped(11,44,218,s.draft,fg,3);
      if(*s.pending) { snprintf(b,sizeof(b),"ローマじ: %s",s.pending); text(11,82,218,b,warn); }
      key(5,98,139,s.busy?"まってね":"Enter おくる",s.armed&&!s.busy?self:warn,ink);
      key(149,98,86,"Del けす");
      if(s.busy){waitText(s,b,sizeof b);footer(s,b);}else footer(s,"Fn+J ABC/JP  Fn+B もどる"); return;
    }
    panel(4,24,232,64,surface);
    if(s.message) {
      const bool incoming=s.message->incoming;
      snprintf(b,sizeof(b),"%s %u   %u/%u",incoming?"あいてから":"じぶんから",
        unsigned(incoming?s.remoteId:s.local),unsigned(s.history+1),unsigned(s.historyCount));
      text(10,25,220,b,incoming?peer:self);
      d_.fillRect(4,25,3,59,incoming?peer:self);
      wrapped(10,38,220,displayText(s.message->text),fg,3);
      if(!incoming){
        if(s.message->fragments)snprintf(b,sizeof b,"%s %u/%u",deliveryLabel(s.message->delivery),unsigned(s.message->acknowledged),unsigned(s.message->fragments));
        else snprintf(b,sizeof b,"%s",deliveryLabel(s.message->delivery));
        text(10,76,220,b,deliveryColor(s.message->delivery));
      }
    } else {
      text(10,31,220,"まだ メッセージは ないよ",dim);
      text(10,51,220,"1 で ことばを えらぼう",fg);
    }
    if(s.busy) {
      waitText(s,b,sizeof b);
      text(5,88,230,b,self);
    } else if(retryable(s.message)) text(5,88,230,"R もういちど / 2 あたらしく",warn);
    key(2,100,58,"1 えらぶ",peer,ink);
    key(62,100,58,"2 かな",self,ink);
    key(122,100,56,"3 ABC");
    key(180,100,58,"4 りれき");
    footer(s,s.busy?"まってね / Tab きりかえ":"Tab きりかえ");
  }
  void settings(const ScreenData& s) {
    char b[96];
    if(s.detail) {
      text(5,25,230,"つうしん の くわしいこと",sim);
      snprintf(b,sizeof(b),"ID %u -> %u",unsigned(s.local),unsigned(s.remoteId)); text(5,40,230,b);
      snprintf(b,sizeof(b),"922.8MHz / SF7  %s",s.simMode?scenarioName(s.scenario):"GPS"); text(5,54,230,b,dim);
      snprintf(b,sizeof(b),"TX %lu  RX %lu",(unsigned long)s.tx,(unsigned long)s.rx); text(5,68,230,b);
      snprintf(b,sizeof(b),"fault %lu  %lu/%lu",(unsigned long)s.fault,(unsigned long)s.reserved,(unsigned long)s.maxAttempts);
      text(5,82,230,b,s.fault?bad:fg);
      text(5,98,230,"SD OK / D もどる",dim);
      footer(s,"A ON  X OFF  Tab"); return;
    }
    snprintf(b,sizeof(b),"じぶん %u / あいて %u",unsigned(s.local),unsigned(s.remoteId));
    text(5,25,230,b,fg);
    panel(4,41,232,29,surface);
    key(8,44,55,"A ON",s.armed?good:surface2,s.armed?ink:fg);
    key(67,44,58,"X OFF",!s.armed?warn:surface2,!s.armed?ink:fg);
    const unsigned long remaining=s.reserved<s.maxAttempts?(unsigned long)(s.maxAttempts-s.reserved):0;
    snprintf(b,sizeof(b),"1h %lu/%lu",remaining,(unsigned long)s.maxAttempts);
    text(130,48,102,b,s.armed?good:dim);
    snprintf(b,sizeof(b),"S ばしょ %s",s.sharing?"ON":"OFF"); text(5,73,125,b,s.sharing?good:fg);
    text(134,73,102,s.soundEnabled?"B おとON":"B おとOFF",s.soundEnabled?good:dim);
    snprintf(b,sizeof(b),"J %s",s.japanese?"ローマじ":"ABC"); text(5,87,103,b,self);
    const char* scenario=s.scenario==Scenario::Static?"とまる":
      s.scenario==Scenario::Moving?"うごく":s.scenario==Scenario::NoFix?"ばしょなし":"ふるくなる";
    if(s.simMode) {snprintf(b,sizeof(b),"M %s",scenario); text(111,87,124,b,sim);}
    else text(111,87,124,"GPS じっさい",self);
    text(5,101,230,"G GPS/SIM  D くわしく",dim);
    footer(s,"F ログ おわり / Tab");
  }
};
}
