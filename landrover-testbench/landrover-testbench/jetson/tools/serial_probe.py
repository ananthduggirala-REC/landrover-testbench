#!/usr/bin/env python3
"""
List serial ports and show what each one says. Run with the bench server STOPPED
(only one program can hold a port).

    python3 tools/serial_probe.py            # list ports + 3 s of output from each
    python3 tools/serial_probe.py /dev/ttyUSB0 --send "MODE TEST"
"""
import argparse
import time

import serial
import serial.tools.list_ports


def show(port, baud, secs, send=None):
    try:
        s = serial.Serial(port, baud, timeout=0.2)
    except Exception as e:
        print(f"  cannot open: {e}")
        return
    time.sleep(1.2)                     # ESP32 resets when the port opens
    if send:
        s.write((send + "\n").encode())
    t = time.time()
    while time.time() - t < secs:
        line = s.readline().decode("utf-8", "replace").strip()
        if line:
            print("  " + line[:160])
    s.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("port", nargs="?")
    ap.add_argument("--baud", type=int, default=460800)
    ap.add_argument("--secs", type=float, default=3)
    ap.add_argument("--send")
    a = ap.parse_args()
    ports = [a.port] if a.port else [p.device for p in serial.tools.list_ports.comports()]
    for p in serial.tools.list_ports.comports():
        if not a.port or p.device == a.port:
            print(f"{p.device}  {p.description}  serial={p.serial_number}  location={p.location}")
    for p in ports:
        print(f"\n== {p}")
        show(p, a.baud if "ttyUSB" in p or "ttyACM" in p else 9600, a.secs, a.send)


if __name__ == "__main__":
    main()
