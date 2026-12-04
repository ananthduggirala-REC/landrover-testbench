# Code and data storage: GitHub + Hugging Face

**Rule:** code and small text files in GitHub; model weights, datasets and bulk logs in Hugging Face Hub. Nothing secret in either repo.

## GitHub — `landrover` (private)

```
landrover-testbench/          <- this repo now; rename to landrover/ when it becomes the robot repo
  firmware/   motor_node · sensor_node · power_node · blink_test   (Arduino-ESP32 3.x sketches)
  jetson/     bench_server.py · sim_nodes.py · vision_node.py · tools/ · systemd/ · udev/
  dashboard/  index.html (served by the bench server; no internet needed)
  docs/       BENCH_PLAN.md · PROTOCOL.md · GITHUB_HF.md · manuals (PDF exports)
  tests/      pytest — runs against the simulated nodes
  tools/      hf_sync.py
  .github/workflows/ci.yml   python tests + firmware compile on every push
```

- Your existing YOLO26 repo stays separate; `vision_node.py` only needs the weights path. Add it later as a git submodule under `vision/` if you want one checkout on the Jetson.
- Branches: `main` = what runs on the robot (protected, PR only); `dev` = bench work; short feature branches. Tag each passed milestone: `bench-v0.1` (T0–T5), `bench-v0.2` (T6–T12), `motors-v0.1` (CL1–CL7).
- CI compiles all four sketches for `esp32:esp32:esp32` (core 3.1.1). Download the `.bin` files from the run's artifacts if you want to flash without the Arduino IDE.
- Commit test reports (`logs/report_*.md`); keep raw `logs/*.jsonl` out of git (`.gitignore`) and push them to HF instead.
- Jetson workflow: `git pull` → `sudo systemctl restart bench-server@$USER`.

## Hugging Face Hub (private)

| Repo | Type | Contents |
|---|---|---|
| `<user>/landrover-yolo26` | model | `weights/latest.pt`, dated weights, `data.yaml`, model card with mAP and the training dataset version |
| `<user>/landrover-bench-logs` | dataset | `bench/<date>/` jsonl + csv + reports from `hf_sync.py push-logs` |
| `<user>/landrover-road-hazards` | dataset | images + YOLO labels (pothole work), versioned by folder or tag |

- Login once per machine: `huggingface-cli login` (token in `~/.cache/huggingface`, never in the repo or in code).
- Jetson: `python3 tools/hf_sync.py pull-model` → `~/models/landrover/weights/latest.pt`. After that set `HF_HUB_OFFLINE=1` — the robot never needs the internet to run.
- TensorRT `.engine` files depend on the JetPack/TensorRT version: build them on the Jetson (`yolo export … format=engine half=True`) and keep them local, or upload them with the JetPack version in the file name.
- Training can run on Kaggle or Colab: pull the dataset repo, train, `push-model` the best weights.
