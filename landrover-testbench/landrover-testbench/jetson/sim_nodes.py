"""
Simulated ESP32 nodes for running the server and dashboard with no hardware.
The telemetry schema and the command set match the firmware exactly
(docs/PROTOCOL.md), so the dashboard cannot tell the difference.
"""
from __future__ import annotations

import json
import math
import random
import threading
import time

MODES = ("HOLD", "MANUAL", "AUTO", "TEST")


def clamp(x, lo, hi):
    return lo if x < lo else hi if x > hi else x


class SimMotor:
    name = "motor"

    def __init__(self):
        self.mode, self.armed, self.fault = "HOLD", False, ""
        self.duty_cmd = [0.0] * 4
        self.duty = [0.0] * 4
        self.speed = [0.0] * 4
        self.counts = [0.0] * 4
        self.target = [0.0] * 4
        self.v = self.w = 0.0
        self.last_host = 0.0
        self.slew, self.dmax, self.kff, self.track = 0.027, 1.0, 1.2, 0.53
        self.blocked = [False] * 4           # set by tests to simulate a stall

    def host_alive(self):
        return time.time() - self.last_host < 0.5

    def handle(self, line: str):
        self.last_host = time.time()
        p = line.split()
        c = p[0]
        if c == "HB":
            return None
        if c == "STOP":
            self.mode, self.armed = "HOLD", False
            self.duty_cmd = [0.0] * 4
            return {"ack": "STOP"}
        if c == "MODE" and len(p) > 1 and p[1] in MODES:
            self.mode, self.armed = p[1], False
            self.duty_cmd = [0.0] * 4
            return {"ack": p[1]}
        if c == "ARM" and len(p) > 1:
            if p[1] == "0":
                self.armed = False
                return {"ack": "ARM 0"}
            if self.mode in ("TEST", "AUTO") and not self.fault:
                self.armed = True
                return {"ack": "ARM 1"}
            return {"err": "ARM refused"}
        if c == "DUTY" and len(p) == 3:
            self.duty_cmd[int(p[1])] = clamp(float(p[2]), -1, 1)
            return None
        if c == "DUTYALL" and len(p) == 5:
            self.duty_cmd = [clamp(float(x), -1, 1) for x in p[1:]]
            return None
        if c == "VEL" and len(p) == 3:
            self.v, self.w = float(p[1]), float(p[2])
            return None
        if c == "CLEAR":
            self.fault = ""
            return {"ack": "CLEAR"}
        if c == "ZERO":
            self.counts = [0.0] * 4
            return {"ack": "ZERO"}
        if c == "CFG" and len(p) >= 3:
            return {"ack": p[1]}
        return {"err": c}

    def step(self, dt):
        gates = self.host_alive() if self.mode in ("TEST", "AUTO") else self.mode == "MANUAL"
        run = self.armed and gates and not self.fault and self.mode != "HOLD"
        vl = self.v - self.w * self.track / 2
        vr = self.v + self.w * self.track / 2
        tgt = [vl, vl, vr, vr]
        for i in range(4):
            if run and self.mode == "TEST":
                d, self.target[i] = self.duty_cmd[i], 0.0
            elif run and self.mode == "AUTO":
                self.target[i] = clamp(tgt[i], -0.5, 0.5)
                d = self.kff * self.target[i] + 0.8 * (self.target[i] - self.speed[i])
            else:
                d, self.target[i] = 0.0, 0.0
            d = clamp(d, -self.dmax, self.dmax)
            self.duty[i] = self.duty[i] + clamp(d - self.duty[i], -self.slew, self.slew) if run else 0.0
            ss = 0.0 if self.blocked[i] else self.duty[i] * 0.80          # m/s at full duty
            self.speed[i] += (ss - self.speed[i]) * min(1.0, dt / 0.15)
            self.counts[i] += self.speed[i] * dt * 15228
        if not run:
            self.armed = self.armed and self.mode != "HOLD"

    def telemetry(self):
        return {"n": "motor", "fw": "sim", "bench": 1, "t": int(time.time() * 1000) % 10**9,
                "mode": self.mode, "arm": int(self.armed), "en": int(self.armed and any(self.duty)),
                "bus": 1, "stop": 1, "bmp": 0, "rc": 0, "kill": 0, "hb": int(self.host_alive()),
                "fault": self.fault, "ch": [0] * 10,
                "w": [[round(self.duty[i], 3), round(self.target[i], 3), round(self.speed[i], 3), int(self.counts[i])]
                      for i in range(4)]}


class SimPower:
    name = "power"

    def __init__(self, motor: SimMotor):
        self.m = motor
        self.i_peak, self.i_cont, self.i_total, self.t_peak = 1.0, 0.6, 3.0, 3.0   # bench fan values
        self.amps = [0.0] * 4
        self.trip = ""
        self.over = [0.0] * 4

    def handle(self, line):
        p = line.split()
        if p[0] == "HB":
            return None
        if p[0] == "RESET":
            self.trip = ""
            return {"ack": "RESET"}
        if p[0] == "ZERO":
            return {"ack": "ZERO"}
        if p[0] == "CFG" and len(p) >= 3:
            k, v = p[1], float(p[-1])
            if k == "ipeak": self.i_peak = v
            elif k == "icont": self.i_cont = v
            elif k == "itotal": self.i_total = v
            elif k == "tpeak": self.t_peak = v / 1000
            return {"ack": k}
        return {"err": p[0]}

    def step(self, dt):
        now = time.time()
        for i in range(4):
            d = abs(self.m.duty[i])
            stall = 3.0 if self.m.blocked[i] else 1.0
            self.amps[i] = (0.04 + 0.30 * d * stall) * d + random.gauss(0, 0.004) if d > 0 else abs(random.gauss(0, 0.003))
            if self.amps[i] > self.i_cont:
                self.over[i] = self.over[i] or now
                if now - self.over[i] > self.t_peak and not self.trip:
                    self.trip = f"CONT_{['FL', 'RL', 'FR', 'RR'][i]}"
            else:
                self.over[i] = 0.0
        if self.trip:
            self.m.fault = self.m.fault or "POWER_TRIP"

    def telemetry(self):
        return {"n": "power", "fw": "sim", "t": int(time.time() * 1000) % 10**9, "ok": int(not self.trip),
                "trip": self.trip, "i": [round(a, 3) for a in self.amps],
                "mv": [round(a * 117.6) for a in self.amps], "vbus": 12.6,
                "lim": [self.i_peak, self.i_cont, self.i_total, int(self.t_peak * 1000)]}


class SimSensor:
    name = "sensor"

    def __init__(self, power: SimPower):
        self.p = power
        self.us = [120.0, 140.0, 200.0, 180.0]
        self.yaw = 0.0
        self.v, self.ah = 13.2, 0.0

    def handle(self, line):
        p = line.split()
        if p[0] == "HB":
            return None
        if p[0] == "RESETAH":
            self.ah = 0.0
            return {"ack": "RESETAH"}
        if p[0] == "CFG":
            return {"ack": p[1] if len(p) > 1 else "CFG"}
        return {"err": p[0]}

    def step(self, dt):
        for i in range(4):
            self.us[i] = clamp(self.us[i] + random.gauss(0, 4), 20, 400)
        self.yaw = (self.yaw + 2 * dt) % 360
        cur = 1.2 + sum(self.p.amps)
        self.ah += cur * dt / 3600
        self.v = 13.25 - 0.02 * cur - self.ah * 0.05

    def telemetry(self):
        stop = int(all(c > 35 for c in self.us[:2]))
        return {"n": "sensor", "fw": "sim", "t": int(time.time() * 1000) % 10**9, "stop": stop,
                "us": [round(c, 1) for c in self.us], "usf": [0, 0, 0, 0],
                "imu": [1, round(math.sin(time.time() / 3) * 2, 1), round(math.cos(time.time() / 4), 1), round(self.yaw - 180, 1)],
                "bat": [1, round(self.v, 3), round(1.2 + sum(self.p.amps), 3), round(self.ah, 4)]}


class SimLink:
    def __init__(self, node, hub):
        self.node, self.hub, self.node_name = node, hub, node.name

    def send(self, line: str) -> bool:
        r = self.node.handle(line)
        if r:
            self.hub.ingest_line(self, f"sim:{self.node.name}", json.dumps({"n": self.node.name, **r}))
        return True


def start_sim(hub):
    motor = SimMotor()
    power = SimPower(motor)
    sensor = SimSensor(power)
    links = [SimLink(n, hub) for n in (motor, power, sensor)]

    def loop():
        for l in links:
            hub.ingest_line(l, f"sim:{l.node.name}", json.dumps({"n": l.node.name, "boot": "sim"}))
        t_last = time.time()
        k = 0
        while True:
            time.sleep(0.01)
            now = time.time()
            dt, t_last = now - t_last, now
            for n in (motor, power, sensor):
                n.step(dt)
            k += 1
            if k % 5 == 0:                      # 20 Hz motor + power
                for l in links[:2]:
                    hub.ingest_line(l, f"sim:{l.node.name}", json.dumps(l.node.telemetry()))
            if k % 10 == 0:                     # 10 Hz sensor
                hub.ingest_line(links[2], "sim:sensor", json.dumps(sensor.telemetry()))
                with hub.lock:
                    hub.gps.update(fix=1, sats=9, lat=17.8467, lon=83.3550, hdop=0.9, alt=42.0)
                    hub.gps_seen = time.time()

    threading.Thread(target=loop, daemon=True).start()
    return motor, power, sensor
