#!/usr/bin/env python3
"""Authenticated OpenAI-compat proxy → Spark's loopback genius llama-server.

Spark Phase 3 is frozen: the gateway exposes /v1/generate (prompt-only), not
tool-capable /v1/chat/completions. Engines bind 127.0.0.1 only (unauthenticated).
This product-plane sibling (NOT a Spark ABI change) adds Bearer identity and
proxies OpenAI chat/completions + models to the resident genius engine so
Hermes / BE llm.ts / Factory QA can leave Product WS :8003.

Listen (default): 127.0.0.1:8910
Upstream: auto-discover llama-server chat ports on 127.0.0.1:8080–8095, or
  H200_GENIUS_ENGINE_URL=http://127.0.0.1:PORT/v1

Auth: Authorization: Bearer <SHINRAI_SPARK_TOKEN> (same lab/prod token as Spark).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional
from urllib.parse import urlparse

LISTEN_HOST = os.environ.get("H200_GENIUS_PROXY_HOST", "127.0.0.1")
LISTEN_PORT = int(os.environ.get("H200_GENIUS_PROXY_PORT", "8910"))
TOKEN = (
    os.environ.get("SHINRAI_SPARK_TOKEN")
    or os.environ.get("H200_GENIUS_PROXY_TOKEN")
    or ""
).strip()
ENGINE_OVERRIDE = (os.environ.get("H200_GENIUS_ENGINE_URL") or "").rstrip("/")
SCAN_LO = int(os.environ.get("H200_GENIUS_SCAN_LO", "8080"))
SCAN_HI = int(os.environ.get("H200_GENIUS_SCAN_HI", "8095"))


def _get(url: str, timeout: float = 1.5) -> tuple[int, bytes]:
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return int(resp.status), resp.read()
    except urllib.error.HTTPError as e:
        return int(e.code), e.read() if e.fp else b""
    except Exception:
        return 0, b""


def _model_entries(body: bytes) -> list:
    try:
        data = json.loads(body.decode("utf-8", errors="replace"))
    except Exception:
        return []
    if not isinstance(data, dict):
        return []
    # OpenAI: {"data":[...]} · llama.cpp ollama-compat: {"models":[...]}
    entries = data.get("data")
    if not isinstance(entries, list):
        entries = data.get("models")
    return entries if isinstance(entries, list) else []


def _looks_like_chat_models(body: bytes) -> bool:
    models = _model_entries(body)
    if not models:
        return False
    blob = json.dumps(models).lower()
    # Reject pure embed/rerank sidecars.
    if "bge" in blob or "rerank" in blob or "embed" in blob:
        if "gemma" not in blob and "genius" not in blob:
            return False
    # Prefer explicit chat LLMs.
    if "gemma" in blob or "genius" in blob or "llama" in blob or "qwen" in blob:
        return True
    # Unknown non-retrieval model — allow as last resort.
    return "bge" not in blob and "rerank" not in blob


def discover_engine_base() -> str:
    if ENGINE_OVERRIDE:
        base = ENGINE_OVERRIDE
        if not base.endswith("/v1"):
            base = base + "/v1" if base.endswith("/") else base + "/v1"
        return base.rstrip("/")
    # Prefer higher ports first: Spark allocates embed→rerank→genius ascending,
    # so genius is typically the last (highest) resident engine.
    for port in range(SCAN_HI, SCAN_LO - 1, -1):
        code, body = _get(f"http://127.0.0.1:{port}/v1/models")
        if code == 200 and _looks_like_chat_models(body):
            return f"http://127.0.0.1:{port}/v1"
    raise SystemExit(
        f"ERROR: no chat OpenAI engine on 127.0.0.1:{SCAN_LO}-{SCAN_HI}; "
        "set H200_GENIUS_ENGINE_URL or bring up Spark B1 genius first"
    )


ENGINE_BASE = discover_engine_base()
print(f"[genius-openai-proxy] upstream={ENGINE_BASE}", flush=True)
print(f"[genius-openai-proxy] listen=http://{LISTEN_HOST}:{LISTEN_PORT}/v1", flush=True)
if not TOKEN:
    print(
        "[genius-openai-proxy] WARN: SHINRAI_SPARK_TOKEN unset — refusing all requests",
        flush=True,
    )


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:  # noqa: A003
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _unauthorized(self) -> None:
        body = b'{"error":{"message":"unauthorized","type":"auth_error"}}'
        self.send_response(401)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _check_auth(self) -> bool:
        if not TOKEN:
            return False
        auth = self.headers.get("Authorization") or ""
        if auth == f"Bearer {TOKEN}":
            return True
        # Some OpenAI clients send api_key as Bearer already; also accept raw token.
        if auth.strip() == TOKEN or auth == f"Bearer {TOKEN}":
            return True
        return False

    def _proxy(self, method: str) -> None:
        if not self._check_auth():
            self._unauthorized()
            return
        parsed = urlparse(self.path)
        path = parsed.path or "/"
        if path.startswith("/v1/"):
            rel = path[len("/v1") :]
        elif path == "/v1":
            rel = "/"
        else:
            # Allow /health for local probes (still authed).
            if path in ("/health", "/"):
                body = json.dumps(
                    {"ok": True, "upstream": ENGINE_BASE, "role": "genius-openai-proxy"}
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(404)
            self.end_headers()
            return

        qs = f"?{parsed.query}" if parsed.query else ""
        target = f"{ENGINE_BASE}{rel}{qs}"
        length = int(self.headers.get("Content-Length") or "0")
        payload = self.rfile.read(length) if length > 0 else None
        headers = {"Content-Type": self.headers.get("Content-Type") or "application/json"}
        req = urllib.request.Request(target, data=payload, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=600) as resp:
                data = resp.read()
                self.send_response(int(resp.status))
                ct = resp.headers.get("Content-Type") or "application/json"
                self.send_header("Content-Type", ct)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
        except urllib.error.HTTPError as e:
            data = e.read() if e.fp else b""
            self.send_response(int(e.code))
            self.send_header("Content-Type", e.headers.get("Content-Type") or "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except Exception as e:
            data = json.dumps({"error": {"message": str(e), "type": "proxy_error"}}).encode()
            self.send_response(502)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        self._proxy("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._proxy("POST")

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()


def main() -> None:
    server = ThreadingHTTPServer((LISTEN_HOST, LISTEN_PORT), Handler)
    print(f"[genius-openai-proxy] ready on {LISTEN_HOST}:{LISTEN_PORT}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("[genius-openai-proxy] stop", flush=True)


if __name__ == "__main__":
    main()
