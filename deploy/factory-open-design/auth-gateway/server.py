from __future__ import annotations

import json
import os
import re
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from urllib.parse import urlparse


COOKIE_NAME = "__Secure-shinrai-factory-session"
MAX_TOKEN_LENGTH = 8192
PRINCIPAL_RE = re.compile(r"^[^\r\n]{1,320}$")


def required_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is required")
    return value


class FactoryAuthHandler(BaseHTTPRequestHandler):
    server_version = "SHINRAIFactoryAuth/1"

    @property
    def core_session_url(self) -> str:
        return required_env("FACTORY_AUTH_CORE_SESSION_URL")

    def log_message(self, message: str, *args: object) -> None:
        print(f"[factory-auth] {self.address_string()} {message % args}", flush=True)

    def send_empty(self, status: HTTPStatus, *, principal: str | None = None) -> None:
        self.send_response(status)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if principal is not None:
            self.send_header("X-Shinrai-Operator", principal)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def cookie_token(self) -> str | None:
        raw_cookie = self.headers.get("Cookie", "")
        if len(raw_cookie) > MAX_TOKEN_LENGTH + 1024:
            return None
        parsed = SimpleCookie()
        try:
            parsed.load(raw_cookie)
        except (CookieError, ValueError):
            return None
        morsel = parsed.get(COOKIE_NAME)
        if morsel is None:
            return None
        token = morsel.value
        if not token or len(token) > MAX_TOKEN_LENGTH:
            return None
        return token

    def validate(self, token: str) -> str | None:
        request = Request(
            self.core_session_url,
            headers={"Authorization": f"Bearer {token}"},
            method="GET",
        )
        try:
            with urlopen(request, timeout=5) as response:
                if response.status != HTTPStatus.OK:
                    return None
                raw = response.read(2048)
        except (HTTPError, URLError, TimeoutError, ValueError):
            return None
        try:
            payload = json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None
        principal = payload.get("principalId") if isinstance(payload, dict) else None
        return principal if isinstance(principal, str) and PRINCIPAL_RE.fullmatch(principal) else None

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/health":
            self.send_empty(HTTPStatus.OK)
            return
        if path != "/auth":
            self.send_empty(HTTPStatus.NOT_FOUND)
            return
        token = self.cookie_token()
        principal = self.validate(token) if token is not None else None
        self.send_empty(HTTPStatus.OK, principal=principal) if principal else self.send_empty(HTTPStatus.UNAUTHORIZED)

    def do_POST(self) -> None:
        self.send_empty(HTTPStatus.METHOD_NOT_ALLOWED)


def main() -> None:
    host = os.environ.get("FACTORY_AUTH_BIND_HOST", "0.0.0.0")
    port = int(os.environ.get("FACTORY_AUTH_PORT", "7461"))
    ThreadingHTTPServer((host, port), FactoryAuthHandler).serve_forever(poll_interval=0.5)


if __name__ == "__main__":
    main()
