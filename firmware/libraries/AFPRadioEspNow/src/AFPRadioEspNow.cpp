#include "AFPRadioEspNow.h"
#include <stdio.h>
#include <string.h>
#include <esp_err.h>
namespace afp { namespace multi {
EspNow* EspNow::instance_=nullptr;
namespace {
bool check(esp_err_t e,const char* what){if(e==ESP_OK)return true;Serial.printf("ESP-NOW %s: %s\n",what,esp_err_to_name(e));return false;}
void printMac(Print& out,const uint8_t* m){char b[18];snprintf(b,sizeof b,"%02X:%02X:%02X:%02X:%02X:%02X",m[0],m[1],m[2],m[3],m[4],m[5]);out.print(b);}
}
bool EspNow::validPeer(const uint8_t* m) const { bool nonzero=false;for(int i=0;i<6;++i)nonzero|=m[i]!=0;return nonzero&&!(m[0]&1)&&memcmp(m,own_,6)!=0; }
bool EspNow::rate(Mode m){esp_now_rate_config_t r{};r.phymode=m==Mode::LR?WIFI_PHY_MODE_LR:WIFI_PHY_MODE_11B;r.rate=m==Mode::LR?WIFI_PHY_RATE_LORA_250K:WIFI_PHY_RATE_1M_L;return check(esp_now_set_peer_rate_config(peer_,&r),"rate");}
bool EspNow::begin(){
  if(instance_)return false;instance_=this;
  WiFi.persistent(false);WiFi.setAutoReconnect(false);if(!WiFi.mode(WIFI_STA))return false;WiFi.disconnect(false,false);
  if(!check(esp_wifi_get_mac(WIFI_IF_STA,own_),"MAC"))return false;wifi_=true;
  if(!check(esp_wifi_set_protocol(WIFI_IF_STA,WIFI_PROTOCOL_11B|WIFI_PROTOCOL_11G|WIFI_PROTOCOL_11N|WIFI_PROTOCOL_LR),"protocol")||!check(esp_wifi_set_ps(WIFI_PS_NONE),"power save")||!check(esp_wifi_set_channel(kChannel,WIFI_SECOND_CHAN_NONE),"channel"))return false;
  uint8_t ch=0;wifi_second_chan_t secondary;if(!check(esp_wifi_get_channel(&ch,&secondary),"read channel")||ch!=kChannel)return false;
  capKnown_=esp_wifi_get_max_tx_power(&cap_)==ESP_OK;
  Preferences p;if(p.begin("afp-survey-rf",true)){peerKnown_=p.getBytesLength("peer")==6&&p.getBytes("peer",peer_,6)==6&&validPeer(peer_);p.end();}
  if(!peerKnown_)return false;
  rx_=xQueueCreate(12,sizeof(Rx));tx_=xQueueCreate(4,sizeof(int));if(!rx_||!tx_)return false;
  if(!check(esp_now_init(),"init"))return false;
  esp_now_peer_info_t peer{};memcpy(peer.peer_addr,peer_,6);peer.channel=kChannel;peer.ifidx=WIFI_IF_STA;peer.encrypt=false;
  if(!check(esp_now_add_peer(&peer),"peer")||!rate(Mode::Normal)||!rate(Mode::LR)||!rate(Mode::Normal))return false;
  if(!check(esp_now_register_recv_cb(receiveCb),"receive callback")||!check(esp_now_register_send_cb(sendCb),"send callback"))return false;
  ready_=true;return true;
}
void EspNow::receiveCb(const esp_now_recv_info_t* info,const uint8_t* p,int n){
  auto* s=instance_;if(!s||!s->rx_||!info||!info->src_addr||memcmp(info->src_addr,s->peer_,6)||!p||n<int(kEnvelopeBytes+kHeaderBytes)||n>int(kEnvelopeBytes+kMaxFrameBytes))return;
  Rx e{};if(!parseHeader(p,size_t(n),e.mode))return;
  e.n=size_t(n)-kEnvelopeBytes;memcpy(e.data,p+kEnvelopeBytes,e.n);e.valid=info->rx_ctrl&&info->rx_ctrl->rssi<0;e.rssi=e.valid?info->rx_ctrl->rssi:0;e.at=uint64_t(esp_timer_get_time())/1000ULL;
  // All application work runs on the Arduino loop. Queue overflow is diagnostic.
  if(xQueueSend(s->rx_,&e,0)!=pdTRUE)__atomic_add_fetch(&s->dropped_,1,__ATOMIC_RELAXED);
}
void EspNow::sendCb(const esp_now_send_info_t*,esp_now_send_status_t status){auto* s=instance_;if(!s||!s->tx_)return;int v=status==ESP_NOW_SEND_SUCCESS?1:0;xQueueSend(s->tx_,&v,0);}
RadioSendResult EspNow::send(Mode mode,const uint8_t* p,size_t n,uint64_t now){
  if(!ready())return RadioSendResult::Error;if(busy_)return RadioSendResult::Busy;
  Packet packet;uint8_t bytes[kEnvelopeBytes+kMaxFrameBytes];if(!Codec::decode(p,n,packet)||!header(bytes,mode)||!rate(mode))return RadioSendResult::Error;
  memcpy(bytes+kEnvelopeBytes,p,n);busy_=true;submittedAt_=now;sentMode_=mode;sentSeq_=packet.seq;lastStatus_=-1;
  if(!check(esp_now_send(peer_,bytes,n+kEnvelopeBytes),"send")){busy_=false;return RadioSendResult::Error;}
  return RadioSendResult::Accepted;
}
void EspNow::poll(uint64_t now,Node* normal,Node* lr){
  if(!ready_)return;
  int status;while(xQueueReceive(tx_,&status,0)==pdTRUE){if(busy_&&!fault_){lastMode_=sentMode_;lastSeq_=sentSeq_;lastStatus_=status;busy_=false;}}
  // Never attribute a late send callback to another send. Stop RF on callback loss.
  if(busy_&&now>=submittedAt_&&now-submittedAt_>=1000){fault_=true;busy_=false;Serial.println("ESP-NOW CALLBACK TIMEOUT: reboot required");}
  Rx e;while(xQueueReceive(rx_,&e,0)==pdTRUE){if(fault_)continue;Node* node=e.mode==Mode::LR?lr:normal;if(node)node->receive(e.data,e.n,e.valid,e.rssi,e.at);}
}
int EspNow::macStatus(Mode m,uint32_t seq) const {return m==lastMode_&&seq==lastSeq_?lastStatus_:-1;}
void EspNow::report(Print& out) const {out.print("ESP-NOW MAC=");printMac(out,own_);out.print(" PEER=");if(peerKnown_)printMac(out,peer_);else out.print("UNSET");out.print(" CH=1 READY=");out.print(ready());out.print(" FAULT=");out.print(fault_);out.print(" TX_CAP_QDBM=");if(capKnown_)out.print(int(cap_));else out.print("unknown");out.print(" RX_DROPPED=");out.println(__atomic_load_n(&dropped_,__ATOMIC_RELAXED));}
bool EspNow::savePeer(const char* s){unsigned v[6];char tail;if(!wifi_||!s||strlen(s)!=17||sscanf(s,"%2x:%2x:%2x:%2x:%2x:%2x%c",v,v+1,v+2,v+3,v+4,v+5,&tail)!=6)return false;uint8_t b[6];for(int i=0;i<6;++i)b[i]=uint8_t(v[i]);if(!validPeer(b))return false;Preferences p;if(!p.begin("afp-survey-rf",false))return false;bool ok=p.putBytes("peer",b,6)==6;p.end();return ok;}
uint32_t loadGnssBaud(){Preferences p;uint32_t b=0;if(p.begin("afp-survey-rf",true)){b=p.getUInt("gnssbaud",0);p.end();}return b==9600||b==115200?b:0;}
bool loadLoraEnabled(){Preferences p;bool enabled=true;if(p.begin("afp-survey-rf",true)){enabled=p.getBool("loraenable",true);p.end();}return enabled;}
bool saveLoraEnabled(bool enabled){Preferences p;if(!p.begin("afp-survey-rf",false))return false;bool ok=p.putBool("loraenable",enabled)==1;p.end();return ok;}
bool saveGnssBaud(uint32_t b){if(b!=0&&b!=9600&&b!=115200)return false;Preferences p;if(!p.begin("afp-survey-rf",false))return false;bool ok=p.putUInt("gnssbaud",b)==4;p.end();return ok;}
} }
