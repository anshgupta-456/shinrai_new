"""P5-M2/M3 — health reports state_mode."""

from __future__ import annotations

import json
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from threading import Thread

from sil.api.app import SilHandler, _health_payload


def test_health_payload_includes_state_mode() -> None:
    payload = _health_payload(ready=True)
    assert "state_mode" in payload
    assert "durable_payload_mode" in payload
    assert "store" in payload
    assert "memory" in payload
    assert payload["memory"]["hermes_sessiondb"] is False
    assert payload["ok"] is True


def test_health_http_shape() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), SilHandler)
    port = int(server.server_address[1])
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        conn = HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.request("GET", "/health")
            resp = conn.getresponse()
            body = json.loads(resp.read().decode("utf-8"))
            assert resp.status == 200
            assert body["ok"] is True
            assert "state_mode" in body
            assert "spark_configured" in body
        finally:
            conn.close()
        conn2 = HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn2.request("GET", "/health/live")
            resp2 = conn2.getresponse()
            assert resp2.status == 200
            resp2.read()
        finally:
            conn2.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
