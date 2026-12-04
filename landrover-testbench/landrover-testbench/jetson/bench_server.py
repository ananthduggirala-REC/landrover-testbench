#!/usr/bin/env python3
"""
Land Robot bench server (runs on the Jetson).

* Finds the ESP32 nodes by themselves: every USB serial port is opened and the
  node is named from the "n" field of its JSON telemetry (motor / sensor /
  power / bench). NMEA lines are recognised as the GPS (CP2102).
* Serves the dashboard (../dashboard/index.html) and a WebSocket with the live
  state at 10 Hz. Commands from the dashboard go to the right node.
* Host heartbeat: "HB" is sent to the nodes only while a dashboard is open
  (or --hb-always). Close the browser and TEST/AUTO motion stops in 0.5 s.
* Logs every telemetry line and every command to logs/bench_<time>.jsonl.

Usage:
    python3 bench_server.py                 # real hardware
    python3 bench_server.py --sim           # no hardware: simulated nodes
    python3 bench_server.py --port 8080 --hb-always
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import threading
import time
from collections import deque
from pathlib import Path

import yaml

try:
    import serial
    import serial.tools.list_ports
except ImportError:  # sim mode still works without pyserial
    serial = None

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse

HERE = Path(__file__).resolve().parent
DASHBOARD = HERE.parent / "dashboard" / "index.html"
CMD_RE = re.compile(r"^[A-Z]{2,10}( [-A-Za-z0-9_.]{1,16}){0,5}$")
NODE_NAMES = ("motor", "sensor", "power", "bench")


# --------------------------------------------------------------------------- logging
class JsonlLogger:
    def __init__(self, folder: Path):
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / time.strftime("bench_%Y%m%d_%H%M%S.jsonl")
        self.f = open(self.path, "a", buffering=1 << 16)
        self.lock = threading.Lock()
        self.last_flush = time.time()

    def write(self, rec: dict):
        with self.lock:
            self.f.write(json.dumps(rec, separators=(",", ":")) + "\n")
            if time.time() - self.last_flush > 1.0:
                self.f.flush()
                self.last_flush = time.time()

    def close(self):
        with self.lock:
            self.f.close()


# --------------------------------------------------------------------------- NMEA (GPS)
def parse_nmea(line: str, gps: dict) -> bool:
    """Update gps dict from a GGA sentence. Returns True if the line was NMEA."""
    if not line.startswith("$"):
        return False
    body = line[1:].split("*")[0].split(",")
    if body[0].endswith("GGA") and len(body) > 9:
        def deg(v, hemi, width):
            if not v:
                return None
            d = float(v[:width]) + float(v[width:]) / 60.0
            return -d if hemi in ("S", "W") else d
        try:
            gps.update(fix=int(body[6] or 0), sats=int(body[7] or 0),
                       lat=deg(body[2], body[3], 2), lon=deg(body[4], body[5], 3),
                       hdop=float(body[8] or 0), alt=float(body[9] or 0))
        except ValueError:
            pass
    return True


# --------------------------------------------------------------------------- shared state
class Hub:
    def __init__(self, logger: JsonlLogger | None, sim: bool = False):
        self.lock = threading.Lock()
        self.nodes: dict[str, dict] = {}       # name -> {"data", "seen", "port", "boot"}
        self.links: dict[str, object] = {}     # name -> link with .send(line)
        self.events = deque(maxlen=200)
        self.vision: dict = {}
        self.vision_seen = 0.0
        self.client_ping = 0.0
        self.hb_always = False
        self.logger = logger
        self.sim = sim
        self.gps: dict = {}
        self.gps_seen = 0.0

    # called by serial / sim links for every received line
    def ingest_line(self, link, port: str, line: str):
        line = line.strip()
        if not line:
            return
        if line.startswith("$"):
            with self.lock:
                if parse_nmea(line, self.gps):
                    self.gps_seen = time.time()
                    self.links.setdefault("gps", link)
            return
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            self.event("raw", f"{port}: {line[:120]}")
            return
        name = obj.get("n")
        if name not in NODE_NAMES:
            return
        now = time.time()
        with self.lock:
            self.links[name] = link
            link.node_name = name
            node = self.nodes.setdefault(name, {"data": {}, "seen": 0.0, "port": port, "boot": None})
            node["port"] = port
            if "boot" in obj:
                node["boot"] = obj["boot"]
                self._event_locked(name, f"boot fw {obj['boot']}")
            elif "ack" in obj or "err" in obj:
                self._event_locked(name, ("ok " if "ack" in obj else "ERR ") + str(obj.get("ack") or obj.get("err")))
            else:
                node["data"] = obj
                node["seen"] = now
        if self.logger:
            self.logger.write({"ts": round(now, 3), **obj})

    def event(self, src: str, msg: str):
        with self.lock:
            self._event_locked(src, msg)

    def _event_locked(self, src, msg):
        self.events.append({"ts": round(time.time(), 2), "src": src, "msg": msg})

    def send(self, node: str, line: str) -> tuple[bool, str]:
        line = line.strip()
        if not CMD_RE.match(line):
            return False, "rejected: bad command format"
        with self.lock:
            link = self.links.get(node)
        if link is None:
            return False, f"node '{node}' not connected"
        if line != "HB":
            self.event("host", f"-> {node}: {line}")
            if self.logger:
                self.logger.write({"ts": round(time.time(), 3), "cmd": line, "node": node})
        ok = link.send(line)
        return ok, "sent" if ok else "write failed"

    def drop_link(self, link):
        with self.lock:
            for k, v in list(self.links.items()):
                if v is link:
                    del self.links[k]
                    self._event_locked(k, "disconnected")

    def snapshot(self) -> dict:
        now = time.time()
        with self.lock:
            nodes = {k: {"age": round(now - v["seen"], 2) if v["seen"] else None, "port": v["port"],
                         "boot": v["boot"], "online": k in self.links and v["seen"] and now - v["seen"] < 2.0,
                         "data": v["data"]} for k, v in self.nodes.items()}
            gps = dict(self.gps, age=round(now - self.gps_seen, 1)) if self.gps_seen else None
            return {
                "t": now,
                "nodes": nodes,
                "gps": gps,
                "vision": dict(self.vision, age=round(now - self.vision_seen, 2)) if self.vision_seen else None,
                "events": list(self.events)[-60:],
                "server": {"sim": self.sim, "hb": self.hb_active(), "log": str(self.logger.path) if self.logger else None},
            }

    def hb_active(self) -> bool:
        return self.hb_always or (time.time() - self.client_ping) < 0.6


# --------------------------------------------------------------------------- serial links
class SerialLink(threading.Thread):
    def __init__(self, hub: Hub, port: str, baud: int, on_close):
        super().__init__(daemon=True)
        self.hub, self.port, self.baud, self.on_close = hub, port, baud, on_close
        self.node_name = None
        self.ser = None
        self.wlock = threading.Lock()

    def send(self, line: str) -> bool:
        try:
            with self.wlock:
                self.ser.write((line + "\n").encode())
            return True
        except Exception:
            return False

    def run(self):
        try:
            self.ser = serial.Serial(self.port, self.baud, timeout=0.2)
        except Exception as e:
            self.hub.event("server", f"open {self.port} failed: {e}")
            self.on_close(self.port, failed=True)
            return
        t_open, got_valid = time.time(), False
        buf = b""
        try:
            while True:
                chunk = self.ser.read(512)
                if chunk:
                    buf += chunk
                    while b"\n" in buf:
                        raw, buf = buf.split(b"\n", 1)
                        line = raw.decode("utf-8", "replace").strip()
                        if line.startswith("{") or line.startswith("$"):
                            got_valid = True
                        self.hub.ingest_line(self, self.port, line)
                if not got_valid and time.time() - t_open > 8:   # not one of ours
                    self.hub.event("server", f"{self.port}: no node data, released")
                    break
        except Exception as e:
            self.hub.event("server", f"{self.port}: {e}")
        finally:
            try:
                self.ser.close()
            except Exception:
                pass
            self.hub.drop_link(self)
            self.on_close(self.port, failed=not got_valid)


class PortScanner(threading.Thread):
    """Opens every new USB serial port; retries released ports after 30 s."""

    def __init__(self, hub: Hub, baud: int, exclude: list[str]):
        super().__init__(daemon=True)
        self.hub, self.baud, self.exclude = hub, baud, set(exclude or [])
        self.active: dict[str, SerialLink] = {}
        self.backoff: dict[str, float] = {}
        self.lock = threading.Lock()

    def closed(self, port, failed=False):
        with self.lock:
            self.active.pop(port, None)
            if failed:
                self.backoff[port] = time.time() + 30

    def run(self):
        while True:
            for p in serial.tools.list_ports.comports():
                dev = p.device
                if dev in self.exclude or not re.search(r"ttyUSB|ttyACM|COM\d", dev):
                    continue
                with self.lock:
                    if dev in self.active or self.backoff.get(dev, 0) > time.time():
                        continue
                    link = SerialLink(self.hub, dev, self.baud, self.closed)
                    self.active[dev] = link
                self.hub.event("server", f"probing {dev} ({p.description})")
                link.start()
            time.sleep(3)


def heartbeat_loop(hub: Hub):
    while True:
        if hub.hb_active():
            for n in ("motor", "sensor", "power"):
                with hub.lock:
                    link = hub.links.get(n)
                if link:
                    link.send("HB")
        time.sleep(0.2)


# --------------------------------------------------------------------------- web app
def make_app(hub: Hub) -> FastAPI:
    app = FastAPI(title="Land Robot bench")

    @app.get("/")
    def index():
        return FileResponse(DASHBOARD)

    @app.get("/api/state")
    def state():
        return JSONResponse(hub.snapshot())

    @app.post("/api/cmd")
    def cmd(body: dict):
        ok, msg = hub.send(str(body.get("node", "")), str(body.get("line", "")))
        return {"ok": ok, "msg": msg}

    @app.post("/api/vision")
    def vision(body: dict):
        with hub.lock:
            hub.vision = body
            hub.vision_seen = time.time()
        if hub.logger:
            hub.logger.write({"ts": round(time.time(), 3), "n": "vision", **{k: body.get(k) for k in ("fps", "nearest", "count")}})
        return {"ok": True}

    @app.websocket("/ws")
    async def ws(sock: WebSocket):
        await sock.accept()
        hub.client_ping = time.time()

        async def rx():
            while True:
                msg = json.loads(await sock.receive_text())
                if msg.get("type") == "ping":
                    hub.client_ping = time.time()
                elif msg.get("type") == "cmd":
                    ok, info = hub.send(str(msg.get("node")), str(msg.get("line")))
                    await sock.send_text(json.dumps({"type": "result", "ok": ok, "msg": info, "line": msg.get("line")}))

        task = asyncio.create_task(rx())
        try:
            while not task.done():
                await sock.send_text(json.dumps({"type": "state", **hub.snapshot()}))
                await asyncio.sleep(0.1)
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            task.cancel()

    return app


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=str(HERE / "config.yaml"))
    ap.add_argument("--sim", action="store_true", help="simulated nodes, no hardware")
    ap.add_argument("--port", type=int, default=None, help="HTTP port (default from config)")
    ap.add_argument("--hb-always", action="store_true", help="send host heartbeat even with no dashboard open")
    args = ap.parse_args()

    cfg = yaml.safe_load(open(args.config)) if os.path.exists(args.config) else {}
    logdir = Path(cfg.get("log_dir", HERE.parent / "logs"))
    if not logdir.is_absolute():
        logdir = (HERE / logdir).resolve()
    hub = Hub(JsonlLogger(logdir), sim=args.sim)
    hub.hb_always = args.hb_always or bool(cfg.get("hb_always", False))

    if args.sim:
        from sim_nodes import start_sim
        start_sim(hub)
        hub.event("server", "SIMULATION mode — no hardware")
    else:
        if serial is None:
            raise SystemExit("pyserial missing: pip install pyserial")
        PortScanner(hub, int(cfg.get("baud", 460800)), cfg.get("exclude_ports", [])).start()
    threading.Thread(target=heartbeat_loop, args=(hub,), daemon=True).start()

    import uvicorn
    port = args.port or int(cfg.get("http_port", 8080))
    print(f"Dashboard: http://localhost:{port}   log: {hub.logger.path}")
    uvicorn.run(make_app(hub), host=cfg.get("host", "0.0.0.0"), port=port, log_level="warning")


if __name__ == "__main__":
    main()
