from __future__ import annotations

import importlib.util
import json
import os
import stat
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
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
        platform_bridge = secrets_dir / "platform-cad-bridge-token"
        password.write_text("correct horse battery staple\n", encoding="utf-8")
        signing.write_text("test-only-signing-key\n", encoding="utf-8")
        cad_signing.write_text("test-only-cad-approval-key\n", encoding="utf-8")
        platform_bridge.write_text("test-only-platform-cad-bridge-token-123456\n", encoding="utf-8")
        password.chmod(0o600)
        signing.chmod(0o600)
        cad_signing.chmod(0o600)
        platform_bridge.chmod(0o600)
        self.old_env = {key: os.environ.get(key) for key in (
            "FACTORY_AUTH_DATA_DIR", "FACTORY_AUTH_OPERATOR_EMAIL", "FACTORY_AUTH_OPERATOR_PASSWORD_FILE",
            "FACTORY_AUTH_SIGNING_KEY_FILE", "FACTORY_AUTH_ORIGIN", "FACTORY_AUTH_ALLOWED_ORIGINS",
            "OPEN_DESIGN_ALLOWED_ORIGINS", "FACTORY_AUTH_SESSION_SECONDS",
            "FACTORY_CAD_APPROVAL_SIGNING_KEY_FILE", "FACTORY_CAD_VERIFY_TOKEN",
            "FACTORY_PLATFORM_CAD_BRIDGE_TOKEN_FILE",
        )}
        os.environ.update({
            "FACTORY_AUTH_DATA_DIR": str(root / "data"),
            "FACTORY_AUTH_OPERATOR_EMAIL": "operator@example.test",
            "FACTORY_AUTH_OPERATOR_PASSWORD_FILE": str(password),
            "FACTORY_AUTH_SIGNING_KEY_FILE": str(signing),
            "FACTORY_CAD_APPROVAL_SIGNING_KEY_FILE": str(cad_signing),
            "FACTORY_CAD_VERIFY_TOKEN": "test-cad-verifier",
            "FACTORY_PLATFORM_CAD_BRIDGE_TOKEN_FILE": str(platform_bridge),
            "FACTORY_AUTH_ORIGIN": "https://factory.example.test",
            "OPEN_DESIGN_ALLOWED_ORIGINS": "https://factory.example.test,https://shinrai.example.test",
            "FACTORY_AUTH_SESSION_SECONDS": "900",
        })
        gateway.AUTH = gateway.FactoryAuth()
        self.password_file = password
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
            policy = response.headers["Content-Security-Policy"]
            self.assertIn("connect-src 'self'", policy)
            self.assertIn(f"style-src 'sha256-{gateway._csp_hash(gateway.LOGIN_STYLE)}'", policy)
            self.assertIn(f"script-src 'sha256-{gateway._csp_hash(gateway.LOGIN_SCRIPT)}'", policy)
            body = response.read()
            self.assertIn(b'<html lang="en" data-shinrai-product="factory">', body)
            self.assertIn(b'aria-label="Shinrai, Factory"', body)
            self.assertIn(b"<strong>Shinrai</strong>Factory", body)
            self.assertIn(b"From drawing to <span>3D CAD.</span>", body)
            self.assertIn(b"Evidence at every step.", body)
            self.assertIn(b">Sign in</h2>", body)
            self.assertIn(b">Continue</button>", body)
            self.assertIn(b"Credentials stay in Factory. CAD requires fresh confirmation.", body)
            self.assertIn(b'value="operator@example.test"', body)
            self.assertIn(b"Built by Shinrai", body)
            self.assertEqual(body.count(b"<h1"), 1)
            self.assertNotIn(b"Shinrai Design", body)
            self.assertNotIn(b"Factory edition", body)
            self.assertNotIn(b"Shinrai Genius ready", body)
            self.assertNotIn(b"ACP", body)
            self.assertNotIn(b"correct horse battery staple", body)
        with self.request("/login?lang=ja") as response:
            body = response.read()
            self.assertIn(b'<html lang="ja" data-shinrai-product="factory">', body)
            self.assertIn("図面から<span>3D CADへ。</span>".encode(), body)
            self.assertIn("すべての工程に根拠を。".encode(), body)
            self.assertIn(">サインイン</h2>".encode(), body)
            self.assertIn(">続ける</button>".encode(), body)
            self.assertIn("認証情報はFactory内に保持されます。CAD生成には再確認が必要です。".encode(), body)
            self.assertNotIn(b"Shinrai Design", body)
        with self.request("/login", headers={"Accept-Language": "ja-JP,ja;q=0.9"}) as response:
            self.assertIn(b'<html lang="ja" data-shinrai-product="factory">', response.read())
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

        umbrella_login = self.request(
            "/session", method="POST", origin="https://shinrai.example.test",
            body={"email": "operator@example.test", "password": "correct horse battery staple"},
        )
        self.assertEqual(umbrella_login.status, HTTPStatus.OK)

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

    def test_operator_password_file_rotation_revokes_old_sessions(self) -> None:
        logged_in = self.request(
            "/session", method="POST", origin="https://factory.example.test",
            body={"email": "operator@example.test", "password": "correct horse battery staple"},
        )
        self.assertEqual(logged_in.status, HTTPStatus.OK)
        old_cookie = logged_in.headers["Set-Cookie"].split(";", 1)[0]

        self.password_file.write_text("new correct horse battery staple\n", encoding="utf-8")
        gateway.AUTH = gateway.FactoryAuth()

        self.assertEqual(self.request("/auth", cookie=old_cookie).code, HTTPStatus.UNAUTHORIZED)
        self.assertEqual(
            self.request(
                "/session", method="POST", origin="https://factory.example.test",
                body={"email": "operator@example.test", "password": "correct horse battery staple"},
            ).code,
            HTTPStatus.UNAUTHORIZED,
        )
        rotated = self.request(
            "/session", method="POST", origin="https://factory.example.test",
            body={"email": "operator@example.test", "password": "new correct horse battery staple"},
        )
        self.assertEqual(rotated.status, HTTPStatus.OK)
        row = gateway.AUTH.db.execute(
            "SELECT auth_version FROM principals WHERE email = ?",
            ("operator@example.test",),
        ).fetchone()
        self.assertEqual(row["auth_version"], 2)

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
        replayed = self.request(
            "/cad-approval/verify", method="POST",
            headers={"X-Shinrai-CAD-Verify": "test-cad-verifier"},
            body={"projectId": "project-1", "requestSha256": request_hash,
                  "evidenceSha256": evidence_hash, "approvalToken": approval_token},
        )
        self.assertEqual(replayed.code, HTTPStatus.UNAUTHORIZED)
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

    def test_platform_sso_cad_bridge_is_identity_bound_single_use_and_read_only(self) -> None:
        now = int(time.time())
        request_hash = "c" * 64
        evidence_hash = "d" * 64
        approval = {
            "sub": "platform-operator-1", "tenant": "factory-tenant-1",
            "jti": "platform-cad-assertion-1", "iat": now, "exp": now + 120,
        }
        headers = {"X-Shinrai-Platform-CAD-Bridge": "test-only-platform-cad-bridge-token-123456"}
        minted = self.request(
            "/cad-approval/platform", method="POST", headers=headers,
            body={"projectId": "project-platform", "requestSha256": request_hash,
                  "evidenceSha256": evidence_hash, "platformApproval": approval},
        )
        self.assertEqual(minted.status, HTTPStatus.OK)
        token = json.load(minted)["approvalToken"]
        duplicate = self.request(
            "/cad-approval/platform", method="POST", headers=headers,
            body={"projectId": "project-platform", "requestSha256": request_hash,
                  "evidenceSha256": evidence_hash, "platformApproval": approval},
        )
        self.assertEqual(duplicate.code, HTTPStatus.UNAUTHORIZED)

        listed = self.request(
            "/approvals/platform/list", method="POST", headers=headers,
            body={"sub": "platform-operator-1", "tenant": "factory-tenant-1"},
        )
        self.assertEqual(listed.status, HTTPStatus.OK)
        before = json.load(listed)["approvals"]
        self.assertEqual(len(before), 1)
        self.assertEqual(before[0]["product"], "factory")
        self.assertEqual(before[0]["status"], "confirmed")
        self.assertEqual(before[0]["payload_hash"], f"sha256:{request_hash}")

        verified = self.request(
            "/cad-approval/verify", method="POST",
            headers={"X-Shinrai-CAD-Verify": "test-cad-verifier"},
            body={"projectId": "project-platform", "requestSha256": request_hash,
                  "evidenceSha256": evidence_hash, "approvalToken": token},
        )
        self.assertEqual(verified.status, HTTPStatus.OK)
        payload = json.load(verified)
        self.assertEqual(payload["operator"], "platform-operator-1")
        replayed = self.request(
            "/cad-approval/verify", method="POST",
            headers={"X-Shinrai-CAD-Verify": "test-cad-verifier"},
            body={"projectId": "project-platform", "requestSha256": request_hash,
                  "evidenceSha256": evidence_hash, "approvalToken": token},
        )
        self.assertEqual(replayed.code, HTTPStatus.UNAUTHORIZED)

        after = self.request(
            "/approvals/platform/list", method="POST", headers=headers,
            body={"sub": "platform-operator-1", "tenant": "factory-tenant-1"},
        )
        self.assertEqual(json.load(after)["approvals"][0]["status"], "outcome_unknown")
        self.assertEqual(
            self.request(
                "/approvals/platform/list", method="POST",
                headers={"X-Shinrai-Platform-CAD-Bridge": "wrong"},
                body={"sub": "platform-operator-1", "tenant": "factory-tenant-1"},
            ).code,
            HTTPStatus.UNAUTHORIZED,
        )

    def test_cad_approval_consumption_is_atomic_under_concurrent_verifiers(self) -> None:
        login = self.request(
            "/session", method="POST", origin="https://factory.example.test",
            body={"email": "operator@example.test", "password": "correct horse battery staple"},
        )
        cookie = login.headers["Set-Cookie"].split(";", 1)[0]
        login.close()
        request_hash = "e" * 64
        evidence_hash = "f" * 64
        approved = self.request(
            "/cad-approval", method="POST", cookie=cookie,
            origin="https://factory.example.test",
            body={"projectId": "project-race", "requestSha256": request_hash,
                  "evidenceSha256": evidence_hash, "password": "correct horse battery staple"},
        )
        token = json.load(approved)["approvalToken"]
        approved.close()

        def consume() -> int:
            response = self.request(
                "/cad-approval/verify", method="POST",
                headers={"X-Shinrai-CAD-Verify": "test-cad-verifier"},
                body={"projectId": "project-race", "requestSha256": request_hash,
                      "evidenceSha256": evidence_hash, "approvalToken": token},
            )
            try:
                return response.status
            finally:
                response.close()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = sorted(executor.map(lambda _item: consume(), range(2)))
        self.assertEqual(results, [HTTPStatus.OK, HTTPStatus.UNAUTHORIZED])
