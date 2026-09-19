#!/usr/bin/env python3
"""Hermes SKU warm listener — demand-start one product gateway, keep the others cold.

Binds 127.0.0.1 only. Auth = Bearer SHINRAI_SPARK_TOKEN (same lab token as Spark).
Core on the laptop reaches this via SSH LocalForward :8899.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import json
import os
import subprocess
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

LISTEN_HOST = os.environ.get("SHINRAI_HERMES_WARM_HOST", "127.0.0.1")
LISTEN_PORT = int(os.environ.get("SHINRAI_HERMES_WARM_PORT", "8899"))
TOKEN = (
    os.environ.get("SHINRAI_SPARK_TOKEN")
    or os.environ.get("SHINRAI_HERMES_WARM_TOKEN")
    or ""
).strip()
if not TOKEN:
    token_file = Path.home() / ".shinrai" / "spark-dev-tokens.txt"
    if token_file.is_file():
        raw = token_file.read_text(encoding="utf-8", errors="replace")
        for line in raw.splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                TOKEN = line.split(":", 1)[0].strip()
                break

REPO = Path(os.environ.get("SHINRAI_WS_ROOT") or Path(__file__).resolve().parents[1])
MUTEX = REPO / "ops" / "h200-hermes-sku-mutex.sh"
PRODUCTS = frozenset({"corporate", "education", "factory"})
PORTS = {"corporate": 8801, "education": 8802, "factory": 8805}


def _auth_ok(handler: BaseHTTPRequestHandler) -> bool:
    if not TOKEN:
        return False
    got = handler.headers.get("Authorization") or ""
    return got == f"Bearer {TOKEN}"


def _health(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as resp:
            return 200 <= int(resp.status) < 300
    except Exception:
        return False


def _status() -> dict:
    active = None
    skus = {}
    for product, port in PORTS.items():
        hot = _health(port)
        skus[product] = {"port": port, "hot": hot}
        if hot:
            active = product
    return {"ok": True, "active": active, "skus": skus}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:  # noqa: A003
        sys_stderr = __import__("sys").stderr
        sys_stderr.write("[hermes-sku-warm] " + (fmt % args) + "\n")

    def _send(self, code: int, body: dict) -> None:
        raw = json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path == "/health":
            self._send(200, _status())
            return
        if path in ("/v1/runtime/status", "/admin/status"):
            if not _auth_ok(self):
                self._send(401, {"error": "unauthorized"})
                return
            self._send(200, _status())
            return
        self._send(404, {"error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path != "/v1/runtime/warm":
            self._send(404, {"error": "not_found"})
            return
        if not _auth_ok(self):
            self._send(401, {"error": "unauthorized"})
            return
        length = int(self.headers.get("Content-Length") or "0")
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            self._send(400, {"error": "invalid_json"})
            return
        product = str(payload.get("product") or "").strip().lower()
        if product not in PRODUCTS:
            self._send(400, {"error": "unknown_product"})
            return
        if not MUTEX.is_file():
            self._send(500, {"error": "mutex_missing"})
            return
        try:
            proc = subprocess.run(
                ["bash", str(MUTEX), "warm", product],
                cwd=str(REPO),
                capture_output=True,
                text=True,
                timeout=90,
                check=False,
            )
        except subprocess.TimeoutExpired:
            self._send(504, {"error": "warm_timeout", "product": product})
            return
        if proc.returncode != 0:
            self._send(
                503,
                {
                    "error": "warm_failed",
                    "product": product,
                    "detail": (proc.stderr or proc.stdout or "")[-400:],
                },
            )
            return
        self._send(200, {"ok": True, "product": product, "status": _status()})


def main() -> None:
    if not TOKEN:
        raise SystemExit("set SHINRAI_SPARK_TOKEN or ~/.shinrai/spark-dev-tokens.txt")
    httpd = ThreadingHTTPServer((LISTEN_HOST, LISTEN_PORT), Handler)
    print(f"[hermes-sku-warm] {LISTEN_HOST}:{LISTEN_PORT}", flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
