from __future__ import annotations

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
from typing import Callable, Iterable

MAX_RAW_BYTES = 20 * 1024 * 1024
MAX_BODY_CHARS = 200_000
MAX_ATTACHMENTS = 32
MAX_FETCH_PER_SYNC = 40
PROJECT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{7,127}$")


class IntakeError(Exception):
    pass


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
                            message_id_header, raw_sha256, raw_path, received_at, sent_at,
                            from_json, to_json, cc_json, subject, body_text, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            message_id,
                            dedupe_key,
                            source,
                            mailbox_id,
                            uid_validity,
                            uid,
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

    def mailbox_state(self, mailbox_id: str) -> dict[str, object] | None:
        with self._lock:
            row = self._db.execute(
                "SELECT * FROM mailbox_state WHERE mailbox_id = ?", (mailbox_id,)
            ).fetchone()
        return dict(row) if row is not None else None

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
            state_rows = self._db.execute(
                "SELECT * FROM mailbox_state ORDER BY mailbox_id"
            ).fetchall()
        return {
            "messageCount": message_count,
            "newCount": new_count,
            "rejectedCount": rejected_count,
            "mailboxes": [dict(row) for row in state_rows],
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
