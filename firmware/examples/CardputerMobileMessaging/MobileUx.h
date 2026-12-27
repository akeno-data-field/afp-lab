#pragma once
#include <AFPMobileMessaging.h>
#include <string.h>
#include "MobileKana.h"

namespace mobile_ux {
using afp::mobilemsg::Composer;
using afp::mobilemsg::Delivery;
using afp::mobilemsg::FixState;
using afp::mobilemsg::Message;
using afp::mobilemsg::kPresetCount;
using afp::mobilemsg::presetText;

// Called once after successful identity allocation, never by a periodic loop.
// The existing arm gates remain authoritative; sharing starts only on success.
template<class Arm,class Share>
bool startDefaults(Arm arm,Share share){
  if(!arm())return false;
  share(true);return true;
}
enum class View : uint8_t { Position, Message, Settings };
enum class MessagePage : uint8_t { Inbox, Presets, Preview, Compose, Kana, KanaPreview };
inline const char* viewName(View v){return v==View::Position?"POSITION":v==View::Message?"MESSAGE":"SETTINGS";}
inline const char* pageName(MessagePage p){return p==MessagePage::Inbox?"INBOX":p==MessagePage::Presets?"PRESETS":p==MessagePage::Preview?"PREVIEW":p==MessagePage::Compose?"COMPOSE":p==MessagePage::Kana?"KANA":"KANA_PREVIEW";}
enum class WaitReason:uint8_t { None,Rest,Queue,Send,Ack };
struct Wait {WaitReason reason=WaitReason::None;uint64_t ms=0;};
inline Wait waiting(const afp::mobilemsg::Session& s,uint64_t now,uint64_t admission){
  Wait w;if(!s.active())return w;
  uint64_t deadline=s.waitDeadline();
  if(s.delivery()==Delivery::Queued) {
    w.reason=admission>now?WaitReason::Rest:WaitReason::Queue;
    if(admission>now&&admission<deadline)deadline=admission;
  } else w.reason=s.delivery()==Delivery::Submitted?WaitReason::Send:WaitReason::Ack;
  w.ms=deadline>now?deadline-now:0;return w;
}
inline const char* waitName(WaitReason w){
  switch(w){case WaitReason::Rest:return "REST";case WaitReason::Queue:return "QUEUE";case WaitReason::Send:return "TX";case WaitReason::Ack:return "ACK";default:return "NONE";}
}
inline bool retryable(const Message* m){return m&&!m->incoming&&(m->delivery==Delivery::Unconfirmed||m->delivery==Delivery::Rejected);}
enum class KeyResult : uint8_t { Ignored, Changed, Invalid };
enum class SendIntent : uint8_t { None, Position, Preset, Text };
inline SendIntent sendIntent(View v,MessagePage p) {
  if(v==View::Position) return SendIntent::Position;
  if(v!=View::Message) return SendIntent::None;
  if(p==MessagePage::Preview) return SendIntent::Preset;
  if(p==MessagePage::Compose||p==MessagePage::KanaPreview) return SendIntent::Text;
  return SendIntent::None;
}

inline const char* presetLabel(size_t index) {
  static const char* const labels[]={
    "わかりました", "いま むかっています", "ここで まっています",
    "ぶじです", "きゅうけいします", "かえります"
  };
  static_assert(sizeof(labels)/sizeof(labels[0])==kPresetCount,"preset label count");
  return index<kPresetCount?labels[index]:nullptr;
}
// This is a display-only reading. The underlying preset code and original
// text are unchanged, so a Rev.1 peer can exchange messages with 005.
inline const char* displayText(const char* s) {
  if (!s) return "";
  for (size_t i=0;i<kPresetCount;++i)
    if (strcmp(s,presetText(i))==0) return presetLabel(i);
  return s;
}
inline const char* deliveryLabel(Delivery d) {
  switch(d) {
    case Delivery::Queued: return "じゅんびちゅう";
    case Delivery::Submitted: return "おくっています";
    case Delivery::TxDone: return "かくにんちゅう";
    case Delivery::Delivered: return "とどいた";
    case Delivery::Unconfirmed: return "とどいたか わからない";
    case Delivery::Rejected: return "おくれなかった";
    default: return "まだ おくっていない";
  }
}
inline const char* fixLabel(FixState state) {
  return state==FixState::Fresh?"OK":state==FixState::Stale?"ふるい":"なし";
}

// The inbox and preset list never send. Only an explicit Enter in the
// preview or editor requests a send; RF/consent gates remain in the sketch.
class MessageUi {
 public:
  MessagePage page() const { return page_; }
  size_t history() const { return history_; }
  size_t selected() const { return selected_; }
  bool unread() const { return unread_; }
  bool sendPage() const { return page_==MessagePage::Preview||page_==MessagePage::Compose||page_==MessagePage::KanaPreview; }
  const mobile_kana::Keyboard& kana()const{return kana_;}
  KeyResult kanaEnter(Composer& draft){
    if(page_!=MessagePage::Kana)return KeyResult::Ignored;
    const auto result=kana_.enter(draft);
    if(result==mobile_kana::Result::Back)leave();
    if(result==mobile_kana::Result::Preview)page_=MessagePage::KanaPreview;
    return result==mobile_kana::Result::Invalid?KeyResult::Invalid:KeyResult::Changed;
  }
  void leave() { page_=MessagePage::Inbox; }
  void received(uint32_t id) { unread_=true; unreadId_=id; history_=0; }
  void shown(const Message* m) {
    if (page_==MessagePage::Inbox && m && m->incoming && unread_ && m->id==unreadId_) unread_=false;
  }
  void sent() { page_=MessagePage::Inbox; history_=0; }
  void clampHistory(size_t count) { if (history_>=count) history_=0; }
  KeyResult erase(Composer& c) {
    if(page_==MessagePage::KanaPreview){page_=MessagePage::Kana;return KeyResult::Changed;}
    if (page_!=MessagePage::Compose&&page_!=MessagePage::Kana) return KeyResult::Ignored;
    c.erase(); return KeyResult::Changed;
  }
  KeyResult key(char c,bool fn,Composer& draft,size_t count) {
    const char lower=c>='A'&&c<='Z'?char(c+('a'-'A')):c;
    if(page_==MessagePage::Kana&&(c==';'||c=='.'||c==','||c=='/')){
      kana_.key(c,draft);return KeyResult::Changed;
    }
    if (fn) {
      if (c>='1'&&c<='6') { select(size_t(c-'1')); return KeyResult::Changed; }
      if (lower=='p') { page_=page_==MessagePage::Presets?MessagePage::Inbox:MessagePage::Presets; return KeyResult::Changed; }
      if (lower=='b') { leave(); return KeyResult::Changed; }
      if (lower=='h') { page_=MessagePage::Inbox; older(count); return KeyResult::Changed; }
      if (lower=='j') {
        if (!draft.toggle()) return KeyResult::Invalid;
        page_=MessagePage::Compose; return KeyResult::Changed;
      }
      if (lower=='c'&&page_==MessagePage::Compose) { draft.clear(); return KeyResult::Changed; }
      return KeyResult::Ignored;
    }
    switch(page_) {
      case MessagePage::Inbox:
        if (c=='1') page_=MessagePage::Presets;
        else if(c=='2') {page_=MessagePage::Kana;kana_.reset();}
        else if(c=='3') page_=MessagePage::Compose;
        else if(c=='4') older(count);
        else return KeyResult::Ignored;
        return KeyResult::Changed;
      case MessagePage::Presets:
        if(c>='1'&&c<='6') select(size_t(c-'1'));
        else if(c=='0') leave();
        else return KeyResult::Ignored;
        return KeyResult::Changed;
      case MessagePage::Preview:
        if(c=='0') { page_=MessagePage::Presets; return KeyResult::Changed; }
        return KeyResult::Ignored;
      case MessagePage::Compose:
        return draft.key(c)?KeyResult::Changed:KeyResult::Invalid;
      case MessagePage::Kana:{
        const auto r=kana_.key(c,draft);
        return r==mobile_kana::Result::Changed?KeyResult::Changed:r==mobile_kana::Result::Invalid?KeyResult::Invalid:KeyResult::Ignored;
      }
      case MessagePage::KanaPreview:
        if(c=='0'){page_=MessagePage::Kana;return KeyResult::Changed;}
        return KeyResult::Ignored;
    }
    return KeyResult::Ignored;
  }
 private:
  mobile_kana::Keyboard kana_;
  MessagePage page_=MessagePage::Inbox;
  size_t history_=0,selected_=0;
  bool unread_=false;
  uint32_t unreadId_=0;
  void select(size_t index) { selected_=index; page_=MessagePage::Preview; }
  void older(size_t count) { history_=count?(history_+1)%count:0; }
};

// Reject ambiguous chords: a simultaneous printable key, tab, delete or Fn
// cannot accidentally confirm a message or position send.
inline bool confirmKey(bool enterEdge,bool tab,bool del,bool fn,bool hasWord) {
  return enterEdge&&!tab&&!del&&!fn&&!hasWord;
}
}
