from __future__ import annotations

import importlib.util
import json
import os
import stat
import tempfile
import threading
import unittest
from http import HTTPStatus
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen


GATEWAY_PATH = Path(__file__).parents[1] / "auth-gateway" / "server.py"
SPEC = importlib.util.spec_from_file_location("factory_auth_gateway", GATEWAY_PATH)
assert SPEC is not None and SPEC.loader is not None
gateway = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gateway)


class GatewayFixture:
    def __init__(self) -> None:
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), gateway.FactoryAuthHandler)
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
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        secrets_dir = root / "secrets"
        secrets_dir.mkdir(mode=0o700)
        password = secrets_dir / "operator-password"
        signing = secrets_dir / "session-signing-key"
        cad_signing = secrets_dir / "cad-approval-signing-key"
        password.write_text("correct horse battery staple\n", encoding="utf-8")
        signing.write_text("test-only-signing-key\n", encoding="utf-8")
        cad_signing.write_text("test-only-cad-approval-key\n", encoding="utf-8")
        password.chmod(0o600)
        signing.chmod(0o600)
        cad_signing.chmod(0o600)
        self.old_env = {key: os.environ.get(key) for key in (
            "FACTORY_AUTH_DATA_DIR", "FACTORY_AUTH_OPERATOR_EMAIL", "FACTORY_AUTH_OPERATOR_PASSWORD_FILE",
            "FACTORY_AUTH_SIGNING_KEY_FILE", "FACTORY_AUTH_ORIGIN", "FACTORY_AUTH_SESSION_SECONDS",
            "FACTORY_CAD_APPROVAL_SIGNING_KEY_FILE", "FACTORY_CAD_VERIFY_TOKEN",
        )}
        os.environ.update({
            "FACTORY_AUTH_DATA_DIR": str(root / "data"),
            "FACTORY_AUTH_OPERATOR_EMAIL": "operator@example.test",
            "FACTORY_AUTH_OPERATOR_PASSWORD_FILE": str(password),
            "FACTORY_AUTH_SIGNING_KEY_FILE": str(signing),
            "FACTORY_CAD_APPROVAL_SIGNING_KEY_FILE": str(cad_signing),
            "FACTORY_CAD_VERIFY_TOKEN": "test-cad-verifier",
            "FACTORY_AUTH_ORIGIN": "https://factory.example.test",
            "FACTORY_AUTH_SESSION_SECONDS": "900",
        })
        gateway.AUTH = gateway.FactoryAuth()
        self.gateway = GatewayFixture()
        self.gateway.__enter__()

    def tearDown(self) -> None:
        self.gateway.__exit__()
        gateway.AUTH = None
        for key, value in self.old_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self.tmp.cleanup()

    def request(self, path: str, *, method: str = "GET", cookie: str | None = None, body: dict | None = None, origin: str | None = None, headers: dict[str, str] | None = None):
        headers = dict(headers or {})
        if cookie is not None:
            headers["Cookie"] = cookie
        if origin is not None:
            headers["Origin"] = origin
        data = None if body is None else json.dumps(body).encode()
        if data is not None:
            headers["Content-Type"] = "application/json"
        request = Request(f"{self.gateway.origin}{path}", method=method, headers=headers, data=data)
        try:
            return urlopen(request, timeout=3)
        except HTTPError as error:
            return error

    def test_factory_local_login_cookie_and_auth(self) -> None:
        with self.request("/login") as response:
            self.assertEqual(response.status, HTTPStatus.OK)
            self.assertIn("connect-src 'self'", response.headers["Content-Security-Policy"])
        with self.request("/health") as response:
            self.assertEqual(response.status, HTTPStatus.OK)
        self.assertEqual(self.request("/auth").code, HTTPStatus.UNAUTHORIZED)
        logged_in = self.request(
            "/session", method="POST", origin="https://factory.example.test",
            body={"email": "operator@example.test", "password": "correct horse battery staple"},
        )
        self.assertEqual(logged_in.status, HTTPStatus.OK)
        cookie = logged_in.headers.get("Set-Cookie")
        assert cookie is not None
        self.assertIn("Path=/factory", cookie)
        self.assertIn("SameSite=Strict", cookie)
        self.assertIn("HttpOnly", cookie)
        token = cookie.split(";", 1)[0]
        with self.request("/auth", cookie=token) as response:
            self.assertEqual(response.status, HTTPStatus.OK)
            self.assertEqual(response.headers.get("X-Shinrai-Operator"), "operator@example.test")

    def test_rejects_core_or_forged_tokens_and_bad_origin(self) -> None:
        self.assertEqual(self.request("/auth", cookie="__Secure-shinrai-factory-session=core-jwt").code, HTTPStatus.UNAUTHORIZED)
        rejected = self.request("/session", method="POST", origin="https://corporate.example.test", body={"email": "operator@example.test", "password": "correct horse battery staple"})
        self.assertEqual(rejected.code, HTTPStatus.FORBIDDEN)
        bad_password = self.request("/session", method="POST", origin="https://factory.example.test", body={"email": "operator@example.test", "password": "wrong"})
        self.assertEqual(bad_password.code, HTTPStatus.UNAUTHORIZED)

    def test_secret_file_permissions_fail_closed(self) -> None:
        root = Path(self.tmp.name)
        insecure = root / "insecure"
        insecure.write_text("secret", encoding="utf-8")
        insecure.chmod(stat.S_IRUSR | stat.S_IWUSR | stat.S_IRGRP)
        previous = os.environ["FACTORY_AUTH_SIGNING_KEY_FILE"]
        os.environ["FACTORY_AUTH_SIGNING_KEY_FILE"] = str(insecure)
        try:
            with self.assertRaisesRegex(RuntimeError, "0600"):
                gateway.FactoryAuth()
        finally:
            os.environ["FACTORY_AUTH_SIGNING_KEY_FILE"] = previous

    def test_cad_approval_is_password_reconfirmed_hash_bound_and_immutable(self) -> None:
        login = self.request(
            "/session", method="POST", origin="https://factory.example.test",
            body={"email": "operator@example.test", "password": "correct horse battery staple"},
        )
        cookie = login.headers["Set-Cookie"].split(";", 1)[0]
        request_hash = "a" * 64
        evidence_hash = "b" * 64
        rejected = self.request(
            "/cad-approval", method="POST", cookie=cookie,
            origin="https://factory.example.test",
            body={"projectId": "project-1", "requestSha256": request_hash,
                  "evidenceSha256": evidence_hash, "password": "wrong"},
        )
        self.assertEqual(rejected.code, HTTPStatus.UNAUTHORIZED)
        approved = self.request(
            "/cad-approval", method="POST", cookie=cookie,
            origin="https://factory.example.test",
            body={"projectId": "project-1", "requestSha256": request_hash,
                  "evidenceSha256": evidence_hash, "password": "correct horse battery staple"},
        )
        self.assertEqual(approved.status, HTTPStatus.OK)
        approval_token = json.load(approved)["approvalToken"]
        verified = self.request(
            "/cad-approval/verify", method="POST",
            headers={"X-Shinrai-CAD-Verify": "test-cad-verifier"},
            body={"projectId": "project-1", "requestSha256": request_hash,
                  "evidenceSha256": evidence_hash, "approvalToken": approval_token},
        )
        self.assertEqual(verified.status, HTTPStatus.OK)
        self.assertTrue(json.load(verified)["valid"])
        tampered = self.request(
            "/cad-approval/verify", method="POST",
            headers={"X-Shinrai-CAD-Verify": "test-cad-verifier"},
            body={"projectId": "project-1", "requestSha256": "c" * 64,
                  "evidenceSha256": evidence_hash, "approvalToken": approval_token},
        )
        self.assertEqual(tampered.code, HTTPStatus.UNAUTHORIZED)
        with self.assertRaisesRegex(Exception, "immutable"):
            with gateway.AUTH.db:
                gateway.AUTH.db.execute("DELETE FROM cad_approvals")
