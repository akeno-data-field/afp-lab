#include <Arduino.h>
#include <WiFi.h>
#include <Adafruit_NeoPixel.h>
#include <esp_system.h>

// Change to 1,2,3 for chamber DUTs. Keep firmware settings otherwise identical.
constexpr int DEVICE_ID=4;
constexpr int HEARTBEAT_PIN=26, RGB_PIN=27;
// Bench diagnostics: keep LEDs visible. Set false for all DUTs during precision power tests.
constexpr bool STATUS_LED=true;
constexpr uint32_t PHASE_MS=60000, HEARTBEAT_MS=500;
constexpr uint32_t EXPECTED=0x65CBD6D6u;
Adafruit_NeoPixel pixel(1,RGB_PIN,NEO_GRB+NEO_KHZ800);
volatile uint32_t resultSink=0;
volatile uint32_t computeSeed=0x12345678u; // runtime read prevents constant folding/hoisting
uint32_t phaseStart=0,lastHeartbeat=0,blocks=0;
bool cpu=false,hb=false,fault=false;

void statusLED(uint8_t r,uint8_t g,uint8_t b){
  if(STATUS_LED) pixel.setPixelColor(0,pixel.Color(r,g,b));
  else pixel.clear();
  pixel.show();
}
void workloadLED(){
  // Same nominal intensity, but colors can still differ in power consumption.
  if(cpu) statusLED(0,0,16); // CPU: blue
  else statusLED(0,16,0);   // IDLE: green
}
uint32_t computeBlock(){
  uint32_t x=computeSeed;
  for(int n=0;n<10000;n++){x^=x<<13;x^=x>>17;x^=x<<5;}
  resultSink=x;return x;
}
void phaseReport(){
  Serial.printf("DUT%d,%lu,%s,blocks=%lu,result=%08lX\n",DEVICE_ID,(unsigned long)millis(),cpu?"CPU":"IDLE",(unsigned long)blocks,(unsigned long)resultSink);
}
void setup(){
  pinMode(HEARTBEAT_PIN,OUTPUT);digitalWrite(HEARTBEAT_PIN,LOW);
  pinMode(32,INPUT); // reserved; no pullup and no connection yet
  Serial.begin(115200);
  pixel.begin();statusLED(12,6,0); // BOOT: amber
  WiFi.mode(WIFI_OFF);
  setCpuFrequencyMhz(240);
  Serial.printf("DUT%d,BOOT,reset=%d,cpu_mhz=%lu,status_led=%s\n",DEVICE_ID,int(esp_reset_reason()),(unsigned long)getCpuFrequencyMhz(),STATUS_LED?"ON":"OFF");
  if(computeBlock()!=EXPECTED){fault=true;statusLED(16,0,0);Serial.println("SELF_CHECK_FAIL");return;}
  // READY signal is generated here; external receiver not part of v0.1.
  hb=true;digitalWrite(HEARTBEAT_PIN,HIGH);lastHeartbeat=millis();
  Serial.printf("DUT%d,READY,%lu\n",DEVICE_ID,(unsigned long)millis());
  statusLED(0,16,0);
  uint32_t until=millis();
  while(millis()-until<1000){
    if(millis()-lastHeartbeat>=HEARTBEAT_MS){lastHeartbeat=millis();hb=!hb;digitalWrite(HEARTBEAT_PIN,hb);}
    delay(1);
  }
  workloadLED();
  phaseStart=millis();phaseReport();
}
void loop(){
  if(fault){digitalWrite(HEARTBEAT_PIN,LOW);delay(100);return;}
  uint32_t t=millis();
  if(t-lastHeartbeat>=HEARTBEAT_MS){lastHeartbeat=t;hb=!hb;digitalWrite(HEARTBEAT_PIN,hb);}
  if(t-phaseStart>=PHASE_MS){
    Serial.printf("DUT%d,END_%s,blocks=%lu\n",DEVICE_ID,cpu?"CPU":"IDLE",(unsigned long)blocks);
    cpu=!cpu;blocks=0;phaseStart=t;workloadLED();phaseReport();
  }
  if(cpu){
    // Short chunks permit heartbeat and RTOS watchdog servicing.
    for(int n=0;n<16;n++){
      if(computeBlock()!=EXPECTED){fault=true;digitalWrite(HEARTBEAT_PIN,LOW);Serial.println("SELF_CHECK_FAIL");statusLED(16,0,0);break;}
      blocks++;
    }
    delay(1);
  }else delay(5);
}
