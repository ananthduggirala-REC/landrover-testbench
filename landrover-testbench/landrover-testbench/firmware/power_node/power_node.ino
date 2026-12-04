// =====================================================================
//  Land Robot — ESP32 #3  POWER NODE  (bench trial of current-sense option B)
//  Reads the four BTS7960 IS outputs on ADC1, the motor-bus voltage, and
//  runs the current-limit trip rules of Manual v4.0 Section 5.15.
//  OK output is HIGH only while healthy, so a dead node also opens the
//  path it guards (bench: green LED / later: MOSFET in the coil loop).
// =====================================================================
#include <Arduino.h>

#define FW_VERSION "0.3.0"

static const uint8_t PIN_IS[4]  = {32, 33, 34, 35};   // FL, RL, FR, RR  (2.2k series + 1N5819 clamp)
static const uint8_t PIN_VBUS   = 36;                 // 100k / 22k divider
static const uint8_t PIN_OK     = 25;                 // HIGH = healthy (green LED / coil-loop MOSFET)
static const uint8_t PIN_TRIPLED= 26;                 // red LED = tripped
static const uint8_t PIN_LED    = 2;
static const char* CH_NAME[4] = {"FL", "RL", "FR", "RR"};

// ---------------- limits (robot values; bench overrides via CFG) ----------------
float iPeak   = 10.0f;     // A per channel, allowed for tPeakMs
float iCont   = 6.5f;      // A per channel, long term
float iTotal  = 36.0f;     // A, all channels
uint32_t tPeakMs = 3000;
float gainVperA[4] = {0.1176f, 0.1176f, 0.1176f, 0.1176f};   // 1 kOhm / 8500 ; calibrate (CL2)
float offsetMv[4]  = {0, 0, 0, 0};
float vbusRatio    = (100.0f + 22.0f) / 22.0f;

// ---------------- state ----------------
float amps[4] = {0}, mv[4] = {0}, vbus = 0;
uint32_t overCont[4] = {0}, overPeak[4] = {0}, overTot = 0;
String trip = "";

void doTrip(const char* why) { if (trip.length() == 0) trip = why; }

void sample() {
  for (int i = 0; i < 4; i++) {
    uint32_t acc = 0;
    for (int s = 0; s < 16; s++) acc += analogReadMilliVolts(PIN_IS[i]);   // averages over PWM periods
    float m = acc / 16.0f - offsetMv[i];
    mv[i] = 0.7f * mv[i] + 0.3f * m;
    amps[i] = mv[i] > 0 ? (mv[i] / 1000.0f) / gainVperA[i] : 0;   // ~ high-side (battery-side) current
  }
  vbus = analogReadMilliVolts(PIN_VBUS) / 1000.0f * vbusRatio;
}

void rules() {
  uint32_t now = millis(); float tot = 0;
  for (int i = 0; i < 4; i++) {
    tot += amps[i];
    // hard ceiling: 1.2 x peak for 100 ms
    if (amps[i] > 1.2f * iPeak) { if (!overPeak[i]) overPeak[i] = now; else if (now - overPeak[i] > 100) { char b[24]; snprintf(b, sizeof b, "PEAK_%s", CH_NAME[i]); doTrip(b); } }
    else overPeak[i] = 0;
    // above continuous for longer than the peak window
    if (amps[i] > iCont) { if (!overCont[i]) overCont[i] = now; else if (now - overCont[i] > tPeakMs) { char b[24]; snprintf(b, sizeof b, "CONT_%s", CH_NAME[i]); doTrip(b); } }
    else overCont[i] = 0;
  }
  if (tot > iTotal) { if (!overTot) overTot = now; else if (now - overTot > 1000) doTrip("TOTAL"); } else overTot = 0;
  bool ok = trip.length() == 0;
  digitalWrite(PIN_OK, ok ? HIGH : LOW);
  digitalWrite(PIN_TRIPLED, ok ? LOW : HIGH);
}

void handleLine(char* line) {
  char cmd[12] = {0}, a[16] = {0}; float x = 0; int ch = 0;
  if (sscanf(line, "%11s", cmd) != 1 || !strcmp(cmd, "HB")) return;
  if (!strcmp(cmd, "RESET")) { trip = ""; Serial.println("{\"n\":\"power\",\"ack\":\"RESET\"}"); return; }
  if (!strcmp(cmd, "ZERO")) {   // no load on any driver: store IS offsets
    for (int i = 0; i < 4; i++) { uint32_t acc = 0; for (int s = 0; s < 64; s++) acc += analogReadMilliVolts(PIN_IS[i]); offsetMv[i] = acc / 64.0f; }
    Serial.println("{\"n\":\"power\",\"ack\":\"ZERO\"}"); return;
  }
  if (!strcmp(cmd, "CFG") && sscanf(line, "%*s %15s %f", a, &x) == 2) {
    bool ok = true;
    if (!strcmp(a, "ipeak")) iPeak = x; else if (!strcmp(a, "icont")) iCont = x;
    else if (!strcmp(a, "itotal")) iTotal = x; else if (!strcmp(a, "tpeak")) tPeakMs = (uint32_t)x;
    else if (!strcmp(a, "vratio")) vbusRatio = x;
    else if (!strcmp(a, "gain") && sscanf(line, "%*s %*s %d %f", &ch, &x) == 2 && ch >= 0 && ch < 4 && x > 0) gainVperA[ch] = x;
    else ok = false;
    Serial.printf("{\"n\":\"power\",\"%s\":\"%s\"}\n", ok ? "ack" : "err", a); return;
  }
  Serial.printf("{\"n\":\"power\",\"err\":\"%s\"}\n", cmd);
}

void serialPoll() {
  static char buf[64]; static uint8_t n = 0;
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') { if (n) { buf[n] = 0; handleLine(buf); n = 0; } }
    else if (n < sizeof(buf) - 1) buf[n++] = c;
  }
}

void setup() {
  Serial.begin(460800);
  analogReadResolution(12);
  for (int i = 0; i < 4; i++) analogSetPinAttenuation(PIN_IS[i], ADC_11db);
  analogSetPinAttenuation(PIN_VBUS, ADC_11db);
  pinMode(PIN_OK, OUTPUT); pinMode(PIN_TRIPLED, OUTPUT); pinMode(PIN_LED, OUTPUT);
  Serial.printf("{\"n\":\"power\",\"boot\":\"%s\"}\n", FW_VERSION);
}

void loop() {
  static uint32_t tS = 0, tT = 0;
  serialPoll();
  if (millis() - tS >= 10) { tS = millis(); sample(); rules(); }
  if (millis() - tT >= 50) {
    tT = millis();
    digitalWrite(PIN_LED, !digitalRead(PIN_LED));
    Serial.printf("{\"n\":\"power\",\"fw\":\"%s\",\"t\":%lu,\"ok\":%d,\"trip\":\"%s\",\"i\":[%.3f,%.3f,%.3f,%.3f],"
                  "\"mv\":[%.0f,%.0f,%.0f,%.0f],\"vbus\":%.2f,\"lim\":[%.2f,%.2f,%.1f,%lu]}\n",
                  FW_VERSION, (unsigned long)millis(), trip.length() == 0, trip.c_str(),
                  amps[0], amps[1], amps[2], amps[3], mv[0], mv[1], mv[2], mv[3], vbus,
                  iPeak, iCont, iTotal, (unsigned long)tPeakMs);
  }
}
