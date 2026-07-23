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
import html
import json
import os
import re
import secrets
import sqlite3
import stat
import threading
import time
import uuid
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse


COOKIE_NAME = "__Secure-shinrai-factory-session"
MAX_BODY_BYTES = 4096
MAX_TOKEN_LENGTH = 4096
PASSWORD_ITERATIONS = 600_000
SESSION_SECONDS_MIN = 300
SESSION_SECONDS_MAX = 43_200
CAD_APPROVAL_SECONDS = 300
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
PROJECT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
IDENTITY_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@/-]{0,255}$")

LOGIN_STYLE = r"""
:root{color-scheme:dark;--bg:#0b0a09;--panel:#171512;--panel-2:#201d19;--line:#3a3329;--line-soft:#2a251f;--text:#f8f2e8;--muted:#b9ad9b;--quiet:#817767;--amber:#e8c36a;--amber-strong:#ffd987;--red:#b33b2e;--green:#79c99e;--shadow:0 34px 110px rgba(0,0,0,.52)}
*{box-sizing:border-box}
html{min-width:320px;background:var(--bg)}
body{margin:0;min-height:100vh;overflow-x:hidden;background:radial-gradient(circle at 18% 8%,rgba(232,195,106,.12),transparent 34%),radial-gradient(circle at 86% 92%,rgba(179,59,46,.11),transparent 33%),var(--bg);color:var(--text);font:15px/1.55 Inter,ui-sans-serif,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
body::before{content:"";position:fixed;inset:0;pointer-events:none;opacity:.28;background-image:linear-gradient(rgba(255,255,255,.025) 1px,transparent 1px),linear-gradient(90deg,rgba(255,255,255,.025) 1px,transparent 1px);background-size:42px 42px;mask-image:linear-gradient(to bottom,black,transparent 80%)}
.page{position:relative;min-height:100vh;display:grid;grid-template-rows:auto 1fr auto;width:min(1180px,100%);margin:auto;padding:28px clamp(20px,4vw,56px) 22px}
.topbar,.footer{display:flex;align-items:center;justify-content:space-between;gap:18px}
.brand{display:flex;align-items:center;gap:12px;font-weight:760;letter-spacing:-.01em}
.seal{width:38px;height:38px;display:grid;place-items:center;border:1px solid rgba(255,255,255,.16);border-radius:12px;background:linear-gradient(145deg,#c54a38,#7e1f1b);box-shadow:0 10px 30px rgba(179,59,46,.28);color:#fff;font:800 18px/1 Georgia,serif}
.product{color:var(--muted);font-size:13px}.product strong{display:block;color:var(--text);font-size:14px}
.top-actions{display:flex;align-items:center;gap:12px}.secure-pill{display:inline-flex;align-items:center;gap:8px;border:1px solid var(--line);border-radius:999px;background:rgba(23,21,18,.74);padding:7px 11px;color:var(--muted);font-size:12px;font-weight:700}
.secure-pill::before{content:"";width:7px;height:7px;border-radius:50%;background:var(--green);box-shadow:0 0 0 4px rgba(121,201,158,.1)}
.language{display:flex;align-items:center;gap:7px;color:var(--quiet);font-size:12px}.language a{color:var(--muted);text-decoration:none}.language a:hover,.language a:focus-visible{color:var(--text)}.language a[aria-current="page"]{color:var(--amber-strong);font-weight:800}.language a:focus-visible{outline:2px solid var(--amber);outline-offset:3px;border-radius:2px}
.layout{display:grid;grid-template-columns:minmax(0,1.15fr) minmax(360px,.85fr);align-items:center;gap:clamp(40px,8vw,100px);padding:64px 0}
.intro{max-width:620px}.intro h1{margin:0;font-size:clamp(44px,6vw,72px);line-height:1.01;letter-spacing:-.055em;font-weight:760}.intro h1 span{display:block;color:var(--amber-strong)}
.lede{max-width:540px;margin:24px 0 0;color:var(--muted);font-size:clamp(17px,1.8vw,20px)}
.card{position:relative;border:1px solid var(--line);border-radius:26px;background:linear-gradient(165deg,rgba(32,29,25,.98),rgba(18,17,15,.98));box-shadow:var(--shadow);padding:clamp(25px,4vw,38px);overflow:hidden}
.card::before{content:"";position:absolute;inset:0 0 auto;height:1px;background:linear-gradient(90deg,transparent,var(--amber),transparent);opacity:.72}
.card-header{margin-bottom:25px}.card-header h2{margin:0;font-size:29px;letter-spacing:-.035em}.card-header span{display:block;margin-top:7px;color:var(--muted);font-size:13px}
form{display:grid;gap:16px}label{display:grid;gap:8px;color:var(--muted);font-size:12px;font-weight:750;letter-spacing:.02em}
.field{position:relative}.field input{width:100%;min-height:50px;border:1px solid var(--line);border-radius:14px;background:#11100e;color:var(--text);padding:13px 14px;font:inherit;transition:border-color .16s,box-shadow .16s,background .16s}.field input:hover{background:#14120f}.field input:focus{outline:0;border-color:var(--amber);box-shadow:0 0 0 4px rgba(232,195,106,.12)}
.submit{min-height:50px;margin-top:4px;border:0;border-radius:14px;background:linear-gradient(135deg,#fff3cf,var(--amber));color:#1b160d;padding:13px 18px;font:inherit;font-size:14px;font-weight:800;cursor:pointer;box-shadow:0 12px 32px rgba(232,195,106,.14);transition:transform .16s,filter .16s}.submit:hover{filter:brightness(1.05);transform:translateY(-1px)}.submit:focus-visible{outline:3px solid rgba(232,195,106,.4);outline-offset:3px}.submit:disabled{cursor:wait;filter:saturate(.45);transform:none}
#error{min-height:21px;margin:0;color:#ffaaa2;font-size:13px}.boundary{display:flex;gap:10px;align-items:flex-start;margin:2px 0 0;padding-top:17px;border-top:1px solid var(--line-soft);color:var(--muted);font-size:13px}.boundary svg{flex:0 0 auto;color:var(--amber)}
.footer{color:var(--quiet);font-size:12px}.footer strong{color:var(--muted)}
@media(max-width:820px){.page{padding-top:20px}.layout{grid-template-columns:1fr;gap:36px;padding:44px 0}.intro{max-width:680px}.intro h1{font-size:clamp(42px,12vw,68px)}.card{width:100%;max-width:560px}.secure-pill{display:none}}
@media(max-width:480px){.page{padding-inline:16px}.top-actions{gap:8px}.layout{padding-top:34px}.intro h1{font-size:44px}.card{border-radius:21px;padding:24px 20px}}
@media(prefers-reduced-motion:reduce){*{scroll-behavior:auto!important;transition:none!important}}
""".strip()

LOGIN_SCRIPT = r"""
const form=document.getElementById("login"),button=document.getElementById("submit"),error=document.getElementById("error");
const copy=document.documentElement.lang==="ja"?{busy:"確認中…",invalid:"メールアドレスまたはパスワードを確認してください。",unavailable:"Factoryの認証サービスに接続できません。",ready:"続ける"}:{busy:"Signing in…",invalid:"Check your email and password.",unavailable:"Factory sign-in is temporarily unavailable.",ready:"Continue"};
form.addEventListener("submit",async(event)=>{event.preventDefault();error.textContent="";button.disabled=true;button.textContent=copy.busy;const fields=new FormData(form);try{const response=await fetch("/factory/session",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({email:fields.get("email"),password:fields.get("password")})});if(response.ok){location.assign("/factory/");return}error.textContent=copy.invalid}catch(_error){error.textContent=copy.unavailable}button.disabled=false;button.textContent=copy.ready});
""".strip()

LOGIN_COPY = {
    "en": {
        "title": "Sign in · Shinrai Factory",
        "trust": "Private on-prem",
        "hero": "From drawing to <span>3D CAD.</span>",
        "support": "Evidence at every step.",
        "sign_in": "Sign in",
        "workspace": "Factory workspace",
        "email": "Email",
        "password": "Password",
        "continue": "Continue",
        "boundary": "Credentials stay in Factory. CAD requires fresh confirmation.",
        "language": "Language",
    },
    "ja": {
        "title": "サインイン · Shinrai Factory",
        "trust": "オンプレミス専用",
        "hero": "図面から<span>3D CADへ。</span>",
        "support": "すべての工程に根拠を。",
        "sign_in": "サインイン",
        "workspace": "Factoryワークスペース",
        "email": "メールアドレス",
        "password": "パスワード",
        "continue": "続ける",
        "boundary": "認証情報はFactory内に保持されます。CAD生成には再確認が必要です。",
        "language": "言語",
    },
}


def _csp_hash(value: str) -> str:
    return base64.b64encode(hashlib.sha256(value.encode("utf-8")).digest()).decode("ascii")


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


def _optional_secret_file(name: str) -> bytes:
    return _secret_file(name) if os.environ.get(name, "").strip() else b""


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


def _configured_origins() -> tuple[str, ...]:
    values = [
        os.environ.get("FACTORY_AUTH_ORIGIN", ""),
        os.environ.get("FACTORY_AUTH_ALLOWED_ORIGINS", ""),
        os.environ.get("OPEN_DESIGN_ALLOWED_ORIGINS", ""),
    ]
    origins: list[str] = []
    for value in values:
        for raw in value.split(","):
            origin = raw.strip().rstrip("/")
            if not origin or origin in origins:
                continue
            if not origin.startswith("https://"):
                raise RuntimeError("Factory auth origins must be https origins")
            origins.append(origin)
    if not origins:
        raise RuntimeError("FACTORY_AUTH_ORIGIN must be an https origin")
    return tuple(origins)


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
        self.platform_bridge_token = _optional_secret_file("FACTORY_PLATFORM_CAD_BRIDGE_TOKEN_FILE")
        bootstrap_password = _secret_file("FACTORY_AUTH_OPERATOR_PASSWORD_FILE")
        self.operator_email = _normalize_email(required_env("FACTORY_AUTH_OPERATOR_EMAIL"))
        raw_seconds = int(os.environ.get("FACTORY_AUTH_SESSION_SECONDS", "14400"))
        if not SESSION_SECONDS_MIN <= raw_seconds <= SESSION_SECONDS_MAX:
            raise RuntimeError("FACTORY_AUTH_SESSION_SECONDS must be 300..43200")
        self.session_seconds = raw_seconds
        self.allowed_origins = _configured_origins()
        self._lock = threading.Lock()
        self._attempts: dict[str, list[float]] = {}
        database = self.data_dir / "factory-auth.sqlite3"
        self.db = sqlite3.connect(database, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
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
                """CREATE TABLE IF NOT EXISTS platform_cad_approvals (
                     id TEXT PRIMARY KEY, platform_jti TEXT NOT NULL UNIQUE,
                     subject TEXT NOT NULL, tenant TEXT NOT NULL,
                     project_id TEXT NOT NULL, request_sha256 TEXT NOT NULL,
                     evidence_sha256 TEXT NOT NULL, issued_at INTEGER NOT NULL,
                     expires_at INTEGER NOT NULL, token_sha256 TEXT NOT NULL UNIQUE
                   )"""
            )
            self.db.execute(
                """CREATE TABLE IF NOT EXISTS cad_approval_consumptions (
                     approval_id TEXT PRIMARY KEY, adapter TEXT NOT NULL,
                     consumed_at INTEGER NOT NULL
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
            for table in ("platform_cad_approvals", "cad_approval_consumptions"):
                self.db.execute(
                    f"""CREATE TRIGGER IF NOT EXISTS {table}_no_update
                        BEFORE UPDATE ON {table} BEGIN
                          SELECT RAISE(ABORT, '{table} records are immutable');
                        END"""
                )
                self.db.execute(
                    f"""CREATE TRIGGER IF NOT EXISTS {table}_no_delete
                        BEFORE DELETE ON {table} BEGIN
                          SELECT RAISE(ABORT, '{table} records are immutable');
                        END"""
                )
            existing = self.db.execute(
                "SELECT id, email, password_salt, password_hash FROM principals WHERE enabled = 1",
            ).fetchall()
            if not existing:
                salt = secrets.token_bytes(32)
                self.db.execute(
                    "INSERT INTO principals VALUES (?, ?, ?, ?, 1, 1, ?)",
                    (secrets.token_hex(16), self.operator_email, salt, _password_hash(bootstrap_password, salt), int(time.time())),
                )
            elif len(existing) != 1:
                raise RuntimeError("Factory auth requires exactly one active operator")
            else:
                principal = existing[0]
                if _normalize_email(principal["email"]) != self.operator_email:
                    raise RuntimeError("Factory auth active operator email differs from configured operator")
                if not hmac.compare_digest(
                    _password_hash(bootstrap_password, principal["password_salt"]),
                    principal["password_hash"],
                ):
                    salt = secrets.token_bytes(32)
                    self.db.execute(
                        """UPDATE principals
                           SET password_salt = ?, password_hash = ?, auth_version = auth_version + 1
                           WHERE id = ?""",
                        (salt, _password_hash(bootstrap_password, salt), principal["id"]),
                    )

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
            "adapter": "local-operator",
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

    @staticmethod
    def _platform_identity(value: object) -> tuple[str, str, str, int, int] | None:
        if not isinstance(value, dict) or set(value) != {"sub", "tenant", "jti", "iat", "exp"}:
            return None
        subject, tenant, assertion_jti = value.get("sub"), value.get("tenant"), value.get("jti")
        issued_at, expires_at = value.get("iat"), value.get("exp")
        if not all(isinstance(item, str) and IDENTITY_ID_RE.fullmatch(item) for item in (subject, tenant, assertion_jti)):
            return None
        now = int(time.time())
        if not isinstance(issued_at, int) or not isinstance(expires_at, int):
            return None
        if issued_at > now + 30 or expires_at <= now or expires_at <= issued_at or expires_at - issued_at > 120:
            return None
        return subject, tenant, assertion_jti, issued_at, expires_at

    def approve_platform_cad(self, platform_approval: object, project_id: object, request_sha256: object, evidence_sha256: object) -> tuple[str, int] | None:
        fields = self._cad_fields(project_id, request_sha256, evidence_sha256)
        identity = self._platform_identity(platform_approval)
        if fields is None or identity is None:
            return None
        subject, tenant, assertion_jti, _assertion_issued, assertion_expires = identity
        now = int(time.time())
        expires = min(assertion_expires, now + CAD_APPROVAL_SECONDS)
        approval_id = str(uuid.uuid4())
        project, request_hash, evidence_hash = fields
        payload = {
            "aud": "shinrai-factory-cad-approval", "jti": approval_id,
            "adapter": "platform-sso", "platform_jti": assertion_jti,
            "sub": subject, "tenant": tenant, "project": project,
            "request": request_hash, "evidence": evidence_hash,
            "iat": now, "exp": expires,
        }
        encoded = _b64(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8"))
        signature = _b64(hmac.new(self.cad_signing_key, encoded.encode("ascii"), hashlib.sha256).digest())
        token = f"{encoded}.{signature}"
        try:
            with self._lock, self.db:
                self.db.execute(
                    "INSERT INTO platform_cad_approvals VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (approval_id, assertion_jti, subject, tenant, project, request_hash,
                     evidence_hash, now, expires, hashlib.sha256(token.encode("ascii")).hexdigest()),
                )
        except sqlite3.IntegrityError:
            return None
        return token, max(0, expires - now)

    def list_platform_approvals(self, subject: object, tenant: object) -> list[dict[str, object]] | None:
        if not all(isinstance(item, str) and IDENTITY_ID_RE.fullmatch(item) for item in (subject, tenant)):
            return None
        with self._lock:
            self.db.row_factory = sqlite3.Row
            rows = self.db.execute(
                """SELECT a.*, c.consumed_at FROM platform_cad_approvals a
                   LEFT JOIN cad_approval_consumptions c ON c.approval_id = a.id
                   WHERE a.subject = ? AND a.tenant = ?
                   ORDER BY a.issued_at DESC, a.id DESC LIMIT 200""",
                (subject, tenant),
            ).fetchall()
        return [
            {
                "id": row["id"], "product": "factory", "tenant": row["tenant"],
                "action": "cad_draft_generate", "payload_hash": f"sha256:{row['request_sha256']}",
                "consequence": "Generate one evidence-bound non-manufacturing CAD draft",
                "expires_at": row["expires_at"],
                "status": "outcome_unknown" if row["consumed_at"] is not None else "confirmed",
                "confirmed_by": row["subject"], "confirmed_at": row["issued_at"],
                **({"execution_started_at": row["consumed_at"]} if row["consumed_at"] is not None else {}),
                "receipt": row["token_sha256"],
            }
            for row in rows
        ]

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
            if not isinstance(payload.get("exp"), int) or payload["exp"] <= int(time.time()):
                return None
            approval_id, principal_id = payload.get("jti"), payload.get("sub")
            if not isinstance(approval_id, str) or not isinstance(principal_id, str):
                return None
        except (ValueError, TypeError, json.JSONDecodeError, UnicodeDecodeError):
            return None
        adapter = payload.get("adapter", "local-operator")
        now = int(time.time())
        token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
        with self._lock:
            self.db.row_factory = sqlite3.Row
            try:
                self.db.execute("BEGIN IMMEDIATE")
                if adapter == "platform-sso":
                    row = self.db.execute(
                        """SELECT id, subject AS operator FROM platform_cad_approvals
                           WHERE id = ? AND subject = ? AND tenant = ? AND platform_jti = ?
                             AND project_id = ? AND request_sha256 = ? AND evidence_sha256 = ?
                             AND token_sha256 = ? AND expires_at > ?""",
                        (approval_id, principal_id, payload.get("tenant"), payload.get("platform_jti"),
                         project, request_hash, evidence_hash, token_hash, now),
                    ).fetchone()
                elif adapter == "local-operator":
                    version = payload.get("ver")
                    if not isinstance(version, int):
                        self.db.execute("ROLLBACK")
                        return None
                    row = self.db.execute(
                        """SELECT a.id, p.email AS operator FROM cad_approvals a JOIN principals p ON p.id = a.principal_id
                           WHERE a.id = ? AND a.principal_id = ? AND a.project_id = ?
                             AND a.request_sha256 = ? AND a.evidence_sha256 = ?
                             AND a.token_sha256 = ? AND a.expires_at > ?
                             AND p.auth_version = ? AND p.enabled = 1""",
                        (approval_id, principal_id, project, request_hash, evidence_hash,
                         token_hash, now, version),
                    ).fetchone()
                else:
                    self.db.execute("ROLLBACK")
                    return None
                if row is None:
                    self.db.execute("ROLLBACK")
                    return None
                self.db.execute(
                    "INSERT INTO cad_approval_consumptions VALUES (?, ?, ?)",
                    (approval_id, adapter, now),
                )
                self.db.execute("COMMIT")
            except sqlite3.IntegrityError:
                self.db.execute("ROLLBACK")
                return None
            except Exception:
                self.db.execute("ROLLBACK")
                raise
        return {"approvalId": row["id"], "operator": row["operator"]}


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
        supplied = self.headers.get("Origin", "").rstrip("/")
        return any(hmac.compare_digest(supplied, origin) for origin in self.auth.allowed_origins)

    def _platform_bridge_allowed(self) -> bool:
        supplied = self.headers.get("X-Shinrai-Platform-CAD-Bridge", "")
        if not supplied or len(supplied) > 1024 or not self.auth.platform_bridge_token:
            return False
        try:
            encoded = supplied.encode("utf-8")
        except UnicodeEncodeError:
            return False
        return hmac.compare_digest(encoded, self.auth.platform_bridge_token)

    def do_GET(self) -> None:
        parsed_path = urlparse(self.path)
        path = parsed_path.path
        if path == "/health":
            self._empty(HTTPStatus.OK)
            return
        if path == "/login":
            requested_locale = parse_qs(parsed_path.query).get("lang", [""])[0].lower()
            if requested_locale not in LOGIN_COPY:
                requested_locale = "ja" if self.headers.get("Accept-Language", "").lower().startswith("ja") else "en"
            copy = LOGIN_COPY[requested_locale]
            operator_email = html.escape(self.auth.operator_email, quote=True)
            body = f'''<!doctype html>
<html lang="{requested_locale}" data-shinrai-product="factory">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <meta name="theme-color" content="#0b0a09">
  <title>{copy["title"]}</title>
  <style>{LOGIN_STYLE}</style>
</head>
<body>
  <main class="page">
    <header class="topbar">
      <div class="brand" aria-label="Shinrai, Factory">
        <span class="seal" aria-hidden="true">信</span>
        <span class="product"><strong>Shinrai</strong>Factory</span>
      </div>
      <div class="top-actions">
        <nav class="language" aria-label="{copy["language"]}">
          <a href="/factory/login?lang=en" lang="en"{' aria-current="page"' if requested_locale == "en" else ""}>EN</a>
          <span aria-hidden="true">/</span>
          <a href="/factory/login?lang=ja" lang="ja"{' aria-current="page"' if requested_locale == "ja" else ""}>日本語</a>
        </nav>
        <span class="secure-pill">{copy["trust"]}</span>
      </div>
    </header>

    <section class="layout" aria-labelledby="factory-title">
      <div class="intro">
        <h1 id="factory-title">{copy["hero"]}</h1>
        <p class="lede">{copy["support"]}</p>
      </div>

      <section class="card" aria-labelledby="sign-in-title">
        <header class="card-header">
          <h2 id="sign-in-title">{copy["sign_in"]}</h2>
          <span>{copy["workspace"]}</span>
        </header>
        <form id="login">
          <label for="email">{copy["email"]}
            <span class="field"><input id="email" name="email" type="email" value="{operator_email}" autocomplete="username" spellcheck="false" required></span>
          </label>
          <label for="password">{copy["password"]}
            <span class="field"><input id="password" name="password" type="password" autocomplete="current-password" required autofocus></span>
          </label>
          <button class="submit" id="submit" type="submit">{copy["continue"]}</button>
          <p id="error" role="alert" aria-live="polite"></p>
          <p class="boundary">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M7 10V8a5 5 0 0 1 10 0v2"/><rect x="5" y="10" width="14" height="10" rx="2"/><path d="M12 14v2"/></svg>
            <span>{copy["boundary"]}</span>
          </p>
        </form>
      </section>
    </section>

    <footer class="footer"><span><strong>Built by Shinrai</strong> · Private · Auditable</span></footer>
  </main>
  <script>{LOGIN_SCRIPT}</script>
</body>
</html>'''.encode("utf-8")
            self._headers(HTTPStatus.OK, len(body), "text/html; charset=utf-8")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; "
                f"style-src 'sha256-{_csp_hash(LOGIN_STYLE)}'; "
                f"script-src 'sha256-{_csp_hash(LOGIN_SCRIPT)}'; "
                "connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
            )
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
        if path == "/cad-approval/platform":
            if not self._platform_bridge_allowed():
                self._json(HTTPStatus.UNAUTHORIZED, {"error": "invalid platform bridge"})
                return
            body = self._read_json()
            approved = self.auth.approve_platform_cad(
                body.get("platformApproval") if body else None,
                body.get("projectId") if body else None,
                body.get("requestSha256") if body else None,
                body.get("evidenceSha256") if body else None,
            )
            if approved is None:
                self._json(HTTPStatus.UNAUTHORIZED, {"error": "platform approval rejected"})
                return
            token, expires_in = approved
            self._json(HTTPStatus.OK, {"approvalToken": token, "expiresIn": expires_in})
            return
        if path == "/approvals/platform/list":
            if not self._platform_bridge_allowed():
                self._json(HTTPStatus.UNAUTHORIZED, {"error": "invalid platform bridge"})
                return
            body = self._read_json()
            approvals = self.auth.list_platform_approvals(
                body.get("sub") if body else None,
                body.get("tenant") if body else None,
            )
            if approvals is None:
                self._json(HTTPStatus.BAD_REQUEST, {"error": "invalid platform identity"})
                return
            self._json(HTTPStatus.OK, {"approvals": approvals})
            return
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
