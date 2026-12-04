import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "jetson"))

from fastapi.testclient import TestClient  # noqa: E402

import bench_server as bs  # noqa: E402
from sim_nodes import start_sim  # noqa: E402


def make(tmp_path):
    hub = bs.Hub(bs.JsonlLogger(tmp_path), sim=True)
    hub.hb_always = True
    motor, power, sensor = start_sim(hub)
    import threading
    threading.Thread(target=bs.heartbeat_loop, args=(hub,), daemon=True).start()
    time.sleep(0.4)
    return hub, motor, power, sensor, TestClient(bs.make_app(hub))


def test_nmea_gga():
    g = {}
    assert bs.parse_nmea("$GPGGA,123519,1750.802,N,08321.300,E,1,08,0.9,45.4,M,,M,,*47", g)
    assert g["fix"] == 1 and g["sats"] == 8 and abs(g["lat"] - 17.8467) < 1e-3 and abs(g["lon"] - 83.355) < 1e-3


def test_command_filter(tmp_path):
    hub, *_ = make(tmp_path)
    assert hub.send("motor", "MODE TEST")[0]
    assert not hub.send("motor", "mode test; rm -rf /")[0]
    assert not hub.send("nope", "STOP")[0]


def test_state_and_dashboard(tmp_path):
    hub, motor, power, sensor, c = make(tmp_path)
    s = c.get("/api/state").json()
    assert {"motor", "power", "sensor"} <= set(s["nodes"])
    assert s["nodes"]["motor"]["online"]
    assert "Electronics Test Bench" in c.get("/").text


def test_test_mode_duty_slew_and_stop(tmp_path):
    hub, motor, power, sensor, c = make(tmp_path)
    for line in ("MODE TEST", "ARM 1", "DUTY 0 0.6"):
        assert c.post("/api/cmd", json={"node": "motor", "line": line}).json()["ok"]
    time.sleep(0.12)
    assert motor.duty[0] < 0.45            # slew-limited, not a step
    time.sleep(0.6)
    assert abs(motor.duty[0] - 0.6) < 1e-6
    assert power.amps[0] > 0.02            # IS current seen
    c.post("/api/cmd", json={"node": "motor", "line": "STOP"})
    time.sleep(0.05)
    assert motor.duty == [0.0] * 4 and motor.mode == "HOLD"


def test_heartbeat_loss_stops_motion(tmp_path):
    hub, motor, power, sensor, c = make(tmp_path)
    for line in ("MODE TEST", "ARM 1", "DUTY 1 0.5"):
        c.post("/api/cmd", json={"node": "motor", "line": line})
    time.sleep(0.5)
    assert motor.duty[1] > 0.4
    hub.hb_always = False                  # no dashboard open -> no HB
    hub.client_ping = 0
    time.sleep(0.9)
    assert motor.duty[1] == 0.0


def test_power_trip_on_blocked_fan(tmp_path):
    hub, motor, power, sensor, c = make(tmp_path)
    for line in ("MODE TEST", "ARM 1", "DUTY 0 1.0"):
        c.post("/api/cmd", json={"node": "motor", "line": line})
    motor.blocked[0] = True
    time.sleep(4.0)
    assert power.trip == "CONT_FL"
    assert motor.duty[0] == 0.0            # motor node faulted -> outputs off


def test_websocket_stream_and_cmd(tmp_path):
    hub, motor, *_ , c = make(tmp_path)
    with c.websocket_connect("/ws") as ws:
        m = json.loads(ws.receive_text())
        assert m["type"] == "state"
        ws.send_text(json.dumps({"type": "cmd", "node": "motor", "line": "MODE TEST"}))
        for _ in range(20):
            m = json.loads(ws.receive_text())
            if m["type"] == "result":
                assert m["ok"]
                break
    assert motor.mode == "TEST"


def test_log_written(tmp_path):
    hub, *_ = make(tmp_path)
    time.sleep(1.2)
    hub.logger.f.flush()
    lines = open(hub.logger.path).read().splitlines()
    assert any(json.loads(l).get("n") == "motor" for l in lines)
