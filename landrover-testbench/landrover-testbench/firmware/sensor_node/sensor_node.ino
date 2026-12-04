// =====================================================================
//  Land Robot — ESP32 #2  SENSOR NODE
//  JSN-SR04T x4, BNO085 (SPI), INA226 + 100 A/75 mV shunt, STOP line
//  Pins: Build Manual v4.0 Table 26.  Arduino-ESP32 core 3.x.
//  Each sensor can be switched off below so the node runs with whatever
//  is connected on the bench.
// =====================================================================
#include <Arduino.h>
#include <Wire.h>
#include <SPI.h>

#define FW_VERSION "0.3.0"
#define USE_ULTRASONIC 1
#define USE_INA226     1
#define USE_BNO085     0   // set 1 once the BNO085 is wired; needs "SparkFun BNO08x Cortex Based IMU" library

#if USE_BNO085
  #include <SparkFun_BNO08x_Arduino_Library.h>
  BNO08x imu;
#endif

// ---------------- pins ----------------
static const uint8_t TRIG[4] = {25, 26, 27, 13};   // FL, FR, RL, RR
static const uint8_t ECHO[4] = {34, 35, 36, 39};   // via 1k/2k divider (echo is 5 V)
static const uint8_t BNO_CS = 5, BNO_INT = 4, BNO_RST = 32, BNO_WAKE = 33;
static const uint8_t I2C_SDA = 21, I2C_SCL = 22;
static const uint8_t PIN_STOP_OUT = 14;            // HIGH = front path clear and node healthy
static const uint8_t PIN_LED = 2;
static const char* US_NAME[4] = {"FL", "FR", "RL", "RR"};

// ---------------- parameters ----------------
float stopCm      = 35.0f;      // front obstacle closer than this -> STOP LOW
float shuntOhm    = 0.00075f;   // 75 mV / 100 A
int   usMaxMiss   = 25;         // consecutive no-echo readings before a sensor is "faulty"

// ---------------- state ----------------
float usCm[4] = {0}; int usMiss[4] = {0};
bool  inaOk = false; float batV = 0, batI = 0, batAh = 0; uint32_t lastInaMs = 0;
bool  imuOk = false; float roll = 0, pitch = 0, yaw = 0;
bool  stopOut = false;

// ---------------- INA226 (raw registers, no library) ----------------
const uint8_t INA = 0x40;
bool inaWrite(uint8_t reg, uint16_t v) {
  Wire.beginTransmission(INA); Wire.write(reg); Wire.write(v >> 8); Wire.write(v & 0xFF);
  return Wire.endTransmission() == 0;
}
bool inaRead(uint8_t reg, uint16_t &v) {
  Wire.beginTransmission(INA); Wire.write(reg);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(INA, (uint8_t)2) != 2) return false;
  v = (Wire.read() << 8) | Wire.read(); return true;
}
void inaInit() {
  uint16_t id = 0;
  inaOk = inaRead(0xFE, id) && id == 0x5449;           // "TI"
  if (inaOk) inaWrite(0x00, 0x4527);                     // avg 16, 1.1 ms / 1.1 ms, continuous
}
void inaPoll() {
  if (!inaOk) return;
  uint16_t rs, rb;
  if (!inaRead(0x01, rs) || !inaRead(0x02, rb)) { inaOk = false; return; }
  float vsh = (int16_t)rs * 2.5e-6f;                     // V
  batI = vsh / shuntOhm;                                 // A (positive = discharge if wired IN+ battery side)
  batV = rb * 1.25e-3f;
  uint32_t now = millis();
  if (lastInaMs) batAh += batI * (now - lastInaMs) / 3.6e6f;
  lastInaMs = now;
}

// ---------------- ultrasonics: one sensor per 60 ms, round robin ----------------
void usPoll() {
  static uint32_t t = 0; static int k = 0;
  if (millis() - t < 60) return;
  t = millis();
  digitalWrite(TRIG[k], LOW); delayMicroseconds(4);
  digitalWrite(TRIG[k], HIGH); delayMicroseconds(12); digitalWrite(TRIG[k], LOW);
  unsigned long us = pulseIn(ECHO[k], HIGH, 26000UL);    // ~4.5 m max
  if (us == 0) { usMiss[k]++; usCm[k] = 0; }
  else { usMiss[k] = 0; usCm[k] = us * 0.0343f / 2.0f; }
  k = (k + 1) % 4;
}
bool usFault(int i) { return usMiss[i] >= usMaxMiss; }

// ---------------- IMU ----------------
#if USE_BNO085
void imuInit() {
  pinMode(BNO_WAKE, OUTPUT); digitalWrite(BNO_WAKE, HIGH);
  imuOk = imu.beginSPI(BNO_CS, BNO_INT, BNO_RST);
  if (imuOk) imu.enableRotationVector(10);               // 100 Hz
}
void imuPoll() {
  if (!imuOk) return;
  if (imu.wasReset()) imu.enableRotationVector(10);
  if (imu.getSensorEvent() && imu.getSensorEventID() == SENSOR_REPORTID_ROTATION_VECTOR) {
    roll = imu.getRoll() * 57.2958f; pitch = imu.getPitch() * 57.2958f; yaw = imu.getYaw() * 57.2958f;
  }
}
#else
void imuInit() {}
void imuPoll() {}
#endif

// ---------------- commands ----------------
void handleLine(char* line) {
  char cmd[12] = {0}, a[16] = {0}; float x = 0;
  if (sscanf(line, "%11s", cmd) != 1 || !strcmp(cmd, "HB")) return;
  if (!strcmp(cmd, "RESETAH")) { batAh = 0; Serial.println("{\"n\":\"sensor\",\"ack\":\"RESETAH\"}"); return; }
  if (!strcmp(cmd, "CFG") && sscanf(line, "%*s %15s %f", a, &x) == 2) {
    bool ok = true;
    if (!strcmp(a, "stop_cm")) stopCm = x; else if (!strcmp(a, "shunt")) shuntOhm = x; else ok = false;
    Serial.printf("{\"n\":\"sensor\",\"%s\":\"%s\"}\n", ok ? "ack" : "err", a); return;
  }
  Serial.printf("{\"n\":\"sensor\",\"err\":\"%s\"}\n", cmd);
}
void serialPoll() {
  static char buf[64]; static uint8_t n = 0;
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') { if (n) { buf[n] = 0; handleLine(buf); n = 0; } }
    else if (n < sizeof(buf) - 1) buf[n++] = c;
  }
}

// ---------------- main ----------------
void setup() {
  Serial.begin(460800);
  pinMode(PIN_STOP_OUT, OUTPUT); digitalWrite(PIN_STOP_OUT, LOW);
  pinMode(PIN_LED, OUTPUT);
  for (int i = 0; i < 4; i++) { pinMode(TRIG[i], OUTPUT); digitalWrite(TRIG[i], LOW); pinMode(ECHO[i], INPUT); }
#if USE_INA226
  Wire.begin(I2C_SDA, I2C_SCL, 400000); inaInit();
#endif
  imuInit();
  Serial.printf("{\"n\":\"sensor\",\"boot\":\"%s\",\"ina\":%d,\"imu\":%d}\n", FW_VERSION, inaOk, imuOk);
}

void loop() {
  static uint32_t tTel = 0, tIna = 0;
  serialPoll();
#if USE_ULTRASONIC
  usPoll();
#endif
  imuPoll();
#if USE_INA226
  if (millis() - tIna >= 20) { tIna = millis(); inaPoll(); }
#endif
  // STOP line: front pair (FL, FR) clear and not faulty. A reading of 0 = no echo = nothing in range.
  bool frontClear = true;
#if USE_ULTRASONIC
  for (int i = 0; i < 2; i++) {
    if (usFault(i)) frontClear = false;
    else if (usCm[i] > 0 && usCm[i] < stopCm) frontClear = false;
  }
#endif
  stopOut = frontClear;
  digitalWrite(PIN_STOP_OUT, stopOut ? HIGH : LOW);
  digitalWrite(PIN_LED, stopOut ? HIGH : (millis() / 150) % 2);

  if (millis() - tTel >= 100) {
    tTel = millis();
    char out[420]; int k = snprintf(out, sizeof out, "{\"n\":\"sensor\",\"fw\":\"%s\",\"t\":%lu,\"stop\":%d,\"us\":[",
                                    FW_VERSION, (unsigned long)millis(), stopOut);
    for (int i = 0; i < 4; i++) k += snprintf(out + k, sizeof out - k, "%s%.1f", i ? "," : "", usCm[i]);
    k += snprintf(out + k, sizeof out - k, "],\"usf\":[");
    for (int i = 0; i < 4; i++) k += snprintf(out + k, sizeof out - k, "%s%d", i ? "," : "", usFault(i));
    k += snprintf(out + k, sizeof out - k,
      "],\"imu\":[%d,%.1f,%.1f,%.1f],\"bat\":[%d,%.3f,%.3f,%.4f]}\n",
      imuOk, roll, pitch, yaw, inaOk, batV, batI, batAh);
    Serial.write(out, k);
  }
}
