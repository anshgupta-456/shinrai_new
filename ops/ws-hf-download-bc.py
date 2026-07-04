#!/usr/bin/env python3
"""Download B/C VLM weights with resume + logging (IPv4-only — WS IPv6 hangs)."""
from __future__ import annotations

import os
import socket
import sys
import time
from pathlib import Path

_orig_getaddrinfo = socket.getaddrinfo


def _ipv4_only(*args, **kwargs):
    return [ai for ai in _orig_getaddrinfo(*args, **kwargs) if ai[0] == socket.AF_INET]


socket.getaddrinfo = _ipv4_only

from huggingface_hub import HfApi, snapshot_download  # noqa: E402

TOKEN_FILE = Path(os.environ.get("SHINRAI_HF_TOKEN_FILE", str(Path.home() / ".shinrai/hf.token")))
TOKEN = TOKEN_FILE.read_text(encoding="utf-8").strip()
LOG = Path(os.environ.get("SHINRAI_HF_DOWNLOAD_LOG", str(Path.home() / ".shinrai/vlm-bc-download.log")))

MODELS = [
    (
        "OpenGVLab/InternVL2_5-8B",
        os.environ.get(
            "SHINRAI_GENIE_VL_DIR",
            "/mnt/e/models/genie/InternVL2_5-8B-Instruct",
        ),
    ),
    (
        "baidu/ERNIE-4.5-VL-28B-A3B-Thinking",
        os.environ.get(
            "SHINRAI_ERNIE_VL_DIR",
            "/mnt/e/models/ernie45/ERNIE-4.5-VL-28B-A3B-Thinking",
        ),
    ),
    (
        "baidu/ERNIE-4.5-VL-28B-A3B-Paddle",
        os.environ.get(
            "SHINRAI_ERNIE_PADDLE_DIR",
            "/mnt/e/models/ernie45/ERNIE-4.5-VL-28B-A3B-Paddle",
        ),
    ),
]


def log(msg: str) -> None:
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    print(line, flush=True)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def main() -> int:
    os.environ["HF_TOKEN"] = TOKEN
    os.environ["HUGGING_FACE_HUB_TOKEN"] = TOKEN
    api = HfApi(token=TOKEN)
    who = api.whoami()
    log(f"HF whoami: {who.get('name', who)}")

    for repo_id, local_dir in MODELS:
        p = Path(local_dir)
        existing = sum(1 for _ in p.rglob("*") if _.is_file()) if p.exists() else 0
        log(f"=== {repo_id} → {local_dir} (existing files: {existing}) ===")
        info = api.model_info(repo_id)
        log(f"model ok gated={getattr(info, 'gated', None)}")
        p.mkdir(parents=True, exist_ok=True)
        t0 = time.time()
        path = snapshot_download(
            repo_id=repo_id,
            local_dir=local_dir,
            token=TOKEN,
            resume_download=True,
            max_workers=4,
        )
        n = sum(1 for _ in Path(path).rglob("*") if _.is_file())
        log(f"DONE {repo_id}: {n} files in {time.time()-t0:.0f}s → {path}")
    log("ALL DOWNLOADS COMPLETE")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        log(f"FATAL: {type(e).__name__}: {e}")
        sys.exit(1)
