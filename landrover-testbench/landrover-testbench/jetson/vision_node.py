#!/usr/bin/env python3
"""
D435i + YOLO vision node -> bench server (/api/vision).

Runs your YOLO26 weights (or any Ultralytics model) on the colour stream,
takes the median aligned depth inside each box, and posts a summary to the
bench server 5 times a second. Works fully offline.

    python3 vision_node.py --model ~/models/yolo26n.pt
    python3 vision_node.py --model yolo26n.engine --show      # TensorRT engine, with a window
    python3 vision_node.py --no-yolo                          # camera + depth only (fps check)

Export once for speed on the Orin Nano:
    yolo export model=yolo26n.pt format=engine half=True imgsz=640
"""
import argparse
import json
import time
import urllib.request

import numpy as np
import pyrealsense2 as rs


def post(url, body):
    try:
        req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=0.3).read()
    except Exception:
        pass   # server may not be running; never block the camera loop


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="yolo26n.pt")
    ap.add_argument("--server", default="http://localhost:8080/api/vision")
    ap.add_argument("--conf", type=float, default=0.40)
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--width", type=int, default=640)
    ap.add_argument("--height", type=int, default=480)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--no-yolo", action="store_true")
    a = ap.parse_args()

    model = None
    if not a.no_yolo:
        from ultralytics import YOLO
        model = YOLO(a.model)

    pipe, cfg = rs.pipeline(), rs.config()
    cfg.enable_stream(rs.stream.color, a.width, a.height, rs.format.bgr8, a.fps)
    cfg.enable_stream(rs.stream.depth, a.width, a.height, rs.format.z16, a.fps)
    prof = pipe.start(cfg)
    depth_scale = prof.get_device().first_depth_sensor().get_depth_scale()
    align = rs.align(rs.stream.color)
    usb = prof.get_device().get_info(rs.camera_info.usb_type_descriptor)
    print(f"D435i on USB {usb}, depth scale {depth_scale}")
    if not usb.startswith("3"):
        print("WARNING: camera is not on USB 3 — use the Jetson port directly and a short USB 3 cable")

    if a.show:
        import cv2

    t_post, n, t0, fps = 0.0, 0, time.time(), 0.0
    try:
        while True:
            frames = align.process(pipe.wait_for_frames())
            color, depth = frames.get_color_frame(), frames.get_depth_frame()
            if not color or not depth:
                continue
            img = np.asanyarray(color.get_data())
            dep = np.asanyarray(depth.get_data())
            dets = []
            if model is not None:
                r = model.predict(img, imgsz=a.imgsz, conf=a.conf, verbose=False)[0]
                for b in r.boxes:
                    x1, y1, x2, y2 = map(int, b.xyxy[0].tolist())
                    cx1, cx2 = x1 + (x2 - x1) // 4, x2 - (x2 - x1) // 4     # central half of the box
                    cy1, cy2 = y1 + (y2 - y1) // 4, y2 - (y2 - y1) // 4
                    roi = dep[max(cy1, 0):max(cy2, 1), max(cx1, 0):max(cx2, 1)]
                    roi = roi[roi > 0]
                    dist = float(np.median(roi) * depth_scale) if roi.size else None
                    dets.append({"cls": r.names[int(b.cls)], "conf": round(float(b.conf), 3),
                                 "dist": None if dist is None else round(dist, 3),
                                 "box": [x1, y1, x2, y2]})
                    if a.show:
                        cv2.rectangle(img, (x1, y1), (x2, y2), (0, 200, 255), 2)
                        cv2.putText(img, f"{dets[-1]['cls']} {dist or 0:.2f}m", (x1, max(y1 - 6, 12)),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 200, 255), 1)
            n += 1
            if time.time() - t0 >= 1.0:
                fps, n, t0 = n / (time.time() - t0), 0, time.time()
            if time.time() - t_post >= 0.2:
                t_post = time.time()
                dists = [d["dist"] for d in dets if d["dist"] is not None]
                post(a.server, {"fps": round(fps, 1), "count": len(dets), "nearest": min(dists) if dists else None,
                                "dets": sorted(dets, key=lambda d: d["dist"] if d["dist"] is not None else 99)[:12],
                                "model": a.model if model is not None else None})
            if a.show:
                cv2.putText(img, f"{fps:.1f} fps", (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
                cv2.imshow("vision_node", img)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
    finally:
        pipe.stop()


if __name__ == "__main__":
    main()
