#pragma once
#include <stdint.h>
#include <stddef.h>
namespace mobile_notice {
enum class Kind:uint8_t { None,Received,Delivered,Failed };
struct Tone {uint16_t hz,ms;};
inline Tone tone(Kind kind,uint8_t step){
  switch(kind){
    case Kind::Received: return step==0?Tone{1050,110}:step==1?Tone{1570,150}:Tone{0,0};
    case Kind::Delivered:return step==0?Tone{1250,100}:Tone{0,0};
    case Kind::Failed:return step<2?Tone{650,100}:Tone{0,0};
    default:return Tone{0,0};
  }
}
// Bounded notification queue; no audio call from radio callback or delay.
// Counters advance even when muted; no replay of missed/muted alerts.
class Notices {
 public:
  bool enabled()const{return enabled_;}
  void setEnabled(bool v){enabled_=v;if(!v){head_=count_=step_=0;current_=Kind::None;due_=0;}}
  bool push(Kind k){
    if(!enabled_||k==Kind::None)return false;
    if(count_==8)return false;
    queue_[(head_+count_)%8]=k;++count_;return true;
  }
  template<class Emit>
  void observe(uint32_t rx,uint32_t ok,uint32_t fail,Emit emit){
    if(rx!=rx_){rx_=rx;emit(Kind::Received,push(Kind::Received));}
    if(ok!=ok_){ok_=ok;emit(Kind::Delivered,push(Kind::Delivered));}
    if(fail!=fail_){fail_=fail;emit(Kind::Failed,push(Kind::Failed));}
  }
  // Start at most one tone per loop; defer while hardware busy/TX.
  bool next(uint64_t now,bool available,Tone& out,Kind& kind){
    if(!enabled_||!available||now<due_)return false;
    if(current_!=Kind::None&&tone(current_,step_).hz==0){current_=Kind::None;step_=0;}
    if(current_==Kind::None){
      if(!count_)return false;
      current_=queue_[head_];head_=(head_+1)%8;--count_;
    }
    out=tone(current_,step_++);kind=current_;due_=now+out.ms+65;return true;
  }
 private:
  bool enabled_=true;Kind queue_[8]={},current_=Kind::None;
  uint8_t head_=0,count_=0,step_=0;uint64_t due_=0;
  uint32_t rx_=0,ok_=0,fail_=0;
};
}
