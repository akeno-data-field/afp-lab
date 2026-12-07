// ATOM Lite / Arduino ESP32 3.3.x (ESP-IDF 5.5). Separate survey firmware.
// No Wi-Fi AP association, no changes to E220, no automatic flash formatting.
#include <Arduino.h>
#include <WiFi.h>
#include <esp_now.h>
#include <esp_err.h>
#include <esp_wifi.h>
#include <esp_system.h>
#include <esp32-hal-rgb-led.h>
#include <LittleFS.h>
#include <Preferences.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include "SurveyWire.h"
#include <stdio.h>
#include <string.h>

using namespace esp_survey;
static constexpr uint8_t kChannel=1, kButton=39, kLed=27;
static constexpr uint32_t kInterval=2000, kTimeout=1500, kAttempts=20;
static constexpr size_t kMaxRecords=1000;
static const char kPath[]="/espnow-survey-v1.csv";
static const char kHeader[]="boot_id,session_id,point_id,seq,mode,elapsed_ms,channel,tx_cap_qdbm,result,mac_status,uplink_rssi_dbm,downlink_rssi_dbm,rtt_ms,fixed_boot_id\n";
static uint8_t ownMac[6], peerMac[6];
static bool fixedRole=false, configured=false, radioReady=false, mounted=false, logOK=false;
static bool running=false, pending=false, stopping=false, txBusy=false, fault=false;
static uint32_t bootId, sessionId, pointId=0, seq, started, sentAt, nextAt, txAt;
static int8_t txCap=0;
static bool txCapKnown=false;
static int macStatus=-1; // -1 unknown, 0 fail, 1 MAC ACK, not application success
static bool gotReply=false;
static Frame probe{}, reply{};
static int8_t downRssi=kUnknownRssi;
static uint32_t replyAt;
static size_t records=0;
struct Received { uint8_t src[6]; Frame frame; int8_t rssi; uint32_t at; };
struct Sent { int status; };
static QueueHandle_t rxQ=nullptr, txQ=nullptr;
static uint32_t lastRxSession=0,lastRxSeq=0;

uint32_t randomNonzero() { uint32_t n=esp_random(); return n?n:1; }
bool reached(uint32_t now,uint32_t at) { return static_cast<int32_t>(now-at)>=0; }
void printMac(const uint8_t* a) {
    Serial.printf("%02X:%02X:%02X:%02X:%02X:%02X",a[0],a[1],a[2],a[3],a[4],a[5]);
}
bool validMac(const uint8_t* a) {
    bool nonzero=false; for(int i=0;i<6;++i) nonzero|=a[i]!=0;
    return nonzero && !(a[0]&1) && memcmp(a,ownMac,6)!=0;
}
bool parseMac(const char* s,uint8_t* a) {
    unsigned x[6]; char tail;
    if(strlen(s)!=17 || sscanf(s,"%2x:%2x:%2x:%2x:%2x:%2x%c",&x[0],&x[1],&x[2],&x[3],&x[4],&x[5],&tail)!=6) return false;
    for(int i=0;i<6;++i) a[i]=static_cast<uint8_t>(x[i]);
    return validMac(a);
}
void onReceive(const esp_now_recv_info_t* info,const uint8_t* data,int len) {
    Received e{};
    if(!info || !info->src_addr || !data || len<0 || !decode(data,size_t(len),e.frame)) return;
    memcpy(e.src,info->src_addr,6);
    e.rssi=info->rx_ctrl && info->rx_ctrl->rssi<=0?info->rx_ctrl->rssi:kUnknownRssi;
    e.at=millis();
    xQueueSend(rxQ,&e,0); // No I/O, allocation or transmission in Wi-Fi task.
}
void onSend(const esp_now_send_info_t*,esp_now_send_status_t status) {
    Sent e{status==ESP_NOW_SEND_SUCCESS?1:0}; xQueueSend(txQ,&e,0);
}
bool check(esp_err_t e,const char* name) {
    if(e==ESP_OK) return true;
    Serial.printf("ERROR %s: %s (%d)\n",name,esp_err_to_name(e),int(e)); return false;
}
bool rate(uint8_t mode) {
    esp_now_rate_config_t r{};
    r.phymode=mode==kLR?WIFI_PHY_MODE_LR:WIFI_PHY_MODE_11B;
    r.rate=mode==kLR?WIFI_PHY_RATE_LORA_250K:WIFI_PHY_RATE_1M_L;
    return check(esp_now_set_peer_rate_config(peerMac,&r),"peer rate");
}
// Exactly one outstanding send; never attribute a late MAC callback to a new probe.
bool sendFrame(const Frame& f,uint32_t now) {
    if(txBusy || !rate(f.mode)) return false;
    uint8_t bytes[kSize]; encode(f,bytes);
    txBusy=true; txAt=now;
    if(!check(esp_now_send(peerMac,bytes,sizeof(bytes)),"send")) {txBusy=false; return false;}
    return true;
}
bool startRadio() {
    WiFi.persistent(false);
    WiFi.setAutoReconnect(false);
    if(!WiFi.mode(WIFI_STA)) return false;
    WiFi.disconnect(false,false);
    if(!check(esp_wifi_get_mac(WIFI_IF_STA,ownMac),"MAC")) return false;
    if(!check(esp_wifi_set_protocol(WIFI_IF_STA,WIFI_PROTOCOL_11B|WIFI_PROTOCOL_11G|WIFI_PROTOCOL_11N|WIFI_PROTOCOL_LR),"protocol") ||
       !check(esp_wifi_set_ps(WIFI_PS_NONE),"power save") ||
       !check(esp_wifi_set_channel(kChannel,WIFI_SECOND_CHAN_NONE),"channel")) return false;
    uint8_t primary; wifi_second_chan_t secondary;
    if(!check(esp_wifi_get_channel(&primary,&secondary),"read channel") || primary!=kChannel) return false;
    txCapKnown=esp_wifi_get_max_tx_power(&txCap)==ESP_OK; // cap, not RF measurement
    return true;
}
bool startPeer() {
    if(!validMac(peerMac)) return false;
    rxQ=xQueueCreate(8,sizeof(Received)); txQ=xQueueCreate(4,sizeof(Sent));
    if(!rxQ || !txQ) return false;
    if(!check(esp_now_init(),"esp_now_init")) return false;
    esp_now_peer_info_t p{}; memcpy(p.peer_addr,peerMac,6); p.channel=kChannel; p.ifidx=WIFI_IF_STA; p.encrypt=false;
    if(!check(esp_now_add_peer(&p),"add peer") || !rate(kNormal) || !rate(kLR) || !rate(kNormal)) return false;
    return check(esp_now_register_recv_cb(onReceive),"receive callback") && check(esp_now_register_send_cb(onSend),"send callback");
}
bool inspectLog() {
    records=0;
    if(!mounted) return false;
    if(!LittleFS.exists(kPath)) return true;
    File f=LittleFS.open(kPath,"r"); if(!f) return false;
    for(size_t i=0;i<sizeof(kHeader)-1;++i) if(f.read()!=kHeader[i]) {f.close();return false;}
    size_t chars=0,commas=0;
    while(f.available()) {
        int c=f.read(); if(c<0){f.close();return false;}
        if(c=='\n'){if(!chars || commas!=13 || ++records>kMaxRecords){f.close();return false;}chars=commas=0;}
        else {if(++chars>=250){f.close();return false;}if(c==',')++commas;}
    }
    f.close(); return chars==0;
}
bool append(const char* s,size_t n) {
    File f=LittleFS.open(kPath,"a"); if(!f) return false;
    size_t before=f.size(),w=f.write(reinterpret_cast<const uint8_t*>(s),n); f.flush();f.close();
    File v=LittleFS.open(kPath,"r"); bool ok=v && v.size()==before+n; if(v)v.close(); return w==n&&ok;
}
void finishPoint(const char* reason) {
    running=pending=stopping=false;
    Serial.printf("POINT END %lu %s (session=%lu; stored=%u)\n",(unsigned long)pointId,reason,(unsigned long)sessionId,unsigned(records));
}
void record(const char* result) {
    char up[8]={},down[8]={},rtt[16]={},fb[16]={},cap[8]={},ms[4]={};
    if(txCapKnown) snprintf(cap,sizeof cap,"%d",int(txCap));
    if(macStatus>=0) snprintf(ms,sizeof ms,"%d",macStatus);
    if(gotReply) {
        if(reply.uplink!=kUnknownRssi) snprintf(up,sizeof up,"%d",int(reply.uplink));
        if(downRssi!=kUnknownRssi) snprintf(down,sizeof down,"%d",int(downRssi));
        snprintf(rtt,sizeof rtt,"%lu",(unsigned long)(replyAt-sentAt));
        snprintf(fb,sizeof fb,"%lu",(unsigned long)reply.fixedBoot);
    }
    char row[250]; int n=snprintf(row,sizeof row,"%lu,%lu,%lu,%lu,%s,%lu,%u,%s,%s,%s,%s,%s,%s,%s\n",
      (unsigned long)bootId,(unsigned long)sessionId,(unsigned long)pointId,(unsigned long)seq,
      probe.mode==kLR?"esp_now_lr":"esp_now",(unsigned long)(sentAt-started),unsigned(kChannel),cap,result,ms,up,down,rtt,fb);
    if(n<=0 || size_t(n)>=sizeof row || !append(row,size_t(n))) {logOK=false;finishPoint("WRITE_ERROR");return;}
    ++records; Serial.print(row); pending=false;
    if(stopping || fault || seq>=kAttempts || records>=kMaxRecords) finishPoint(fault?"RADIO_FAULT":seq==kAttempts?"COMPLETE":"PARTIAL");
}
void startPoint(uint32_t now) {
    if(running || txBusy || fault || !radioReady || !logOK || fixedRole || records+kAttempts>kMaxRecords || pointId==UINT32_MAX) {
        Serial.println("START REFUSED: check ?; D exports saved records.");return;
    }
    if(!LittleFS.exists(kPath) && !append(kHeader,sizeof(kHeader)-1)) {logOK=false;return;}
    ++pointId; sessionId=randomNonzero(); seq=0; started=nextAt=now; running=true; stopping=false;
    Serial.printf("POINT START %lu session=%lu: stay still for 20 attempts\n",(unsigned long)pointId,(unsigned long)sessionId);
}
void tick(uint32_t now) {
    Sent s;
    while(xQueueReceive(txQ,&s,0)==pdTRUE) {if(txBusy){txBusy=false;if(pending)macStatus=s.status;}}
    Received e;
    while(xQueueReceive(rxQ,&e,0)==pdTRUE) {
        if(memcmp(e.src,peerMac,6)!=0) continue;
        if(fixedRole && e.frame.kind==kProbe && !txBusy && !fault &&
           (e.frame.session!=lastRxSession || e.frame.seq!=lastRxSeq)) {
            Frame f=e.frame; f.kind=kReply;f.fixedBoot=bootId;f.uplink=e.rssi;
            if(sendFrame(f,now)){lastRxSession=f.session;lastRxSeq=f.seq;}
        } else if(!fixedRole && pending && !gotReply && matches(e.frame,probe) &&
                  uint32_t(e.at-sentAt)<=kTimeout) {
            reply=e.frame;downRssi=e.rssi;replyAt=e.at;gotReply=true;
        }
    }
    if(txBusy && uint32_t(now-txAt)>kTimeout) {fault=true;Serial.println("ERROR: no send callback; reboot before further RF");txBusy=false;}
    if(fixedRole || !running) return;
    if(pending && ((!txBusy && gotReply) || uint32_t(now-sentAt)>=kTimeout)) {
        if(txBusy) {fault=true;txBusy=false;}
        record(gotReply?"SUCCESS":fault?"CALLBACK_TIMEOUT":"TIMEOUT");
    }
    if(!running || pending) return;
    if(stopping || fault) {finishPoint("PARTIAL");return;}
    if(!reached(now,nextAt)) return;
    ++seq; probe={kProbe,uint8_t(seq%2?kNormal:kLR),sessionId,seq,0,kUnknownRssi};
    sentAt=now;nextAt=now+kInterval;macStatus=-1;gotReply=false;downRssi=kUnknownRssi;pending=true;
    if(!sendFrame(probe,now)) record("LOCAL_ERROR");
}
void dump() {
    if(running){Serial.println("Stop first.");return;}
    Serial.println("=== CSV BEGIN ==="); File f=LittleFS.open(kPath,"r");
    if(f){while(f.available()){int c=f.read();if(c<0)break;Serial.write(uint8_t(c));}f.close();}
    else if(mounted&&!LittleFS.exists(kPath))Serial.print(kHeader);
    else Serial.println("ERROR: no readable log");
    Serial.println("=== CSV END ===");
}
void status() {
    Serial.print("MAC=");printMac(ownMac);Serial.printf(" role=%s peer=",configured?(fixedRole?"FIXED":"MOBILE"):"UNCONFIGURED");printMac(peerMac);
    Serial.printf(" channel=%u tx_cap_qdbm=%d known=%d radio=%d fault=%d storage=%d records=%u point=%lu boot=%lu\n",unsigned(kChannel),int(txCap),int(txCapKnown),int(radioReady),int(fault),int(logOK),unsigned(records),(unsigned long)pointId,(unsigned long)bootId);
    Serial.println("F <peer MAC> / M <peer MAC>: save role + peer, reboot; R/button start; S/button stop; D dump; C clear this CSV; ? status");
}
void command(const char* line,uint32_t now) {
    if((line[0]=='F'||line[0]=='M') && line[1]==' ') {
        if(running||txBusy){Serial.println("Stop before configuring.");return;}
        uint8_t mac[6];if(!parseMac(line+2,mac)){Serial.println("Invalid peer MAC");return;}
        // Store role and address in one NVS blob, separate from AFP/E220 settings.
        uint8_t config[7];config[0]=line[0]=='F'?1:2;memcpy(config+1,mac,6);
        Preferences p; if(!p.begin("afp-espnow",false)){Serial.println("NVS error");return;}
        bool ok=p.putBytes("peer",config,sizeof config)==sizeof config;p.end();
        if(ok){Serial.println("SAVED; rebooting");Serial.flush();delay(100);ESP.restart();}else Serial.println("NVS error");return;
    }
    if(strcmp(line,"R")==0) startPoint(now);
    else if(strcmp(line,"S")==0) {if(running)stopping=true;}
    else if(strcmp(line,"D")==0) dump();
    else if(strcmp(line,"C")==0) {
        if(!running && mounted){if(LittleFS.exists(kPath)&&!LittleFS.remove(kPath)){logOK=false;Serial.println("Clear failed");}else {logOK=inspectLog();Serial.println("CSV cleared (ESP-NOW only)");}}
    } else if(strcmp(line,"FORMAT")==0) {
        // Explicit initialization only after backing up other sketches data.
        if(running || mounted) Serial.println("FORMAT refused: mounted or recording");
        else { mounted=LittleFS.begin(true);logOK=inspectLog();Serial.println(logOK?"FILESYSTEM READY":"FORMAT failed"); }
    } else if(strcmp(line,"?")==0) status();
}
void serialTick(uint32_t now) {
    static char line[64];static size_t n=0;static bool overflow=false;
    for(int i=0;i<64&&Serial.available();++i){int c=Serial.read();if(c=='\r'||c=='\n'){if(n&&!overflow){line[n]=0;command(line,now);}n=0;overflow=false;}else if(n<sizeof(line)-1)line[n++]=char(c);else overflow=true;}
}
void setup() {
    Serial.begin(115200);pinMode(kButton,INPUT);bootId=randomNonzero();
    bool wifiOK=startRadio();
    Preferences p;if(p.begin("afp-espnow",true)){uint8_t b[7];if(p.getBytesLength("peer")==sizeof b&&p.getBytes("peer",b,sizeof b)==sizeof b&&(b[0]==1||b[0]==2)){memcpy(peerMac,b+1,6);fixedRole=b[0]==1;configured=validMac(peerMac);}p.end();}
    radioReady=wifiOK&&configured&&startPeer();
    mounted=LittleFS.begin(false);logOK=inspectLog();
    Serial.println("AFP ESP-NOW survey v0.1 experimental; normal 1 Mbps / LR 250 kbps. No automatic TX on mobile.");
    if(!mounted)Serial.println("LittleFS unavailable; no auto-format. Initialize separately only after preserving data.");
    status();
}
void loop() {
    uint32_t now=millis();serialTick(now);
    static bool raw=digitalRead(kButton)==LOW,stable=raw;static uint32_t changed=0;
    bool pressed=digitalRead(kButton)==LOW;if(pressed!=raw){raw=pressed;changed=now;}
    if(raw!=stable&&uint32_t(now-changed)>=50){stable=raw;if(stable&&!fixedRole){if(running)stopping=true;else startPoint(now);}}
    if(radioReady)tick(now);
    static uint32_t prev=UINT32_MAX;uint32_t rgb=!radioReady||fault||(!fixedRole&&!logOK)?0x200000:fixedRole?0x002020:running?0x002000:0x000020;
    if(rgb!=prev){rgbLedWrite(kLed,(rgb>>16)&255,(rgb>>8)&255,rgb&255);prev=rgb;}
    delay(1);
}
