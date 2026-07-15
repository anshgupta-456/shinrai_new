"""Factory-local session authority.

This service is deliberately a small, standalone credential boundary.  It does
not call Core, accept Core JWTs, or join a shared product network.  A Factory
installation owns its operator credential, signing secret, session database,
and cookie scope in its package volume.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import stat
import threading
import time
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse


COOKIE_NAME = "__Secure-shinrai-factory-session"
MAX_BODY_BYTES = 4096
MAX_TOKEN_LENGTH = 4096
PASSWORD_ITERATIONS = 600_000
SESSION_SECONDS_MIN = 300
SESSION_SECONDS_MAX = 43_200
CAD_APPROVAL_SECONDS = 300
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
PROJECT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def required_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is required")
    return value


def _secret_file(name: str) -> bytes:
    path = Path(required_env(name))
    info = os.lstat(path)
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        raise RuntimeError(f"{name} must reference a regular non-symlink file")
    if info.st_mode & 0o077:
        raise RuntimeError(f"{name} file permissions must be 0600")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    try:
        current = os.fstat(fd)
        if current.st_dev != info.st_dev or current.st_ino != info.st_ino:
            raise RuntimeError(f"{name} changed while opening")
        value = os.read(fd, 16_384).strip()
    finally:
        os.close(fd)
    if not value:
        raise RuntimeError(f"{name} file is empty")
    return value


def _b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _unb64(value: str) -> bytes:
    if not value or any(ch not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_" for ch in value):
        raise ValueError("invalid base64url")
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _normalize_email(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("email is required")
    email = value.strip().lower()
    if not email or len(email) > 320 or "@" not in email or any(ord(ch) < 33 for ch in email):
        raise ValueError("email is invalid")
    return email


def _password_hash(password: bytes, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password, salt, PASSWORD_ITERATIONS)


class FactoryAuth:
    def __init__(self) -> None:
        self.data_dir = Path(required_env("FACTORY_AUTH_DATA_DIR"))
        self.data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = os.lstat(self.data_dir)
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode) or info.st_mode & 0o077:
            raise RuntimeError("FACTORY_AUTH_DATA_DIR must be a private regular directory")
        self.signing_key = _secret_file("FACTORY_AUTH_SIGNING_KEY_FILE")
        self.cad_signing_key = _secret_file("FACTORY_CAD_APPROVAL_SIGNING_KEY_FILE")
        self.cad_verify_token = required_env("FACTORY_CAD_VERIFY_TOKEN")
        bootstrap_password = _secret_file("FACTORY_AUTH_OPERATOR_PASSWORD_FILE")
        self.operator_email = _normalize_email(required_env("FACTORY_AUTH_OPERATOR_EMAIL"))
        raw_seconds = int(os.environ.get("FACTORY_AUTH_SESSION_SECONDS", "14400"))
        if not SESSION_SECONDS_MIN <= raw_seconds <= SESSION_SECONDS_MAX:
            raise RuntimeError("FACTORY_AUTH_SESSION_SECONDS must be 300..43200")
        self.session_seconds = raw_seconds
        self.allowed_origin = os.environ.get("FACTORY_AUTH_ORIGIN", "").rstrip("/")
        if not self.allowed_origin.startswith("https://"):
            raise RuntimeError("FACTORY_AUTH_ORIGIN must be an https origin")
        self._lock = threading.Lock()
        self._attempts: dict[str, list[float]] = {}
        database = self.data_dir / "factory-auth.sqlite3"
        self.db = sqlite3.connect(database, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA busy_timeout=5000")
        with self.db:
            self.db.execute(
                """CREATE TABLE IF NOT EXISTS principals (
                     id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE,
                     password_salt BLOB NOT NULL, password_hash BLOB NOT NULL,
                     auth_version INTEGER NOT NULL, enabled INTEGER NOT NULL,
                     created_at INTEGER NOT NULL
                   )"""
            )
            self.db.execute(
                """CREATE TABLE IF NOT EXISTS cad_approvals (
                     id TEXT PRIMARY KEY, principal_id TEXT NOT NULL,
                     project_id TEXT NOT NULL, request_sha256 TEXT NOT NULL,
                     evidence_sha256 TEXT NOT NULL, issued_at INTEGER NOT NULL,
                     expires_at INTEGER NOT NULL, token_sha256 TEXT NOT NULL UNIQUE,
                     FOREIGN KEY(principal_id) REFERENCES principals(id)
                   )"""
            )
            self.db.execute(
                """CREATE TRIGGER IF NOT EXISTS cad_approvals_no_update
                   BEFORE UPDATE ON cad_approvals BEGIN
                     SELECT RAISE(ABORT, 'CAD approvals are immutable');
                   END"""
            )
            self.db.execute(
                """CREATE TRIGGER IF NOT EXISTS cad_approvals_no_delete
                   BEFORE DELETE ON cad_approvals BEGIN
                     SELECT RAISE(ABORT, 'CAD approvals are immutable');
                   END"""
            )
            existing = self.db.execute("SELECT id FROM principals WHERE enabled = 1").fetchall()
            if not existing:
                salt = secrets.token_bytes(32)
                self.db.execute(
                    "INSERT INTO principals VALUES (?, ?, ?, ?, 1, 1, ?)",
                    (secrets.token_hex(16), self.operator_email, salt, _password_hash(bootstrap_password, salt), int(time.time())),
                )
            elif len(existing) != 1:
                raise RuntimeError("Factory auth requires exactly one active operator")

    def _rate_allowed(self, address: str) -> bool:
        now = time.monotonic()
        with self._lock:
            hits = [item for item in self._attempts.get(address, []) if now - item < 900]
            if len(hits) >= 8:
                self._attempts[address] = hits
                return False
            hits.append(now)
            self._attempts[address] = hits
            return True

    def _token(self, principal: sqlite3.Row) -> str:
        payload = {
            "aud": "shinrai-factory-auth", "sub": principal["id"], "email": principal["email"],
            "ver": int(principal["auth_version"]), "exp": int(time.time()) + self.session_seconds,
        }
        encoded = _b64(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8"))
        signature = _b64(hmac.new(self.signing_key, encoded.encode("ascii"), hashlib.sha256).digest())
        return f"{encoded}.{signature}"

    def login(self, email: object, password: object, address: str) -> str | None:
        if not self._rate_allowed(address) or not isinstance(password, str) or len(password) > 1024:
            return None
        try:
            normalized = _normalize_email(email)
        except ValueError:
            return None
        with self._lock:
            self.db.row_factory = sqlite3.Row
            row = self.db.execute(
                "SELECT * FROM principals WHERE email = ? AND enabled = 1", (normalized,)
            ).fetchone()
        if row is None or not hmac.compare_digest(_password_hash(password.encode("utf-8"), row["password_salt"]), row["password_hash"]):
            return None
        return self._token(row)

    def validate(self, token: str) -> str | None:
        row = self._session_principal(token)
        return str(row["email"]) if row is not None else None

    def _session_principal(self, token: str) -> sqlite3.Row | None:
        try:
            encoded, signature = token.split(".", 1)
            expected = hmac.new(self.signing_key, encoded.encode("ascii"), hashlib.sha256).digest()
            if not hmac.compare_digest(expected, _unb64(signature)):
                return None
            payload = json.loads(_unb64(encoded))
            if not isinstance(payload, dict) or payload.get("aud") != "shinrai-factory-auth":
                return None
            subject, email, version, expires = payload.get("sub"), payload.get("email"), payload.get("ver"), payload.get("exp")
            if not all((isinstance(subject, str), isinstance(email, str), isinstance(version, int), isinstance(expires, int))) or expires < int(time.time()):
                return None
        except (ValueError, TypeError, json.JSONDecodeError, UnicodeDecodeError):
            return None
        with self._lock:
            self.db.row_factory = sqlite3.Row
            row = self.db.execute(
                "SELECT * FROM principals WHERE id = ? AND email = ? AND auth_version = ? AND enabled = 1",
                (subject, email, version),
            ).fetchone()
        return row

    @staticmethod
    def _cad_fields(project_id: object, request_sha256: object, evidence_sha256: object) -> tuple[str, str, str] | None:
        if not isinstance(project_id, str) or not PROJECT_ID_RE.fullmatch(project_id):
            return None
        if not isinstance(request_sha256, str) or not SHA256_RE.fullmatch(request_sha256):
            return None
        if not isinstance(evidence_sha256, str) or not SHA256_RE.fullmatch(evidence_sha256):
            return None
        return project_id, request_sha256, evidence_sha256

    def approve_cad(self, session_token: str, password: object, project_id: object, request_sha256: object, evidence_sha256: object) -> str | None:
        fields = self._cad_fields(project_id, request_sha256, evidence_sha256)
        principal = self._session_principal(session_token)
        if fields is None or principal is None or not isinstance(password, str) or len(password) > 1024:
            return None
        if not hmac.compare_digest(
            _password_hash(password.encode("utf-8"), principal["password_salt"]),
            principal["password_hash"],
        ):
            return None
        now = int(time.time())
        approval_id = secrets.token_hex(16)
        project, request_hash, evidence_hash = fields
        payload = {
            "aud": "shinrai-factory-cad-approval", "jti": approval_id,
            "sub": principal["id"], "email": principal["email"],
            "ver": int(principal["auth_version"]), "project": project,
            "request": request_hash, "evidence": evidence_hash,
            "iat": now, "exp": now + CAD_APPROVAL_SECONDS,
        }
        encoded = _b64(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8"))
        signature = _b64(hmac.new(self.cad_signing_key, encoded.encode("ascii"), hashlib.sha256).digest())
        token = f"{encoded}.{signature}"
        with self._lock, self.db:
            self.db.execute(
                "INSERT INTO cad_approvals VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (approval_id, principal["id"], project, request_hash, evidence_hash, now,
                 now + CAD_APPROVAL_SECONDS, hashlib.sha256(token.encode("ascii")).hexdigest()),
            )
        return token

    def verify_cad_approval(self, token: object, project_id: object, request_sha256: object, evidence_sha256: object) -> dict[str, object] | None:
        fields = self._cad_fields(project_id, request_sha256, evidence_sha256)
        if fields is None or not isinstance(token, str) or len(token) > MAX_TOKEN_LENGTH:
            return None
        try:
            encoded, signature = token.split(".", 1)
            expected = hmac.new(self.cad_signing_key, encoded.encode("ascii"), hashlib.sha256).digest()
            if not hmac.compare_digest(expected, _unb64(signature)):
                return None
            payload = json.loads(_unb64(encoded))
            project, request_hash, evidence_hash = fields
            if not isinstance(payload, dict) or payload.get("aud") != "shinrai-factory-cad-approval":
                return None
            if payload.get("project") != project or payload.get("request") != request_hash or payload.get("evidence") != evidence_hash:
                return None
            if not isinstance(payload.get("exp"), int) or payload["exp"] < int(time.time()):
                return None
            approval_id, principal_id, version = payload.get("jti"), payload.get("sub"), payload.get("ver")
            if not isinstance(approval_id, str) or not isinstance(principal_id, str) or not isinstance(version, int):
                return None
        except (ValueError, TypeError, json.JSONDecodeError, UnicodeDecodeError):
            return None
        with self._lock:
            self.db.row_factory = sqlite3.Row
            row = self.db.execute(
                """SELECT a.id, p.email FROM cad_approvals a JOIN principals p ON p.id = a.principal_id
                   WHERE a.id = ? AND a.principal_id = ? AND a.project_id = ?
                     AND a.request_sha256 = ? AND a.evidence_sha256 = ?
                     AND a.token_sha256 = ? AND a.expires_at >= ?
                     AND p.auth_version = ? AND p.enabled = 1""",
                (approval_id, principal_id, project, request_hash, evidence_hash,
                 hashlib.sha256(token.encode("ascii")).hexdigest(), int(time.time()), version),
            ).fetchone()
        return {"approvalId": row["id"], "operator": row["email"]} if row is not None else None


AUTH: FactoryAuth | None = None


class FactoryAuthHandler(BaseHTTPRequestHandler):
    server_version = "SHINRAIFactoryAuth/2"

    @property
    def auth(self) -> FactoryAuth:
        assert AUTH is not None
        return AUTH

    def log_message(self, message: str, *args: object) -> None:
        print(f"[factory-auth] {self.address_string()} {message % args}", flush=True)

    def _headers(self, status: HTTPStatus, length: int, content_type: str | None = None) -> None:
        self.send_response(status)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if content_type:
            self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))

    def _empty(self, status: HTTPStatus, principal: str | None = None) -> None:
        self._headers(status, 0)
        if principal:
            self.send_header("X-Shinrai-Operator", principal)
        self.end_headers()

    def _json(self, status: HTTPStatus, payload: dict[str, object], cookie: str | None = None) -> None:
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        self._headers(status, len(body), "application/json; charset=utf-8")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def _token(self) -> str | None:
        raw = self.headers.get("Cookie", "")
        if len(raw) > MAX_TOKEN_LENGTH + 1024:
            return None
        try:
            jar = SimpleCookie(raw)
        except (CookieError, ValueError):
            return None
        morsel = jar.get(COOKIE_NAME)
        if morsel is None or not morsel.value or len(morsel.value) > MAX_TOKEN_LENGTH:
            return None
        return morsel.value

    def _read_json(self) -> dict[str, object] | None:
        if self.headers.get("Content-Type", "").split(";", 1)[0].strip() != "application/json":
            return None
        try:
            length = int(self.headers.get("Content-Length", "-1"))
        except ValueError:
            return None
        if length < 2 or length > MAX_BODY_BYTES:
            return None
        try:
            value = json.loads(self.rfile.read(length))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None
        return value if isinstance(value, dict) else None

    def _origin_allowed(self) -> bool:
        return hmac.compare_digest(self.headers.get("Origin", "").rstrip("/"), self.auth.allowed_origin)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/health":
            self._empty(HTTPStatus.OK)
            return
        if path == "/login":
            body = b'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>SHINRAI Factory login</title></head><body><main><h1>SHINRAI Factory</h1><form id="login"><label>Email <input name="email" type="email" autocomplete="username" required></label><label>Password <input name="password" type="password" autocomplete="current-password" required></label><button>Sign in</button><p id="error" role="alert"></p></form></main><script>document.getElementById("login").addEventListener("submit",async(e)=>{e.preventDefault();const f=new FormData(e.currentTarget),r=await fetch("/factory/session",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({email:f.get("email"),password:f.get("password")})});if(r.ok)location.assign("/factory/");else document.getElementById("error").textContent="Sign-in failed"})</script></body></html>'''
            self._headers(HTTPStatus.OK, len(body), "text/html; charset=utf-8")
            self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'sha256-RSv/XAvqvAJ3MCZsvFyekQB6zEACv9qiyQPBG6Nm1js='; connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/auth":
            principal = self.auth.validate(self._token() or "")
            self._empty(HTTPStatus.OK, principal) if principal else self._empty(HTTPStatus.UNAUTHORIZED)
            return
        self._empty(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if path == "/session":
            if not self._origin_allowed():
                self._json(HTTPStatus.FORBIDDEN, {"error": "origin rejected"})
                return
            body = self._read_json()
            token = self.auth.login(body.get("email") if body else None, body.get("password") if body else None, self.client_address[0])
            if token is None:
                self._json(HTTPStatus.UNAUTHORIZED, {"error": "invalid credentials"})
                return
            cookie = f"{COOKIE_NAME}={token}; Path=/factory; HttpOnly; Secure; SameSite=Strict; Max-Age={self.auth.session_seconds}"
            self._json(HTTPStatus.OK, {"ok": True}, cookie)
            return
        if path == "/logout":
            if not self._origin_allowed():
                self._json(HTTPStatus.FORBIDDEN, {"error": "origin rejected"})
                return
            self._json(HTTPStatus.OK, {"ok": True}, f"{COOKIE_NAME}=; Path=/factory; HttpOnly; Secure; SameSite=Strict; Max-Age=0")
            return
        if path == "/cad-approval":
            if not self._origin_allowed():
                self._json(HTTPStatus.FORBIDDEN, {"error": "origin rejected"})
                return
            body = self._read_json()
            token = self.auth.approve_cad(
                self._token() or "", body.get("password") if body else None,
                body.get("projectId") if body else None,
                body.get("requestSha256") if body else None,
                body.get("evidenceSha256") if body else None,
            )
            if token is None:
                self._json(HTTPStatus.UNAUTHORIZED, {"error": "approval rejected"})
                return
            self._json(HTTPStatus.OK, {"approvalToken": token, "expiresIn": CAD_APPROVAL_SECONDS})
            return
        if path == "/cad-approval/verify":
            supplied = self.headers.get("X-Shinrai-CAD-Verify", "")
            if not supplied or not hmac.compare_digest(supplied, self.auth.cad_verify_token):
                self._json(HTTPStatus.UNAUTHORIZED, {"error": "invalid verifier"})
                return
            body = self._read_json()
            verified = self.auth.verify_cad_approval(
                body.get("approvalToken") if body else None,
                body.get("projectId") if body else None,
                body.get("requestSha256") if body else None,
                body.get("evidenceSha256") if body else None,
            )
            if verified is None:
                self._json(HTTPStatus.UNAUTHORIZED, {"error": "invalid approval"})
                return
            self._json(HTTPStatus.OK, {"valid": True, **verified})
            return
        self._empty(HTTPStatus.NOT_FOUND)


def main() -> None:
    global AUTH
    AUTH = FactoryAuth()
    ThreadingHTTPServer((os.environ.get("FACTORY_AUTH_BIND_HOST", "0.0.0.0"), int(os.environ.get("FACTORY_AUTH_PORT", "7461"))), FactoryAuthHandler).serve_forever(poll_interval=0.5)


if __name__ == "__main__":
    main()
