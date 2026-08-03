#!/usr/bin/env python3
"""Unlimited-OCR contract stand-in for P5-C3 (enterprise CI / laptop).

Implements the same public surface as ``projects/shinrai/ingest/unlimited-ocr``:

  POST /v1/parse  multipart field ``file``  →  {"markdown": "...", "text": "..."}
  GET  /health    →  {"status":"healthy","model_loaded":true,"provider":"contract"}

This is **not** baidu Unlimited-OCR weights. It proves the SIL product.ocr multipart
path and P5-C4 (≠ Spark OCR). Production/H200 must point ``SIL_PRODUCT_OCR_URL`` at
the real ``shinrai-unlimited-ocr:9010`` (host ``:9011``) when weights are present.

Usage:
  python scripts/product_ocr_contract_server.py --port 19010
  export SIL_PRODUCT_OCR_URL=http://127.0.0.1:19010/v1/parse
  export SIL_PRODUCT_OCR_FIXTURE=testdata/ocr/p5_c3_fixture.png
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

_MARKER = "SHINRAI_P5_C3_PRODUCT_OCR"
_MARKDOWN = (
    f"<PAGE>\n"
    f"Payment is due on the 25th of each month.\n"
    f"支払期限は毎月25日です。\n"
    f"{_MARKER}\n"
    f"</PAGE>\n"
)


def _parse_multipart(body: bytes, content_type: str) -> bytes | None:
    m = re.search(r"boundary=([^\s;]+)", content_type or "")
    if not m:
        return None
    boundary = m.group(1).strip().strip('"').encode("ascii")
    parts = body.split(b"--" + boundary)
    for part in parts:
        if b"Content-Disposition:" not in part or b'name="file"' not in part:
            continue
        sep = part.find(b"\r\n\r\n")
        if sep < 0:
            continue
        payload = part[sep + 4 :]
        if payload.endswith(b"\r\n"):
            payload = payload[:-2]
        if payload.endswith(b"--"):
            payload = payload[:-2]
        return payload
    return None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args: object) -> None:  # noqa: A003
        sys.stderr.write("product_ocr_contract: " + (fmt % args) + "\n")

    def do_GET(self) -> None:  # noqa: N802
        if self.path.split("?", 1)[0] in {"/health", "/v1/health"}:
            self._json(
                200,
                {
                    "status": "healthy",
                    "model_loaded": True,
                    "provider": "product_ocr_contract",
                    "not_spark_ocr": True,
                    "not_unlimited_ocr_weights": True,
                },
            )
            return
        self._json(404, {"error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path not in {"/v1/parse", "/parse"}:
            self._json(404, {"error": "not_found"})
            return
        length = int(self.headers.get("Content-Length") or "0")
        body = self.rfile.read(length) if length else b""
        ctype = self.headers.get("Content-Type") or ""
        raw = _parse_multipart(body, ctype)
        if raw is None or len(raw) < 8:
            self._json(400, {"error": "multipart file required"})
            return
        # Refuse empty / tiny stubs that are not a real upload.
        self._json(
            200,
            {
                "markdown": _MARKDOWN,
                "text": _MARKDOWN,
                "provider": "product_ocr_contract",
                "bytes": len(raw),
                "not_spark_ocr": True,
            },
        )

    def _json(self, code: int, payload: dict) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Product OCR contract server (P5-C3)")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=19010)
    args = p.parse_args(argv)
    httpd = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"product_ocr_contract listening on http://{args.host}:{args.port}", flush=True)
    print(f"  POST /v1/parse  GET /health  marker={_MARKER}", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
