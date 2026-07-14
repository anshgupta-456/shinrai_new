from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import html
import imaplib
import json
import os
import re
import sqlite3
import ssl
import tempfile
import threading
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from email import policy
from email.message import Message
from email.parser import BytesParser
from email.utils import getaddresses, parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable, Iterable, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

MAX_RAW_BYTES = 20 * 1024 * 1024
MAX_BODY_CHARS = 200_000
MAX_ATTACHMENTS = 32
MAX_FETCH_PER_SYNC = 40
PROJECT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{7,127}$")
CATALOG_ID_RE = re.compile(r"^(cli|prj|case)_[0-9a-f]{32}$")
PUBLIC_MAIL_DOMAINS = frozenset(
    {
        "gmail.com",
        "googlemail.com",
        "hotmail.com",
        "icloud.com",
        "outlook.com",
        "yahoo.co.jp",
        "yahoo.com",
    }
)


class IntakeError(Exception):
    pass


class ProviderError(IntakeError):
    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._chunks: list[str] = []
        self._suppressed_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs
        if tag.lower() in {"script", "style", "template", "noscript"}:
            self._suppressed_depth += 1
        elif tag.lower() in {"br", "p", "div", "li", "tr", "h1", "h2", "h3", "h4"}:
            self._chunks.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style", "template", "noscript"}:
            self._suppressed_depth = max(0, self._suppressed_depth - 1)
        elif tag.lower() in {"p", "div", "li", "tr", "h1", "h2", "h3", "h4"}:
            self._chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if self._suppressed_depth == 0:
            self._chunks.append(data)

    def text(self) -> str:
        value = "".join(self._chunks)
        value = re.sub(r"[\t\r\f\v ]+", " ", value)
        value = re.sub(r"\n{3,}", "\n\n", value)
        return html.unescape(value).strip()


def html_to_text(value: str) -> str:
    parser = _TextExtractor()
    parser.feed(value)
    parser.close()
    return parser.text()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _header(value: object) -> str:
    return str(value or "").replace("\x00", "").strip()


def _addresses(values: Iterable[object]) -> list[str]:
    pairs = getaddresses([_header(value) for value in values if value is not None])
    return [address.strip().lower() for _, address in pairs if address.strip()]


def _date(value: object, fallback: str) -> str:
    if value is None:
        return fallback
    try:
        parsed = parsedate_to_datetime(_header(value))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    except (TypeError, ValueError, OverflowError):
        return fallback


def safe_filename(value: str | None, ordinal: int) -> str:
    normalized = unicodedata.normalize("NFKC", value or "")
    normalized = normalized.replace("\\", "/").split("/")[-1]
    normalized = "".join(ch for ch in normalized if unicodedata.category(ch)[0] != "C")
    normalized = re.sub(r"[<>:\"/\\|?*]", "_", normalized).strip(" .")
    if not normalized:
        normalized = f"attachment-{ordinal:02d}.bin"
    while len(normalized.encode("utf-8")) > 180:
        normalized = normalized[:-1]
    return normalized or f"attachment-{ordinal:02d}.bin"


def safe_slug(value: str, fallback: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).strip().casefold()
    normalized = re.sub(r"[\\/]+", "-", normalized)
    normalized = "".join(
        ch if ch.isalnum() or ch in {"-", "_"} else "-"
        for ch in normalized
        if unicodedata.category(ch)[0] != "C"
    )
    normalized = re.sub(r"[-_]{2,}", "-", normalized).strip("-_. ")
    return (normalized[:64].strip("-_. ") or fallback).lower()


def _bounded_text(value: object, field: str, *, maximum: int = 200) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).replace("\x00", "").strip()
    if not text or len(text) > maximum or any(ord(ch) < 32 for ch in text):
        raise IntakeError(f"{field} must be between 1 and {maximum} characters")
    return text


def _catalog_id(value: object, prefix: str) -> str:
    text = str(value or "")
    if not CATALOG_ID_RE.fullmatch(text) or not text.startswith(f"{prefix}_"):
        raise IntakeError(f"invalid {prefix} id")
    return text


def _canonical_json(payload: object) -> bytes:
    return (
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode("utf-8")


def _normalize_identity(kind: str, value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).strip().lower()
    if kind == "email":
        addresses = _addresses([normalized])
        if len(addresses) != 1 or addresses[0] != normalized or "@" not in normalized:
            raise IntakeError("invalid email identity")
    elif kind == "domain":
        normalized = normalized.removeprefix("@")
        if (
            not normalized
            or len(normalized) > 253
            or normalized in PUBLIC_MAIL_DOMAINS
            or not re.fullmatch(r"[a-z0-9.-]+", normalized)
            or ".." in normalized
            or "." not in normalized
        ):
            raise IntakeError("invalid or public mailbox domain identity")
    else:
        raise IntakeError("identity kind must be email or domain")
    return normalized


def _normalize_alias(value: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", value).casefold()).strip()


def _source_contains_alias(source: str, alias: str, kind: str) -> bool:
    if kind in {"code", "po", "rfq"}:
        return re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", source) is not None
    return alias in source


def _part_bytes(part: Message) -> bytes:
    payload = part.get_payload(decode=True)
    if isinstance(payload, bytes):
        return payload
    content = part.get_content()
    if isinstance(content, bytes):
        return content
    charset = part.get_content_charset() or "utf-8"
    return str(content).encode(charset, errors="replace")


def _part_text(part: Message) -> str:
    try:
        content = part.get_content()
        if isinstance(content, str):
            return content
        if isinstance(content, bytes):
            return content.decode(part.get_content_charset() or "utf-8", errors="replace")
    except (LookupError, UnicodeError):
        pass
    return _part_bytes(part).decode("utf-8", errors="replace")


@dataclass(frozen=True)
class ParsedAttachment:
    ordinal: int
    original_name: str
    safe_name: str
    mime_type: str
    disposition: str
    content: bytes
    sha256: str


@dataclass(frozen=True)
class ParsedMail:
    message_id_header: str
    subject: str
    from_addresses: list[str]
    to_addresses: list[str]
    cc_addresses: list[str]
    sent_at: str
    body_text: str
    attachments: list[ParsedAttachment]


@dataclass(frozen=True)
class ProviderMessage:
    key: str
    raw: bytes
    received_at: str


@dataclass(frozen=True)
class ProviderBatch:
    mode: str
    cursor: str
    messages: list[ProviderMessage]


class MailProvider(Protocol):
    provider: str
    account_id: str
    mailbox_label: str

    def fetch(self, cursor: str | None) -> ProviderBatch: ...


JsonTransport = Callable[
    [str, str, dict[str, str], object], tuple[int, dict[str, object]]
]


def _json_transport(
    method: str,
    url: str,
    headers: dict[str, str],
    body: bytes | None,
) -> tuple[int, dict[str, object]]:
    request = Request(url, method=method, headers=headers, data=body)
    try:
        with urlopen(request, timeout=30) as response:
            payload = json.loads(response.read())
            if not isinstance(payload, dict):
                raise ProviderError("provider returned a non-object response")
            return response.status, payload
    except HTTPError as error:
        try:
            payload = json.loads(error.read())
        except (json.JSONDecodeError, UnicodeDecodeError):
            payload = {}
        message = "provider request failed"
        if isinstance(payload, dict):
            provider_error = payload.get("error")
            if isinstance(provider_error, dict) and isinstance(provider_error.get("message"), str):
                message = provider_error["message"]
        raise ProviderError(message[:300], status=error.code) from error
    except (URLError, TimeoutError) as error:
        raise ProviderError("provider is unavailable") from error


@dataclass(frozen=True)
class GmailConfig:
    user: str
    access_token: str | None = None
    client_id: str | None = None
    client_secret: str | None = None
    refresh_token: str | None = None
    max_results: int = MAX_FETCH_PER_SYNC

    @property
    def account_id(self) -> str:
        digest = hashlib.sha256(f"gmail\0{self.user.lower()}".encode("utf-8")).hexdigest()[:24]
        return f"gmail-{digest}"


def gmail_config_from_env(env: dict[str, str] | None = None) -> GmailConfig | None:
    source = env or os.environ
    user = source.get("FACTORY_MAIL_GMAIL_USER", "").strip()
    access_token = source.get("FACTORY_MAIL_GMAIL_ACCESS_TOKEN", "").strip() or None
    client_id = source.get("FACTORY_MAIL_GMAIL_CLIENT_ID", "").strip() or None
    client_secret = source.get("FACTORY_MAIL_GMAIL_CLIENT_SECRET", "").strip() or None
    refresh_token = source.get("FACTORY_MAIL_GMAIL_REFRESH_TOKEN", "").strip() or None
    values = [user, access_token, client_id, client_secret, refresh_token]
    if not any(values):
        return None
    if not user or "@" not in user:
        raise IntakeError("Gmail user must be a mailbox address")
    has_refresh = all([client_id, client_secret, refresh_token])
    if not access_token and not has_refresh:
        raise IntakeError(
            "Gmail requires an access token or client ID, client secret, and refresh token"
        )
    if any([client_id, client_secret, refresh_token]) and not has_refresh:
        raise IntakeError("Gmail refresh credentials must be configured together")
    try:
        max_results = int(source.get("FACTORY_MAIL_GMAIL_MAX_RESULTS", str(MAX_FETCH_PER_SYNC)))
    except ValueError as error:
        raise IntakeError("Gmail max results must be an integer") from error
    if not 1 <= max_results <= 100:
        raise IntakeError("Gmail max results must be between 1 and 100")
    return GmailConfig(
        user=user.lower(),
        access_token=access_token,
        client_id=client_id,
        client_secret=client_secret,
        refresh_token=refresh_token,
        max_results=max_results,
    )


class GmailAdapter:
    provider = "gmail"

    def __init__(self, config: GmailConfig, transport: JsonTransport = _json_transport) -> None:
        self.config = config
        self.transport = transport
        self.account_id = config.account_id
        self.mailbox_label = config.user
        self._access_token = config.access_token

    def _token(self, *, force_refresh: bool = False) -> str:
        if self._access_token and not force_refresh:
            return self._access_token
        assert self.config.client_id is not None
        assert self.config.client_secret is not None
        assert self.config.refresh_token is not None
        body = urlencode(
            {
                "client_id": self.config.client_id,
                "client_secret": self.config.client_secret,
                "refresh_token": self.config.refresh_token,
                "grant_type": "refresh_token",
            }
        ).encode("ascii")
        _, payload = self.transport(
            "POST",
            "https://oauth2.googleapis.com/token",
            {"Content-Type": "application/x-www-form-urlencoded"},
            body,
        )
        token = payload.get("access_token")
        if not isinstance(token, str) or not token:
            raise ProviderError("Gmail token response omitted access_token")
        self._access_token = token
        return token

    def _get(self, path: str, query: dict[str, str] | None = None) -> dict[str, object]:
        suffix = f"?{urlencode(query)}" if query else ""
        url = f"https://gmail.googleapis.com/gmail/v1/users/{quote(self.config.user, safe='')}/{path}{suffix}"
        try:
            _, payload = self.transport(
                "GET",
                url,
                {"Authorization": f"Bearer {self._token()}", "Accept": "application/json"},
                None,
            )
        except ProviderError as error:
            can_refresh = all(
                [self.config.client_id, self.config.client_secret, self.config.refresh_token]
            )
            if error.status != 401 or not can_refresh:
                raise
            self._access_token = None
            _, payload = self.transport(
                "GET",
                url,
                {
                    "Authorization": f"Bearer {self._token(force_refresh=True)}",
                    "Accept": "application/json",
                },
                None,
            )
        return payload

    def _raw_message(self, message_id: str) -> tuple[ProviderMessage, str]:
        payload = self._get(f"messages/{quote(message_id, safe='')}", {"format": "raw"})
        encoded = payload.get("raw")
        history_id = payload.get("historyId")
        if not isinstance(encoded, str) or not isinstance(history_id, str):
            raise ProviderError("Gmail raw message omitted raw or historyId")
        try:
            raw = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
        except (ValueError, binascii.Error) as error:
            raise ProviderError("Gmail raw message is invalid base64url") from error
        internal_date = payload.get("internalDate")
        try:
            received_at = datetime.fromtimestamp(
                int(str(internal_date)) / 1000,
                tz=timezone.utc,
            ).isoformat().replace("+00:00", "Z")
        except (TypeError, ValueError, OverflowError):
            received_at = utc_now()
        return ProviderMessage(message_id, raw, received_at), history_id

    def _full(self) -> ProviderBatch:
        payload = self._get(
            "messages",
            {"maxResults": str(self.config.max_results), "labelIds": "INBOX"},
        )
        refs = payload.get("messages") if isinstance(payload.get("messages"), list) else []
        ids = [item.get("id") for item in refs if isinstance(item, dict)]
        messages: list[ProviderMessage] = []
        cursor = "0"
        for message_id in ids:
            if not isinstance(message_id, str) or not message_id:
                continue
            message, history_id = self._raw_message(message_id)
            messages.append(message)
            if history_id.isdigit() and int(history_id) > int(cursor):
                cursor = history_id
        if cursor == "0":
            profile = self._get("profile")
            history_id = profile.get("historyId")
            if not isinstance(history_id, str) or not history_id.isdigit():
                raise ProviderError("Gmail profile omitted historyId")
            cursor = history_id
        return ProviderBatch("full", cursor, messages)

    def fetch(self, cursor: str | None) -> ProviderBatch:
        if not cursor:
            return self._full()
        history_cursor = cursor
        pending_ids: list[str] = []
        if cursor.startswith("{"):
            try:
                state = json.loads(cursor)
            except json.JSONDecodeError as error:
                raise ProviderError("stored Gmail cursor is invalid") from error
            if not isinstance(state, dict):
                raise ProviderError("stored Gmail cursor is invalid")
            history_value = state.get("historyId")
            pending_value = state.get("pending")
            if not isinstance(history_value, str) or not history_value.isdigit():
                raise ProviderError("stored Gmail historyId is invalid")
            if not isinstance(pending_value, list) or not all(
                isinstance(item, str) and item for item in pending_value
            ):
                raise ProviderError("stored Gmail pending queue is invalid")
            history_cursor = history_value
            pending_ids = list(dict.fromkeys(pending_value))
        if pending_ids:
            selected = pending_ids[: self.config.max_results]
            remaining = pending_ids[self.config.max_results :]
            messages = [self._raw_message(message_id)[0] for message_id in selected]
            next_cursor = (
                _canonical_json({"historyId": history_cursor, "pending": remaining})
                .decode("utf-8")
                .strip()
                if remaining
                else history_cursor
            )
            return ProviderBatch("pending", next_cursor, messages)
        message_ids: list[str] = []
        next_page: str | None = None
        latest_cursor = history_cursor
        try:
            while True:
                query = {"startHistoryId": history_cursor, "historyTypes": "messageAdded"}
                if next_page:
                    query["pageToken"] = next_page
                payload = self._get("history", query)
                response_cursor = payload.get("historyId")
                if isinstance(response_cursor, str) and response_cursor.isdigit():
                    latest_cursor = response_cursor
                history = payload.get("history") if isinstance(payload.get("history"), list) else []
                for event in history:
                    if not isinstance(event, dict):
                        continue
                    additions = event.get("messagesAdded")
                    if not isinstance(additions, list):
                        continue
                    for addition in additions:
                        message = addition.get("message") if isinstance(addition, dict) else None
                        message_id = message.get("id") if isinstance(message, dict) else None
                        labels = message.get("labelIds") if isinstance(message, dict) else None
                        if (
                            isinstance(message_id, str)
                            and message_id not in message_ids
                            and (not isinstance(labels, list) or "INBOX" in labels)
                        ):
                            message_ids.append(message_id)
                            if len(message_ids) > 2_000:
                                raise ProviderError("Gmail change backlog exceeds the safe pending limit")
                next_page_value = payload.get("nextPageToken")
                next_page = next_page_value if isinstance(next_page_value, str) else None
                if not next_page:
                    break
        except ProviderError as error:
            if error.status == 404:
                return self._full()
            raise
        messages: list[ProviderMessage] = []
        selected = message_ids[: self.config.max_results]
        remaining = message_ids[self.config.max_results :]
        for message_id in selected:
            message, _history_id = self._raw_message(message_id)
            messages.append(message)
        next_cursor = (
            _canonical_json({"historyId": latest_cursor, "pending": remaining})
            .decode("utf-8")
            .strip()
            if remaining
            else latest_cursor
        )
        return ProviderBatch("partial", next_cursor, messages)


def parse_mail(raw: bytes, received_at: str) -> ParsedMail:
    if not raw or len(raw) > MAX_RAW_BYTES:
        raise IntakeError(f"raw message must be between 1 and {MAX_RAW_BYTES} bytes")
    try:
        message = BytesParser(policy=policy.default).parsebytes(raw)
    except Exception as error:
        raise IntakeError(f"invalid RFC822 message: {error}") from error

    plain_parts: list[str] = []
    html_parts: list[str] = []
    attachments: list[ParsedAttachment] = []
    for part in message.walk():
        if part.is_multipart():
            continue
        filename = part.get_filename()
        disposition = (part.get_content_disposition() or "").lower()
        is_attachment = disposition == "attachment" or bool(filename)
        if is_attachment:
            if len(attachments) >= MAX_ATTACHMENTS:
                raise IntakeError(f"message exceeds {MAX_ATTACHMENTS} attachments")
            content = _part_bytes(part)
            ordinal = len(attachments) + 1
            original_name = _header(filename) or f"attachment-{ordinal:02d}.bin"
            digest = hashlib.sha256(content).hexdigest()
            attachments.append(
                ParsedAttachment(
                    ordinal=ordinal,
                    original_name=original_name,
                    safe_name=safe_filename(original_name, ordinal),
                    mime_type=part.get_content_type() or "application/octet-stream",
                    disposition=disposition or "attachment",
                    content=content,
                    sha256=digest,
                )
            )
            continue
        if part.get_content_type() == "text/plain":
            plain_parts.append(_part_text(part))
        elif part.get_content_type() == "text/html":
            html_parts.append(_part_text(part))

    body_text = "\n\n".join(value.strip() for value in plain_parts if value.strip())
    if not body_text and html_parts:
        body_text = html_to_text("\n".join(html_parts))
    body_text = body_text.replace("\x00", "")[:MAX_BODY_CHARS]
    return ParsedMail(
        message_id_header=_header(message.get("Message-ID")),
        subject=_header(message.get("Subject")) or "(no subject)",
        from_addresses=_addresses(message.get_all("From", [])),
        to_addresses=_addresses(message.get_all("To", [])),
        cc_addresses=_addresses(message.get_all("Cc", [])),
        sent_at=_date(message.get("Date"), received_at),
        body_text=body_text,
        attachments=attachments,
    )


def _atomic_write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.exists():
        if path.is_symlink() or not path.is_file():
            raise IntakeError(f"refusing unsafe evidence target: {path.name}")
        if hashlib.sha256(path.read_bytes()).digest() == hashlib.sha256(content).digest():
            return
        raise IntakeError(f"refusing to replace immutable evidence: {path.name}")
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        os.chmod(path, 0o400)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


class MailStore:
    def __init__(self, data_dir: str | Path) -> None:
        self.root = Path(data_dir).resolve()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.root, 0o700)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.root / "mail.sqlite3", check_same_thread=False, timeout=10)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.execute("PRAGMA synchronous = FULL")
        self._db.execute("PRAGMA trusted_schema = OFF")
        self._db.execute("PRAGMA busy_timeout = 10000")
        self._migrate()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _migrate(self) -> None:
        with self._lock, self._db:
            self._db.executescript(
                """
                CREATE TABLE IF NOT EXISTS mailbox_state (
                    mailbox_id TEXT PRIMARY KEY,
                    uid_validity INTEGER,
                    last_uid INTEGER NOT NULL DEFAULT 0,
                    last_sync_at TEXT,
                    last_error TEXT
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY,
                    dedupe_key TEXT NOT NULL UNIQUE,
                    source TEXT NOT NULL,
                    mailbox_id TEXT NOT NULL,
                    uid_validity INTEGER,
                    uid INTEGER,
                    provider_message_key TEXT,
                    message_id_header TEXT NOT NULL,
                    raw_sha256 TEXT NOT NULL,
                    raw_path TEXT NOT NULL,
                    received_at TEXT NOT NULL,
                    sent_at TEXT NOT NULL,
                    from_json TEXT NOT NULL,
                    to_json TEXT NOT NULL,
                    cc_json TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    body_text TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'new' CHECK(status IN ('new', 'promoted')),
                    project_id TEXT,
                    created_at TEXT NOT NULL,
                    promoted_at TEXT
                );
                CREATE INDEX IF NOT EXISTS messages_received_idx
                    ON messages(received_at DESC, id DESC);
                CREATE TABLE IF NOT EXISTS attachments (
                    id TEXT PRIMARY KEY,
                    message_id TEXT NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
                    ordinal INTEGER NOT NULL,
                    original_name TEXT NOT NULL,
                    stored_name TEXT NOT NULL,
                    mime_type TEXT NOT NULL,
                    disposition TEXT NOT NULL,
                    size INTEGER NOT NULL,
                    sha256 TEXT NOT NULL,
                    path TEXT NOT NULL,
                    UNIQUE(message_id, ordinal)
                );
                CREATE TABLE IF NOT EXISTS rejections (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    mailbox_id TEXT NOT NULL,
                    uid_validity INTEGER NOT NULL,
                    uid INTEGER NOT NULL,
                    reason TEXT NOT NULL,
                    size INTEGER,
                    created_at TEXT NOT NULL,
                    UNIQUE(mailbox_id, uid_validity, uid)
                );
                CREATE TABLE IF NOT EXISTS provider_cursors (
                    provider TEXT NOT NULL,
                    account_id TEXT NOT NULL,
                    cursor TEXT,
                    last_sync_at TEXT,
                    last_error TEXT,
                    PRIMARY KEY(provider, account_id)
                );
                CREATE TABLE IF NOT EXISTS clients (
                    id TEXT PRIMARY KEY,
                    slug TEXT NOT NULL UNIQUE,
                    display_name TEXT NOT NULL,
                    legal_name TEXT,
                    status TEXT NOT NULL DEFAULT 'active'
                        CHECK(status IN ('active', 'inactive')),
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS client_identities (
                    id TEXT PRIMARY KEY,
                    client_id TEXT NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
                    kind TEXT NOT NULL CHECK(kind IN ('email', 'domain')),
                    value TEXT NOT NULL,
                    verified INTEGER NOT NULL DEFAULT 1 CHECK(verified IN (0, 1)),
                    source TEXT NOT NULL DEFAULT 'operator',
                    created_at TEXT NOT NULL,
                    UNIQUE(kind, value)
                );
                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY,
                    client_id TEXT NOT NULL REFERENCES clients(id) ON DELETE RESTRICT,
                    slug TEXT NOT NULL,
                    name TEXT NOT NULL,
                    code TEXT,
                    status TEXT NOT NULL DEFAULT 'active'
                        CHECK(status IN ('provisional', 'active', 'closed')),
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(client_id, slug),
                    UNIQUE(client_id, code)
                );
                CREATE TABLE IF NOT EXISTS project_aliases (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                    kind TEXT NOT NULL CHECK(kind IN ('code', 'name', 'po', 'rfq', 'alias')),
                    value TEXT NOT NULL,
                    normalized_value TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(project_id, kind, normalized_value)
                );
                CREATE INDEX IF NOT EXISTS project_alias_value_idx
                    ON project_aliases(normalized_value, project_id);
                CREATE TABLE IF NOT EXISTS intake_cases (
                    id TEXT PRIMARY KEY,
                    message_id TEXT NOT NULL UNIQUE REFERENCES messages(id) ON DELETE RESTRICT,
                    status TEXT NOT NULL DEFAULT 'needs_routing_review'
                        CHECK(status IN ('needs_routing_review', 'assigned', 'promoted')),
                    client_id TEXT REFERENCES clients(id) ON DELETE RESTRICT,
                    project_id TEXT REFERENCES projects(id) ON DELETE RESTRICT,
                    route_hash TEXT,
                    version INTEGER NOT NULL DEFAULT 1,
                    assigned_by TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    promoted_at TEXT
                );
                CREATE TABLE IF NOT EXISTS routing_candidates (
                    case_id TEXT NOT NULL REFERENCES intake_cases(id) ON DELETE CASCADE,
                    candidate_key TEXT NOT NULL,
                    client_id TEXT REFERENCES clients(id) ON DELETE CASCADE,
                    project_id TEXT REFERENCES projects(id) ON DELETE CASCADE,
                    score INTEGER NOT NULL,
                    evidence_json TEXT NOT NULL,
                    route_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY(case_id, candidate_key)
                );
                CREATE TABLE IF NOT EXISTS promotions (
                    id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL UNIQUE REFERENCES intake_cases(id) ON DELETE RESTRICT,
                    message_id TEXT NOT NULL UNIQUE REFERENCES messages(id) ON DELETE RESTRICT,
                    client_id TEXT NOT NULL REFERENCES clients(id) ON DELETE RESTRICT,
                    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
                    canonical_path TEXT NOT NULL UNIQUE,
                    manifest_sha256 TEXT NOT NULL,
                    route_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS evidence_index_queue (
                    id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL UNIQUE REFERENCES intake_cases(id) ON DELETE RESTRICT,
                    client_id TEXT NOT NULL REFERENCES clients(id) ON DELETE RESTRICT,
                    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
                    source_sha256 TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'queued'
                        CHECK(status IN ('queued', 'processing', 'indexed', 'failed')),
                    attempts INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    last_error TEXT
                );
                CREATE TABLE IF NOT EXISTS audit_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL,
                    entity_type TEXT NOT NULL,
                    entity_id TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS audit_entity_idx
                    ON audit_events(entity_type, entity_id, id);
                """
            )
            message_columns = {
                row["name"] for row in self._db.execute("PRAGMA table_info(messages)").fetchall()
            }
            if "provider_message_key" not in message_columns:
                self._db.execute("ALTER TABLE messages ADD COLUMN provider_message_key TEXT")
            self._db.execute(
                """
                INSERT OR IGNORE INTO intake_cases (
                    id, message_id, status, version, created_at, updated_at
                )
                SELECT 'case_' || replace(id, '-', ''), id, 'needs_routing_review', 1,
                       created_at, created_at
                  FROM messages
                """
            )
            self._db.execute(
                """
                UPDATE promotions
                   SET canonical_path = canonical_path || '/00-mail/' || message_id
                 WHERE canonical_path NOT LIKE '%/00-mail/' || message_id
                """
            )

    def _row_to_summary(self, row: sqlite3.Row) -> dict[str, object]:
        return {
            "id": row["id"],
            "source": row["source"],
            "mailboxId": row["mailbox_id"],
            "messageId": row["message_id_header"],
            "rawSha256": row["raw_sha256"],
            "receivedAt": row["received_at"],
            "sentAt": row["sent_at"],
            "from": json.loads(row["from_json"]),
            "to": json.loads(row["to_json"]),
            "cc": json.loads(row["cc_json"]),
            "subject": row["subject"],
            "bodyText": row["body_text"],
            "status": row["status"],
            "projectId": row["project_id"],
            "createdAt": row["created_at"],
            "promotedAt": row["promoted_at"],
        }

    def ingest(
        self,
        raw: bytes,
        *,
        source: str,
        mailbox_id: str,
        uid_validity: int | None = None,
        uid: int | None = None,
        provider_message_key: str | None = None,
        received_at: str | None = None,
    ) -> dict[str, object]:
        received = received_at or utc_now()
        raw_sha256 = hashlib.sha256(raw).hexdigest()
        if source == "imap":
            if uid_validity is None or uid is None:
                raise IntakeError("IMAP intake requires UIDVALIDITY and UID")
            dedupe_source = f"imap\0{mailbox_id}\0{uid_validity}\0{uid}"
        elif source == "import":
            dedupe_source = f"import\0{raw_sha256}"
        elif source in {"gmail", "graph"}:
            if not provider_message_key or len(provider_message_key) > 512:
                raise IntakeError(f"{source} intake requires a bounded provider message key")
            dedupe_source = f"{source}\0{mailbox_id}\0{provider_message_key}"
        else:
            raise IntakeError("unsupported intake source")
        dedupe_key = hashlib.sha256(dedupe_source.encode("utf-8")).hexdigest()
        message_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"shinrai-factory-mail:{dedupe_key}"))

        with self._lock:
            existing = self._db.execute(
                "SELECT * FROM messages WHERE dedupe_key = ?", (dedupe_key,)
            ).fetchone()
            if existing is not None:
                return {**self._row_to_summary(existing), "duplicate": True}

            parsed = parse_mail(raw, received)
            raw_rel = f"raw/{message_id}.eml"
            raw_path = self.root / raw_rel
            attachment_rows: list[tuple[object, ...]] = []
            written: list[Path] = []
            try:
                _atomic_write(raw_path, raw)
                written.append(raw_path)
                for attachment in parsed.attachments:
                    stored_name = (
                        f"{attachment.ordinal:02d}-{attachment.sha256[:12]}-{attachment.safe_name}"
                    )
                    relative = f"attachments/{message_id}/{stored_name}"
                    target = self.root / relative
                    _atomic_write(target, attachment.content)
                    written.append(target)
                    attachment_id = str(
                        uuid.uuid5(
                            uuid.NAMESPACE_URL,
                            f"shinrai-factory-attachment:{message_id}:{attachment.ordinal}:{attachment.sha256}",
                        )
                    )
                    attachment_rows.append(
                        (
                            attachment_id,
                            message_id,
                            attachment.ordinal,
                            attachment.original_name,
                            stored_name,
                            attachment.mime_type,
                            attachment.disposition,
                            len(attachment.content),
                            attachment.sha256,
                            relative,
                        )
                    )
                created_at = utc_now()
                with self._db:
                    self._db.execute(
                        """
                        INSERT INTO messages (
                            id, dedupe_key, source, mailbox_id, uid_validity, uid,
                            provider_message_key, message_id_header, raw_sha256, raw_path, received_at, sent_at,
                            from_json, to_json, cc_json, subject, body_text, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            message_id,
                            dedupe_key,
                            source,
                            mailbox_id,
                            uid_validity,
                            uid,
                            provider_message_key,
                            parsed.message_id_header,
                            raw_sha256,
                            raw_rel,
                            received,
                            parsed.sent_at,
                            json.dumps(parsed.from_addresses, ensure_ascii=False),
                            json.dumps(parsed.to_addresses, ensure_ascii=False),
                            json.dumps(parsed.cc_addresses, ensure_ascii=False),
                            parsed.subject,
                            parsed.body_text,
                            created_at,
                        ),
                    )
                    self._db.executemany(
                        """
                        INSERT INTO attachments (
                            id, message_id, ordinal, original_name, stored_name,
                            mime_type, disposition, size, sha256, path
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        attachment_rows,
                    )
                    self._db.execute(
                        """
                        INSERT INTO intake_cases (
                            id, message_id, status, version, created_at, updated_at
                        ) VALUES (?, ?, 'needs_routing_review', 1, ?, ?)
                        """,
                        (
                            f"case_{message_id.replace('-', '')}",
                            message_id,
                            created_at,
                            created_at,
                        ),
                    )
            except Exception:
                for path in reversed(written):
                    try:
                        path.unlink()
                    except FileNotFoundError:
                        pass
                raise
            row = self._db.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
            assert row is not None
            return {**self._row_to_summary(row), "duplicate": False}

    def list_messages(self, limit: int = 100) -> list[dict[str, object]]:
        bounded = min(200, max(1, limit))
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM messages ORDER BY received_at DESC, id DESC LIMIT ?", (bounded,)
            ).fetchall()
            counts = {
                row["message_id"]: row["count"]
                for row in self._db.execute(
                    "SELECT message_id, COUNT(*) AS count FROM attachments GROUP BY message_id"
                ).fetchall()
            }
        return [
            {**self._row_to_summary(row), "attachmentCount": counts.get(row["id"], 0)}
            for row in rows
        ]

    def get_message(self, message_id: str) -> dict[str, object] | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
            if row is None:
                return None
            attachments = self._db.execute(
                "SELECT * FROM attachments WHERE message_id = ? ORDER BY ordinal", (message_id,)
            ).fetchall()
        return {
            **self._row_to_summary(row),
            "attachments": [
                {
                    "id": item["id"],
                    "ordinal": item["ordinal"],
                    "name": item["original_name"],
                    "storedName": item["stored_name"],
                    "mimeType": item["mime_type"],
                    "disposition": item["disposition"],
                    "size": item["size"],
                    "sha256": item["sha256"],
                }
                for item in attachments
            ],
        }

    def _read_regular(self, relative: str, expected_sha256: str) -> bytes:
        relative_path = Path(relative)
        if relative_path.is_absolute() or ".." in relative_path.parts:
            raise IntakeError("stored evidence is unavailable or unsafe")
        candidate = self.root / relative_path
        current = self.root
        for component in relative_path.parts:
            current = current / component
            try:
                if current.is_symlink():
                    raise IntakeError("stored evidence is unavailable or unsafe")
            except OSError as error:
                raise IntakeError("stored evidence is unavailable or unsafe") from error
        target = candidate.resolve()
        if self.root not in target.parents or not target.is_file():
            raise IntakeError("stored evidence is unavailable or unsafe")
        content = target.read_bytes()
        if not hmac.compare_digest(hashlib.sha256(content).hexdigest(), expected_sha256):
            raise IntakeError("stored evidence failed its integrity check")
        return content

    def read_raw(self, message_id: str) -> bytes:
        with self._lock:
            row = self._db.execute(
                "SELECT raw_path, raw_sha256 FROM messages WHERE id = ?", (message_id,)
            ).fetchone()
        if row is None:
            raise KeyError(message_id)
        return self._read_regular(row["raw_path"], row["raw_sha256"])

    def read_attachment(self, message_id: str, attachment_id: str) -> tuple[dict[str, object], bytes]:
        with self._lock:
            row = self._db.execute(
                "SELECT * FROM attachments WHERE id = ? AND message_id = ?",
                (attachment_id, message_id),
            ).fetchone()
        if row is None:
            raise KeyError(attachment_id)
        return (
            {
                "id": row["id"],
                "name": row["original_name"],
                "storedName": row["stored_name"],
                "mimeType": row["mime_type"],
                "size": row["size"],
                "sha256": row["sha256"],
            },
            self._read_regular(row["path"], row["sha256"]),
        )

    def mark_promoted(self, message_id: str, project_id: str) -> dict[str, object]:
        if not PROJECT_ID_RE.fullmatch(project_id):
            raise IntakeError("invalid project id")
        with self._lock, self._db:
            row = self._db.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
            if row is None:
                raise KeyError(message_id)
            if row["project_id"] not in (None, project_id):
                raise IntakeError("message is already promoted to another project")
            self._db.execute(
                """
                UPDATE messages
                   SET status = 'promoted', project_id = ?, promoted_at = COALESCE(promoted_at, ?)
                 WHERE id = ?
                """,
                (project_id, utc_now(), message_id),
            )
            updated = self._db.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
            assert updated is not None
            return self._row_to_summary(updated)

    def _audit(
        self,
        event_type: str,
        entity_type: str,
        entity_id: str,
        actor: str,
        payload: object,
    ) -> None:
        self._db.execute(
            """
            INSERT INTO audit_events (
                event_type, entity_type, entity_id, actor, payload_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                event_type,
                entity_type,
                entity_id,
                actor,
                _canonical_json(payload).decode("utf-8").strip(),
                utc_now(),
            ),
        )

    @staticmethod
    def _client_payload(row: sqlite3.Row, identities: list[sqlite3.Row]) -> dict[str, object]:
        return {
            "id": row["id"],
            "slug": row["slug"],
            "displayName": row["display_name"],
            "legalName": row["legal_name"],
            "status": row["status"],
            "path": f"clients/{row['slug']}--{row['id']}",
            "identities": [
                {
                    "id": item["id"],
                    "kind": item["kind"],
                    "value": item["value"],
                    "verified": bool(item["verified"]),
                }
                for item in identities
            ],
        }

    @staticmethod
    def _project_payload(row: sqlite3.Row, aliases: list[sqlite3.Row]) -> dict[str, object]:
        return {
            "id": row["id"],
            "clientId": row["client_id"],
            "slug": row["slug"],
            "name": row["name"],
            "code": row["code"],
            "status": row["status"],
            "path": f"projects/{row['slug']}--{row['id']}",
            "aliases": [
                {"id": item["id"], "kind": item["kind"], "value": item["value"]}
                for item in aliases
            ],
        }

    def list_catalog(self) -> list[dict[str, object]]:
        with self._lock:
            clients = self._db.execute(
                "SELECT * FROM clients ORDER BY display_name COLLATE NOCASE, id"
            ).fetchall()
            identities = self._db.execute(
                "SELECT * FROM client_identities ORDER BY kind, value"
            ).fetchall()
            projects = self._db.execute(
                "SELECT * FROM projects ORDER BY name COLLATE NOCASE, id"
            ).fetchall()
            aliases = self._db.execute(
                "SELECT * FROM project_aliases ORDER BY kind, value"
            ).fetchall()
        identity_map: dict[str, list[sqlite3.Row]] = {}
        for item in identities:
            identity_map.setdefault(str(item["client_id"]), []).append(item)
        alias_map: dict[str, list[sqlite3.Row]] = {}
        for item in aliases:
            alias_map.setdefault(str(item["project_id"]), []).append(item)
        project_map: dict[str, list[dict[str, object]]] = {}
        for project in projects:
            project_map.setdefault(str(project["client_id"]), []).append(
                self._project_payload(project, alias_map.get(str(project["id"]), []))
            )
        return [
            {
                **self._client_payload(client, identity_map.get(str(client["id"]), [])),
                "projects": project_map.get(str(client["id"]), []),
            }
            for client in clients
        ]

    def create_client(
        self,
        display_name: object,
        *,
        legal_name: object = None,
        identities: object = None,
        actor: str = "operator",
    ) -> dict[str, object]:
        display = _bounded_text(display_name, "displayName")
        legal = None if legal_name in (None, "") else _bounded_text(legal_name, "legalName")
        identity_input = identities if isinstance(identities, list) else []
        if len(identity_input) > 20:
            raise IntakeError("a client may have at most 20 identities")
        normalized_identities: list[tuple[str, str]] = []
        for identity in identity_input:
            if not isinstance(identity, dict):
                raise IntakeError("identities must be objects")
            kind = str(identity.get("kind") or "")
            value = _normalize_identity(kind, str(identity.get("value") or ""))
            if (kind, value) not in normalized_identities:
                normalized_identities.append((kind, value))
        client_id = f"cli_{uuid.uuid4().hex}"
        slug = safe_slug(display, "client")
        now = utc_now()
        with self._lock, self._db:
            if self._db.execute("SELECT 1 FROM clients WHERE slug = ?", (slug,)).fetchone():
                slug = f"{slug[:54]}-{client_id[-8:]}"
            try:
                self._db.execute(
                    """
                    INSERT INTO clients (
                        id, slug, display_name, legal_name, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (client_id, slug, display, legal, now, now),
                )
                for kind, value in normalized_identities:
                    self._db.execute(
                        """
                        INSERT INTO client_identities (
                            id, client_id, kind, value, verified, source, created_at
                        ) VALUES (?, ?, ?, ?, 1, 'operator', ?)
                        """,
                        (uuid.uuid4().hex, client_id, kind, value, now),
                    )
            except sqlite3.IntegrityError as error:
                raise IntakeError("client name or identity already belongs to another client") from error
            self._audit("client_created", "client", client_id, actor, {"identities": normalized_identities})
            row = self._db.execute("SELECT * FROM clients WHERE id = ?", (client_id,)).fetchone()
            identity_rows = self._db.execute(
                "SELECT * FROM client_identities WHERE client_id = ? ORDER BY kind, value",
                (client_id,),
            ).fetchall()
        assert row is not None
        return self._client_payload(row, identity_rows)

    def create_project(
        self,
        client_id: object,
        name: object,
        *,
        code: object = None,
        aliases: object = None,
        actor: str = "operator",
    ) -> dict[str, object]:
        client = _catalog_id(client_id, "cli")
        project_name = _bounded_text(name, "name")
        project_code = None if code in (None, "") else _bounded_text(code, "code", maximum=80)
        alias_input = aliases if isinstance(aliases, list) else []
        if len(alias_input) > 30:
            raise IntakeError("a project may have at most 30 aliases")
        normalized_aliases: list[tuple[str, str, str]] = [("name", project_name, _normalize_alias(project_name))]
        if project_code:
            normalized_aliases.append(("code", project_code, _normalize_alias(project_code)))
        for alias in alias_input:
            if not isinstance(alias, dict):
                raise IntakeError("aliases must be objects")
            kind = str(alias.get("kind") or "alias")
            if kind not in {"code", "name", "po", "rfq", "alias"}:
                raise IntakeError("invalid project alias kind")
            value = _bounded_text(alias.get("value"), "alias", maximum=120)
            item = (kind, value, _normalize_alias(value))
            if item not in normalized_aliases:
                normalized_aliases.append(item)
        project_id = f"prj_{uuid.uuid4().hex}"
        slug = safe_slug(project_code or project_name, "project")
        now = utc_now()
        with self._lock, self._db:
            if self._db.execute("SELECT 1 FROM clients WHERE id = ?", (client,)).fetchone() is None:
                raise KeyError(client)
            if self._db.execute(
                "SELECT 1 FROM projects WHERE client_id = ? AND slug = ?", (client, slug)
            ).fetchone():
                slug = f"{slug[:54]}-{project_id[-8:]}"
            try:
                self._db.execute(
                    """
                    INSERT INTO projects (
                        id, client_id, slug, name, code, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (project_id, client, slug, project_name, project_code, now, now),
                )
                for kind, value, normalized in normalized_aliases:
                    self._db.execute(
                        """
                        INSERT INTO project_aliases (
                            id, project_id, kind, value, normalized_value, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (uuid.uuid4().hex, project_id, kind, value, normalized, now),
                    )
            except sqlite3.IntegrityError as error:
                raise IntakeError("project code or alias already exists for this project") from error
            self._audit("project_created", "project", project_id, actor, {"clientId": client})
            row = self._db.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
            alias_rows = self._db.execute(
                "SELECT * FROM project_aliases WHERE project_id = ? ORDER BY kind, value",
                (project_id,),
            ).fetchall()
        assert row is not None
        return self._project_payload(row, alias_rows)

    @staticmethod
    def _case_payload(row: sqlite3.Row) -> dict[str, object]:
        return {
            "id": row["id"],
            "messageId": row["message_id"],
            "status": row["status"],
            "clientId": row["client_id"],
            "projectId": row["project_id"],
            "routeHash": row["route_hash"],
            "version": row["version"],
            "assignedBy": row["assigned_by"],
            "promotedAt": row["promoted_at"],
        }

    def _ensure_case(self, message_id: str) -> sqlite3.Row:
        row = self._db.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
        if row is None:
            raise KeyError(message_id)
        existing = self._db.execute(
            "SELECT * FROM intake_cases WHERE message_id = ?", (message_id,)
        ).fetchone()
        if existing is not None:
            return existing
        case_id = f"case_{message_id.replace('-', '')}"
        now = utc_now()
        self._db.execute(
            """
            INSERT INTO intake_cases (id, message_id, created_at, updated_at)
            VALUES (?, ?, ?, ?)
            """,
            (case_id, message_id, now, now),
        )
        created = self._db.execute("SELECT * FROM intake_cases WHERE id = ?", (case_id,)).fetchone()
        assert created is not None
        return created

    def routing_context(self, message_id: str) -> dict[str, object]:
        with self._lock, self._db:
            case = self._ensure_case(message_id)
            message = self._db.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
            assert message is not None
            attachments = self._db.execute(
                "SELECT original_name FROM attachments WHERE message_id = ? ORDER BY ordinal",
                (message_id,),
            ).fetchall()
            senders = json.loads(message["from_json"])
            sender_domains = {
                sender.rsplit("@", 1)[1]
                for sender in senders
                if isinstance(sender, str) and "@" in sender
            }
            client_scores: dict[str, int] = {}
            client_evidence: dict[str, list[str]] = {}
            for identity in self._db.execute(
                """
                SELECT ci.*, c.display_name
                  FROM client_identities ci
                  JOIN clients c ON c.id = ci.client_id
                 WHERE ci.verified = 1
                """
            ).fetchall():
                matched = (
                    identity["kind"] == "email" and identity["value"] in senders
                ) or (
                    identity["kind"] == "domain"
                    and identity["value"] in sender_domains
                    and identity["value"] not in PUBLIC_MAIL_DOMAINS
                )
                if not matched:
                    continue
                client_id = str(identity["client_id"])
                score = 100 if identity["kind"] == "email" else 55
                client_scores[client_id] = client_scores.get(client_id, 0) + score
                client_evidence.setdefault(client_id, []).append(
                    f"verified_{identity['kind']}:{identity['value']}"
                )

            source_text = _normalize_alias(
                "\n".join(
                    [message["subject"], message["body_text"]]
                    + [str(item["original_name"]) for item in attachments]
                )
            )
            project_scores: dict[str, int] = {}
            project_evidence: dict[str, list[str]] = {}
            project_clients: dict[str, str] = {}
            for alias in self._db.execute(
                """
                SELECT pa.*, p.client_id, p.name
                  FROM project_aliases pa
                  JOIN projects p ON p.id = pa.project_id
                 WHERE p.status IN ('provisional', 'active')
                """
            ).fetchall():
                normalized = str(alias["normalized_value"])
                if len(normalized) < 2 or not _source_contains_alias(
                    source_text, normalized, str(alias["kind"])
                ):
                    continue
                project_id = str(alias["project_id"])
                client_id = str(alias["client_id"])
                alias_score = 90 if alias["kind"] in {"code", "po", "rfq"} else 35
                project_scores[project_id] = project_scores.get(project_id, 0) + alias_score
                project_clients[project_id] = client_id
                project_evidence.setdefault(project_id, []).append(
                    f"{alias['kind']}:{alias['value']}"
                )
                client_scores[client_id] = client_scores.get(client_id, 0) + alias_score
                client_evidence.setdefault(client_id, []).append(
                    f"project_{alias['kind']}:{alias['value']}"
                )

            client_rows = {
                str(row["id"]): row
                for row in self._db.execute("SELECT * FROM clients").fetchall()
            }
            project_rows = {
                str(row["id"]): row
                for row in self._db.execute("SELECT * FROM projects").fetchall()
            }
            candidates: list[dict[str, object]] = []
            for client_id, client_score in client_scores.items():
                matching_projects = [
                    project_id
                    for project_id, owner in project_clients.items()
                    if owner == client_id
                ]
                if not matching_projects:
                    row = client_rows.get(client_id)
                    if row is not None:
                        candidates.append(
                            {
                                "clientId": client_id,
                                "clientName": row["display_name"],
                                "projectId": None,
                                "projectName": None,
                                "score": client_score,
                                "evidence": client_evidence.get(client_id, []),
                            }
                        )
                    continue
                for project_id in matching_projects:
                    client_row = client_rows.get(client_id)
                    project_row = project_rows.get(project_id)
                    if client_row is None or project_row is None:
                        continue
                    candidates.append(
                        {
                            "clientId": client_id,
                            "clientName": client_row["display_name"],
                            "projectId": project_id,
                            "projectName": project_row["name"],
                            "score": client_score + project_scores.get(project_id, 0),
                            "evidence": list(
                                dict.fromkeys(
                                    client_evidence.get(client_id, [])
                                    + project_evidence.get(project_id, [])
                                )
                            ),
                        }
                    )
            candidates.sort(
                key=lambda item: (-int(item["score"]), str(item["clientId"]), str(item["projectId"]))
            )
            route_hash = hashlib.sha256(
                _canonical_json(
                    {
                        "sourceSha256": message["raw_sha256"],
                        "candidates": candidates,
                        "catalogVersion": [
                            [row["id"], row["updated_at"]]
                            for row in self._db.execute(
                                "SELECT id, updated_at FROM clients "
                                "UNION ALL SELECT id, updated_at FROM projects ORDER BY id"
                            ).fetchall()
                        ],
                    }
                )
            ).hexdigest()
            self._db.execute("DELETE FROM routing_candidates WHERE case_id = ?", (case["id"],))
            now = utc_now()
            for candidate in candidates:
                key = f"{candidate['clientId']}:{candidate['projectId'] or ''}"
                self._db.execute(
                    """
                    INSERT INTO routing_candidates (
                        case_id, candidate_key, client_id, project_id, score,
                        evidence_json, route_hash, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        case["id"],
                        key,
                        candidate["clientId"],
                        candidate["projectId"],
                        candidate["score"],
                        _canonical_json(candidate["evidence"]).decode("utf-8").strip(),
                        route_hash,
                        now,
                    ),
                )
            refreshed = self._db.execute(
                "SELECT * FROM intake_cases WHERE id = ?", (case["id"],)
            ).fetchone()
            assert refreshed is not None
            promotion = self._db.execute(
                "SELECT canonical_path, manifest_sha256 FROM promotions WHERE case_id = ?",
                (case["id"],),
            ).fetchone()
            index_job = self._db.execute(
                "SELECT id, status, attempts, last_error FROM evidence_index_queue WHERE case_id = ?",
                (case["id"],),
            ).fetchone()
        top_score = int(candidates[0]["score"]) if candidates else 0
        recommended = candidates[0] if candidates and sum(
            1 for item in candidates if int(item["score"]) == top_score
        ) == 1 else None
        return {
            "case": self._case_payload(refreshed),
            "routeHash": route_hash,
            "candidates": candidates,
            "recommended": recommended,
            "requiresHumanReview": True,
            "promotion": (
                {
                    "canonicalPath": promotion["canonical_path"],
                    "manifestSha256": promotion["manifest_sha256"],
                }
                if promotion is not None
                else None
            ),
            "indexJob": (
                {
                    "id": index_job["id"],
                    "status": index_job["status"],
                    "attempts": index_job["attempts"],
                    "lastError": index_job["last_error"],
                }
                if index_job is not None
                else None
            ),
        }

    def assign_case(
        self,
        message_id: str,
        *,
        client_id: object,
        project_id: object,
        expected_version: object,
        route_hash: object,
        actor: str = "operator",
    ) -> dict[str, object]:
        client = _catalog_id(client_id, "cli")
        project = _catalog_id(project_id, "prj")
        if not isinstance(expected_version, int) or expected_version < 1:
            raise IntakeError("expectedVersion must be a positive integer")
        supplied_hash = str(route_hash or "")
        context = self.routing_context(message_id)
        if not hmac.compare_digest(supplied_hash, str(context["routeHash"])):
            raise IntakeError("routing evidence changed; reload before assigning")
        with self._lock, self._db:
            case = self._db.execute(
                "SELECT * FROM intake_cases WHERE message_id = ?", (message_id,)
            ).fetchone()
            if case is None:
                raise KeyError(message_id)
            if case["status"] == "promoted":
                if case["client_id"] == client and case["project_id"] == project:
                    return self._case_payload(case)
                raise IntakeError("a promoted case cannot be reassigned")
            owner = self._db.execute(
                "SELECT client_id FROM projects WHERE id = ?", (project,)
            ).fetchone()
            if owner is None:
                raise KeyError(project)
            if owner["client_id"] != client:
                raise IntakeError("project does not belong to the selected client")
            cursor = self._db.execute(
                """
                UPDATE intake_cases
                   SET status = 'assigned', client_id = ?, project_id = ?, route_hash = ?,
                       version = version + 1, assigned_by = ?, updated_at = ?
                 WHERE id = ? AND version = ? AND status IN ('needs_routing_review', 'assigned')
                """,
                (
                    client,
                    project,
                    supplied_hash,
                    actor,
                    utc_now(),
                    case["id"],
                    expected_version,
                ),
            )
            if cursor.rowcount != 1:
                raise IntakeError("case changed; reload before assigning")
            self._audit(
                "case_assigned",
                "case",
                str(case["id"]),
                actor,
                {"clientId": client, "projectId": project, "routeHash": supplied_hash},
            )
            updated = self._db.execute(
                "SELECT * FROM intake_cases WHERE id = ?", (case["id"],)
            ).fetchone()
        assert updated is not None
        return self._case_payload(updated)

    def promote_case(
        self,
        message_id: str,
        *,
        expected_version: object,
        actor: str = "operator",
    ) -> dict[str, object]:
        if not isinstance(expected_version, int) or expected_version < 1:
            raise IntakeError("expectedVersion must be a positive integer")
        with self._lock, self._db:
            case = self._db.execute(
                "SELECT * FROM intake_cases WHERE message_id = ?", (message_id,)
            ).fetchone()
            if case is None:
                raise KeyError(message_id)
            existing = self._db.execute(
                "SELECT * FROM promotions WHERE case_id = ?", (case["id"],)
            ).fetchone()
            if existing is not None:
                return {
                    "case": self._case_payload(case),
                    "promotion": {
                        "canonicalPath": existing["canonical_path"],
                        "manifestSha256": existing["manifest_sha256"],
                    },
                }
            if case["status"] != "assigned" or not case["client_id"] or not case["project_id"]:
                raise IntakeError("case must be assigned before filing")
            if case["version"] != expected_version:
                raise IntakeError("case changed; reload before filing")
            client = self._db.execute(
                "SELECT * FROM clients WHERE id = ?", (case["client_id"],)
            ).fetchone()
            project = self._db.execute(
                "SELECT * FROM projects WHERE id = ? AND client_id = ?",
                (case["project_id"], case["client_id"]),
            ).fetchone()
            message = self._db.execute(
                "SELECT * FROM messages WHERE id = ?", (message_id,)
            ).fetchone()
            attachments = self._db.execute(
                "SELECT * FROM attachments WHERE message_id = ? ORDER BY ordinal", (message_id,)
            ).fetchall()
            if client is None or project is None or message is None:
                raise IntakeError("assigned catalog records are unavailable")

            client_segment = f"{client['slug']}--{client['id']}"
            project_segment = f"{project['slug']}--{project['id']}"
            client_root = Path("workspace") / "clients" / client_segment
            canonical = client_root / "projects" / project_segment
            mail_dir = canonical / "00-mail" / message_id
            _atomic_write(
                self.root / client_root / "client.json",
                _canonical_json(
                    {
                        "id": client["id"],
                        "displayName": client["display_name"],
                        "legalName": client["legal_name"],
                    }
                ),
            )
            _atomic_write(
                self.root / canonical / "project.json",
                _canonical_json(
                    {
                        "id": project["id"],
                        "clientId": client["id"],
                        "name": project["name"],
                        "code": project["code"],
                    }
                ),
            )
            raw = self._read_regular(message["raw_path"], message["raw_sha256"])
            _atomic_write(self.root / mail_dir / "original.eml", raw)
            attachment_manifest: list[dict[str, object]] = []
            for attachment in attachments:
                content = self._read_regular(attachment["path"], attachment["sha256"])
                target = mail_dir / "attachments" / attachment["stored_name"]
                _atomic_write(self.root / target, content)
                attachment_manifest.append(
                    {
                        "id": attachment["id"],
                        "name": attachment["original_name"],
                        "storedName": attachment["stored_name"],
                        "mimeType": attachment["mime_type"],
                        "size": attachment["size"],
                        "sha256": attachment["sha256"],
                        "path": str(target),
                    }
                )
            manifest = {
                "schemaVersion": 1,
                "caseId": case["id"],
                "messageId": message_id,
                "clientId": client["id"],
                "projectId": project["id"],
                "routeHash": case["route_hash"],
                "rawSha256": message["raw_sha256"],
                "source": message["source"],
                "providerMessageKey": message["provider_message_key"],
                "receivedAt": message["received_at"],
                "attachments": attachment_manifest,
            }
            manifest_bytes = _canonical_json(manifest)
            manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()
            _atomic_write(self.root / mail_dir / "message.json", manifest_bytes)

            promotion_id = uuid.uuid5(
                uuid.NAMESPACE_URL, f"shinrai-promotion:{case['id']}:{case['route_hash']}"
            ).hex
            index_id = uuid.uuid5(
                uuid.NAMESPACE_URL, f"shinrai-index:{case['id']}:{message['raw_sha256']}"
            ).hex
            now = utc_now()
            canonical_path = str(mail_dir)
            self._db.execute(
                """
                INSERT INTO promotions (
                    id, case_id, message_id, client_id, project_id, canonical_path,
                    manifest_sha256, route_hash, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    promotion_id,
                    case["id"],
                    message_id,
                    client["id"],
                    project["id"],
                    canonical_path,
                    manifest_sha,
                    case["route_hash"],
                    now,
                ),
            )
            metadata = {
                "tenant_id": "factory-default",
                "product": "factory",
                "client_id": client["id"],
                "project_id": project["id"],
                "case_id": case["id"],
                "message_id": message_id,
                "source_sha256": message["raw_sha256"],
                "manifest_sha256": manifest_sha,
                "canonical_path": canonical_path,
                "evidence_status": "immutable_received",
            }
            self._db.execute(
                """
                INSERT INTO evidence_index_queue (
                    id, case_id, client_id, project_id, source_sha256,
                    metadata_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    index_id,
                    case["id"],
                    client["id"],
                    project["id"],
                    message["raw_sha256"],
                    _canonical_json(metadata).decode("utf-8").strip(),
                    now,
                    now,
                ),
            )
            cursor = self._db.execute(
                """
                UPDATE intake_cases
                   SET status = 'promoted', version = version + 1,
                       promoted_at = ?, updated_at = ?
                 WHERE id = ? AND version = ? AND status = 'assigned'
                """,
                (now, now, case["id"], expected_version),
            )
            if cursor.rowcount != 1:
                raise IntakeError("case changed; reload before filing")
            self._db.execute(
                """
                UPDATE messages
                   SET status = 'promoted', project_id = ?, promoted_at = COALESCE(promoted_at, ?)
                 WHERE id = ?
                """,
                (project["id"], now, message_id),
            )
            self._audit(
                "case_promoted",
                "case",
                str(case["id"]),
                actor,
                {
                    "canonicalPath": canonical_path,
                    "manifestSha256": manifest_sha,
                    "indexJobId": index_id,
                },
            )
            updated = self._db.execute(
                "SELECT * FROM intake_cases WHERE id = ?", (case["id"],)
            ).fetchone()
        assert updated is not None
        return {
            "case": self._case_payload(updated),
            "promotion": {"canonicalPath": canonical_path, "manifestSha256": manifest_sha},
            "indexJob": {"id": index_id, "status": "queued"},
        }

    def mailbox_state(self, mailbox_id: str) -> dict[str, object] | None:
        with self._lock:
            row = self._db.execute(
                "SELECT * FROM mailbox_state WHERE mailbox_id = ?", (mailbox_id,)
            ).fetchone()
        return dict(row) if row is not None else None

    def provider_cursor(self, provider: str, account_id: str) -> str | None:
        with self._lock:
            row = self._db.execute(
                "SELECT cursor FROM provider_cursors WHERE provider = ? AND account_id = ?",
                (provider, account_id),
            ).fetchone()
        return str(row["cursor"]) if row is not None and row["cursor"] is not None else None

    def set_provider_cursor(
        self,
        provider: str,
        account_id: str,
        *,
        cursor: str | None,
        error: str | None,
    ) -> None:
        with self._lock, self._db:
            self._db.execute(
                """
                INSERT INTO provider_cursors (
                    provider, account_id, cursor, last_sync_at, last_error
                ) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(provider, account_id) DO UPDATE SET
                    cursor = excluded.cursor,
                    last_sync_at = excluded.last_sync_at,
                    last_error = excluded.last_error
                """,
                (provider, account_id, cursor, utc_now(), error),
            )

    def status(self) -> dict[str, object]:
        with self._lock:
            message_count = int(
                self._db.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
            )
            new_count = int(
                self._db.execute(
                    "SELECT COUNT(*) FROM messages WHERE status = 'new'"
                ).fetchone()[0]
            )
            rejected_count = int(
                self._db.execute("SELECT COUNT(*) FROM rejections").fetchone()[0]
            )
            needs_routing_count = int(
                self._db.execute(
                    "SELECT COUNT(*) FROM intake_cases WHERE status = 'needs_routing_review'"
                ).fetchone()[0]
            )
            queued_index_count = int(
                self._db.execute(
                    "SELECT COUNT(*) FROM evidence_index_queue WHERE status = 'queued'"
                ).fetchone()[0]
            )
            state_rows = self._db.execute(
                "SELECT * FROM mailbox_state ORDER BY mailbox_id"
            ).fetchall()
            provider_rows = self._db.execute(
                "SELECT * FROM provider_cursors ORDER BY provider, account_id"
            ).fetchall()
        return {
            "messageCount": message_count,
            "newCount": new_count,
            "rejectedCount": rejected_count,
            "needsRoutingCount": needs_routing_count,
            "queuedIndexCount": queued_index_count,
            "mailboxes": [dict(row) for row in state_rows],
            "providerCursors": [dict(row) for row in provider_rows],
        }

    def record_rejection(
        self,
        mailbox_id: str,
        *,
        uid_validity: int,
        uid: int,
        reason: str,
        size: int | None,
    ) -> None:
        with self._lock, self._db:
            self._db.execute(
                """
                INSERT INTO rejections (
                    mailbox_id, uid_validity, uid, reason, size, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(mailbox_id, uid_validity, uid) DO UPDATE SET
                    reason = excluded.reason,
                    size = excluded.size
                """,
                (mailbox_id, uid_validity, uid, reason[:300], size, utc_now()),
            )

    def set_mailbox_state(
        self,
        mailbox_id: str,
        *,
        uid_validity: int | None,
        last_uid: int,
        error: str | None,
    ) -> None:
        with self._lock, self._db:
            self._db.execute(
                """
                INSERT INTO mailbox_state (
                    mailbox_id, uid_validity, last_uid, last_sync_at, last_error
                ) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(mailbox_id) DO UPDATE SET
                    uid_validity = excluded.uid_validity,
                    last_uid = excluded.last_uid,
                    last_sync_at = excluded.last_sync_at,
                    last_error = excluded.last_error
                """,
                (mailbox_id, uid_validity, last_uid, utc_now(), error),
            )


def sync_provider_once(store: MailStore, provider: MailProvider) -> dict[str, object]:
    cursor = store.provider_cursor(provider.provider, provider.account_id)
    try:
        batch = provider.fetch(cursor)
        synced = 0
        duplicates = 0
        for message in batch.messages:
            result = store.ingest(
                message.raw,
                source=provider.provider,
                mailbox_id=provider.account_id,
                provider_message_key=message.key,
                received_at=message.received_at,
            )
            if result["duplicate"]:
                duplicates += 1
            else:
                synced += 1
        store.set_provider_cursor(
            provider.provider,
            provider.account_id,
            cursor=batch.cursor,
            error=None,
        )
        return {
            "provider": provider.provider,
            "accountId": provider.account_id,
            "mode": batch.mode,
            "messagesSynced": synced,
            "duplicates": duplicates,
            "cursor": batch.cursor,
        }
    except Exception as error:
        store.set_provider_cursor(
            provider.provider,
            provider.account_id,
            cursor=cursor,
            error=str(error)[:300],
        )
        raise


@dataclass(frozen=True)
class ImapConfig:
    host: str
    port: int
    username: str
    password: str
    mailbox: str = "INBOX"
    timeout_seconds: int = 30

    @property
    def mailbox_id(self) -> str:
        material = f"{self.host.lower()}\0{self.port}\0{self.username.lower()}\0{self.mailbox}"
        return hashlib.sha256(material.encode("utf-8")).hexdigest()[:24]


def imap_config_from_env(env: dict[str, str] | None = None) -> ImapConfig | None:
    source = env or os.environ
    host = source.get("FACTORY_MAIL_IMAP_HOST", "").strip()
    username = source.get("FACTORY_MAIL_IMAP_USERNAME", "").strip()
    password = source.get("FACTORY_MAIL_IMAP_PASSWORD", "")
    if not host and not username and not password:
        return None
    if not host or not username or not password:
        raise IntakeError("IMAP host, username, and password must be configured together")
    try:
        port = int(source.get("FACTORY_MAIL_IMAP_PORT", "993"))
        timeout = int(source.get("FACTORY_MAIL_IMAP_TIMEOUT", "30"))
    except ValueError as error:
        raise IntakeError("IMAP port and timeout must be integers") from error
    if not 1 <= port <= 65535 or not 5 <= timeout <= 120:
        raise IntakeError("IMAP port or timeout is outside the permitted range")
    mailbox = source.get("FACTORY_MAIL_IMAP_MAILBOX", "INBOX").strip() or "INBOX"
    if any(ord(ch) < 32 for ch in mailbox) or len(mailbox) > 255:
        raise IntakeError("invalid IMAP mailbox name")
    return ImapConfig(host, port, username, password, mailbox, timeout)


def _uid_validity(client: imaplib.IMAP4_SSL) -> int:
    status, values = client.response("UIDVALIDITY")
    if status != "UIDVALIDITY" or not values:
        raise IntakeError("IMAP server did not provide UIDVALIDITY")
    return int(values[0])


def _fetch_size(client: imaplib.IMAP4_SSL, uid: int) -> int:
    status, values = client.uid("FETCH", str(uid), "(RFC822.SIZE)")
    if status != "OK":
        raise IntakeError(f"failed to fetch size for UID {uid}")
    text = b" ".join(item for item in values if isinstance(item, bytes))
    match = re.search(rb"RFC822\.SIZE\s+(\d+)", text, re.IGNORECASE)
    if match is None:
        raise IntakeError(f"IMAP server omitted size for UID {uid}")
    return int(match.group(1))


def _fetch_raw(client: imaplib.IMAP4_SSL, uid: int) -> bytes:
    status, values = client.uid("FETCH", str(uid), "(RFC822)")
    if status != "OK":
        raise IntakeError(f"failed to fetch message UID {uid}")
    for item in values:
        if isinstance(item, tuple) and len(item) >= 2 and isinstance(item[1], bytes):
            return item[1]
    raise IntakeError(f"IMAP server omitted source for UID {uid}")


ImapFactory = Callable[..., imaplib.IMAP4_SSL]


def sync_imap_once(
    store: MailStore,
    config: ImapConfig,
    *,
    client_factory: ImapFactory = imaplib.IMAP4_SSL,
) -> dict[str, object]:
    state = store.mailbox_state(config.mailbox_id) or {}
    client = client_factory(
        config.host,
        config.port,
        ssl_context=ssl.create_default_context(),
        timeout=config.timeout_seconds,
    )
    max_uid = 0
    synced = 0
    skipped_large = 0
    skipped_invalid = 0
    mode = "bootstrap"
    try:
        client.login(config.username, config.password)
        status, _ = client.select(config.mailbox, readonly=True)
        if status != "OK":
            raise IntakeError("could not open configured IMAP mailbox")
        validity = _uid_validity(client)
        prior_validity = state.get("uid_validity")
        prior_uid = int(state.get("last_uid") or 0)
        cursor_valid = prior_validity == validity and prior_uid > 0
        mode = "delta" if cursor_valid else "bootstrap"
        search_args = ("UID", f"{prior_uid + 1}:*") if cursor_valid else ("ALL",)
        search_status, values = client.uid("SEARCH", None, *search_args)
        if search_status != "OK":
            raise IntakeError("IMAP UID search failed")
        raw_uids = values[0].split() if values and isinstance(values[0], bytes) else []
        uids = [int(value) for value in raw_uids]
        if not cursor_valid:
            uids = uids[-MAX_FETCH_PER_SYNC:]
        else:
            uids = uids[:MAX_FETCH_PER_SYNC]
        max_uid = prior_uid if cursor_valid else 0
        for uid in uids:
            size = _fetch_size(client, uid)
            if size < 1 or size > MAX_RAW_BYTES:
                skipped_large += 1
                store.record_rejection(
                    config.mailbox_id,
                    uid_validity=validity,
                    uid=uid,
                    reason="message size is outside the intake limit",
                    size=size,
                )
                max_uid = max(max_uid, uid)
                continue
            raw = _fetch_raw(client, uid)
            try:
                store.ingest(
                    raw,
                    source="imap",
                    mailbox_id=config.mailbox_id,
                    uid_validity=validity,
                    uid=uid,
                )
                synced += 1
            except IntakeError as error:
                skipped_invalid += 1
                store.record_rejection(
                    config.mailbox_id,
                    uid_validity=validity,
                    uid=uid,
                    reason=f"message rejected: {error}",
                    size=size,
                )
            max_uid = max(max_uid, uid)
        store.set_mailbox_state(
            config.mailbox_id,
            uid_validity=validity,
            last_uid=max_uid,
            error=None,
        )
        return {
            "mode": mode,
            "messagesSynced": synced,
            "skippedLarge": skipped_large,
            "skippedInvalid": skipped_invalid,
            "lastUid": max_uid,
            "uidValidity": validity,
        }
    except Exception as error:
        store.set_mailbox_state(
            config.mailbox_id,
            uid_validity=int(state["uid_validity"]) if state.get("uid_validity") is not None else None,
            last_uid=int(state.get("last_uid") or 0),
            error=str(error)[:300],
        )
        raise
    finally:
        try:
            client.logout()
        except Exception:
            pass


def masked_mailbox(username: str) -> str:
    if "@" not in username:
        return "configured"
    local, domain = username.rsplit("@", 1)
    visible = local[:2] if local else ""
    return f"{visible}{'*' * max(1, len(local) - len(visible))}@{domain}"
