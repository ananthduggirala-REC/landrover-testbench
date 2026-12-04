// =====================================================================
//  Land Robot — ESP32 #1  MOTOR NODE  (bench + robot firmware)
//  Board  : ESP32-WROOM-32 38-pin DevKit, Arduino-ESP32 core 3.x (IDF 5)
//  Pins   : Build Manual v4.0, Table 25 (unchanged, so the same wiring
//           carries from the bench to the robot on Monday)
//  Link   : USB serial 460800 baud. Telemetry = one JSON object per line.
//           Commands = plain text lines (see docs/PROTOCOL.md).
// =====================================================================
#include <Arduino.h>
#include "driver/pulse_cnt.h"

#define FW_VERSION "0.3.0"

// ---------------- build options ----------------
#define BENCH_BUILD          1     // 1 = lab bench (RPS, fans, LEDs, small BLDC)
#if BENCH_BUILD
  #define ALLOW_NO_RC        1     // host may arm in TEST mode without the radio
  #define REQUIRE_BUS_SENSE  0     // bench may run without the contactor / bus divider
#else
  #define ALLOW_NO_RC        0
  #define REQUIRE_BUS_SENSE  1
#endif

// ---------------- pin map (Manual v4.0 Table 25) ----------------
static const uint8_t PIN_RPWM[4] = {27, 13, 16, 18};   // FL, RL, FR, RR  (via 74HCT245 U1)
static const uint8_t PIN_LPWM[4] = {14,  4, 17, 19};
static const uint8_t PIN_ENC_A[4] = {34, 36, 32, 25};
static const uint8_t PIN_ENC_B[4] = {35, 39, 33, 26};
static const uint8_t PIN_EN      = 23;   // all drivers, via U2, 10k pull-down
static const uint8_t PIN_IBUS_RX = 22;   // FS-iA10B iBUS
static const uint8_t PIN_BUS     = 21;   // motor-bus alive (100k/27k divider), HIGH = power
static const uint8_t PIN_BUMPER  = 5;    // NC chain to GND, INPUT_PULLUP, HIGH = hit/broken
static const uint8_t PIN_STOP    = 15;   // from sensor node, 10k pull-down, HIGH = path clear
static const uint8_t PIN_LED     = 2;

static const char* CH_NAME[4] = {"FL", "RL", "FR", "RR"};

// ---------------- channel configuration ----------------
// DRV_HBRIDGE : BTS7960 (or 2 LEDs on RPWM/LPWM). duty>0 -> RPWM, duty<0 -> LPWM
// DRV_BLDC    : small BLDC with its own driver. RPWM pin = PWM speed, LPWM pin = DIR level
// ENC_QUAD    : A/B quadrature x4 ; ENC_PULSE : single FG/hall line on A, sign from command
enum DrvType { DRV_HBRIDGE, DRV_BLDC };
enum EncType { ENC_NONE, ENC_QUAD, ENC_PULSE };

struct ChanCfg { DrvType drv; EncType enc; float countsPerRev; };

#if BENCH_BUILD
// Bench: FL = fan on BTS7960 #1, RL = fan/lamp on BTS7960 #2,
//        FR = small BLDC with encoder, RR = 2 LEDs (fwd/rev) straight from U1
static ChanCfg CH[4] = {
  {DRV_HBRIDGE, ENC_NONE,  1.0f},
  {DRV_HBRIDGE, ENC_NONE,  1.0f},
  {DRV_BLDC,    ENC_PULSE, 6.0f},     // set to your BLDC's FG pulses per rev (CFG cpr 2 <n>)
  {DRV_HBRIDGE, ENC_NONE,  1.0f},
};
#else
static ChanCfg CH[4] = {             // RMCS-2083: 13 PPR x4 x 92 = 4784 counts/rev
  {DRV_HBRIDGE, ENC_QUAD, 4784.0f}, {DRV_HBRIDGE, ENC_QUAD, 4784.0f},
  {DRV_HBRIDGE, ENC_QUAD, 4784.0f}, {DRV_HBRIDGE, ENC_QUAD, 4784.0f},
};
#endif

// ---------------- parameters (CFG command can change) ----------------
struct Params {
  float wheelCirc  = 0.31416f;  // m, 100 mm wheel
  float track      = 0.53f;     // m, effective track (re-calibrate)
  float manualMax  = 0.60f;     // m/s MANUAL clamp
  float autoMax    = 0.50f;     // m/s AUTO clamp
  float wMax       = 1.2f;      // rad/s
  float slew       = 0.027f;    // duty per 10 ms tick
  float dutyMax    = 1.0f;      // global duty cap
  float kff        = 1.20f;     // duty per (m/s)  ~ 1 / no-load speed at 12.8 V
  float kp         = 0.80f;
  float ki         = 2.0f;
  float stallDuty  = 0.30f;     // encoder-based stall rule (bench placeholder)
  uint32_t stallMs = 500;
  uint32_t hostTimeoutMs = 500; // TEST / AUTO need host heartbeat
} P;

// ---------------- state ----------------
enum Mode { M_HOLD, M_MANUAL, M_AUTO, M_TEST };
static const char* MODE_NAME[4] = {"HOLD", "MANUAL", "AUTO", "TEST"};
Mode mode = M_HOLD;
bool armed = false;
bool enOut = false;
String fault = "";

float dutyCmd[4] = {0}, dutyOut[4] = {0}, target[4] = {0}, speed[4] = {0}, integ[4] = {0};
int64_t counts[4] = {0}, lastCounts[4] = {0};
uint32_t stallStart[4] = {0};
float hostV = 0, hostW = 0;
uint32_t lastHostMs = 0;

pcnt_unit_handle_t pcu[4] = {nullptr, nullptr, nullptr, nullptr};

// ---------------- iBUS ----------------
uint16_t rc[14];
uint32_t lastRcMs = 0;
bool rcOk() { return lastRcMs && (millis() - lastRcMs) < 150; }

void ibusPoll() {
  static uint8_t buf[32]; static uint8_t n = 0;
  while (Serial2.available()) {
    uint8_t b = Serial2.read();
    if (n == 0 && b != 0x20) continue;
    if (n == 1 && b != 0x40) { n = 0; continue; }
    buf[n++] = b;
    if (n == 32) {
      uint16_t sum = 0xFFFF;
      for (int i = 0; i < 30; i++) sum -= buf[i];
      if (sum == (uint16_t)(buf[30] | (buf[31] << 8))) {
        for (int c = 0; c < 14; c++) rc[c] = buf[2 + 2 * c] | ((buf[3 + 2 * c] & 0x0F) << 8);
        lastRcMs = millis();
      }
      n = 0;
    }
  }
}

// ---------------- encoders (IDF5 pulse_cnt, accumulating) ----------------
void encInit(int i) {
  if (CH[i].enc == ENC_NONE) return;
  pcnt_unit_config_t ucfg = {};
  ucfg.high_limit = 30000; ucfg.low_limit = -30000;
  ucfg.flags.accum_count = 1;
  if (pcnt_new_unit(&ucfg, &pcu[i]) != ESP_OK) { pcu[i] = nullptr; return; }
  pcnt_glitch_filter_config_t f = {}; f.max_glitch_ns = 1000;
  pcnt_unit_set_glitch_filter(pcu[i], &f);
  if (CH[i].enc == ENC_QUAD) {
    pcnt_chan_config_t a = {}; a.edge_gpio_num = PIN_ENC_A[i]; a.level_gpio_num = PIN_ENC_B[i];
    pcnt_chan_config_t b = {}; b.edge_gpio_num = PIN_ENC_B[i]; b.level_gpio_num = PIN_ENC_A[i];
    pcnt_channel_handle_t ca, cb;
    pcnt_new_channel(pcu[i], &a, &ca); pcnt_new_channel(pcu[i], &b, &cb);
    pcnt_channel_set_edge_action(ca, PCNT_CHANNEL_EDGE_ACTION_DECREASE, PCNT_CHANNEL_EDGE_ACTION_INCREASE);
    pcnt_channel_set_level_action(ca, PCNT_CHANNEL_LEVEL_ACTION_KEEP, PCNT_CHANNEL_LEVEL_ACTION_INVERSE);
    pcnt_channel_set_edge_action(cb, PCNT_CHANNEL_EDGE_ACTION_INCREASE, PCNT_CHANNEL_EDGE_ACTION_DECREASE);
    pcnt_channel_set_level_action(cb, PCNT_CHANNEL_LEVEL_ACTION_KEEP, PCNT_CHANNEL_LEVEL_ACTION_INVERSE);
  } else {
    pcnt_chan_config_t a = {}; a.edge_gpio_num = PIN_ENC_A[i]; a.level_gpio_num = -1;
    pcnt_channel_handle_t ca;
    pcnt_new_channel(pcu[i], &a, &ca);
    pcnt_channel_set_edge_action(ca, PCNT_CHANNEL_EDGE_ACTION_INCREASE, PCNT_CHANNEL_EDGE_ACTION_HOLD);
    pcnt_channel_set_level_action(ca, PCNT_CHANNEL_LEVEL_ACTION_KEEP, PCNT_CHANNEL_LEVEL_ACTION_KEEP);
  }
  pcnt_unit_add_watch_point(pcu[i], ucfg.high_limit);
  pcnt_unit_add_watch_point(pcu[i], ucfg.low_limit);
  pcnt_unit_enable(pcu[i]); pcnt_unit_clear_count(pcu[i]); pcnt_unit_start(pcu[i]);
}

int64_t pulseAccum[4] = {0};
int lastRawPulse[4] = {0};
void encRead(int i) {
  if (!pcu[i]) return;
  int v = 0; pcnt_unit_get_count(pcu[i], &v);
  if (CH[i].enc == ENC_QUAD) { counts[i] = v; return; }
  int d = v - lastRawPulse[i]; lastRawPulse[i] = v;          // pulse mode: sign from command
  pulseAccum[i] += (dutyOut[i] < 0) ? -d : d;
  counts[i] = pulseAccum[i];
}

// ---------------- outputs ----------------
const uint32_t PWM_FREQ = 20000; const uint8_t PWM_BITS = 10; const int PWM_MAX = (1 << PWM_BITS) - 1;

void outInit() {
  for (int i = 0; i < 4; i++) {
    ledcAttach(PIN_RPWM[i], PWM_FREQ, PWM_BITS); ledcWrite(PIN_RPWM[i], 0);
    if (CH[i].drv == DRV_HBRIDGE) { ledcAttach(PIN_LPWM[i], PWM_FREQ, PWM_BITS); ledcWrite(PIN_LPWM[i], 0); }
    else { pinMode(PIN_LPWM[i], OUTPUT); digitalWrite(PIN_LPWM[i], LOW); }
  }
  pinMode(PIN_EN, OUTPUT); digitalWrite(PIN_EN, LOW);
}

void writeDuty(int i, float d) {
  int v = (int)(fabsf(d) * PWM_MAX + 0.5f); if (v > PWM_MAX) v = PWM_MAX;
  if (CH[i].drv == DRV_HBRIDGE) {
    if (d >= 0) { ledcWrite(PIN_LPWM[i], 0); ledcWrite(PIN_RPWM[i], v); }   // never both non-zero
    else        { ledcWrite(PIN_RPWM[i], 0); ledcWrite(PIN_LPWM[i], v); }
  } else {
    digitalWrite(PIN_LPWM[i], d < 0 ? HIGH : LOW);
    ledcWrite(PIN_RPWM[i], v);
  }
}

// ---------------- safety gates ----------------
bool busAlive()  { return REQUIRE_BUS_SENSE ? digitalRead(PIN_BUS) == HIGH : true; }
bool bumperHit() { return digitalRead(PIN_BUMPER) == HIGH; }
bool pathClear() { return digitalRead(PIN_STOP) == HIGH; }
bool hostAlive() { return lastHostMs && (millis() - lastHostMs) < P.hostTimeoutMs; }
bool rcKill()    { return rcOk() && rc[4] < 1200; }                 // CH5 SWA

void disarm(const char* why) {
  armed = false;
  for (int i = 0; i < 4; i++) { dutyCmd[i] = 0; integ[i] = 0; }
  if (why && *why) fault = why;
}

// RC mode / arm handling (CH6 = mode, CH7 = ARM edge)
void rcLogic() {
  static bool lastArmSw = true;
  if (!rcOk()) {
    if (mode == M_MANUAL) { mode = M_HOLD; disarm(""); }
    return;
  }
  Mode want = rc[5] < 1300 ? M_HOLD : (rc[5] < 1700 ? M_MANUAL : M_AUTO);
  if (mode != M_TEST && want != mode) { mode = want; disarm(""); }
  bool armSw = rc[6] > 1500;
  bool sticksCentred = abs((int)rc[1] - 1500) < 60 && abs((int)rc[0] - 1500) < 60;
  if (armSw && !lastArmSw && mode != M_HOLD && sticksCentred && fault.length() == 0) armed = true;
  if (!armSw) armed = false;
  lastArmSw = armSw;
}

// ---------------- control ----------------
float clampf(float x, float lo, float hi) { return x < lo ? lo : (x > hi ? hi : x); }

void control(float dt) {
  for (int i = 0; i < 4; i++) {
    encRead(i);
    float rev = (counts[i] - lastCounts[i]) / CH[i].countsPerRev;
    lastCounts[i] = counts[i];
    speed[i] = 0.8f * speed[i] + 0.2f * (rev * P.wheelCirc / dt);   // m/s (filtered)
  }

  bool gatesOk = busAlive() && !bumperHit() && !rcKill() && fault.length() == 0;
  if ((mode == M_TEST || mode == M_AUTO) && !hostAlive()) gatesOk = false;
  if (mode == M_AUTO && !pathClear()) gatesOk = false;
  if (mode == M_HOLD) gatesOk = false;
  if (armed && bumperHit()) disarm("BUMPER");
  bool run = armed && gatesOk;

  float v = 0, w = 0;
  if (mode == M_MANUAL && rcOk()) {
    auto stick = [](int us) { int d = us - 1500; return abs(d) < 30 ? 0.0f : clampf(d / 500.0f, -1, 1); };
    v = stick(rc[1]) * P.manualMax; w = -stick(rc[0]) * P.wMax;
  } else if (mode == M_AUTO) {
    v = clampf(hostV, -P.autoMax, P.autoMax); w = clampf(hostW, -P.wMax, P.wMax);
  }
  float vl = v - w * P.track / 2, vr = v + w * P.track / 2;
  float tgt[4] = {vl, vl, vr, vr};

  for (int i = 0; i < 4; i++) {
    float d = 0;
    if (run) {
      if (mode == M_TEST) { d = dutyCmd[i]; target[i] = 0; }
      else {
        target[i] = tgt[i];
        d = P.kff * target[i];
        if (CH[i].enc != ENC_NONE) {
          float e = target[i] - speed[i];
          integ[i] = clampf(integ[i] + e * dt, -0.3f / P.ki, 0.3f / P.ki);
          d += P.kp * e + P.ki * integ[i];
        }
      }
    } else { target[i] = 0; integ[i] = 0; }
    d = clampf(d, -P.dutyMax, P.dutyMax);
    float step = clampf(d - dutyOut[i], -P.slew, P.slew);    // duty slew limit (CL5)
    dutyOut[i] = run ? dutyOut[i] + step : 0;                 // stop is immediate
    writeDuty(i, dutyOut[i]);

    // stall rule (encoder based; current-based rule lives in the power node)
    if (run && CH[i].enc != ENC_NONE && fabsf(dutyOut[i]) > P.stallDuty && fabsf(speed[i]) < 0.02f) {
      if (!stallStart[i]) stallStart[i] = millis();
      else if (millis() - stallStart[i] > P.stallMs) { char b[24]; snprintf(b, sizeof b, "STALL_%s", CH_NAME[i]); disarm(b); }
    } else stallStart[i] = 0;
  }
  enOut = run;
  digitalWrite(PIN_EN, run ? HIGH : LOW);
}

// ---------------- host commands ----------------
void ack(const char* what, bool ok) {
  Serial.printf("{\"n\":\"motor\",\"%s\":\"%s\"}\n", ok ? "ack" : "err", what);
}

void handleLine(char* line) {
  lastHostMs = millis();
  char cmd[12] = {0}; char a[16] = {0}; float x = 0, y = 0; int ch = 0;
  if (sscanf(line, "%11s", cmd) != 1) return;
  if (!strcmp(cmd, "HB")) return;
  if (!strcmp(cmd, "STOP")) { mode = M_HOLD; disarm(""); ack("STOP", true); return; }
  if (!strcmp(cmd, "MODE") && sscanf(line, "%*s %15s", a) == 1) {
    Mode m = M_HOLD;
    if (!strcmp(a, "MANUAL")) m = M_MANUAL; else if (!strcmp(a, "AUTO")) m = M_AUTO; else if (!strcmp(a, "TEST")) m = M_TEST;
    if (rcOk() && m != M_TEST && m != M_HOLD) { ack("MODE needs RC switch", false); return; }
    mode = m; disarm(""); ack(MODE_NAME[m], true); return;
  }
  if (!strcmp(cmd, "ARM") && sscanf(line, "%*s %d", &ch) == 1) {
    if (!ch) { disarm(""); ack("ARM 0", true); return; }
    bool hostMayArm = (mode == M_TEST || mode == M_AUTO) && (ALLOW_NO_RC || rcOk());
    if (rcOk() && mode != M_TEST) hostMayArm = false;        // radio owns ARM outside TEST
    if (!hostMayArm || fault.length()) { ack("ARM refused", false); return; }
    armed = true; ack("ARM 1", true); return;
  }
  if (!strcmp(cmd, "DUTY") && sscanf(line, "%*s %d %f", &ch, &x) == 2 && ch >= 0 && ch < 4) {
    dutyCmd[ch] = clampf(x, -1, 1); return;
  }
  if (!strcmp(cmd, "DUTYALL")) {
    float d[4]; if (sscanf(line, "%*s %f %f %f %f", &d[0], &d[1], &d[2], &d[3]) == 4)
      for (int i = 0; i < 4; i++) dutyCmd[i] = clampf(d[i], -1, 1);
    return;
  }
  if (!strcmp(cmd, "VEL") && sscanf(line, "%*s %f %f", &x, &y) == 2) { hostV = x; hostW = y; return; }
  if (!strcmp(cmd, "CLEAR")) { fault = ""; ack("CLEAR", true); return; }
  if (!strcmp(cmd, "ZERO")) { for (int i = 0; i < 4; i++) { if (pcu[i]) pcnt_unit_clear_count(pcu[i]); counts[i] = lastCounts[i] = pulseAccum[i] = 0; lastRawPulse[i] = 0; } ack("ZERO", true); return; }
  if (!strcmp(cmd, "CFG") && sscanf(line, "%*s %15s %f", a, &x) == 2) {
    bool ok = true;
    if (!strcmp(a, "kp")) P.kp = x; else if (!strcmp(a, "ki")) P.ki = x; else if (!strcmp(a, "kff")) P.kff = x;
    else if (!strcmp(a, "slew")) P.slew = x; else if (!strcmp(a, "dmax")) P.dutyMax = clampf(x, 0, 1);
    else if (!strcmp(a, "track")) P.track = x; else if (!strcmp(a, "circ")) P.wheelCirc = x;
    else if (!strcmp(a, "manual")) P.manualMax = x; else if (!strcmp(a, "auto")) P.autoMax = x;
    else if (!strcmp(a, "cpr") && sscanf(line, "%*s %*s %d %f", &ch, &y) == 2 && ch >= 0 && ch < 4 && y > 0) CH[ch].countsPerRev = y;
    else ok = false;
    ack(a, ok); return;
  }
  ack(cmd, false);
}

void serialPoll() {
  static char buf[96]; static uint8_t n = 0;
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') { if (n) { buf[n] = 0; handleLine(buf); n = 0; } }
    else if (n < sizeof(buf) - 1) buf[n++] = c;
  }
}

// ---------------- telemetry ----------------
void telemetry() {
  char out[640]; int k = 0;
  k += snprintf(out + k, sizeof out - k,
    "{\"n\":\"motor\",\"fw\":\"%s\",\"bench\":%d,\"t\":%lu,\"mode\":\"%s\",\"arm\":%d,\"en\":%d,"
    "\"bus\":%d,\"stop\":%d,\"bmp\":%d,\"rc\":%d,\"kill\":%d,\"hb\":%d,\"fault\":\"%s\",\"ch\":[",
    FW_VERSION, BENCH_BUILD, (unsigned long)millis(), MODE_NAME[mode], armed, enOut,
    digitalRead(PIN_BUS), pathClear(), bumperHit(), rcOk(), rcKill(), hostAlive(), fault.c_str());
  for (int c = 0; c < 10; c++) k += snprintf(out + k, sizeof out - k, "%s%u", c ? "," : "", rcOk() ? rc[c] : 0);
  k += snprintf(out + k, sizeof out - k, "],\"w\":[");
  for (int i = 0; i < 4; i++)
    k += snprintf(out + k, sizeof out - k, "%s[%.3f,%.3f,%.3f,%ld]", i ? "," : "",
                  dutyOut[i], target[i], speed[i], (long)counts[i]);
  k += snprintf(out + k, sizeof out - k, "]}\n");
  Serial.write(out, k);
}

// ---------------- main ----------------
void setup() {
  Serial.begin(460800);
  Serial2.begin(115200, SERIAL_8N1, PIN_IBUS_RX, -1);
  pinMode(PIN_BUS, INPUT); pinMode(PIN_BUMPER, INPUT_PULLUP); pinMode(PIN_STOP, INPUT);
  pinMode(PIN_LED, OUTPUT);
  outInit();
  for (int i = 0; i < 4; i++) encInit(i);
  Serial.printf("{\"n\":\"motor\",\"boot\":\"%s\",\"bench\":%d}\n", FW_VERSION, BENCH_BUILD);
}

void loop() {
  static uint32_t tCtl = micros(), tTel = millis(), tLed = millis();
  serialPoll(); ibusPoll();
  uint32_t now = micros();
  if (now - tCtl >= 10000) { float dt = (now - tCtl) * 1e-6f; tCtl = now; rcLogic(); control(dt); }
  if (millis() - tTel >= 50) { tTel = millis(); telemetry(); }
  // LED: off = HOLD, slow = disarmed, fast = armed, solid = fault
  uint32_t per = fault.length() ? 0 : (mode == M_HOLD ? 0 : (armed ? 150 : 600));
  if (per == 0) digitalWrite(PIN_LED, fault.length() ? HIGH : LOW);
  else if (millis() - tLed >= per) { tLed = millis(); digitalWrite(PIN_LED, !digitalRead(PIN_LED)); }
}
