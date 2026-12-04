#!/usr/bin/env python3
"""
Convert a bench log (logs/bench_*.jsonl) into one CSV per node for Excel / pandas.

    python3 tools/log_to_csv.py ../logs/bench_20261203_190000.jsonl
"""
import csv
import json
import sys
from pathlib import Path

CH = ["FL", "RL", "FR", "RR"]


def flatten(r):
    n = r.get("n")
    out = {"ts": r["ts"]}
    if n == "motor":
        out.update({k: r.get(k) for k in ("mode", "arm", "en", "bus", "stop", "bmp", "rc", "kill", "hb", "fault")})
        for i, w in enumerate(r.get("w", [])):
            out.update({f"{CH[i]}_duty": w[0], f"{CH[i]}_target": w[1], f"{CH[i]}_speed": w[2], f"{CH[i]}_counts": w[3]})
    elif n == "power":
        out.update({"ok": r.get("ok"), "trip": r.get("trip"), "vbus": r.get("vbus")})
        out.update({f"{CH[i]}_A": a for i, a in enumerate(r.get("i", []))})
    elif n == "sensor":
        out.update({f"us_{k}": v for k, v in zip(["FL", "FR", "RL", "RR"], r.get("us", []))})
        bat, imu = r.get("bat", [0, 0, 0, 0]), r.get("imu", [0, 0, 0, 0])
        out.update(stop=r.get("stop"), bat_v=bat[1], bat_i=bat[2], bat_ah=bat[3], roll=imu[1], pitch=imu[2], yaw=imu[3])
    else:
        out.update({k: v for k, v in r.items() if k not in ("n", "ts") and not isinstance(v, (list, dict))})
    return n or ("cmd" if "cmd" in r else "other"), out


def main(path):
    path = Path(path)
    rows = {}
    for line in open(path):
        try:
            node, row = flatten(json.loads(line))
        except Exception:
            continue
        rows.setdefault(node, []).append(row)
    for node, rs in rows.items():
        out = path.with_name(f"{path.stem}_{node}.csv")
        keys = list(dict.fromkeys(k for r in rs for k in r))
        with open(out, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            w.writerows(rs)
        print(f"{out}  ({len(rs)} rows)")


if __name__ == "__main__":
    main(sys.argv[1])
