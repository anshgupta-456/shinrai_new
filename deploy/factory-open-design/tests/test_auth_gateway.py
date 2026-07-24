from __future__ import annotations

import importlib.util
import json
import os
import threading
import unittest
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen


GATEWAY_PATH = Path(__file__).parents[1] / "auth-gateway" / "server.py"
SPEC = importlib.util.spec_from_file_location("factory_auth_gateway", GATEWAY_PATH)
assert SPEC is not None and SPEC.loader is not None
gateway = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gateway)


class CoreFixture(BaseHTTPRequestHandler):
    def log_message(self, *_args: object) -> None:
        pass

    def do_GET(self) -> None:
        if self.path == "/auth/factory/session" and self.headers.get("Authorization") == "Bearer valid-token":
            body = json.dumps({"ok": True, "principalId": "operator@example.test"}).encode()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(HTTPStatus.UNAUTHORIZED)
        self.end_headers()


class GatewayFixture:
    def __init__(self, handler: type[BaseHTTPRequestHandler]) -> None:
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def origin(self) -> str:
        return f"http://127.0.0.1:{self.server.server_port}"

    def __enter__(self) -> "GatewayFixture":
        self.thread.start()
        return self

    def __exit__(self, *_args: object) -> None:
        self.server.shutdown()
        self.thread.join(timeout=5)
        self.server.server_close()


class FactoryAuthGatewayTests(unittest.TestCase):
    def setUp(self) -> None:
        self.old_url = os.environ.get("FACTORY_AUTH_CORE_SESSION_URL")
        self.core = GatewayFixture(CoreFixture)
        self.core.__enter__()
        os.environ["FACTORY_AUTH_CORE_SESSION_URL"] = f"{self.core.origin}/auth/factory/session"
        self.gateway = GatewayFixture(gateway.FactoryAuthHandler)
        self.gateway.__enter__()

    def tearDown(self) -> None:
        self.gateway.__exit__()
        self.core.__exit__()
        if self.old_url is None:
            os.environ.pop("FACTORY_AUTH_CORE_SESSION_URL", None)
        else:
            os.environ["FACTORY_AUTH_CORE_SESSION_URL"] = self.old_url

    def request(self, path: str, cookie: str | None = None):
        request = Request(f"{self.gateway.origin}{path}", headers={} if cookie is None else {"Cookie": cookie})
        try:
            return urlopen(request, timeout=3)
        except HTTPError as error:
            return error

    def test_health_is_public_but_auth_requires_a_valid_http_only_cookie(self) -> None:
        with self.request("/health") as response:
            self.assertEqual(response.status, HTTPStatus.OK)

        missing = self.request("/auth")
        self.assertEqual(missing.code, HTTPStatus.UNAUTHORIZED)

        invalid = self.request("/auth", "__Secure-shinrai-factory-session=forged")
        self.assertEqual(invalid.code, HTTPStatus.UNAUTHORIZED)

        with self.request("/auth", "__Secure-shinrai-factory-session=valid-token") as response:
            self.assertEqual(response.status, HTTPStatus.OK)
            self.assertEqual(response.headers.get("X-Shinrai-Operator"), "operator@example.test")
            self.assertEqual(response.headers.get("Cache-Control"), "no-store")

    def test_gateway_rejects_non_auth_paths_and_oversized_cookie_headers(self) -> None:
        missing = self.request("/unexpected")
        self.assertEqual(missing.code, HTTPStatus.NOT_FOUND)

        oversized = self.request("/auth", "x=" + ("a" * (gateway.MAX_TOKEN_LENGTH + 1025)))
        self.assertEqual(oversized.code, HTTPStatus.UNAUTHORIZED)
