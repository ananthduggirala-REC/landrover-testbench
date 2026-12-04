#!/usr/bin/env bash
# One-time setup of the bench server on the Jetson (JetPack 6, Python 3.10).
set -euo pipefail
cd "$(dirname "$0")"
sudo usermod -aG dialout "$USER"          # serial ports without sudo (log out / in once)
python3 -m pip install --user -r requirements.txt
mkdir -p ../logs
echo
echo "Done. Next:"
echo "  python3 bench_server.py --sim     # check the dashboard first: http://<jetson-ip>:8080"
echo "  python3 bench_server.py           # with the ESP32 nodes plugged into the USB hub"
echo "Run at boot (optional):"
echo "  sudo cp systemd/bench-server.service /etc/systemd/system/bench-server@.service"
echo "  sudo systemctl enable --now bench-server@$USER"
