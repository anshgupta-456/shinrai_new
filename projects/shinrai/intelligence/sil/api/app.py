"""Minimal stdlib HTTP app for SIL (CPU product plane)."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

from sil.api import (
    handle_cancel_run,
    handle_classify,
    handle_create_run,
    handle_get_run,
    handle_run_events,
)
from sil.config import load_sil_config
from sil.errors import ConfigError
from sil.memory import build_memory_port, memory_backend_name
from sil.memory.desktop_sqlite import DesktopConversationStore
from sil.runstore import build_run_store
from sil.runstore.desktop_sqlite import DesktopSqliteRunStore
from sil.spark_client import SparkClient

_CFG = load_sil_config()
_STORE = build_run_store(config=_CFG)
_MEMORY = build_memory_port(config=_CFG)
_SPARK: SparkClient | None
try:
    _SPARK = SparkClient()
except ConfigError:
    _SPARK = None


def _health_payload(*, ready: bool = True) -> dict[str, object]:
    store_info: dict[str, object] = {"backend": type(_STORE).__name__}
    if isinstance(_STORE, DesktopSqliteRunStore):
        store_info.update(_STORE.health_info())
    memory_info: dict[str, object] = {
        "backend": memory_backend_name(_MEMORY),
        "hermes_sessiondb": False,
    }
    if isinstance(_MEMORY.conversation, DesktopConversationStore):
        memory_info.update(_MEMORY.conversation.health_info())
    return {
        "ok": ready,
        "state_mode": _CFG.state_mode,
        "appliance_transitional": _CFG.state_mode == "appliance_transitional",
        "desktop_store_configured": bool(_CFG.desktop_store_path),
        "durable_payload_mode": _CFG.durable_payload_mode,
        "run_retention_days": _CFG.run_retention_days,
        "spark_configured": _SPARK is not None,
        "store": store_info,
        "memory": memory_info,
        "oad_p5_1": "sidecar",
        "oad_p5_2": "expire_appliance",
        "oad_p5_6_sessiondb": "do_not_grow",
    }


class SilHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
        # Avoid writing tenant payloads to stdout by default.
        return

    def _auth(self) -> str | None:
        return self.headers.get("Authorization")

    def _run_ns(self) -> tuple[str | None, str | None]:
        """Caller-asserted run namespace.

        Sent as headers, never as query params, so tenant identifiers stay out of
        URLs (and out of access logs). Core supplies these from the bound JWT
        claims; when absent, lookups behave as before unless SIL_REQUIRE_RUN_NS=1.
        """
        return (
            self.headers.get("X-SIL-Tenant-Id"),
            self.headers.get("X-SIL-Product"),
        )

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        data = json.loads(raw.decode("utf-8") or "{}")
        if not isinstance(data, dict):
            raise ValueError("body must be object")
        return data

    def _send(self, status: int, payload: dict[str, object]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        try:
            body = self._read_json()
        except Exception as exc:
            self._send(
                400,
                {"ok": False, "error": {"code": "sil.http.bad_json", "message": str(exc)}},
            )
            return
        auth = self._auth()
        if path == "/intel/v1/classify":
            status, payload = handle_classify(body, auth_header=auth)
            self._send(status, payload)
            return
        if path == "/intel/v1/runs":
            status, payload = handle_create_run(
                body, auth_header=auth, store=_STORE, spark=_SPARK, memory=_MEMORY
            )
            self._send(status, payload)
            return
        if path.startswith("/intel/v1/runs/") and path.endswith("/cancel"):
            run_id = path[len("/intel/v1/runs/") : -len("/cancel")].strip("/")
            tenant_id, product = self._run_ns()
            status, payload = handle_cancel_run(
                run_id,
                auth_header=auth,
                store=_STORE,
                spark=_SPARK,
                tenant_id=tenant_id,
                product=product,
            )
            self._send(status, payload)
            return
        self._send(
            404, {"ok": False, "error": {"code": "sil.http.not_found", "message": path}}
        )

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        auth = self._auth()
        if path.startswith("/intel/v1/runs/") and path.endswith("/events"):
            run_id = path[len("/intel/v1/runs/") : -len("/events")].strip("/")
            tenant_id, product = self._run_ns()
            status, payload = handle_run_events(
                run_id,
                auth_header=auth,
                store=_STORE,
                tenant_id=tenant_id,
                product=product,
            )
            self._send(status, payload)
            return
        if path.startswith("/intel/v1/runs/"):
            run_id = path[len("/intel/v1/runs/") :].strip("/")
            if "/" in run_id:
                self._send(
                    404,
                    {"ok": False, "error": {"code": "sil.http.not_found", "message": path}},
                )
                return
            tenant_id, product = self._run_ns()
            status, payload = handle_get_run(
                run_id,
                auth_header=auth,
                store=_STORE,
                tenant_id=tenant_id,
                product=product,
            )
            self._send(status, payload)
            return
        if path == "/health/live":
            self._send(200, {"ok": True, "live": True})
            return
        if path in {"/health", "/health/ready"}:
            ready = True
            if _CFG.state_mode == "desktop":
                if not isinstance(_STORE, DesktopSqliteRunStore):
                    ready = False
                if memory_backend_name(_MEMORY) != "desktop_sqlite":
                    ready = False
            payload = _health_payload(ready=ready)
            self._send(200 if ready else 503, payload)
            return
        self._send(
            404, {"ok": False, "error": {"code": "sil.http.not_found", "message": path}}
        )


def serve(host: str = "0.0.0.0", port: int = 8700) -> None:
    server = ThreadingHTTPServer((host, port), SilHandler)
    server.serve_forever()
