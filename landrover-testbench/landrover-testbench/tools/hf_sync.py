#!/usr/bin/env python3
"""
Hugging Face Hub sync for models and bench data (keeps big files out of GitHub).

    pip install huggingface_hub
    huggingface-cli login                      # token stays on the machine, never in the repo

    python3 tools/hf_sync.py pull-model                     # weights -> ~/models/landrover (works offline after)
    python3 tools/hf_sync.py push-model  runs/detect/train/weights/best.pt
    python3 tools/hf_sync.py push-logs   logs/              # bench logs + reports -> dataset repo

Repo names are set below or with --model-repo / --data-repo. Create both as PRIVATE first.
"""
import argparse
import os
import time
from pathlib import Path

from huggingface_hub import HfApi, snapshot_download

MODEL_REPO = os.environ.get("LR_MODEL_REPO", "YOUR_HF_USER/landrover-yolo26")
DATA_REPO = os.environ.get("LR_DATA_REPO", "YOUR_HF_USER/landrover-bench-logs")
LOCAL_MODELS = Path.home() / "models" / "landrover"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["pull-model", "push-model", "push-logs"])
    ap.add_argument("path", nargs="?")
    ap.add_argument("--model-repo", default=MODEL_REPO)
    ap.add_argument("--data-repo", default=DATA_REPO)
    a = ap.parse_args()
    api = HfApi()

    if a.action == "pull-model":
        p = snapshot_download(a.model_repo, local_dir=LOCAL_MODELS)
        print(f"model files in {p}")
    elif a.action == "push-model":
        f = Path(a.path)
        api.upload_file(path_or_fileobj=str(f), path_in_repo=f"weights/{time.strftime('%Y%m%d')}_{f.name}",
                        repo_id=a.model_repo, commit_message=f"weights {f.name}")
        api.upload_file(path_or_fileobj=str(f), path_in_repo=f"weights/latest{f.suffix}", repo_id=a.model_repo,
                        commit_message="update latest")
        print("uploaded")
    elif a.action == "push-logs":
        api.upload_folder(folder_path=a.path or "logs", repo_id=a.data_repo, repo_type="dataset",
                          path_in_repo=f"bench/{time.strftime('%Y-%m-%d')}", allow_patterns=["*.jsonl", "*.csv", "*.md"],
                          commit_message="bench logs")
        print("uploaded")


if __name__ == "__main__":
    main()
