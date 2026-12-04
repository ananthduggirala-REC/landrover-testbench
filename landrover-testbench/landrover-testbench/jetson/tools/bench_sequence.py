#!/usr/bin/env python3
"""
Scripted bench checks against a running bench_server (real nodes or --sim).
Writes a pass/fail report to ../logs/report_<time>.md.

    python3 tools/bench_sequence.py                 # automatic checks only
    python3 tools/bench_sequence.py --interactive   # also the steps that need a hand (block the fan, press e-stop)

The server must be started with --hb-always (no dashboard needed), or keep the
dashboard open in a browser while this runs.
"""
import argparse
import json
import time
import urllib.request
from pathlib import Path

CH = ["FL", "RL", "FR", "RR"]


class Bench:
    def __init__(self, base):
        self.base = base.rstrip("/")
        self.results = []

    def state(self):
        return json.load(urllib.request.urlopen(self.base + "/api/state", timeout=2))

    def cmd(self, node, line):
        req = urllib.request.Request(self.base + "/api/cmd", data=json.dumps({"node": node, "line": line}).encode(),
                                     headers={"Content-Type": "application/json"})
        return json.load(urllib.request.urlopen(req, timeout=2))

    def node(self, name):
        n = self.state()["nodes"].get(name)
        return n["data"] if n and n["online"] else None

    def record(self, test, ok, detail):
        self.results.append((test, ok, detail))
        print(f"[{'PASS' if ok else 'FAIL'}] {test}: {detail}")

    def wait(self, s):
        time.sleep(s)


def run(b: Bench, interactive: bool):
    st = b.state()
    online = {k: v["online"] for k, v in st["nodes"].items()}
    for n in ("motor", "sensor", "power"):
        b.record(f"T1 node {n} online", bool(online.get(n)), f"online={online.get(n)}")
    if not st["server"]["hb"]:
        b.record("T1 host heartbeat", False, "start the server with --hb-always or open the dashboard")
        return
    m = b.node("motor")
    if not m:
        return

    # T2: mode + arm
    b.cmd("motor", "STOP"); b.cmd("motor", "CLEAR"); b.cmd("power", "RESET")
    b.cmd("motor", "MODE TEST"); b.wait(0.3); b.cmd("motor", "ARM 1"); b.wait(0.4)
    m = b.node("motor")
    b.record("T2 TEST mode armed", m["mode"] == "TEST" and m["arm"] == 1, f"mode={m['mode']} arm={m['arm']}")

    # T3: each channel ramps and slew limit holds
    p0 = b.node("power") or {}
    for i in range(4):
        c0 = b.node("motor")["w"][i][3]
        b.cmd("motor", f"DUTY {i} 0.6"); b.wait(0.15)
        d_early = b.node("motor")["w"][i][0]
        b.wait(2.5)
        m = b.node("motor"); p = b.node("power") or {}
        d, cnt = m["w"][i][0], m["w"][i][3]
        amp = (p.get("i") or [0, 0, 0, 0])[i]
        b.record(f"T3 {CH[i]} duty reaches 60 %", abs(d - 0.6) < 0.02, f"duty={d:.2f}")
        b.record(f"T3 {CH[i]} slew limited", d_early < 0.45, f"duty after 0.15 s = {d_early:.2f} (limit 2.7 %/10 ms)")
        b.record(f"T3 {CH[i]} encoder / current seen", abs(cnt - c0) > 0 or amp > 0.02,
                 f"counts {c0}->{cnt}, IS current {amp:.3f} A")
        b.cmd("motor", f"DUTY {i} 0"); b.wait(0.8)

    # T4: STOP is immediate
    b.cmd("motor", "DUTYALL 0.5 0.5 0.5 0.5"); b.wait(1.5)
    b.cmd("motor", "STOP"); b.wait(0.15)
    m = b.node("motor")
    b.record("T4 STOP zeroes all duty within 150 ms", all(abs(w[0]) < 1e-3 for w in m["w"]) and m["mode"] == "HOLD",
             f"duty={[w[0] for w in m['w']]} mode={m['mode']}")

    if interactive:
        # T5: current trip on a blocked fan
        b.cmd("power", "CFG ipeak 1.0"); b.cmd("power", "CFG icont 0.6"); b.cmd("power", "CFG tpeak 3000")
        b.cmd("motor", "MODE TEST"); b.wait(0.2); b.cmd("motor", "ARM 1"); b.cmd("motor", "DUTY 0 1.0")
        input("T5: FL fan running at 100 %. Hold the fan hub (gloved) to load it, then press Enter… ")
        b.wait(4.0)
        p = b.node("power") or {}
        b.record("T5 power node trips on overload", p.get("ok") == 0, f"trip={p.get('trip')} i={p.get('i')}")
        b.cmd("motor", "STOP"); input("Release the fan and press Enter… "); b.cmd("power", "RESET")
        # T6: e-stop
        b.cmd("motor", "MODE TEST"); b.wait(0.2); b.cmd("motor", "ARM 1"); b.cmd("motor", "DUTY 0 0.5")
        input("T6: press e-stop 1 now, then press Enter… ")
        m = b.node("motor")
        b.record("T6 e-stop drops motor bus", m["bus"] == 0, f"bus={m['bus']} (needs bus divider + contactor wired)")
        b.cmd("motor", "STOP")
    b.cmd("motor", "STOP")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", default="http://localhost:8080")
    ap.add_argument("--interactive", action="store_true")
    a = ap.parse_args()
    b = Bench(a.server)
    try:
        run(b, a.interactive)
    finally:
        try:
            b.cmd("motor", "STOP")
        except Exception:
            pass
    out = Path(__file__).resolve().parents[2] / "logs" / time.strftime("report_%Y%m%d_%H%M%S.md")
    out.parent.mkdir(exist_ok=True)
    passed = sum(ok for _, ok, _ in b.results)
    with open(out, "w") as f:
        f.write(f"# Bench report {time.strftime('%Y-%m-%d %H:%M')}\n\n{passed}/{len(b.results)} passed\n\n| Test | Result | Detail |\n|---|---|---|\n")
        for t, ok, d in b.results:
            f.write(f"| {t} | {'PASS' if ok else 'FAIL'} | {d} |\n")
    print(f"\n{passed}/{len(b.results)} passed — report: {out}")


if __name__ == "__main__":
    main()
