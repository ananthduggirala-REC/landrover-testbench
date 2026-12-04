// =====================================================================
//  Land Robot — BENCH BRING-UP  (any ESP32, nothing else connected yet)
//  4 LEDs (330 Ohm to GND) on GPIO 25, 26, 27, 14
//  1 fan  on GPIO 13 PWM 25 kHz -> logic-level MOSFET low side, or
//         BTS7960 RPWM (EN tied high) for a 12 V desktop fan from the RPS
//  Prints node "bench" telemetry so the dashboard shows it.
//  Commands: PATTERN <0..3>, FAN <0..100>, AUTO <0|1>, HB
// =====================================================================
#include <Arduino.h>

#define FW_VERSION "0.3.0"
static const uint8_t LED[4] = {25, 26, 27, 14};
static const uint8_t PIN_FAN = 13, PIN_BOARD_LED = 2;
const uint32_t FAN_FREQ = 25000; const uint8_t FAN_BITS = 10;

int pattern = 0; int fanPct = 0; bool autoRun = true;
uint32_t step = 0;
const int FAN_STEPS[] = {0, 30, 60, 100, 60, 30};

void setLeds(uint8_t mask) { for (int i = 0; i < 4; i++) digitalWrite(LED[i], (mask >> i) & 1); }

void handleLine(char* line) {
  char cmd[12] = {0}; int v = 0;
  if (sscanf(line, "%11s %d", cmd, &v) < 1 || !strcmp(cmd, "HB")) return;
  if (!strcmp(cmd, "PATTERN")) pattern = constrain(v, 0, 3);
  else if (!strcmp(cmd, "FAN")) { fanPct = constrain(v, 0, 100); autoRun = false; }
  else if (!strcmp(cmd, "AUTO")) autoRun = v;
  else { Serial.printf("{\"n\":\"bench\",\"err\":\"%s\"}\n", cmd); return; }
  Serial.printf("{\"n\":\"bench\",\"ack\":\"%s\"}\n", cmd);
}

void setup() {
  Serial.begin(460800);
  for (int i = 0; i < 4; i++) pinMode(LED[i], OUTPUT);
  pinMode(PIN_BOARD_LED, OUTPUT);
  ledcAttach(PIN_FAN, FAN_FREQ, FAN_BITS);
  Serial.printf("{\"n\":\"bench\",\"boot\":\"%s\"}\n", FW_VERSION);
}

void loop() {
  static uint32_t tStep = 0, tTel = 0, tFan = 0;
  static char buf[48]; static uint8_t n = 0;
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') { if (n) { buf[n] = 0; handleLine(buf); n = 0; } }
    else if (n < sizeof(buf) - 1) buf[n++] = c;
  }
  if (millis() - tStep >= 200) {
    tStep = millis(); step++;
    uint8_t m = 0;
    switch (pattern) {
      case 0: m = 1 << (step % 4); break;                       // chase
      case 1: m = step % 16; break;                             // binary count
      case 2: m = (step % 2) ? 0x5 : 0xA; break;                // alternate pairs
      case 3: m = (step % 2) ? 0xF : 0x0; break;                // all blink
    }
    setLeds(m);
    digitalWrite(PIN_BOARD_LED, step % 2);
  }
  if (autoRun && millis() - tFan >= 5000) {                    // fan ramp 0-30-60-100-60-30 %
    tFan = millis(); static int k = 0; fanPct = FAN_STEPS[k]; k = (k + 1) % 6;
    if (k == 1) pattern = (pattern + 1) % 4;
  }
  ledcWrite(PIN_FAN, (uint32_t)(fanPct / 100.0f * ((1 << FAN_BITS) - 1)));
  if (millis() - tTel >= 100) {
    tTel = millis();
    uint8_t m = 0; for (int i = 0; i < 4; i++) m |= digitalRead(LED[i]) << i;
    Serial.printf("{\"n\":\"bench\",\"fw\":\"%s\",\"t\":%lu,\"pattern\":%d,\"leds\":%u,\"fan\":%d,\"auto\":%d}\n",
                  FW_VERSION, (unsigned long)millis(), pattern, m, fanPct, autoRun);
  }
}
