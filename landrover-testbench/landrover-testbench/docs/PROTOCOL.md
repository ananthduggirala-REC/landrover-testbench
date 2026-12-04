# Serial protocol (ESP32 ↔ Jetson)

USB serial, **460800 baud**, 8N1. Each node sends one JSON object per line; the host sends plain-text command lines ending in `\n`. Every node also sends `{"n":"<node>","boot":"<fw>"}` at start-up and `{"n":"<node>","ack":"…"}` / `{"n":"<node>","err":"…"}` in reply to commands. The server names a port from the `n` field, so USB order does not matter.

## motor (ESP32 #1), 20 Hz

```json
{"n":"motor","fw":"0.3.0","bench":1,"t":123456,"mode":"TEST","arm":1,"en":1,"bus":1,"stop":1,"bmp":0,
 "rc":1,"kill":0,"hb":1,"fault":"","ch":[1500,1500,1000,1500,1900,1500,1900,1500,1500,1500],
 "w":[[0.600,0.000,0.420,17339],[0,0,0,0],[0,0,0,0],[0,0,0,0]]}
```

`w[i]` = [duty −1…1, target m/s, measured m/s, encoder counts] for FL, RL, FR, RR. `ch` = iBUS µs (0 = no radio). `hb` = host heartbeat alive.

| Command | Effect |
|---|---|
| `HB` | host heartbeat (server sends 5 Hz while a dashboard is open). TEST/AUTO stop if none for 500 ms |
| `STOP` | mode HOLD, disarm, outputs off at once |
| `MODE HOLD\|TEST\|AUTO\|MANUAL` | change mode (disarms). With radio linked, MANUAL/AUTO come from SWC instead |
| `ARM 1` / `ARM 0` | arm/disarm. Host may arm in TEST (and AUTO on the bench build) |
| `DUTY <ch> <d>` | TEST: duty for one channel, −1…1 (slew-limited 0.027 / 10 ms) |
| `DUTYALL a b c d` | TEST: all four |
| `VEL <v> <w>` | AUTO: m/s, rad/s (clamped to 0.50 m/s, 1.2 rad/s) |
| `CLEAR` | clear a latched fault |
| `ZERO` | zero encoder counts |
| `CFG kp\|ki\|kff\|slew\|dmax\|track\|circ\|manual\|auto <v>` | tune |
| `CFG cpr <ch> <counts>` | counts per wheel revolution for one channel |

Gates (all must hold for output): armed · not HOLD · bus alive (robot build) · bumper not hit · RC KILL off · no fault · host heartbeat (TEST/AUTO) · STOP line HIGH (AUTO).

## sensor (ESP32 #2), 10 Hz

```json
{"n":"sensor","fw":"0.3.0","t":1234,"stop":1,"us":[100.0,285.0,174.0,0.0],"usf":[0,0,0,0],
 "imu":[1,-1.0,0.9,-113.5],"bat":[1,13.220,1.610,0.0120]}
```

`us` cm (0 = no echo), `usf` sensor fault (25 missed echoes in a row), `imu` = [ok, roll, pitch, yaw] °, `bat` = [ok, V, A, Ah].
Commands: `HB`, `RESETAH`, `CFG stop_cm <cm>`, `CFG shunt <ohm>`.

## power (ESP32 #3), 20 Hz

```json
{"n":"power","fw":"0.3.0","t":1234,"ok":1,"trip":"","i":[0.220,0.061,0,0],"mv":[26,7,0,0],"vbus":12.60,"lim":[1.00,0.60,3.0,3000]}
```

Trip rules: channel > 1.2 × peak for 100 ms (`PEAK_xx`); channel > continuous for > t_peak (`CONT_xx`); sum > total for 1 s (`TOTAL`). `ok` = 0 latches until `RESET`.
Commands: `HB`, `RESET`, `ZERO`, `CFG ipeak|icont|itotal <A>`, `CFG tpeak <ms>`, `CFG gain <ch> <V/A>`, `CFG vratio <x>`.

## bench (blink test), 10 Hz

`{"n":"bench","pattern":1,"leds":5,"fan":60,"auto":1}` · commands `PATTERN 0-3`, `FAN 0-100`, `AUTO 0|1`.

## Jetson server API

| Endpoint | Use |
|---|---|
| `GET /` | dashboard |
| `GET /api/state` | full state JSON |
| `POST /api/cmd {"node":"motor","line":"DUTY 0 0.3"}` | send a command (format-checked) |
| `POST /api/vision {...}` | vision node summary |
| `WS /ws` | state at 10 Hz; send `{"type":"ping"}` every 200 ms and `{"type":"cmd","node":…,"line":…}` |
