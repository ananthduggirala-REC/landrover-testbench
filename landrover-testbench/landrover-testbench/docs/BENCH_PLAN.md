# Electronics test bench plan (no drive motors)

**Goal:** prove every electronic subsystem, the firmware and the Jetson software on the lab bench before the four RMCS-2083 motors arrive on Monday 7 Dec 2026. Lab RPS supplies stand in for the battery. 12 V desktop fans, a small BLDC with encoder and LEDs stand in for the wheels. The ESP32 pin maps are the final ones from Build Manual v4.0, so on Monday only the loads change, not the wiring of the nodes.

Status on 3 Dec: Jetson Orin Nano Super + D435i working; YOLO26 runs offline from the GitHub repo. Motors in transit.

---

## 1. Electronics on the bench

Source: Robu order #3830484 (25 Nov), Amazon orders (27 Nov), and the manual's pending list. "Bench role" says how each part is used before the motors arrive.

| # | Item | Qty | Source | Bench role |
|---|---|---|---|---|
| 1 | NVIDIA Jetson Orin Nano Super Dev Kit 8 GB + 19 V adapter | 1 | Tanna TechBiz | Runs bench server, dashboard, vision node — on its own adapter at first |
| 2 | NVMe 256 GB (EVM PCIe Gen3 x4) | 1 | Amazon | Jetson boot drive |
| 3 | Intel RealSense D435i | 1 | Robu | Vision node (YOLO + depth) |
| 4 | ESP32-WROOM-32 38-pin DevKit | 3 | Robu | #1 motor node, #2 sensor node, #3 power node (current sense, bench trial) |
| 5 | BTS7960 43 A H-bridge (IBT-2) | 5 | Robu | #1 FL fan, #2 RL fan/lamp; spare 3 |
| 6 | 74HCT245N + DIP-20 sockets | 2 + 4 | pending list / Robu | 3.3 V → 5 V for PWM/EN on the motor carrier |
| 7 | FlySky FS-i6X + FS-iA10B | 1 | Robu | iBUS to motor node; MANUAL mode, ARM, KILL |
| 8 | ReadytoSky 5 A RC relay switch | 1 | Robu | RC KILL in the contactor coil loop |
| 9 | TE 1-1414147-0 contactor 12 V 50 A | 1 | element14 | Switches the bench "motor bus" |
| 10 | Mushroom e-stops (latching, NC) | 3 | Robocraze | 2 in the coil loop, 1 spare |
| 11 | 50 A battery isolator switch | 1 | Robu | Master switch on RPS-A |
| 12 | ABB SB201-C50DC breaker | 1 | pending list | Fitted in the power path (will not trip at bench currents) |
| 13 | Littelfuse 0498040.M MIDI 40 A + holder | 3 + 1 | Robu / pending | Motor-bus fuse |
| 14 | 6-way blade fuse block + blade fuses | 1 | Robu | Electronics branches F1–F6 |
| 15 | DC-DC buck 5 V 5 A (LM2596S class) | 1 | Robu | 5 V logic rail from RPS-A |
| 16 | DC-DC boost 150 W 10–32 V → 12–35 V | 1 | Robu | Set to 19.0 V into a dummy load; Jetson moves to it last (T11) |
| 17 | INA226 module + 100 A / 75 mV shunt | 1 | pending list | Battery-side current and voltage on RPS-A |
| 18 | BNO085 IMU breakout | 1 | pending list | Sensor node, SPI |
| 19 | JSN-SR04T waterproof ultrasonic | 4 | pending list | Sensor node; STOP line |
| 20 | KW10 lever switches | 4 | Robu | Bumper chain (2 on the bench) |
| 21 | NEO-M8N GPS + CP2102 USB-UART | 1 + 1 | Robu | GPS on Jetson USB (NMEA shown on dashboard) |
| 22 | SN74LVC245AN | 2 | pending list | 5 V echo / encoder lines into ESP32 (or the dividers below) |
| 23 | Passives: 1 k, 2.2 k, 4.7 k, 10 k, 22 k, 27 k, 100 k; 1N5819, 1N4007, SMBJ15A; 100 nF, 10 nF, 470 µF 25 V, 1000 µF 35 V | kit | Robu / pending | Dividers, IS conditioning, flyback, decoupling |
| 24 | Shielded 4-core cable 5 m | 1 | Amazon (arrives 5 Dec) | Encoder runs |
| 25 | USB 2.0 hub, short USB cables | 1 | pending list | ESP32 ×3 + CP2102 → one Jetson port |
| 26 | Perfboard, headers, JST-XH, Dupont kit | 1 lot | Robu / pending | Carrier boards |
| 27 | DC clamp meter, multimeter, current-limited RPS ×2–3, scope (if free) | — | lab | Measurement |
| 28 | Bench loads: 12 V desktop fans ×2, small BLDC with encoder + its driver, LEDs ×6 + 330 Ω, 12 V lamp (optional) | — | lab | Stand-ins for the four wheels |

**Not on the bench yet:** 30 Ah LiFePO4 (use RPS until Stage 2 of the manual), RMCS-2083 ×4 (Monday), mechanical parts (mech team, separate manual).

---

## 2. Bench topology

```mermaid
flowchart LR
  RPS_A["RPS-A 12.8 V, limit 3 A (battery stand-in)"]
  RPS_A --> SW[Master switch] --> BRK[ABB 50 A] --> J((junction))
  J --> FB[Fuse block] --> BUCK[5 V buck] --> L5[5 V logic rail]
  FB --> BOOST[19 V boost -> dummy load]
  FB --> LOOP[E-stop 1 -> E-stop 2 -> contactor coil -> RC switch]
  J --> K[Contactor] --> MIDI[40 A MIDI] --> BUS((motor bus))
  BUS --> B1[BTS7960 #1 -> fan FL]
  BUS --> B2[BTS7960 #2 -> fan RL]
  RPS_A -. negative via shunt .-> INA[INA226]
  RPS_C["RPS-C, BLDC voltage, limit 1 A"] --> BLDC[BLDC + driver = FR]
  subgraph JETSON[Jetson Orin Nano]
    SRV[bench_server.py] --- DASH[dashboard]
    VIS[vision_node.py] --- SRV
  end
  CAM[D435i] -- USB3 --> VIS
  HUB[USB hub] --> SRV
  E1[ESP32 #1 motor] --> HUB
  E2[ESP32 #2 sensor] --> HUB
  E3[ESP32 #3 power] --> HUB
  GPS[NEO-M8N + CP2102] --> HUB
  E1 -- PWM/EN via 74HCT245 --> B1
  E1 --> B2
  E1 --> BLDC
  E1 -- RR --> LED[LED pair fwd/rev]
  B1 -- IS --> E3
  B2 -- IS --> E3
  RX[FS-iA10B] -- iBUS --> E1
  E2 -- STOP line --> E1
```

- **One common ground** at the negative bus bar: RPS-A −, RPS-C −, 5 V buck −, ESP32 GND, BTS7960 GND. The Jetson ground joins through USB, so keep the Jetson's adapter and the RPS on the same mains strip.
- **RPS current limits** are the first protection on the bench: RPS-A 3 A, RPS-C 1 A. Raise RPS-A only for the trip test (T7).
- ESP32s are powered from USB (Jetson hub) during the bench. Their 5 V pins stay **unconnected** from the 5 V rail unless the board has the VBUS Schottky (Manual 9.6).

---

## 3. Wiring per node

### ESP32 #1 — motor node (firmware `motor_node`, `BENCH_BUILD 1`)

| Function | GPIO | Bench connection |
|---|---|---|
| FL RPWM / LPWM | 27 / 14 | → U1 → BTS7960 #1 RPWM / LPWM → **fan** on M+/M− |
| RL RPWM / LPWM | 13 / 4 | → U1 → BTS7960 #2 → **fan or 12 V lamp** |
| FR RPWM / LPWM | 16 / 17 | → U1 → **BLDC driver**: 16 = PWM speed input, 17 = DIR input |
| RR RPWM / LPWM | 18 / 19 | → U1 → **LED fwd / LED rev** (330 Ω to GND each) |
| Driver enable | 23 | → U2 → R_EN + L_EN of both BTS7960; 10 k pull-down at the ESP32 |
| FR encoder A (BLDC FG) | 32 | via 10 k / 20 k divider if the signal is 5 V |
| Other encoder inputs | 34, 35, 36, 39, 33, 25, 26 | unused on the bench; real quadrature from Monday |
| iBUS in | 22 | FS-iA10B iBUS servo pin (check idle level ≤ 3.6 V, else 1 k / 2 k divider) |
| Motor-bus sense | 21 | 100 k at the bus, 27 k to GND at the carrier |
| Bumper chain | 5 | 2 × KW10 COM–NC in series to GND |
| STOP line in | 15 | from sensor node GPIO 14; 10 k pull-down |

**Quick start before the carriers are built:** the BTS7960 input buffer wants ≥ 3.5 V; a direct 3.3 V connection usually works for fans on the bench. Use the 74HCT245 board before Monday's motors — no exceptions with motors.

**BLDC channel:** set its feedback pulses per revolution once: `CFG cpr 2 <pulses>` (dashboard events show the ack). Change `CH[]` in the firmware if your BLDC needs a different wiring (e.g. separate brake pin).

### ESP32 #2 — sensor node (`sensor_node`)

| Function | GPIO | Bench connection |
|---|---|---|
| Ultrasonic TRIG FL/FR/RL/RR | 25/26/27/13 | JSN-SR04T boards, 5 V supply |
| Ultrasonic ECHO FL/FR/RL/RR | 34/35/36/39 | 1 k / 2 k divider each (5 V echo) |
| BNO085 SCK/MISO/MOSI/CS | 18/19/23/5 | PS0 + PS1 high (SPI); set `USE_BNO085 1` once wired |
| BNO085 INT/RST/WAKE | 4/32/33 | |
| INA226 SDA/SCL | 21/22 | 3.3 V from this ESP32; address 0x40; on-board R100 removed |
| STOP line out | 14 | → motor node GPIO 15 |

### ESP32 #3 — power node (`power_node`) — bench trial of current-sense option B

| Function | GPIO | Bench connection |
|---|---|---|
| IS1 FL / IS2 RL | 32 / 33 | BTS7960 #1 / #2: R_IS + L_IS joined → 2.2 k → GPIO; 1N5819 GPIO → 3V3; 10 nF to GND |
| IS3 / IS4 | 34 / 35 | 10 k to GND on the bench (no driver on FR/RR) |
| Motor-bus voltage | 36 | 100 k / 22 k divider |
| OK output | 25 | green LED (330 Ω). Later: gate of a logic MOSFET in series with the coil loop |
| TRIP LED | 26 | red LED (330 Ω) |

Bench limits for fans (dashboard button "Bench limits"): peak 1.0 A, continuous 0.6 A, total 3.0 A, 3 s. Robot limits: 10 / 6.5 / 36 A.

### Blink-test sketch (`blink_test`) — any ESP32, first power-up

4 LEDs (330 Ω) on GPIO 25, 26, 27, 14; fan PWM on GPIO 13 → BTS7960 RPWM (EN tied to 5 V, LPWM to GND) or a logic-level MOSFET low side with a 1N4007 across the fan. Patterns cycle chase → count → pairs → all, fan steps 0-30-60-100-60-30 % every 5 s.

---

## 4. Test sequence

Run in order; each row's pass criterion goes into the log. `bench_sequence.py` automates T5, T8 and parts of T7 and writes `logs/report_*.md`.

| ID | Test | How | Pass |
|---|---|---|---|
| T0 | ESP32 bring-up | Flash `blink_test` to all three; open dashboard | LEDs and fan follow patterns; dashboard shows node "bench" for each board |
| T1 | Server + node discovery | Flash node firmware; `python3 bench_server.py` | motor, sensor, power online; ages < 0.2 s |
| T2 | Power path on RPS | RPS-A 12.8 V limit 1 A, no loads: insulation check, then rails | 5.0 V (4.9–5.2); boost 19.0 V into dummy load (18.8–19.2); idle current < 0.3 A |
| T3 | E-stop chain | Coil loop wired; bus-sense divider fitted | Contactor drops 10/10 per e-stop and per SWA KILL; "Motor bus" chip follows; transmitter off → bus off ≤ 0.5 s |
| T4 | Radio | Bind, failsafe (Manual 10.3) | RC panel shows CH1–CH10; SWC switches HOLD/MANUAL/AUTO; SWB arms only with sticks centred |
| T5 | Wheel channels in TEST | Dashboard TEST → ARM → sliders; "Direction check" | Fans spin both ways; RR LEDs swap; BLDC turns, counts rise; 0 → 60 % takes ≈ 0.22 s (slew 2.7 %/tick) |
| T6 | IS calibration | Fan at 30/60/100 %, clamp meter on the fan lead | Dashboard current within ± 10 % after `CFG gain <ch> <V/A>`; `ZERO` with drivers idle |
| T7 | Current trip | Bench limits; fan at 100 %; load the fan hub by hand | Power node trips CONT_FL after 3 s; OK LED off, red LED on; motor node faults and stops |
| T8 | Host heartbeat | TEST at 50 %, close the browser tab | Duty → 0 within 0.5 s; "Host HB lost" |
| T9 | Sensors | Board at 0.3/1/2 m; IMU turn; INA226 vs meter; GPS outdoors | ± 3 cm; yaw follows 90° turn ± 3°; V ± 0.05 V, I ± 0.2 A; fix ≤ 2 min |
| T10 | STOP line → AUTO | AUTO, ARM, v = 0.2; hand at 30 cm in front of FL sensor | Duty → 0 while blocked, resumes when clear |
| T11 | Vision | `vision_node.py --model <yolo26>` | Dashboard ≥ 15 fps (PyTorch) / ≥ 25 fps (TensorRT); person at 1.00 m reads 1.00 ± 0.05 m |
| T12 | Soak | 30 min: fans cycling, vision running, Jetson on the 19 V boost from RPS-A | No node drop-outs, no Jetson reset, no part > 60 °C; log uploaded |

---

## 5. Schedule to Monday

| Day | Work |
|---|---|
| Thu 3 Dec (eve) | Repo on GitHub; `setup_jetson.sh`; `bench_server.py --sim` on the Jetson; flash `blink_test` (T0) |
| Fri 4 Dec | Motor carrier with 74HCT245; flash nodes (T1); power path on RPS (T2); e-stop chain (T3); radio (T4); TEST channels (T5) |
| Sat 5 Dec | Power node + IS (T6, T7); heartbeat (T8); sensors (T9, T10); encoder cable arrives |
| Sun 6 Dec | Vision (T11); soak (T12); push logs and report; fix list |
| Mon 7 Dec | Motors arrive → receiving checks (Manual 7.2) → one motor on RPS 12.8 V / 5 A, wheel free → quad encoder 4,784 counts/rev → CL1–CL7 |

## 6. Monday: switching from bench loads to motors

1. In `motor_node.ino` set `BENCH_BUILD 0` (all four channels become H-bridge + quadrature, 4,784 counts/rev; radio required; bus sense required). For the first motor tests you may keep `BENCH_BUILD 1` and change only that channel's `CH[]` entry to `{DRV_HBRIDGE, ENC_QUAD, 4784.0f}`.
2. Power node: press "Robot limits" (10 / 6.5 / 36 A); recalibrate IS gain per driver against the clamp meter (CL2).
3. Bench supply first (12.8 V, limit 5 A), wheel off the ground. Battery only after CL4 passes on that motor.
4. The ADC option for current sensing (Manual 5.15: A, B or C) is still Jai's decision; the power node is option B running on the bench so it can be judged with real data.
