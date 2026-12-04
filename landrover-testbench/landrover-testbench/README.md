# Land Robot — electronics test bench

Firmware for the three ESP32 nodes, the Jetson bench server, a live HTML dashboard and the bench test plan for the autonomous land robot. The plan covers the bench phase with no drive motors: lab RPS stand in for the battery, and fans, a small BLDC and LEDs stand in for the wheels. Pin maps follow Build Manual v4.0, so the same nodes move to the robot unchanged.

```
ESP32 #1 motor  ─┐                     ┌─ dashboard (any browser on the LAN)
ESP32 #2 sensor ─┼─ USB hub ─ Jetson ──┤   http://<jetson-ip>:8080
ESP32 #3 power  ─┤   bench_server.py   └─ logs/bench_*.jsonl
GPS (CP2102)    ─┘   vision_node.py ← D435i + YOLO26
```

## Start here

| Step | Command / file |
|---|---|
| 1. Read the plan | [docs/BENCH_PLAN.md](docs/BENCH_PLAN.md) — parts, topology, wiring per node, tests T0–T12, schedule to Monday |
| 2. Jetson setup | `cd jetson && ./setup_jetson.sh` |
| 3. Dashboard with no hardware | `python3 bench_server.py --sim` → open `http://<jetson-ip>:8080` |
| 4. Flash the ESP32s | Arduino IDE 2 + **esp32 by Espressif 3.x**, board "ESP32 Dev Module". First `firmware/blink_test` on every board (T0), then `motor_node`, `sensor_node`, `power_node` |
| 5. Real bench | `python3 bench_server.py` — nodes are found by their telemetry, any USB order |
| 6. Vision | `python3 vision_node.py --model ~/models/landrover/weights/latest.pt` |
| 7. Scripted checks | `python3 bench_server.py --hb-always` then `python3 tools/bench_sequence.py [--interactive]` → `logs/report_*.md` |
| 8. Logs to CSV | `python3 tools/log_to_csv.py ../logs/bench_<time>.jsonl` |
| 9. Models and data | [docs/GITHUB_HF.md](docs/GITHUB_HF.md), `tools/hf_sync.py` |

Protocol and commands: [docs/PROTOCOL.md](docs/PROTOCOL.md).

## Safety on the bench

- **STOP ALL** (dashboard button or space bar) → HOLD, outputs off at once. The e-stops and RC KILL cut the motor bus in hardware.
- TEST and AUTO run only while a dashboard is open (host heartbeat). Close the tab and outputs stop within 0.5 s.
- Keep the RPS current limits on (RPS-A 3 A, BLDC supply 1 A) and wear glasses near spinning fans.
- `BENCH_BUILD 1` lets the host arm without the radio in TEST. Set `BENCH_BUILD 0` for the robot (radio and bus sense required).

## Tested here

- `pytest tests` — 8 tests against the simulated nodes: command filtering, slew limit, STOP, heartbeat loss, power trip, WebSocket, logging.
- `tools/bench_sequence.py` against `--sim`: 17/17 pass.
- The firmware is compiled by CI on GitHub (`.github/workflows/ci.yml`, ESP32 core 3.1.1); it has not yet run on hardware. Expect first-flash fixes; check T0–T1 before wiring loads.
