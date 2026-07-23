from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ops.lib.operator_auth import OperatorAuthError, load_operator_sessions


class OperatorAuthTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(prefix="shinrai-operator-auth-")
        self.root = Path(self.temp_dir.name).resolve()
        self.root.chmod(0o700)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def private_file(self, name: str, content: str) -> Path:
        path = self.root / name
        path.write_text(content, encoding="utf-8")
        path.chmod(0o600)
        return path

    def test_password_file_drives_real_auth_login_for_each_product(self) -> None:
        password = "correct-horse-battery-staple-operator-secret"
        password_file = self.private_file("password", password)
        calls: list[tuple[str, str, dict[str, str]]] = []

        def fake_http(method: str, url: str, body: dict[str, str]):
            calls.append((method, url, body))
            product = body["product"]
            return 200, {
                "token": f"protected-{product}-session-token",
                "tenantId": f"operator-{product}-tenant",
                "product": product,
            }

        sessions = load_operator_sessions(
            fake_http,
            "https://api.example.test",
            ("corporate", "education"),
            email="operator@example.test",
            password_file=str(password_file),
            token_file=None,
        )

        self.assertEqual([call[1] for call in calls], [
            "https://api.example.test/auth/login",
            "https://api.example.test/auth/login",
        ])
        self.assertEqual(sessions["corporate"].tenant_id, "operator-corporate-tenant")
        self.assertEqual(sessions["education"].product, "education")
        self.assertTrue(all(call[2]["password"] == password for call in calls))

    def test_protected_token_file_is_an_explicit_non_argv_auth_mode(self) -> None:
        token_file = self.private_file(
            "sessions.json",
            json.dumps({
                "corporate": {
                    "token": "protected-corporate-session-token",
                    "principalId": "operator-principal",
                    "operatorEmail": "operator@example.test",
                    "tenantId": "operator-corporate-tenant",
                    "product": "corporate",
                },
                "education": {
                    "token": "protected-education-session-token",
                    "principalId": "operator-principal",
                    "operatorEmail": "operator@example.test",
                    "tenantId": "operator-education-tenant",
                    "product": "education",
                },
            }),
        )

        calls: list[tuple[str, str, dict[str, str]]] = []

        def fake_http(method: str, url: str, body=None, headers=None):
            self.assertIsNone(body)
            self.assertEqual(method, "GET")
            self.assertEqual(url, "https://api.example.test/auth/session")
            self.assertIsInstance(headers, dict)
            calls.append((method, url, headers))
            product = headers["X-Shinrai-Product"]
            return 200, {
                "ok": True,
                "principalId": "operator-principal",
                "operatorEmail": "operator@example.test",
                "tenantId": f"operator-{product}-tenant",
                "product": product,
            }

        sessions = load_operator_sessions(
            fake_http,
            "https://api.example.test",
            ("corporate", "education"),
            email=None,
            password_file=None,
            token_file=str(token_file),
        )
        self.assertEqual(sessions["corporate"].token, "protected-corporate-session-token")
        self.assertEqual(len(calls), 2)
        self.assertEqual(
            calls[0][2]["Authorization"],
            "Bearer protected-corporate-session-token",
        )

    def test_token_file_rejects_fake_token_before_sidecar_use(self) -> None:
        token_file = self.private_file(
            "fake-token.json",
            json.dumps({
                "corporate": {
                    "token": "forged-corporate-session-token",
                    "principalId": "operator-principal",
                    "operatorEmail": "operator@example.test",
                    "tenantId": "claimed-tenant",
                    "product": "corporate",
                },
            }),
        )

        with self.assertRaisesRegex(OperatorAuthError, "verification failed.*HTTP 401"):
            load_operator_sessions(
                lambda *_args, **_kwargs: (401, {"error": "unauthorized"}),
                "https://api.example.test",
                ("corporate",),
                email=None,
                password_file=None,
                token_file=str(token_file),
            )

    def test_token_file_rejects_tenant_metadata_not_bound_by_core(self) -> None:
        token_file = self.private_file(
            "fake-tenant.json",
            json.dumps({
                "corporate": {
                    "token": "protected-corporate-session-token",
                    "principalId": "operator-principal",
                    "operatorEmail": "operator@example.test",
                    "tenantId": "attacker-selected-tenant",
                    "product": "corporate",
                },
            }),
        )

        def fake_http(_method: str, _url: str, body=None, headers=None):
            self.assertIsNone(body)
            self.assertEqual(headers["X-Shinrai-Product"], "corporate")
            return 200, {
                "ok": True,
                "principalId": "operator-principal",
                "operatorEmail": "operator@example.test",
                "tenantId": "server-bound-tenant",
                "product": "corporate",
            }

        with self.assertRaisesRegex(OperatorAuthError, "binding does not match Core"):
            load_operator_sessions(
                fake_http,
                "https://api.example.test",
                ("corporate",),
                email=None,
                password_file=None,
                token_file=str(token_file),
            )

    def test_token_file_rejects_principal_mismatch_and_cross_product_identity_split(self) -> None:
        mismatch = self.private_file(
            "principal-mismatch.json",
            json.dumps({
                "corporate": {
                    "token": "protected-corporate-session-token",
                    "principalId": "declared-operator",
                    "operatorEmail": "operator@example.test",
                    "tenantId": "operator-corporate-tenant",
                    "product": "corporate",
                },
            }),
        )

        with self.assertRaisesRegex(OperatorAuthError, "binding does not match Core"):
            load_operator_sessions(
                lambda *_args, **_kwargs: (200, {
                    "principalId": "different-operator",
                    "operatorEmail": "operator@example.test",
                    "tenantId": "operator-corporate-tenant",
                    "product": "corporate",
                }),
                "https://api.example.test",
                ("corporate",),
                email=None,
                password_file=None,
                token_file=str(mismatch),
            )

        split = self.private_file(
            "principal-split.json",
            json.dumps({
                "corporate": {
                    "token": "protected-corporate-session-token",
                    "principalId": "corporate-operator",
                    "operatorEmail": "corporate@example.test",
                    "tenantId": "operator-corporate-tenant",
                    "product": "corporate",
                },
                "education": {
                    "token": "protected-education-session-token",
                    "principalId": "education-operator",
                    "operatorEmail": "education@example.test",
                    "tenantId": "operator-education-tenant",
                    "product": "education",
                },
            }),
        )

        def split_http(_method: str, _url: str, body=None, headers=None):
            self.assertIsNone(body)
            product = headers["X-Shinrai-Product"]
            return 200, {
                "principalId": f"{product}-operator",
                "operatorEmail": f"{product}@example.test",
                "tenantId": f"operator-{product}-tenant",
                "product": product,
            }

        with self.assertRaisesRegex(OperatorAuthError, "do not belong to one principal"):
            load_operator_sessions(
                split_http,
                "https://api.example.test",
                ("corporate", "education"),
                email=None,
                password_file=None,
                token_file=str(split),
            )

    def test_unsafe_files_and_ambient_static_credentials_fail_closed(self) -> None:
        password_file = self.private_file("password", "x" * 48)
        password_file.chmod(0o644)
        with self.assertRaisesRegex(OperatorAuthError, "mode must be exactly 0600"):
            load_operator_sessions(
                lambda *_args: (500, {}),
                "https://api.example.test",
                ("corporate", "education"),
                email="operator@example.test",
                password_file=str(password_file),
                token_file=None,
            )

        password_file.chmod(0o600)
        password_link = self.root / "password-link"
        password_link.symlink_to(password_file)
        with self.assertRaisesRegex(OperatorAuthError, "regular non-symlink"):
            load_operator_sessions(
                lambda *_args: (500, {}),
                "https://api.example.test",
                ("corporate", "education"),
                email="operator@example.test",
                password_file=str(password_link),
                token_file=None,
            )

        with patch.dict(os.environ, {"SHINRAI_AUDIT_PASSWORD": "forbidden-static-password"}):
            with self.assertRaisesRegex(OperatorAuthError, "requires --operator-email"):
                load_operator_sessions(
                    lambda *_args: (500, {}),
                    "https://api.example.test",
                    ("corporate", "education"),
                    email=None,
                    password_file=None,
                    token_file=None,
                )


if __name__ == "__main__":
    unittest.main()
