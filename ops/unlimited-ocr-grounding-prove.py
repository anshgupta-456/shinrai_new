#!/usr/bin/env python3
"""Linear-8 Stage 0b — prove Unlimited-OCR answers ?grounding=true.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Does not load the model in-process. Hits the running sidecar.

  python ops/unlimited-ocr-grounding-prove.py
  SHINRAI_UNLIMITED_OCR_URL=http://127.0.0.1:9011 python ops/unlimited-ocr-grounding-prove.py

Exit 0 = health + default parse has no items + grounding parse has an items list.
Exit 2 = sidecar not running or kill-switch URL.
Exit 1 = contract broken.
"""
from __future__ import annotations

import json
import os
import struct
import sys
import urllib.error
import urllib.request
import zlib

KILL = ("http://127.0.0.1:1", "http://127.0.0.1:1/")


def _blank_png(width: int = 128, height: int = 128) -> bytes:
    """A real page, not a 1×1 pixel — the live vision encoder rejects a degenerate raster."""

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    raw = b"".join(b"\x00" + (b"\xff\xff\xff" * width) for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


DOT = _blank_png()


def _url() -> str:
    raw = os.environ.get("SHINRAI_UNLIMITED_OCR_URL", "http://127.0.0.1:9011").rstrip("/")
    if raw.endswith("/v1/parse"):
        raw = raw[: -len("/v1/parse")]
    return raw.rstrip("/")


def _get(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _post(url: str, png: bytes) -> dict:
    boundary = "----shinrai-stage0"
    body = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="file"; filename="dot.png"\r\n'
        "Content-Type: image/png\r\n\r\n"
    ).encode("ascii") + png + f"\r\n--{boundary}--\r\n".encode("ascii")
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    timeout = int(os.environ.get("UOCR_PROVE_TIMEOUT", "600"))
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    base = _url()
    print(f"sidecar: {base}")
    if base.rstrip("/") in KILL or base.endswith(":1"):
        print("FAIL: SHINRAI_UNLIMITED_OCR_URL is the unroutable kill switch (:1)")
        print("Set it to http://127.0.0.1:9011 (host) or http://shinrai-unlimited-ocr:9010 (compose)")
        return 2
    try:
        health = _get(f"{base}/health")
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as err:
        print(f"FAIL: sidecar not reachable ({err})")
        print("Bring it up, then re-run. Weights: /mnt/d/models/unlimited-ocr · host :9011")
        return 2
    print("health:", json.dumps(health, ensure_ascii=False))
    if health.get("status") != "healthy":
        print("FAIL: health.status is not healthy")
        return 1
    if health.get("grounding") is not True:
        print("FAIL: health.grounding is not true — rebuild the sidecar image")
        return 1
    try:
        default = _post(f"{base}/v1/parse", DOT)
        grounded = _post(f"{base}/v1/parse?grounding=true", DOT)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as err:
        print(f"FAIL: /v1/parse ({err})")
        return 1
    if "items" in default:
        print("FAIL: default /v1/parse grew an items key — Corporate/Education ingest must stay unchanged")
        return 1
    if "markdown" not in default:
        print("FAIL: default /v1/parse has no markdown")
        return 1
    if not isinstance(grounded.get("items"), list):
        print("FAIL: ?grounding=true did not return items:[]")
        print(json.dumps({k: grounded.get(k) for k in ("markdown", "items")}, ensure_ascii=False)[:500])
        return 1
    print(
        "ok: default has no items; grounding items="
        f"{len(grounded['items'])} model_loaded={health.get('model_loaded')}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
