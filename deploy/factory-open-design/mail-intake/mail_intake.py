from __future__ import annotations

import base64
import binascii
import ctypes
import errno
import fcntl
import hashlib
import hmac
import html
import imaplib
import json
import os
import re
import sqlite3
import ssl
import stat
import sys
import tempfile
import threading
import unicodedata
import uuid
from contextlib import contextmanager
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
CATALOG_ID_RE = re.compile(r"^(cli|prj|case)_[0-9a-f]{32}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
STORE_EVIDENCE_SCHEMA_VERSION = 3
ROUTING_CONFIRMATION_ENVELOPE_VERSION = 2
PROMOTION_EVIDENCE_VERSION = 1
PROMOTION_MANIFEST_VERSION = 2
PROMOTION_INTENT_ENVELOPE_VERSION = 1
PROMOTION_JOURNAL_EVENT_VERSION = 1
PROMOTION_RECOVERY_RECORD_VERSION = 1
AUDIT_EVENT_ENVELOPE_VERSION = 1
ROUTING_CONFIRMATION_ACTION = "confirm_project_routing"
PROMOTION_ACTION = "promote_confirmed_routing"
PROMOTION_INTENT_ACTION = "publish_confirmed_promotion"
PROMOTION_STAGING_ROOT = ".promotion-staging"
PROMOTION_QUARANTINE_ROOT = ".promotion-quarantine"
PROMOTION_LEASE_FILE = ".promotion.lock"
PROMOTION_FILE_MODE = 0o400
PROMOTION_DIRECTORY_MODE = 0o700
PROMOTION_SEALED_DIRECTORY_MODE = 0o500
PROMOTION_STATES = frozenset(
    {"prepared", "files_published", "committed", "aborted", "quarantined"}
)
PROMOTION_TRANSITIONS = frozenset(
    {
        (None, "prepared"),
        ("prepared", "files_published"),
        ("prepared", "aborted"),
        ("prepared", "quarantined"),
        ("files_published", "committed"),
        ("files_published", "quarantined"),
    }
)
ACTOR_PRINCIPAL_RE = re.compile(r"^basic:[A-Za-z0-9][A-Za-z0-9._@+\-]{0,127}$")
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


class _PublicationLeaseState:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.depth = 0
        self.descriptor: int | None = None
        self.owner_thread: int | None = None


_PUBLICATION_LEASE_STATES_LOCK = threading.Lock()
_PUBLICATION_LEASE_STATES: dict[str, _PublicationLeaseState] = {}
_BOOTSTRAP_LEASES_LOCK = threading.Lock()
_BOOTSTRAP_LEASES: dict[str, threading.RLock] = {}


def _publication_lease_state(root: Path) -> _PublicationLeaseState:
    key = str(root)
    with _PUBLICATION_LEASE_STATES_LOCK:
        state = _PUBLICATION_LEASE_STATES.get(key)
        if state is None:
            state = _PublicationLeaseState()
            _PUBLICATION_LEASE_STATES[key] = state
        return state


def _bootstrap_thread_lease(key: str) -> threading.RLock:
    with _BOOTSTRAP_LEASES_LOCK:
        lease = _BOOTSTRAP_LEASES.get(key)
        if lease is None:
            lease = threading.RLock()
            _BOOTSTRAP_LEASES[key] = lease
        return lease


def _directory_open_flags() -> int:
    return (
        os.O_RDONLY
        | getattr(os, "O_DIRECTORY", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_CLOEXEC", 0)
    )


def _validate_bootstrap_directory(
    descriptor: int, path: Path, *, expected_device: int | None = None
) -> os.stat_result:
    try:
        current = os.fstat(descriptor)
        linked = os.stat(path, follow_symlinks=False)
    except OSError as error:
        raise IntakeError("mail data bootstrap directory validation failed") from error
    if (
        not stat.S_ISDIR(current.st_mode)
        or not stat.S_ISDIR(linked.st_mode)
        or (current.st_dev, current.st_ino) != (linked.st_dev, linked.st_ino)
        or (expected_device is not None and current.st_dev != expected_device)
        or os.get_inheritable(descriptor)
    ):
        raise IntakeError("mail data bootstrap directory changed or is unsafe")
    return current


@contextmanager
def _directory_bootstrap_lease(
    directory_fd: int, *, path: Path, key: str
) -> Iterable[os.stat_result]:
    thread_lease = _bootstrap_thread_lease(key)
    with thread_lease:
        before = _validate_bootstrap_directory(directory_fd, path)
        try:
            fcntl.flock(directory_fd, fcntl.LOCK_EX)
        except OSError as error:
            raise IntakeError("mail data bootstrap lease could not be acquired") from error
        try:
            current = _validate_bootstrap_directory(
                directory_fd, path, expected_device=int(before.st_dev)
            )
            yield current
        finally:
            try:
                fcntl.flock(directory_fd, fcntl.LOCK_UN)
            except OSError as error:
                raise IntakeError(
                    "mail data bootstrap lease could not be released"
                ) from error


def _bootstrap_mail_root(target: Path) -> None:
    if (
        not target.is_absolute()
        or target == target.parent
        or target.name in {"", ".", ".."}
    ):
        raise IntakeError("mail data directory target is unsafe")
    parent = target.parent
    try:
        parent_status = os.lstat(parent)
    except FileNotFoundError:
        _bootstrap_mail_root(parent)
        try:
            parent_status = os.lstat(parent)
        except FileNotFoundError as error:
            raise IntakeError("mail data directory parent bootstrap failed") from error
    if not stat.S_ISDIR(parent_status.st_mode):
        raise IntakeError("mail data directory parent is unsafe")
    try:
        parent_fd = os.open(parent, _directory_open_flags())
    except OSError as error:
        raise IntakeError("mail data directory parent is unavailable") from error
    try:
        os.set_inheritable(parent_fd, False)
        current_parent = _validate_bootstrap_directory(parent_fd, parent)
        with _directory_bootstrap_lease(
            parent_fd,
            path=parent,
            key=f"parent:{current_parent.st_dev}:{current_parent.st_ino}",
        ) as leased_parent:
            created = False
            try:
                os.mkdir(target.name, PROMOTION_DIRECTORY_MODE, dir_fd=parent_fd)
                created = True
            except FileExistsError:
                pass
            except OSError as error:
                raise IntakeError("mail data directory could not be bootstrapped") from error
            try:
                target_fd = os.open(
                    target.name, _directory_open_flags(), dir_fd=parent_fd
                )
            except OSError as error:
                raise IntakeError(
                    "mail data bootstrap path is unavailable or unsafe"
                ) from error
            os.set_inheritable(target_fd, False)
            try:
                current = os.fstat(target_fd)
                linked = os.stat(
                    target.name, dir_fd=parent_fd, follow_symlinks=False
                )
                if (
                    not stat.S_ISDIR(current.st_mode)
                    or not stat.S_ISDIR(linked.st_mode)
                    or (current.st_dev, current.st_ino)
                    != (linked.st_dev, linked.st_ino)
                    or current.st_dev != leased_parent.st_dev
                    or current.st_uid != os.geteuid()
                    or linked.st_uid != os.geteuid()
                    or stat.S_IMODE(current.st_mode) & 0o022
                    or stat.S_IMODE(linked.st_mode) & 0o022
                    or stat.S_IMODE(current.st_mode) & 0o500 != 0o500
                    or stat.S_IMODE(linked.st_mode) & 0o500 != 0o500
                    or os.get_inheritable(target_fd)
                ):
                    raise IntakeError("mail data bootstrap path is unsafe")
                if created:
                    if stat.S_IMODE(current.st_mode) != PROMOTION_DIRECTORY_MODE:
                        os.fchmod(target_fd, PROMOTION_DIRECTORY_MODE)
                    os.fsync(target_fd)
                    os.fsync(parent_fd)
            finally:
                os.close(target_fd)
    finally:
        os.close(parent_fd)


def _promotion_publish_platform() -> tuple[str, int]:
    if sys.platform.startswith("linux"):
        return "renameat2", 0x00000001  # RENAME_NOREPLACE
    if sys.platform == "darwin":
        return "renameatx_np", 0x00000004  # RENAME_EXCL
    raise IntakeError(
        "promotion publication requires Linux renameat2 or Darwin renameatx_np"
    )


def _rename_no_replace_at(
    source_directory_fd: int,
    source_name: str,
    target_directory_fd: int,
    target_name: str,
) -> None:
    function_name, flags = _promotion_publish_platform()
    libc = ctypes.CDLL(None, use_errno=True)
    try:
        rename_no_replace = getattr(libc, function_name)
    except AttributeError as error:
        raise IntakeError(
            f"promotion publication primitive {function_name} is unavailable"
        ) from error
    rename_no_replace.argtypes = (
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_uint,
    )
    rename_no_replace.restype = ctypes.c_int
    ctypes.set_errno(0)
    result = rename_no_replace(
        source_directory_fd,
        os.fsencode(source_name),
        target_directory_fd,
        os.fsencode(target_name),
        flags,
    )
    if result == 0:
        return
    error_number = ctypes.get_errno()
    if error_number == errno.EEXIST:
        raise FileExistsError(error_number, os.strerror(error_number), target_name)
    raise OSError(error_number, os.strerror(error_number), target_name)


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
        json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        + "\n"
    ).encode("utf-8")


def _sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _content_id(prefix: str, payload: object) -> str:
    return f"{prefix}{_sha256_bytes(_canonical_json(payload))}"


def _actor_principal(value: object) -> str:
    principal = str(value or "")
    if not ACTOR_PRINCIPAL_RE.fullmatch(principal):
        raise IntakeError("authenticated actor principal is required")
    return principal


def authenticated_actor_principal(value: object) -> str:
    return _actor_principal(value)


def _timestamp(value: object, field: str) -> str:
    timestamp = str(value or "")
    if not timestamp.endswith("Z") or len(timestamp) > 40:
        raise IntakeError(f"{field} is invalid")
    try:
        parsed = datetime.fromisoformat(timestamp[:-1] + "+00:00")
    except ValueError as error:
        raise IntakeError(f"{field} is invalid") from error
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise IntakeError(f"{field} is invalid")
    return timestamp


def _sha256_digest(value: object, field: str) -> str:
    digest = str(value or "")
    if not SHA256_RE.fullmatch(digest):
        raise IntakeError(f"{field} must be a SHA-256 digest")
    return digest


def _canonical_routing_candidates(
    candidates: Iterable[dict[str, object]],
) -> list[dict[str, object]]:
    canonical: list[dict[str, object]] = []
    for candidate in candidates:
        client_id = _catalog_id(candidate.get("clientId"), "cli")
        project_value = candidate.get("projectId")
        project_id = None if project_value is None else _catalog_id(project_value, "prj")
        client_name = str(candidate.get("clientName") or "")
        project_name_value = candidate.get("projectName")
        project_name = None if project_name_value is None else str(project_name_value)
        score = candidate.get("score")
        evidence = candidate.get("evidence")
        if not client_name or isinstance(score, bool) or not isinstance(score, int):
            raise IntakeError("invalid routing candidate")
        if (project_id is None) != (project_name is None):
            raise IntakeError("invalid routing candidate project")
        if not isinstance(evidence, list) or not all(isinstance(item, str) for item in evidence):
            raise IntakeError("invalid routing candidate evidence")
        explanations = candidate.get("explanations", evidence)
        if not isinstance(explanations, list) or not all(
            isinstance(item, str) for item in explanations
        ):
            raise IntakeError("invalid routing candidate explanations")
        normalized_evidence = sorted(set(evidence))
        if sorted(set(explanations)) != normalized_evidence:
            raise IntakeError("routing candidate explanations do not match evidence")
        canonical.append(
            {
                "clientId": client_id,
                "clientName": client_name,
                "projectId": project_id,
                "projectName": project_name,
                "score": score,
                "evidence": normalized_evidence,
                "explanations": normalized_evidence,
            }
        )
    canonical.sort(
        key=lambda item: (-int(item["score"]), str(item["clientId"]), str(item["projectId"] or ""))
    )
    return canonical


def _routing_evidence_payload(
    source_sha256: object,
    candidates: Iterable[dict[str, object]],
    catalog_version: Iterable[Iterable[object]],
) -> dict[str, object]:
    source_hash = str(source_sha256 or "")
    if not SHA256_RE.fullmatch(source_hash):
        raise IntakeError("invalid routing source hash")
    canonical_catalog: list[list[str]] = []
    for entry in catalog_version:
        values = list(entry)
        if len(values) != 2:
            raise IntakeError("invalid routing catalog version")
        catalog_id = str(values[0])
        updated_at = str(values[1])
        if not CATALOG_ID_RE.fullmatch(catalog_id) or not updated_at:
            raise IntakeError("invalid routing catalog version")
        canonical_catalog.append([catalog_id, updated_at])
    canonical_catalog.sort(key=lambda item: (item[0], item[1]))
    return {
        "sourceSha256": source_hash,
        "candidates": _canonical_routing_candidates(candidates),
        "catalogVersion": canonical_catalog,
    }


def _routing_hash(evidence: object) -> str:
    return hashlib.sha256(_canonical_json(evidence)).hexdigest()


def _candidate_snapshot_hash(candidates: object) -> str:
    return hashlib.sha256(_canonical_json(candidates)).hexdigest()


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
class PromotionPlan:
    envelope: dict[str, object]
    staged_content: dict[str, bytes]


@dataclass(frozen=True)
class _GuardedDirectory:
    path: str
    parent_path: str | None
    name: str | None
    descriptor: int
    device: int
    inode: int
    owner: int
    links: int
    mode: int
    size: int
    modified_ns: int
    changed_ns: int


@dataclass(frozen=True)
class _GuardedFile:
    path: str
    parent_path: str
    name: str
    descriptor: int
    device: int
    inode: int
    owner: int
    links: int
    mode: int
    size: int
    modified_ns: int
    changed_ns: int
    sha256: str


@dataclass(frozen=True)
class _PromotionCommitGuard:
    directories: dict[str, _GuardedDirectory]
    files: tuple[_GuardedFile, ...]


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


class MailStore:
    def __init__(
        self,
        data_dir: str | Path,
        *,
        promotion_fault: Callable[[str, str | None], None] | None = None,
    ) -> None:
        self._promotion_fault = promotion_fault
        self._lock = threading.RLock()
        self._root_fd = -1
        self._root_device = -1
        self._publication_lease_fd = -1
        self._publication_lease_created = False
        self._publication_lease_state: _PublicationLeaseState
        database: sqlite3.Connection | None = None
        try:
            self.root = self._canonical_mail_root(data_dir)
            self._root_fd = os.open(self.root, _directory_open_flags())
            os.set_inheritable(self._root_fd, False)
            root_descriptor = os.fstat(self._root_fd)
            linked_root = os.stat(self.root, follow_symlinks=False)
            if (
                not stat.S_ISDIR(root_descriptor.st_mode)
                or not stat.S_ISDIR(linked_root.st_mode)
                or (root_descriptor.st_dev, root_descriptor.st_ino)
                != (linked_root.st_dev, linked_root.st_ino)
                or root_descriptor.st_uid != os.geteuid()
                or linked_root.st_uid != os.geteuid()
                or stat.S_IMODE(root_descriptor.st_mode) & 0o022
                or stat.S_IMODE(root_descriptor.st_mode) & 0o500 != 0o500
                or os.get_inheritable(self._root_fd)
            ):
                raise IntakeError("mail data directory is unsafe")
            self._root_device = int(root_descriptor.st_dev)
            self._publication_lease_state = _publication_lease_state(self.root)
            with self._constructor_bootstrap_lease():
                (
                    self._publication_lease_fd,
                    self._publication_lease_created,
                ) = self._open_publication_lease_file()
                with self._publication_lease(initialize=True):
                    try:
                        self._prepare_sqlite_store_file("mail.sqlite3", create=True)
                        for sidecar in ("mail.sqlite3-wal", "mail.sqlite3-shm"):
                            self._prepare_sqlite_store_file(sidecar, create=False)
                        database = sqlite3.connect(
                            self.root / "mail.sqlite3",
                            check_same_thread=False,
                            timeout=10,
                        )
                        self._db = database
                        self._initialize_database()
                    except BaseException:
                        if database is not None:
                            database.close()
                            database = None
                        raise
        except BaseException:
            if self._publication_lease_fd >= 0:
                os.close(self._publication_lease_fd)
            if self._root_fd >= 0:
                os.close(self._root_fd)
            raise

    @staticmethod
    def _canonical_mail_root(data_dir: str | Path) -> Path:
        requested_root = Path(data_dir).expanduser()
        try:
            if requested_root.is_symlink():
                raise IntakeError("mail data directory must not be a symlink")
            target = requested_root.resolve(strict=False)
        except (OSError, RuntimeError) as error:
            raise IntakeError("mail data directory path is unsafe") from error
        _bootstrap_mail_root(target)
        try:
            current = os.lstat(target)
        except FileNotFoundError as error:
            raise IntakeError("mail data directory bootstrap failed") from error
        if not stat.S_ISDIR(current.st_mode):
            raise IntakeError("mail data directory is unsafe")
        try:
            return target.resolve(strict=True)
        except (OSError, RuntimeError) as error:
            raise IntakeError("mail data directory path is unsafe") from error

    def close(self) -> None:
        with self._publication_lease(), self._lock:
            self._db.close()
        with self._lock:
            os.close(self._publication_lease_fd)
            os.close(self._root_fd)

    @contextmanager
    def _constructor_bootstrap_lease(self) -> Iterable[None]:
        thread_lease = _bootstrap_thread_lease(f"root:{self.root}")
        with thread_lease:
            self._validate_mail_root_descriptor(require_normalized=False)
            try:
                fcntl.flock(self._root_fd, fcntl.LOCK_EX)
            except OSError as error:
                raise IntakeError(
                    "mail data root bootstrap lease could not be acquired"
                ) from error
            try:
                self._validate_mail_root_descriptor(require_normalized=False)
                yield
            finally:
                try:
                    fcntl.flock(self._root_fd, fcntl.LOCK_UN)
                except OSError as error:
                    raise IntakeError(
                        "mail data root bootstrap lease could not be released"
                    ) from error

    def _initialize_database(self) -> None:
        try:
            self._db.execute("PRAGMA recursive_triggers = ON")
            recursive_triggers = self._db.execute(
                "PRAGMA recursive_triggers"
            ).fetchone()
        except sqlite3.Error as error:
            raise IntakeError(
                "SQLite recursive triggers are required for immutable evidence"
            ) from error
        if recursive_triggers != (1,):
            raise IntakeError(
                "SQLite recursive triggers are required for immutable evidence"
            )

        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.execute("PRAGMA synchronous = FULL")
        self._db.execute("PRAGMA trusted_schema = OFF")
        self._db.execute("PRAGMA busy_timeout = 10000")
        for sidecar in ("mail.sqlite3-wal", "mail.sqlite3-shm"):
            self._prepare_sqlite_store_file(sidecar, create=False)
        self._verify_sqlite_quick_check()
        self._db.execute("PRAGMA journal_mode = WAL")
        for sidecar in ("mail.sqlite3-wal", "mail.sqlite3-shm"):
            self._prepare_sqlite_store_file(sidecar, create=False)
        self._migrate()
        self._reconcile_promotion_publications()
        self._validate_integrity_state()

    def _promotion_boundary(self, name: str, intent_id: str | None = None) -> None:
        if self._promotion_fault is not None:
            self._promotion_fault(name, intent_id)

    def _validate_mail_root_descriptor(
        self, *, require_normalized: bool
    ) -> os.stat_result:
        try:
            current = os.fstat(self._root_fd)
            linked = os.stat(self.root, follow_symlinks=False)
        except OSError as error:
            raise IntakeError("mail data directory validation failed") from error
        mode = stat.S_IMODE(current.st_mode)
        if current.st_dev != self._root_device:
            raise IntakeError("mail data directory is on the wrong filesystem")
        if (
            not stat.S_ISDIR(current.st_mode)
            or not stat.S_ISDIR(linked.st_mode)
            or (current.st_dev, current.st_ino) != (linked.st_dev, linked.st_ino)
            or current.st_uid != os.geteuid()
            or linked.st_uid != os.geteuid()
            or mode & 0o022
            or mode & 0o500 != 0o500
            or (require_normalized and mode != PROMOTION_DIRECTORY_MODE)
            or os.get_inheritable(self._root_fd)
        ):
            raise IntakeError("mail data directory changed or is unsafe")
        return current

    def _open_publication_lease_file(self) -> tuple[int, bool]:
        no_follow = getattr(os, "O_NOFOLLOW", None)
        close_on_exec = getattr(os, "O_CLOEXEC", None)
        if no_follow is None or close_on_exec is None:
            raise IntakeError("secure promotion publication lease is unavailable")
        flags = os.O_RDWR | no_follow | close_on_exec
        descriptor: int | None = None
        created = False
        for _attempt in range(2):
            try:
                descriptor = os.open(
                    PROMOTION_LEASE_FILE, flags, dir_fd=self._root_fd
                )
                break
            except FileNotFoundError:
                try:
                    descriptor = os.open(
                        PROMOTION_LEASE_FILE,
                        flags | os.O_CREAT | os.O_EXCL,
                        0o600,
                        dir_fd=self._root_fd,
                    )
                    created = True
                    break
                except FileExistsError:
                    continue
            except OSError as error:
                raise IntakeError(
                    "promotion publication lease is unavailable or unsafe"
                ) from error
        if descriptor is None:
            raise IntakeError("promotion publication lease changed during open")
        try:
            os.set_inheritable(descriptor, False)
            current = os.fstat(descriptor)
            linked = os.stat(
                PROMOTION_LEASE_FILE,
                dir_fd=self._root_fd,
                follow_symlinks=False,
            )
            if (
                not stat.S_ISREG(current.st_mode)
                or not stat.S_ISREG(linked.st_mode)
                or (current.st_dev, current.st_ino)
                != (linked.st_dev, linked.st_ino)
                or current.st_dev != self._root_device
                or current.st_uid != os.geteuid()
                or linked.st_uid != os.geteuid()
                or current.st_nlink != 1
                or linked.st_nlink != 1
                or stat.S_IMODE(current.st_mode) & 0o022
                or stat.S_IMODE(linked.st_mode) & 0o022
                or os.get_inheritable(descriptor)
            ):
                raise IntakeError(
                    "promotion publication lease is unsafe or on the wrong filesystem"
                )
            self._validate_publication_lease_descriptor(
                descriptor, require_normalized=False
            )
            return descriptor, created
        except BaseException:
            os.close(descriptor)
            raise

    def _validate_publication_lease_descriptor(
        self, descriptor: int, *, require_normalized: bool = True
    ) -> os.stat_result:
        try:
            current = os.fstat(descriptor)
            linked = os.stat(
                PROMOTION_LEASE_FILE,
                dir_fd=self._root_fd,
                follow_symlinks=False,
            )
        except OSError as error:
            raise IntakeError("promotion publication lease validation failed") from error
        if (
            not stat.S_ISREG(current.st_mode)
            or not stat.S_ISREG(linked.st_mode)
            or (current.st_dev, current.st_ino) != (linked.st_dev, linked.st_ino)
            or current.st_dev != self._root_device
            or current.st_uid != os.geteuid()
            or linked.st_uid != os.geteuid()
            or current.st_nlink != 1
            or linked.st_nlink != 1
            or stat.S_IMODE(current.st_mode) & 0o022
            or stat.S_IMODE(linked.st_mode) & 0o022
            or (
                require_normalized
                and (
                    stat.S_IMODE(current.st_mode) != 0o600
                    or stat.S_IMODE(linked.st_mode) != 0o600
                )
            )
            or os.get_inheritable(descriptor)
        ):
            raise IntakeError(
                "promotion publication lease changed or is on the wrong filesystem"
            )
        return current

    def _normalize_constructor_namespace(self) -> None:
        self._assert_publication_lease_held()
        root = self._validate_mail_root_descriptor(require_normalized=False)
        lease = self._validate_publication_lease_descriptor(
            self._publication_lease_fd, require_normalized=False
        )
        root_changed = stat.S_IMODE(root.st_mode) != PROMOTION_DIRECTORY_MODE
        lease_changed = stat.S_IMODE(lease.st_mode) != 0o600
        if root_changed:
            os.fchmod(self._root_fd, PROMOTION_DIRECTORY_MODE)
            os.fsync(self._root_fd)
        if lease_changed:
            os.fchmod(self._publication_lease_fd, 0o600)
            os.fsync(self._publication_lease_fd)
        if self._publication_lease_created or lease_changed:
            os.fsync(self._publication_lease_fd)
            os.fsync(self._root_fd)
        self._publication_lease_created = False
        self._validate_mail_root_descriptor(require_normalized=True)
        self._validate_publication_lease_descriptor(self._publication_lease_fd)

    def _assert_publication_lease_held(self) -> None:
        state = self._publication_lease_state
        if (
            state.depth < 1
            or state.descriptor != self._publication_lease_fd
            or state.owner_thread != threading.get_ident()
        ):
            raise IntakeError("filesystem mutation requires the publication lease")

    @contextmanager
    def _publication_lease(self, *, initialize: bool = False) -> Iterable[None]:
        state = self._publication_lease_state
        with state.lock:
            current_thread = threading.get_ident()
            if state.depth > 0:
                if (
                    state.descriptor != self._publication_lease_fd
                    or state.owner_thread != current_thread
                ):
                    raise IntakeError(
                        "another MailStore owns the in-process publication lease"
                    )
                if initialize:
                    raise IntakeError("publication lease initialization is reentrant")
                state.depth += 1
                try:
                    yield
                finally:
                    state.depth -= 1
                return
            self._validate_mail_root_descriptor(require_normalized=not initialize)
            self._validate_publication_lease_descriptor(
                self._publication_lease_fd,
                require_normalized=not initialize,
            )
            try:
                fcntl.flock(self._publication_lease_fd, fcntl.LOCK_EX)
            except OSError as error:
                raise IntakeError(
                    "promotion publication lease could not be acquired"
                ) from error
            state.descriptor = self._publication_lease_fd
            state.owner_thread = current_thread
            state.depth = 1
            try:
                if initialize:
                    self._normalize_constructor_namespace()
                else:
                    self._validate_mail_root_descriptor(require_normalized=True)
                self._validate_publication_lease_descriptor(
                    self._publication_lease_fd
                )
                yield
            finally:
                descriptor = state.descriptor
                state.depth = 0
                state.descriptor = None
                state.owner_thread = None
                if descriptor is None:
                    raise IntakeError("promotion publication lease state is invalid")
                try:
                    fcntl.flock(descriptor, fcntl.LOCK_UN)
                except OSError as error:
                    raise IntakeError(
                        "promotion publication lease could not be released"
                    ) from error

    def _verify_sqlite_quick_check(self) -> None:
        try:
            rows = self._db.execute("PRAGMA quick_check(1)").fetchall()
        except sqlite3.Error as error:
            raise IntakeError("SQLite quick check failed") from error
        if len(rows) != 1 or str(rows[0][0]).strip().lower() != "ok":
            detail = str(rows[0][0])[:200] if rows else "no result"
            raise IntakeError(f"SQLite quick check failed: {detail}")

    def _prepare_sqlite_store_file(self, name: str, *, create: bool) -> None:
        self._assert_publication_lease_held()
        if Path(name).name != name:
            raise IntakeError("SQLite store path is unsafe")
        no_follow = getattr(os, "O_NOFOLLOW", None)
        close_on_exec = getattr(os, "O_CLOEXEC", None)
        if no_follow is None or close_on_exec is None:
            raise IntakeError("secure SQLite store access is unavailable")
        flags = os.O_RDWR | no_follow | close_on_exec
        descriptor: int | None = None
        created = False
        for _attempt in range(2):
            try:
                descriptor = os.open(name, flags, dir_fd=self._root_fd)
                break
            except FileNotFoundError:
                if not create:
                    return
                try:
                    descriptor = os.open(
                        name,
                        flags | os.O_CREAT | os.O_EXCL,
                        0o600,
                        dir_fd=self._root_fd,
                    )
                    created = True
                    break
                except FileExistsError:
                    continue
            except OSError as error:
                raise IntakeError("SQLite store file is unavailable or unsafe") from error
        if descriptor is None:
            raise IntakeError("SQLite store file changed during secure open")
        try:
            os.set_inheritable(descriptor, False)
            current = os.fstat(descriptor)
            linked = os.stat(name, dir_fd=self._root_fd, follow_symlinks=False)
            if (
                not stat.S_ISREG(current.st_mode)
                or not stat.S_ISREG(linked.st_mode)
                or (current.st_dev, current.st_ino) != (linked.st_dev, linked.st_ino)
                or current.st_dev != self._root_device
                or current.st_uid != os.geteuid()
                or linked.st_uid != os.geteuid()
                or current.st_nlink != 1
                or linked.st_nlink != 1
                or os.get_inheritable(descriptor)
            ):
                raise IntakeError("SQLite store file is unsafe or on the wrong filesystem")
            mode_changed = stat.S_IMODE(current.st_mode) != 0o600
            if mode_changed:
                os.fchmod(descriptor, 0o600)
            if created or mode_changed:
                os.fsync(descriptor)
                os.fsync(self._root_fd)
        finally:
            os.close(descriptor)

    @staticmethod
    def _promotion_relative_path(value: object, label: str) -> Path:
        raw = str(value or "")
        path = Path(raw)
        if (
            not raw
            or path.is_absolute()
            or str(path) != raw
            or any(part in {"", ".", ".."} for part in path.parts)
        ):
            raise IntakeError(f"{label} is unsafe")
        return path

    def _validate_directory_descriptor(self, fd: int, *, label: str) -> os.stat_result:
        try:
            descriptor = os.fstat(fd)
            inheritable = os.get_inheritable(fd)
        except OSError as error:
            raise IntakeError(f"{label} directory validation failed") from error
        if (
            not stat.S_ISDIR(descriptor.st_mode)
            or descriptor.st_dev != self._root_device
            or descriptor.st_uid != os.geteuid()
            or stat.S_IMODE(descriptor.st_mode) & 0o022
            or stat.S_IMODE(descriptor.st_mode) & 0o500 != 0o500
            or inheritable
        ):
            raise IntakeError(f"{label} directory is unsafe or on the wrong filesystem")
        return descriptor

    def _promotion_fsync(
        self, fd: int, boundary: str, intent_id: str | None = None
    ) -> None:
        self._promotion_boundary(f"before_{boundary}", intent_id)
        os.fsync(fd)
        self._promotion_boundary(f"after_{boundary}", intent_id)

    def _atomic_write_evidence(self, path: Path, content: bytes) -> None:
        self._assert_publication_lease_held()
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if path.exists():
            if path.is_symlink() or not path.is_file():
                raise IntakeError(f"refusing unsafe evidence target: {path.name}")
            if hashlib.sha256(path.read_bytes()).digest() == hashlib.sha256(
                content
            ).digest():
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
            os.chmod(path, PROMOTION_FILE_MODE)
            directory = os.open(path.parent, _directory_open_flags())
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass

    def _open_relative_directory(
        self,
        relative: object | None,
        *,
        create: bool,
        intent_id: str | None = None,
    ) -> int:
        if create:
            self._assert_publication_lease_held()
        parts: tuple[str, ...]
        if relative in {None, ""}:
            parts = ()
        else:
            parts = self._promotion_relative_path(
                relative, "promotion directory path"
            ).parts
        current_fd = os.dup(self._root_fd)
        os.set_inheritable(current_fd, False)
        self._validate_directory_descriptor(current_fd, label="mail data")
        directory_flags = (
            os.O_RDONLY
            | getattr(os, "O_DIRECTORY", 0)
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_CLOEXEC", 0)
        )
        traversed: list[str] = []
        try:
            for part in parts:
                traversed.append(part)
                created = False
                if create:
                    try:
                        os.mkdir(part, PROMOTION_DIRECTORY_MODE, dir_fd=current_fd)
                        created = True
                    except FileExistsError:
                        pass
                    except OSError as error:
                        raise IntakeError(
                            "promotion directory could not be created safely"
                        ) from error
                try:
                    next_fd = os.open(part, directory_flags, dir_fd=current_fd)
                except FileNotFoundError:
                    raise
                except OSError as error:
                    raise IntakeError(
                        "promotion directory path is unavailable or unsafe"
                    ) from error
                os.set_inheritable(next_fd, False)
                try:
                    self._validate_directory_descriptor(
                        next_fd, label="/".join(traversed)
                    )
                    if created:
                        self._promotion_fsync(
                            current_fd,
                            "promotion_parent_directory_fsync",
                            intent_id,
                        )
                except BaseException:
                    os.close(next_fd)
                    raise
                os.close(current_fd)
                current_fd = next_fd
            return current_fd
        except BaseException:
            os.close(current_fd)
            raise

    def _open_relative_parent(
        self,
        relative: object,
        *,
        create: bool,
        intent_id: str | None = None,
    ) -> tuple[int, str]:
        path = self._promotion_relative_path(relative, "promotion file path")
        parent = str(path.parent) if path.parent != Path(".") else None
        return (
            self._open_relative_directory(
                parent, create=create, intent_id=intent_id
            ),
            path.name,
        )

    def _secure_file_bytes(
        self,
        relative: object,
        expected_sha256: object,
        *,
        expected_size: int | None = None,
        expected_mode: int = PROMOTION_FILE_MODE,
    ) -> bytes:
        digest_value = _sha256_digest(expected_sha256, "file sha256")
        try:
            parent_fd, name = self._open_relative_parent(relative, create=False)
        except FileNotFoundError as error:
            raise IntakeError("stored evidence is unavailable or unsafe") from error
        no_follow = getattr(os, "O_NOFOLLOW", None)
        close_on_exec = getattr(os, "O_CLOEXEC", None)
        if no_follow is None or close_on_exec is None:
            os.close(parent_fd)
            raise IntakeError("secure promotion file access is unavailable")
        try:
            try:
                fd = os.open(
                    name,
                    os.O_RDONLY | no_follow | close_on_exec,
                    dir_fd=parent_fd,
                )
            except OSError as error:
                raise IntakeError("stored evidence is unavailable or unsafe") from error
            try:
                os.set_inheritable(fd, False)
                before = os.fstat(fd)
                current_before = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
                identity = before.st_dev, before.st_ino
                if (
                    not stat.S_ISREG(before.st_mode)
                    or not stat.S_ISREG(current_before.st_mode)
                    or identity != (current_before.st_dev, current_before.st_ino)
                    or before.st_dev != self._root_device
                    or before.st_uid != os.geteuid()
                    or current_before.st_uid != os.geteuid()
                    or before.st_nlink != 1
                    or current_before.st_nlink != 1
                    or stat.S_IMODE(before.st_mode) != expected_mode
                    or stat.S_IMODE(current_before.st_mode) != expected_mode
                    or (expected_size is not None and before.st_size != expected_size)
                    or os.get_inheritable(fd)
                ):
                    raise IntakeError(
                        "stored evidence integrity or safety check failed"
                    )
                chunks: list[bytes] = []
                while True:
                    chunk = os.read(fd, 1024 * 1024)
                    if not chunk:
                        break
                    chunks.append(chunk)
                content = b"".join(chunks)
                after = os.fstat(fd)
                current_after = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
                if (
                    (after.st_dev, after.st_ino) != identity
                    or (current_after.st_dev, current_after.st_ino) != identity
                    or after.st_nlink != 1
                    or current_after.st_nlink != 1
                    or after.st_size != before.st_size
                    or current_after.st_size != before.st_size
                    or stat.S_IMODE(after.st_mode) != expected_mode
                    or stat.S_IMODE(current_after.st_mode) != expected_mode
                ):
                    raise IntakeError("stored evidence changed during read")
            finally:
                os.close(fd)
        finally:
            os.close(parent_fd)
        if expected_size is not None and len(content) != expected_size:
            raise IntakeError("stored evidence size check failed")
        if not hmac.compare_digest(_sha256_bytes(content), digest_value):
            raise IntakeError("stored evidence failed its integrity check")
        return content

    def _write_immutable_staged_file(
        self,
        relative: str,
        content: bytes,
        *,
        intent_id: str | None,
    ) -> None:
        self._assert_publication_lease_held()
        expected_sha256 = _sha256_bytes(content)
        parent_fd, name = self._open_relative_parent(
            relative, create=True, intent_id=intent_id
        )
        no_follow = getattr(os, "O_NOFOLLOW", None)
        close_on_exec = getattr(os, "O_CLOEXEC", None)
        if no_follow is None or close_on_exec is None:
            os.close(parent_fd)
            raise IntakeError("secure promotion staging is unavailable")
        try:
            self._promotion_boundary("before_stage_file_create", intent_id)
            try:
                fd = os.open(
                    name,
                    os.O_WRONLY
                    | os.O_CREAT
                    | os.O_EXCL
                    | no_follow
                    | close_on_exec,
                    0o600,
                    dir_fd=parent_fd,
                )
            except FileExistsError:
                retained = self._secure_file_bytes(
                    relative,
                    expected_sha256,
                    expected_size=len(content),
                )
                if not hmac.compare_digest(retained, content):
                    raise IntakeError("staging content collision")
                return
            except OSError as error:
                raise IntakeError("promotion staging file creation failed") from error
            try:
                os.set_inheritable(fd, False)
                descriptor = os.fstat(fd)
                if (
                    not stat.S_ISREG(descriptor.st_mode)
                    or descriptor.st_dev != self._root_device
                    or descriptor.st_uid != os.geteuid()
                    or descriptor.st_nlink != 1
                    or os.get_inheritable(fd)
                ):
                    raise IntakeError("promotion staging file is unsafe")
                offset = 0
                while offset < len(content):
                    written = os.write(fd, content[offset:])
                    if written <= 0:
                        raise IntakeError("promotion staging write made no progress")
                    offset += written
                self._promotion_fsync(fd, "stage_file_content_fsync", intent_id)
                os.fchmod(fd, PROMOTION_FILE_MODE)
                self._promotion_fsync(fd, "stage_file_mode_fsync", intent_id)
            finally:
                os.close(fd)
            self._promotion_fsync(parent_fd, "stage_file_parent_fsync", intent_id)
            self._promotion_boundary("after_stage_file_persisted", intent_id)
        finally:
            os.close(parent_fd)
        retained = self._secure_file_bytes(
            relative,
            expected_sha256,
            expected_size=len(content),
        )
        if not hmac.compare_digest(retained, content):
            raise IntakeError("promotion staging verification failed")

    def _table_exists(self, table: str) -> bool:
        return self._db.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
        ).fetchone() is not None

    def _table_columns(self, table: str) -> set[str]:
        if not self._table_exists(table):
            return set()
        return {
            str(row["name"])
            for row in self._db.execute(f"PRAGMA table_info({table})").fetchall()
        }

    def _reject_future_evidence_schema(self) -> None:
        if self._table_exists("schema_metadata"):
            row = self._db.execute(
                "SELECT value FROM schema_metadata WHERE key = 'evidence_schema_version'"
            ).fetchone()
            if row is not None:
                try:
                    version = int(row["value"])
                except (TypeError, ValueError) as error:
                    raise IntakeError("evidence schema version is invalid") from error
                if version > STORE_EVIDENCE_SCHEMA_VERSION:
                    raise IntakeError("future evidence schema version is not supported")

        versioned_tables = (
            (
                "routing_confirmations",
                "envelope_version",
                ROUTING_CONFIRMATION_ENVELOPE_VERSION,
            ),
            (
                "promotion_intents",
                "intent_version",
                PROMOTION_INTENT_ENVELOPE_VERSION,
            ),
            (
                "promotion_journal",
                "event_version",
                PROMOTION_JOURNAL_EVENT_VERSION,
            ),
            (
                "promotion_recovery_records",
                "record_version",
                PROMOTION_RECOVERY_RECORD_VERSION,
            ),
            ("promotions", "evidence_version", PROMOTION_EVIDENCE_VERSION),
            ("audit_events", "envelope_version", AUDIT_EVENT_ENVELOPE_VERSION),
        )
        for table, column, supported in versioned_tables:
            if column not in self._table_columns(table):
                continue
            row = self._db.execute(
                f"SELECT {column} AS version FROM {table} "
                f"WHERE {column} > ? ORDER BY {column} DESC LIMIT 1",
                (supported,),
            ).fetchone()
            if row is not None:
                raise IntakeError(f"future {table} evidence version is not supported")

    def _migrate(self) -> None:
        self._assert_publication_lease_held()
        with self._lock, self._db:
            self._reject_future_evidence_schema()
            self._db.executescript(
                """
                CREATE TABLE IF NOT EXISTS schema_metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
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
                    version INTEGER NOT NULL DEFAULT 1 CHECK(version >= 1),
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
                    version INTEGER NOT NULL DEFAULT 1 CHECK(version >= 1),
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
                    routing_confirmation_id TEXT,
                    routing_snapshot_sha256 TEXT,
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
                CREATE TABLE IF NOT EXISTS routing_confirmations (
                    id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL REFERENCES intake_cases(id) ON DELETE RESTRICT,
                    case_version INTEGER NOT NULL,
                    route_hash TEXT NOT NULL CHECK(length(route_hash) = 64),
                    candidate_snapshot_sha256 TEXT NOT NULL
                        CHECK(length(candidate_snapshot_sha256) = 64),
                    snapshot_sha256 TEXT NOT NULL CHECK(length(snapshot_sha256) = 64),
                    snapshot_json TEXT NOT NULL,
                    selected_client_id TEXT NOT NULL,
                    selected_project_id TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    envelope_version INTEGER,
                    action TEXT,
                    envelope_sha256 TEXT,
                    envelope_bytes BLOB,
                    UNIQUE(case_id, case_version)
                );
                CREATE INDEX IF NOT EXISTS routing_confirmations_case_idx
                    ON routing_confirmations(case_id, case_version, id);
                CREATE INDEX IF NOT EXISTS routing_confirmations_hash_idx
                    ON routing_confirmations(route_hash, snapshot_sha256);
                CREATE TRIGGER IF NOT EXISTS routing_confirmations_no_update
                BEFORE UPDATE ON routing_confirmations
                BEGIN
                    SELECT RAISE(ABORT, 'routing confirmations are immutable');
                END;
                CREATE TRIGGER IF NOT EXISTS routing_confirmations_no_delete
                BEFORE DELETE ON routing_confirmations
                BEGIN
                    SELECT RAISE(ABORT, 'routing confirmations are immutable');
                END;
                CREATE TABLE IF NOT EXISTS promotion_intents (
                    id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL UNIQUE REFERENCES intake_cases(id) ON DELETE RESTRICT,
                    message_id TEXT NOT NULL UNIQUE REFERENCES messages(id) ON DELETE RESTRICT,
                    client_id TEXT NOT NULL REFERENCES clients(id) ON DELETE RESTRICT,
                    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
                    staging_path TEXT NOT NULL UNIQUE,
                    final_path TEXT NOT NULL UNIQUE,
                    actor TEXT NOT NULL,
                    nonce TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL,
                    intent_version INTEGER NOT NULL,
                    action TEXT NOT NULL,
                    intent_sha256 TEXT NOT NULL UNIQUE,
                    intent_bytes BLOB NOT NULL
                );
                CREATE TRIGGER IF NOT EXISTS promotion_intents_no_update
                BEFORE UPDATE ON promotion_intents
                BEGIN
                    SELECT RAISE(ABORT, 'promotion intents are immutable');
                END;
                CREATE TRIGGER IF NOT EXISTS promotion_intents_no_delete
                BEFORE DELETE ON promotion_intents
                BEGIN
                    SELECT RAISE(ABORT, 'promotion intents are immutable');
                END;
                CREATE TABLE IF NOT EXISTS promotion_journal (
                    id TEXT PRIMARY KEY,
                    intent_id TEXT NOT NULL REFERENCES promotion_intents(id) ON DELETE RESTRICT,
                    sequence INTEGER NOT NULL CHECK(sequence >= 1),
                    from_state TEXT,
                    state TEXT NOT NULL CHECK(
                        state IN ('prepared', 'files_published', 'committed', 'aborted', 'quarantined')
                    ),
                    occurred_at TEXT NOT NULL,
                    event_version INTEGER NOT NULL,
                    previous_event_sha256 TEXT,
                    event_sha256 TEXT NOT NULL UNIQUE,
                    event_bytes BLOB NOT NULL,
                    UNIQUE(intent_id, sequence)
                );
                CREATE INDEX IF NOT EXISTS promotion_journal_intent_idx
                    ON promotion_journal(intent_id, sequence);
                CREATE TRIGGER IF NOT EXISTS promotion_journal_no_update
                BEFORE UPDATE ON promotion_journal
                BEGIN
                    SELECT RAISE(ABORT, 'promotion journal is append-only');
                END;
                CREATE TRIGGER IF NOT EXISTS promotion_journal_no_delete
                BEFORE DELETE ON promotion_journal
                BEGIN
                    SELECT RAISE(ABORT, 'promotion journal is append-only');
                END;
                CREATE TABLE IF NOT EXISTS promotion_recovery_records (
                    id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL CHECK(kind IN ('staging_orphan', 'final_orphan')),
                    original_path TEXT NOT NULL,
                    quarantine_path TEXT NOT NULL UNIQUE,
                    discovered_at TEXT NOT NULL,
                    record_version INTEGER NOT NULL,
                    record_sha256 TEXT NOT NULL UNIQUE,
                    record_bytes BLOB NOT NULL
                );
                CREATE TRIGGER IF NOT EXISTS promotion_recovery_records_no_update
                BEFORE UPDATE ON promotion_recovery_records
                BEGIN
                    SELECT RAISE(ABORT, 'promotion recovery records are append-only');
                END;
                CREATE TRIGGER IF NOT EXISTS promotion_recovery_records_no_delete
                BEFORE DELETE ON promotion_recovery_records
                BEGIN
                    SELECT RAISE(ABORT, 'promotion recovery records are append-only');
                END;
                CREATE TABLE IF NOT EXISTS promotions (
                    id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL UNIQUE REFERENCES intake_cases(id) ON DELETE RESTRICT,
                    message_id TEXT NOT NULL UNIQUE REFERENCES messages(id) ON DELETE RESTRICT,
                    client_id TEXT NOT NULL REFERENCES clients(id) ON DELETE RESTRICT,
                    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
                    canonical_path TEXT NOT NULL UNIQUE,
                    manifest_sha256 TEXT NOT NULL,
                    route_hash TEXT NOT NULL,
                    routing_confirmation_id TEXT,
                    routing_snapshot_sha256 TEXT,
                    created_at TEXT NOT NULL,
                    confirmation_envelope_sha256 TEXT,
                    case_version INTEGER,
                    actor TEXT,
                    promoted_at TEXT,
                    evidence_version INTEGER,
                    action TEXT,
                    evidence_sha256 TEXT,
                    evidence_bytes BLOB,
                    intent_id TEXT UNIQUE REFERENCES promotion_intents(id) ON DELETE RESTRICT
                );
                CREATE TRIGGER IF NOT EXISTS promotions_no_update
                BEFORE UPDATE ON promotions
                BEGIN
                    SELECT RAISE(ABORT, 'promotions are immutable');
                END;
                CREATE TRIGGER IF NOT EXISTS promotions_no_delete
                BEFORE DELETE ON promotions
                BEGIN
                    SELECT RAISE(ABORT, 'promotions are immutable');
                END;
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
                    last_error TEXT,
                    promotion_id TEXT,
                    promotion_intent_id TEXT REFERENCES promotion_intents(id) ON DELETE RESTRICT,
                    payload_sha256 TEXT
                );
                CREATE TRIGGER IF NOT EXISTS evidence_index_queue_evidence_no_update
                BEFORE UPDATE OF
                    id, case_id, client_id, project_id, source_sha256,
                    metadata_json, created_at, promotion_id,
                    promotion_intent_id, payload_sha256
                ON evidence_index_queue
                BEGIN
                    SELECT RAISE(ABORT, 'index queue evidence is immutable');
                END;
                CREATE TRIGGER IF NOT EXISTS evidence_index_queue_no_delete
                BEFORE DELETE ON evidence_index_queue
                BEGIN
                    SELECT RAISE(ABORT, 'index queue evidence is immutable');
                END;
                CREATE TABLE IF NOT EXISTS audit_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL,
                    entity_type TEXT NOT NULL,
                    entity_id TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    event_uid TEXT,
                    previous_event_sha256 TEXT,
                    envelope_version INTEGER,
                    envelope_sha256 TEXT,
                    envelope_bytes BLOB
                );
                CREATE INDEX IF NOT EXISTS audit_entity_idx
                    ON audit_events(entity_type, entity_id, id);
                CREATE TRIGGER IF NOT EXISTS audit_events_no_update
                BEFORE UPDATE ON audit_events
                BEGIN
                    SELECT RAISE(ABORT, 'audit events are immutable');
                END;
                CREATE TRIGGER IF NOT EXISTS audit_events_no_delete
                BEFORE DELETE ON audit_events
                BEGIN
                    SELECT RAISE(ABORT, 'audit events are immutable');
                END;
                """
            )
            message_columns = {
                row["name"] for row in self._db.execute("PRAGMA table_info(messages)").fetchall()
            }
            if "provider_message_key" not in message_columns:
                self._db.execute("ALTER TABLE messages ADD COLUMN provider_message_key TEXT")
            for table in ("clients", "projects"):
                if "version" not in self._table_columns(table):
                    self._db.execute(
                        f"ALTER TABLE {table} ADD COLUMN version INTEGER NOT NULL DEFAULT 1"
                    )
            case_columns = {
                row["name"]
                for row in self._db.execute("PRAGMA table_info(intake_cases)").fetchall()
            }
            if "routing_confirmation_id" not in case_columns:
                self._db.execute(
                    "ALTER TABLE intake_cases ADD COLUMN routing_confirmation_id TEXT"
                )
            if "routing_snapshot_sha256" not in case_columns:
                self._db.execute(
                    "ALTER TABLE intake_cases ADD COLUMN routing_snapshot_sha256 TEXT"
                )
            promotion_columns = {
                row["name"]
                for row in self._db.execute("PRAGMA table_info(promotions)").fetchall()
            }
            if "routing_confirmation_id" not in promotion_columns:
                self._db.execute(
                    "ALTER TABLE promotions ADD COLUMN routing_confirmation_id TEXT"
                )
            if "routing_snapshot_sha256" not in promotion_columns:
                self._db.execute(
                    "ALTER TABLE promotions ADD COLUMN routing_snapshot_sha256 TEXT"
                )
            confirmation_columns = self._table_columns("routing_confirmations")
            for column, definition in (
                ("envelope_version", "INTEGER"),
                ("action", "TEXT"),
                ("envelope_sha256", "TEXT"),
                ("envelope_bytes", "BLOB"),
            ):
                if column not in confirmation_columns:
                    self._db.execute(
                        f"ALTER TABLE routing_confirmations ADD COLUMN {column} {definition}"
                    )
            promotion_columns = self._table_columns("promotions")
            for column, definition in (
                ("confirmation_envelope_sha256", "TEXT"),
                ("case_version", "INTEGER"),
                ("actor", "TEXT"),
                ("promoted_at", "TEXT"),
                ("evidence_version", "INTEGER"),
                ("action", "TEXT"),
                ("evidence_sha256", "TEXT"),
                ("evidence_bytes", "BLOB"),
                ("intent_id", "TEXT"),
            ):
                if column not in promotion_columns:
                    self._db.execute(
                        f"ALTER TABLE promotions ADD COLUMN {column} {definition}"
                    )
            queue_columns = self._table_columns("evidence_index_queue")
            for column, definition in (
                ("promotion_id", "TEXT"),
                ("promotion_intent_id", "TEXT"),
                ("payload_sha256", "TEXT"),
            ):
                if column not in queue_columns:
                    self._db.execute(
                        f"ALTER TABLE evidence_index_queue ADD COLUMN {column} {definition}"
                    )
            audit_columns = self._table_columns("audit_events")
            for column, definition in (
                ("event_uid", "TEXT"),
                ("previous_event_sha256", "TEXT"),
                ("envelope_version", "INTEGER"),
                ("envelope_sha256", "TEXT"),
                ("envelope_bytes", "BLOB"),
            ):
                if column not in audit_columns:
                    self._db.execute(
                        f"ALTER TABLE audit_events ADD COLUMN {column} {definition}"
                    )
            self._db.execute(
                "CREATE INDEX IF NOT EXISTS routing_confirmations_envelope_idx "
                "ON routing_confirmations(envelope_sha256, id)"
            )
            self._db.execute(
                "CREATE INDEX IF NOT EXISTS promotions_evidence_idx "
                "ON promotions(evidence_sha256, id)"
            )
            self._db.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS promotions_intent_idx "
                "ON promotions(intent_id) WHERE intent_id IS NOT NULL"
            )
            self._db.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS evidence_index_intent_idx "
                "ON evidence_index_queue(promotion_intent_id) "
                "WHERE promotion_intent_id IS NOT NULL"
            )
            self._db.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS audit_event_uid_idx "
                "ON audit_events(event_uid) WHERE event_uid IS NOT NULL"
            )
            self._db.executescript(
                """
                CREATE TRIGGER IF NOT EXISTS promotions_require_committed_intent
                BEFORE INSERT ON promotions
                WHEN NEW.intent_id IS NULL
                  OR NOT EXISTS (
                      SELECT 1
                        FROM promotion_journal AS journal
                       WHERE journal.intent_id = NEW.intent_id
                         AND journal.state = 'committed'
                         AND journal.sequence = (
                             SELECT MAX(latest.sequence)
                               FROM promotion_journal AS latest
                              WHERE latest.intent_id = NEW.intent_id
                         )
                  )
                BEGIN
                    SELECT RAISE(ABORT, 'promotion requires committed publication intent');
                END;
                CREATE TRIGGER IF NOT EXISTS evidence_index_requires_committed_intent
                BEFORE INSERT ON evidence_index_queue
                WHEN NEW.promotion_intent_id IS NULL
                  OR NEW.promotion_id IS NULL
                  OR NOT EXISTS (
                      SELECT 1
                        FROM promotions AS promotion
                        JOIN promotion_journal AS journal
                          ON journal.intent_id = promotion.intent_id
                       WHERE promotion.id = NEW.promotion_id
                         AND promotion.intent_id = NEW.promotion_intent_id
                         AND journal.state = 'committed'
                         AND journal.sequence = (
                             SELECT MAX(latest.sequence)
                               FROM promotion_journal AS latest
                              WHERE latest.intent_id = promotion.intent_id
                         )
                  )
                BEGIN
                    SELECT RAISE(ABORT, 'index evidence requires committed promotion');
                END;
                CREATE TRIGGER IF NOT EXISTS intake_case_promotion_requires_evidence
                BEFORE UPDATE OF status ON intake_cases
                WHEN NEW.status = 'promoted' AND OLD.status != 'promoted'
                  AND NOT EXISTS (
                      SELECT 1 FROM promotions
                       WHERE promotions.case_id = NEW.id
                  )
                BEGIN
                    SELECT RAISE(ABORT, 'case promotion requires committed evidence');
                END;
                CREATE TRIGGER IF NOT EXISTS message_promotion_requires_evidence
                BEFORE UPDATE OF status ON messages
                WHEN NEW.status = 'promoted' AND OLD.status != 'promoted'
                  AND NOT EXISTS (
                      SELECT 1 FROM promotions
                       WHERE promotions.message_id = NEW.id
                  )
                BEGIN
                    SELECT RAISE(ABORT, 'message promotion requires committed evidence');
                END;
                DROP VIEW IF EXISTS committed_evidence_index_queue;
                CREATE VIEW committed_evidence_index_queue AS
                SELECT queue.*
                  FROM evidence_index_queue AS queue
                  JOIN promotions AS promotion
                    ON promotion.case_id = queue.case_id
                 WHERE (
                       queue.promotion_intent_id IS NULL
                   AND queue.promotion_id IS NULL
                   AND promotion.intent_id IS NULL
                 )
                    OR (
                       queue.promotion_intent_id = promotion.intent_id
                   AND queue.promotion_id = promotion.id
                   AND EXISTS (
                       SELECT 1
                         FROM promotion_journal AS journal
                        WHERE journal.intent_id = promotion.intent_id
                          AND journal.state = 'committed'
                          AND journal.sequence = (
                              SELECT MAX(latest.sequence)
                                FROM promotion_journal AS latest
                               WHERE latest.intent_id = promotion.intent_id
                          )
                   )
                 );
                """
            )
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
                INSERT INTO schema_metadata (key, value)
                VALUES ('evidence_schema_version', ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """
                ,
                (str(STORE_EVIDENCE_SCHEMA_VERSION),),
            )

    def _row_to_summary(self, row: sqlite3.Row) -> dict[str, object]:
        promotion_row = self._db.execute(
            "SELECT * FROM promotions WHERE message_id = ?", (row["id"],)
        ).fetchone()
        promotion = (
            self._validated_promotion_payload(promotion_row)
            if promotion_row is not None
            else None
        )
        if row["status"] == "promoted" and promotion is None:
            raise IntakeError("promoted message lacks immutable promotion evidence")
        if row["status"] != "promoted" and promotion is not None:
            raise IntakeError("unpromoted message has immutable promotion evidence")
        manifest = promotion["manifest"] if promotion else None
        return {
            "id": promotion["messageId"] if promotion else row["id"],
            "source": manifest["source"] if manifest else row["source"],
            "mailboxId": manifest["mailboxId"] if manifest else row["mailbox_id"],
            "messageId": (
                manifest["messageIdHeader"] if manifest else row["message_id_header"]
            ),
            "rawSha256": promotion["rawSha256"] if promotion else row["raw_sha256"],
            "receivedAt": (
                manifest["receivedAt"] if manifest else row["received_at"]
            ),
            "sentAt": manifest["sentAt"] if manifest else row["sent_at"],
            "from": manifest["from"] if manifest else json.loads(row["from_json"]),
            "to": manifest["to"] if manifest else json.loads(row["to_json"]),
            "cc": manifest["cc"] if manifest else json.loads(row["cc_json"]),
            "subject": manifest["subject"] if manifest else row["subject"],
            "bodyText": manifest["bodyText"] if manifest else row["body_text"],
            "status": "promoted" if promotion is not None else "new",
            "projectId": promotion["projectId"] if promotion else None,
            "createdAt": manifest["createdAt"] if manifest else row["created_at"],
            "promotedAt": promotion["promotedAt"] if promotion else None,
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

        with self._publication_lease(), self._lock:
            self._assert_publication_lease_held()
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
                self._atomic_write_evidence(raw_path, raw)
                written.append(raw_path)
                for attachment in parsed.attachments:
                    stored_name = (
                        f"{attachment.ordinal:02d}-{attachment.sha256[:12]}-{attachment.safe_name}"
                    )
                    relative = f"attachments/{message_id}/{stored_name}"
                    target = self.root / relative
                    self._atomic_write_evidence(target, attachment.content)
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
            self._validate_integrity_state()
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
            self._validate_integrity_state()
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
        return self._secure_file_bytes(relative, expected_sha256)

    def read_raw(self, message_id: str) -> bytes:
        with self._lock:
            self._validate_integrity_state()
            row = self._db.execute(
                "SELECT * FROM messages WHERE id = ?", (message_id,)
            ).fetchone()
            if row is None:
                raise KeyError(message_id)
            promotion_row = self._db.execute(
                "SELECT * FROM promotions WHERE message_id = ?", (message_id,)
            ).fetchone()
            if promotion_row is not None:
                promotion = self._validated_promotion_payload(promotion_row)
                return self._read_regular(
                    f"{promotion['canonicalPath']}/original.eml",
                    str(promotion["rawSha256"]),
                )
            if row["status"] == "promoted":
                raise IntakeError("promoted message lacks immutable promotion evidence")
            return self._read_regular(row["raw_path"], row["raw_sha256"])

    def read_attachment(self, message_id: str, attachment_id: str) -> tuple[dict[str, object], bytes]:
        with self._lock:
            self._validate_integrity_state()
            row = self._db.execute(
                "SELECT * FROM attachments WHERE id = ? AND message_id = ?",
                (attachment_id, message_id),
            ).fetchone()
            if row is None:
                raise KeyError(attachment_id)
            promotion_row = self._db.execute(
                "SELECT * FROM promotions WHERE message_id = ?", (message_id,)
            ).fetchone()
            if promotion_row is not None:
                promotion = self._validated_promotion_payload(promotion_row)
                immutable = next(
                    (
                        item
                        for item in promotion["attachments"]
                        if isinstance(item, dict) and item.get("id") == attachment_id
                    ),
                    None,
                )
                if immutable is None:
                    raise IntakeError("promotion attachment binding mismatch")
                return (
                    {
                        "id": immutable["id"],
                        "name": immutable["name"],
                        "storedName": immutable["storedName"],
                        "mimeType": immutable["mimeType"],
                        "size": immutable["size"],
                        "sha256": immutable["sha256"],
                    },
                    self._read_regular(
                        str(immutable["path"]), str(immutable["sha256"])
                    ),
                )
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

    @staticmethod
    def _envelope_bytes(row: sqlite3.Row, column: str, label: str) -> bytes:
        value = row[column]
        if isinstance(value, memoryview):
            value = value.tobytes()
        if not isinstance(value, bytes) or not value:
            raise IntakeError(f"legacy {label} lacks complete canonical evidence")
        return value

    def _validated_audit_event(
        self,
        row: sqlite3.Row,
        *,
        expected_previous_sha256: str | None,
    ) -> dict[str, object]:
        envelope_bytes = self._envelope_bytes(row, "envelope_bytes", "audit event")
        try:
            envelope = json.loads(envelope_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise IntakeError("audit event envelope is unreadable") from error
        if not isinstance(envelope, dict) or _canonical_json(envelope) != envelope_bytes:
            raise IntakeError("audit event envelope is not canonical")
        version = envelope.get("schemaVersion")
        if isinstance(version, int) and version > AUDIT_EVENT_ENVELOPE_VERSION:
            raise IntakeError("future audit event envelope is not supported")
        if version != AUDIT_EVENT_ENVELOPE_VERSION:
            raise IntakeError("legacy audit event lacks complete canonical evidence")
        envelope_sha256 = _sha256_bytes(envelope_bytes)
        if not hmac.compare_digest(str(row["envelope_sha256"] or ""), envelope_sha256):
            raise IntakeError("audit event envelope integrity check failed")
        event_id = str(envelope.get("eventId") or "")
        seed = {key: value for key, value in envelope.items() if key != "eventId"}
        if not hmac.compare_digest(event_id, _content_id("audit_", seed)):
            raise IntakeError("audit event id validation failed")
        actor = _actor_principal(envelope.get("actorPrincipal"))
        occurred_at = _timestamp(envelope.get("occurredAt"), "audit occurredAt")
        previous = envelope.get("previousEventSha256")
        if previous is not None:
            previous = _sha256_digest(previous, "previousEventSha256")
        payload = envelope.get("payload")
        if not isinstance(payload, dict):
            raise IntakeError("audit event payload is invalid")
        expected_columns = {
            "event_uid": event_id,
            "event_type": envelope.get("eventType"),
            "entity_type": envelope.get("entityType"),
            "entity_id": envelope.get("entityId"),
            "actor": actor,
            "created_at": occurred_at,
            "previous_event_sha256": previous,
            "envelope_version": AUDIT_EVENT_ENVELOPE_VERSION,
            "envelope_sha256": envelope_sha256,
            "payload_json": _canonical_json(payload).decode("utf-8").strip(),
        }
        for column, expected in expected_columns.items():
            if row[column] != expected:
                raise IntakeError("audit event metadata mismatch")
        if previous != expected_previous_sha256:
            raise IntakeError("audit event chain validation failed")
        return {
            "id": event_id,
            "eventType": envelope["eventType"],
            "entityType": envelope["entityType"],
            "entityId": envelope["entityId"],
            "actorPrincipal": actor,
            "occurredAt": occurred_at,
            "previousEventSha256": previous,
            "envelopeSha256": envelope_sha256,
            "payload": payload,
        }

    def _validated_audit_chain(self) -> list[dict[str, object]]:
        previous: str | None = None
        validated: list[dict[str, object]] = []
        for row in self._db.execute("SELECT * FROM audit_events ORDER BY id").fetchall():
            event = self._validated_audit_event(
                row, expected_previous_sha256=previous
            )
            previous = str(event["envelopeSha256"])
            validated.append(event)
        return validated

    def _validated_audit_records(self) -> list[dict[str, object]]:
        events = self._validated_audit_chain()
        confirmation_rows = self._db.execute(
            "SELECT * FROM routing_confirmations ORDER BY case_version, id"
        ).fetchall()
        confirmations = {
            str(item["id"]): item
            for item in (
                self._validated_confirmation_payload(row)
                for row in confirmation_rows
            )
        }
        promotion_rows = self._db.execute(
            "SELECT * FROM promotions ORDER BY created_at, id"
        ).fetchall()
        promotions = {
            str(item["id"]): item
            for item in (
                self._validated_promotion_payload(row) for row in promotion_rows
            )
        }
        assigned_seen: set[str] = set()
        promoted_seen: set[str] = set()
        for event in events:
            payload = event["payload"]
            assert isinstance(payload, dict)
            if event["eventType"] == "case_assigned":
                confirmation_id = str(payload.get("routingConfirmationId") or "")
                confirmation = confirmations.get(confirmation_id)
                if confirmation is None:
                    raise IntakeError("assignment audit references unknown confirmation")
                if (
                    event["entityType"] != "case"
                    or event["entityId"] != confirmation["caseId"]
                    or event["actorPrincipal"] != confirmation["actorPrincipal"]
                    or event["occurredAt"] != confirmation["createdAt"]
                    or payload.get("routingEnvelopeSha256")
                    != confirmation["envelopeSha256"]
                    or payload.get("routingEnvelope") != confirmation["envelope"]
                    or payload.get("clientId") != confirmation["selectedClientId"]
                    or payload.get("projectId") != confirmation["selectedProjectId"]
                ):
                    raise IntakeError("assignment audit evidence mismatch")
                if confirmation_id in assigned_seen:
                    raise IntakeError("duplicate assignment audit evidence")
                assigned_seen.add(confirmation_id)
            elif event["eventType"] == "case_promoted":
                promotion_id = str(payload.get("promotionId") or "")
                promotion = promotions.get(promotion_id)
                if promotion is None:
                    raise IntakeError("promotion audit references unknown promotion")
                if (
                    event["entityType"] != "case"
                    or event["entityId"] != promotion["caseId"]
                    or event["actorPrincipal"] != promotion["actorPrincipal"]
                    or event["occurredAt"] != promotion["promotedAt"]
                    or payload.get("promotionEvidenceSha256")
                    != promotion["evidenceSha256"]
                    or payload.get("canonicalPath") != promotion["canonicalPath"]
                    or payload.get("manifestSha256") != promotion["manifestSha256"]
                    or payload.get("routingConfirmationId")
                    != promotion["confirmationId"]
                    or payload.get("routingEnvelopeSha256")
                    != promotion["confirmationEnvelopeSha256"]
                ):
                    raise IntakeError("promotion audit evidence mismatch")
                if promotion_id in promoted_seen:
                    raise IntakeError("duplicate promotion audit evidence")
                promoted_seen.add(promotion_id)
        if assigned_seen != set(confirmations):
            raise IntakeError("routing confirmation lacks immutable assignment audit")
        if promoted_seen != set(promotions):
            raise IntakeError("promotion lacks immutable audit evidence")
        return events

    def _audit(
        self,
        event_type: str,
        entity_type: str,
        entity_id: str,
        actor: str,
        payload: object,
        *,
        created_at: str | None = None,
    ) -> dict[str, object]:
        principal = _actor_principal(actor)
        if not isinstance(payload, dict):
            raise IntakeError("audit payload must be an object")
        occurred_at = _timestamp(created_at or utc_now(), "audit occurredAt")
        previous_row = self._db.execute(
            "SELECT envelope_sha256 FROM audit_events ORDER BY id DESC LIMIT 1"
        ).fetchone()
        previous = None
        if previous_row is not None:
            previous = _sha256_digest(
                previous_row["envelope_sha256"], "previousEventSha256"
            )
        seed = {
            "schemaVersion": AUDIT_EVENT_ENVELOPE_VERSION,
            "eventType": _bounded_text(event_type, "eventType", maximum=80),
            "entityType": _bounded_text(entity_type, "entityType", maximum=80),
            "entityId": _bounded_text(entity_id, "entityId", maximum=160),
            "actorPrincipal": principal,
            "occurredAt": occurred_at,
            "previousEventSha256": previous,
            "payload": payload,
        }
        event_id = _content_id("audit_", seed)
        envelope = {**seed, "eventId": event_id}
        envelope_bytes = _canonical_json(envelope)
        envelope_sha256 = _sha256_bytes(envelope_bytes)
        self._db.execute(
            """
            INSERT INTO audit_events (
                event_type, entity_type, entity_id, actor, payload_json, created_at,
                event_uid, previous_event_sha256, envelope_version,
                envelope_sha256, envelope_bytes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                seed["eventType"],
                seed["entityType"],
                seed["entityId"],
                principal,
                _canonical_json(payload).decode("utf-8").strip(),
                occurred_at,
                event_id,
                previous,
                AUDIT_EVENT_ENVELOPE_VERSION,
                envelope_sha256,
                envelope_bytes,
            ),
        )
        row = self._db.execute(
            "SELECT * FROM audit_events WHERE event_uid = ?", (event_id,)
        ).fetchone()
        assert row is not None
        return self._validated_audit_event(
            row, expected_previous_sha256=previous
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
            self._validate_integrity_state()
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
        actor: str,
    ) -> dict[str, object]:
        principal = _actor_principal(actor)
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
            self._validate_integrity_state()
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
            self._audit(
                "client_created",
                "client",
                client_id,
                principal,
                {"identities": normalized_identities},
                created_at=now,
            )
            self._validated_audit_records()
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
        actor: str,
    ) -> dict[str, object]:
        principal = _actor_principal(actor)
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
            self._validate_integrity_state()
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
            self._audit(
                "project_created",
                "project",
                project_id,
                principal,
                {"clientId": client},
                created_at=now,
            )
            self._validated_audit_records()
            row = self._db.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
            alias_rows = self._db.execute(
                "SELECT * FROM project_aliases WHERE project_id = ? ORDER BY kind, value",
                (project_id,),
            ).fetchall()
        assert row is not None
        return self._project_payload(row, alias_rows)

    def _case_payload(self, row: sqlite3.Row) -> dict[str, object]:
        confirmation = self._confirmation_for_case(row)
        promotion = self._promotion_for_case(row)
        if row["status"] == "promoted" and promotion is None:
            raise IntakeError("promoted case lacks immutable promotion evidence")
        if row["status"] != "promoted" and promotion is not None:
            raise IntakeError("unpromoted case has immutable promotion evidence")
        return {
            "id": row["id"],
            "messageId": row["message_id"],
            "status": row["status"],
            "clientId": confirmation["selectedClientId"] if confirmation else None,
            "projectId": confirmation["selectedProjectId"] if confirmation else None,
            "routeHash": confirmation["routeHash"] if confirmation else None,
            "routingConfirmationId": confirmation["id"] if confirmation else None,
            "routingSnapshotSha256": confirmation["envelopeSha256"] if confirmation else None,
            "routingEnvelopeSha256": confirmation["envelopeSha256"] if confirmation else None,
            "version": row["version"],
            "assignedBy": confirmation["actorPrincipal"] if confirmation else None,
            "promotedAt": promotion["promotedAt"] if promotion else None,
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

    def _catalog_version(self) -> list[list[str]]:
        return [
            [str(row["id"]), str(row["updated_at"])]
            for row in self._db.execute(
                "SELECT id, updated_at FROM clients "
                "UNION ALL SELECT id, updated_at FROM projects ORDER BY id"
            ).fetchall()
        ]

    def _build_confirmation_envelope(
        self,
        *,
        case_id: str,
        message_id: str,
        case_version_before: int,
        case_created_at: str,
        case_updated_at_before: str,
        route_hash: str,
        candidate_snapshot_sha256: str,
        routing_evidence: object,
        client_id: str,
        project_id: str,
        actor: str,
        confirmed_at: str,
    ) -> dict[str, object]:
        if not isinstance(routing_evidence, dict):
            raise IntakeError("invalid routing evidence snapshot")
        raw_candidates = routing_evidence.get("candidates")
        raw_catalog_version = routing_evidence.get("catalogVersion")
        if not isinstance(raw_candidates, list) or not isinstance(
            raw_catalog_version, list
        ):
            raise IntakeError("invalid routing evidence snapshot")
        evidence = _routing_evidence_payload(
            routing_evidence.get("sourceSha256"),
            raw_candidates,
            raw_catalog_version,
        )
        if evidence != routing_evidence:
            raise IntakeError("routing evidence is not canonical")
        route_digest = _sha256_digest(route_hash, "routeHash")
        candidate_digest = _sha256_digest(
            candidate_snapshot_sha256, "candidateSnapshotSha256"
        )
        expected_route_hash = _routing_hash(evidence)
        expected_candidate_hash = _candidate_snapshot_hash(evidence["candidates"])
        if not hmac.compare_digest(route_digest, expected_route_hash):
            raise IntakeError("routing evidence hash validation failed")
        if not hmac.compare_digest(candidate_digest, expected_candidate_hash):
            raise IntakeError("routing candidate snapshot hash validation failed")
        if (
            isinstance(case_version_before, bool)
            or not isinstance(case_version_before, int)
            or case_version_before < 1
        ):
            raise IntakeError("routing confirmation case version is invalid")
        principal = _actor_principal(actor)
        selected_client = _catalog_id(client_id, "cli")
        selected_project = _catalog_id(project_id, "prj")
        confirmation_time = _timestamp(confirmed_at, "confirmedAt")
        seed = {
            "schemaVersion": ROUTING_CONFIRMATION_ENVELOPE_VERSION,
            "intendedAction": ROUTING_CONFIRMATION_ACTION,
            "case": {
                "id": _catalog_id(case_id, "case"),
                "messageId": _bounded_text(message_id, "messageId", maximum=160),
                "versionBefore": case_version_before,
                "versionAfter": case_version_before + 1,
                "createdAt": _timestamp(case_created_at, "case.createdAt"),
                "updatedAtBefore": _timestamp(
                    case_updated_at_before, "case.updatedAtBefore"
                ),
                "updatedAtAfter": confirmation_time,
            },
            "routing": {
                "sourceSha256": evidence["sourceSha256"],
                "routeHash": route_digest,
                "candidateSnapshotSha256": candidate_digest,
                "catalogVersion": evidence["catalogVersion"],
                "candidates": evidence["candidates"],
            },
            "selection": {
                "clientId": selected_client,
                "projectId": selected_project,
            },
            "actorPrincipal": principal,
            "confirmedAt": confirmation_time,
        }
        return {**seed, "confirmationId": _content_id("routeconf_", seed)}

    def _validated_confirmation_payload(self, row: sqlite3.Row) -> dict[str, object]:
        envelope_bytes = self._envelope_bytes(
            row, "envelope_bytes", "routing confirmation"
        )
        try:
            envelope = json.loads(envelope_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise IntakeError("routing confirmation envelope is unreadable") from error
        if not isinstance(envelope, dict) or _canonical_json(envelope) != envelope_bytes:
            raise IntakeError("routing confirmation envelope is not canonical")
        version = envelope.get("schemaVersion")
        if isinstance(version, int) and version > ROUTING_CONFIRMATION_ENVELOPE_VERSION:
            raise IntakeError("future routing confirmation envelope is not supported")
        if version != ROUTING_CONFIRMATION_ENVELOPE_VERSION:
            raise IntakeError("legacy routing confirmation lacks complete canonical evidence")
        envelope_sha256 = _sha256_bytes(envelope_bytes)
        if not hmac.compare_digest(
            str(row["envelope_sha256"] or ""), envelope_sha256
        ):
            raise IntakeError("routing confirmation envelope integrity check failed")
        case = envelope.get("case")
        routing = envelope.get("routing")
        selection = envelope.get("selection")
        if not isinstance(case, dict) or not isinstance(routing, dict):
            raise IntakeError("routing confirmation envelope metadata is invalid")
        if not isinstance(selection, dict):
            raise IntakeError("routing confirmation selection is invalid")
        expected = self._build_confirmation_envelope(
            case_id=case.get("id"),
            message_id=case.get("messageId"),
            case_version_before=case.get("versionBefore"),
            case_created_at=case.get("createdAt"),
            case_updated_at_before=case.get("updatedAtBefore"),
            route_hash=routing.get("routeHash"),
            candidate_snapshot_sha256=routing.get("candidateSnapshotSha256"),
            routing_evidence={
                "sourceSha256": routing.get("sourceSha256"),
                "catalogVersion": routing.get("catalogVersion"),
                "candidates": routing.get("candidates"),
            },
            client_id=selection.get("clientId"),
            project_id=selection.get("projectId"),
            actor=envelope.get("actorPrincipal"),
            confirmed_at=envelope.get("confirmedAt"),
        )
        if expected != envelope:
            raise IntakeError("routing confirmation envelope metadata mismatch")
        expected_columns = {
            "id": envelope["confirmationId"],
            "case_id": case["id"],
            "case_version": case["versionAfter"],
            "route_hash": routing["routeHash"],
            "candidate_snapshot_sha256": routing["candidateSnapshotSha256"],
            "snapshot_sha256": envelope_sha256,
            "snapshot_json": envelope_bytes.decode("utf-8"),
            "selected_client_id": selection["clientId"],
            "selected_project_id": selection["projectId"],
            "actor": envelope["actorPrincipal"],
            "created_at": envelope["confirmedAt"],
            "envelope_version": ROUTING_CONFIRMATION_ENVELOPE_VERSION,
            "action": ROUTING_CONFIRMATION_ACTION,
            "envelope_sha256": envelope_sha256,
        }
        for column, expected_value in expected_columns.items():
            if row[column] != expected_value:
                raise IntakeError("routing confirmation metadata mismatch")
        return {
            "id": envelope["confirmationId"],
            "caseId": case["id"],
            "messageId": case["messageId"],
            "caseVersion": case["versionAfter"],
            "caseVersionBefore": case["versionBefore"],
            "catalogVersion": routing["catalogVersion"],
            "routeHash": routing["routeHash"],
            "candidateSnapshotSha256": routing["candidateSnapshotSha256"],
            "snapshotSha256": envelope_sha256,
            "envelopeSha256": envelope_sha256,
            "selectedClientId": selection["clientId"],
            "selectedProjectId": selection["projectId"],
            "actor": envelope["actorPrincipal"],
            "actorPrincipal": envelope["actorPrincipal"],
            "createdAt": envelope["confirmedAt"],
            "intendedAction": envelope["intendedAction"],
            "snapshot": envelope,
            "envelope": envelope,
        }

    def _insert_routing_confirmation(
        self,
        *,
        case_id: str,
        message_id: str,
        case_version_before: int,
        case_created_at: str,
        case_updated_at_before: str,
        route_hash: str,
        candidate_snapshot_sha256: str,
        routing_evidence: object,
        client_id: str,
        project_id: str,
        actor: str,
        created_at: str,
    ) -> dict[str, object]:
        envelope = self._build_confirmation_envelope(
            case_id=case_id,
            message_id=message_id,
            case_version_before=case_version_before,
            case_created_at=case_created_at,
            case_updated_at_before=case_updated_at_before,
            route_hash=route_hash,
            candidate_snapshot_sha256=candidate_snapshot_sha256,
            routing_evidence=routing_evidence,
            client_id=client_id,
            project_id=project_id,
            actor=actor,
            confirmed_at=created_at,
        )
        envelope_bytes = _canonical_json(envelope)
        envelope_sha256 = _sha256_bytes(envelope_bytes)
        confirmation_id = str(envelope["confirmationId"])
        self._db.execute(
            """
            INSERT INTO routing_confirmations (
                id, case_id, case_version, route_hash, candidate_snapshot_sha256,
                snapshot_sha256, snapshot_json, selected_client_id,
                selected_project_id, actor, created_at, envelope_version, action,
                envelope_sha256, envelope_bytes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                confirmation_id,
                case_id,
                case_version_before + 1,
                route_hash,
                candidate_snapshot_sha256,
                envelope_sha256,
                envelope_bytes.decode("utf-8"),
                client_id,
                project_id,
                actor,
                created_at,
                ROUTING_CONFIRMATION_ENVELOPE_VERSION,
                ROUTING_CONFIRMATION_ACTION,
                envelope_sha256,
                envelope_bytes,
            ),
        )
        row = self._db.execute(
            "SELECT * FROM routing_confirmations WHERE id = ?", (confirmation_id,)
        ).fetchone()
        assert row is not None
        return self._validated_confirmation_payload(row)

    def _confirmation_for_case(self, case: sqlite3.Row) -> dict[str, object] | None:
        confirmation_id = case["routing_confirmation_id"]
        if confirmation_id is None:
            if case["status"] in {"assigned", "promoted"}:
                raise IntakeError("case lacks immutable routing confirmation")
            return None
        if case["status"] not in {"assigned", "promoted"}:
            raise IntakeError("unassigned case has a routing confirmation pointer")
        row = self._db.execute(
            "SELECT * FROM routing_confirmations WHERE id = ? AND case_id = ?",
            (confirmation_id, case["id"]),
        ).fetchone()
        if row is None:
            raise IntakeError("routing confirmation is unavailable")
        confirmation = self._validated_confirmation_payload(row)
        if not hmac.compare_digest(
            str(case["routing_snapshot_sha256"] or ""),
            str(confirmation["envelopeSha256"]),
        ):
            raise IntakeError("case routing confirmation integrity check failed")
        expected_version = int(case["version"]) - (1 if case["status"] == "promoted" else 0)
        if (
            confirmation["caseId"] != case["id"]
            or confirmation["messageId"] != case["message_id"]
            or confirmation["caseVersion"] != expected_version
            or confirmation["selectedClientId"] != case["client_id"]
            or confirmation["selectedProjectId"] != case["project_id"]
            or confirmation["actorPrincipal"] != case["assigned_by"]
            or not hmac.compare_digest(
                str(confirmation["routeHash"]), str(case["route_hash"] or "")
            )
        ):
            raise IntakeError("case routing confirmation metadata mismatch")
        return confirmation

    def routing_audit(self, message_id: str) -> dict[str, object]:
        with self._lock, self._db:
            case = self._db.execute(
                "SELECT * FROM intake_cases WHERE message_id = ?", (message_id,)
            ).fetchone()
            if case is None:
                if self._db.execute(
                    "SELECT 1 FROM messages WHERE id = ?", (message_id,)
                ).fetchone() is None:
                    raise KeyError(message_id)
                case = self._ensure_case(message_id)
            rows = self._db.execute(
                """
                SELECT * FROM routing_confirmations
                 WHERE case_id = ?
                 ORDER BY case_version, created_at, id
                """,
                (case["id"],),
            ).fetchall()
            confirmations = [self._validated_confirmation_payload(row) for row in rows]
            current = self._confirmation_for_case(case)
            if current is not None and (
                not confirmations or confirmations[-1]["id"] != current["id"]
            ):
                raise IntakeError("current routing confirmation pointer is corrupt")
            audit_events = [
                event
                for event in self._validated_audit_records()
                if event["entityType"] == "case" and event["entityId"] == case["id"]
            ]
        return {
            "caseId": case["id"],
            "messageId": message_id,
            "currentConfirmationId": current["id"] if current is not None else None,
            "confirmations": confirmations,
            "auditEvents": audit_events,
        }

    def _routing_context_in_transaction(self, message_id: str) -> dict[str, object]:
        with self._lock:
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
            candidates = _canonical_routing_candidates(candidates)
            routing_evidence = _routing_evidence_payload(
                message["raw_sha256"], candidates, self._catalog_version()
            )
            route_hash = _routing_hash(routing_evidence)
            candidate_snapshot_sha256 = _candidate_snapshot_hash(candidates)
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
            promotion_row = self._db.execute(
                "SELECT * FROM promotions WHERE case_id = ?",
                (case["id"],),
            ).fetchone()
            index_job = self._db.execute(
                "SELECT id, status, attempts, last_error FROM evidence_index_queue WHERE case_id = ?",
                (case["id"],),
            ).fetchone()
            confirmed_routing = self._confirmation_for_case(refreshed)
            promotion = (
                self._validated_promotion_payload(promotion_row)
                if promotion_row is not None
                else None
            )
        top_score = int(candidates[0]["score"]) if candidates else 0
        recommended = candidates[0] if candidates and sum(
            1 for item in candidates if int(item["score"]) == top_score
        ) == 1 else None
        return {
            "case": self._case_payload(refreshed),
            "routeHash": route_hash,
            "candidateSnapshotSha256": candidate_snapshot_sha256,
            "candidates": candidates,
            "routingEvidence": routing_evidence,
            "recommended": recommended,
            "requiresHumanReview": True,
            "confirmedRouting": confirmed_routing,
            "promotion": promotion,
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

    def routing_context(self, message_id: str) -> dict[str, object]:
        with self._lock:
            try:
                self._db.execute("BEGIN IMMEDIATE")
                self._validate_integrity_state()
                context = self._routing_context_in_transaction(message_id)
                self._db.commit()
            except BaseException:
                self._db.rollback()
                raise
        return context

    def assign_case(
        self,
        message_id: str,
        *,
        client_id: object,
        project_id: object,
        expected_version: object,
        route_hash: object,
        candidate_snapshot_sha256: object,
        actor: str,
    ) -> dict[str, object]:
        principal = _actor_principal(actor)
        client = _catalog_id(client_id, "cli")
        project = _catalog_id(project_id, "prj")
        if not isinstance(expected_version, int) or expected_version < 1:
            raise IntakeError("expectedVersion must be a positive integer")
        supplied_hash = str(route_hash or "")
        supplied_candidate_hash = str(candidate_snapshot_sha256 or "")
        if not SHA256_RE.fullmatch(supplied_hash):
            raise IntakeError("routeHash must be a SHA-256 digest")
        if not SHA256_RE.fullmatch(supplied_candidate_hash):
            raise IntakeError("candidateSnapshotSha256 must be a SHA-256 digest")
        with self._lock:
            try:
                self._db.execute("BEGIN IMMEDIATE")
                self._validate_integrity_state()
                context = self._routing_context_in_transaction(message_id)
                if not hmac.compare_digest(supplied_hash, str(context["routeHash"])):
                    raise IntakeError("routing evidence changed; reload before assigning")
                if not hmac.compare_digest(
                    supplied_candidate_hash, str(context["candidateSnapshotSha256"])
                ):
                    raise IntakeError("routing candidates changed; reload before assigning")
                case = self._db.execute(
                    "SELECT * FROM intake_cases WHERE message_id = ?", (message_id,)
                ).fetchone()
                if case is None:
                    raise KeyError(message_id)
                if case["status"] == "promoted":
                    if case["client_id"] == client and case["project_id"] == project:
                        result = self._case_payload(case)
                        self._db.commit()
                        return result
                    raise IntakeError("a promoted case cannot be reassigned")
                owner = self._db.execute(
                    "SELECT client_id FROM projects WHERE id = ?", (project,)
                ).fetchone()
                if owner is None:
                    raise KeyError(project)
                if owner["client_id"] != client:
                    raise IntakeError("project does not belong to the selected client")
                if case["version"] != expected_version:
                    raise IntakeError("case changed; reload before assigning")
                now = utc_now()
                confirmation = self._insert_routing_confirmation(
                    case_id=str(case["id"]),
                    message_id=message_id,
                    case_version_before=expected_version,
                    case_created_at=str(case["created_at"]),
                    case_updated_at_before=str(case["updated_at"]),
                    route_hash=supplied_hash,
                    candidate_snapshot_sha256=supplied_candidate_hash,
                    routing_evidence=context["routingEvidence"],
                    client_id=client,
                    project_id=project,
                    actor=principal,
                    created_at=now,
                )
                cursor = self._db.execute(
                    """
                    UPDATE intake_cases
                       SET status = 'assigned', client_id = ?, project_id = ?, route_hash = ?,
                           routing_confirmation_id = ?, routing_snapshot_sha256 = ?,
                           version = version + 1, assigned_by = ?, updated_at = ?
                     WHERE id = ? AND version = ? AND status IN ('needs_routing_review', 'assigned')
                    """,
                    (
                        client,
                        project,
                        supplied_hash,
                        confirmation["id"],
                        confirmation["envelopeSha256"],
                        principal,
                        now,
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
                    principal,
                    {
                        "caseVersionBefore": expected_version,
                        "caseVersionAfter": expected_version + 1,
                        "clientId": client,
                        "projectId": project,
                        "routeHash": supplied_hash,
                        "candidateSnapshotSha256": supplied_candidate_hash,
                        "routingConfirmationId": confirmation["id"],
                        "routingEnvelopeSha256": confirmation["envelopeSha256"],
                        "routingEnvelope": confirmation["envelope"],
                    },
                    created_at=now,
                )
                self._validate_integrity_state()
                updated = self._db.execute(
                    "SELECT * FROM intake_cases WHERE id = ?", (case["id"],)
                ).fetchone()
                self._db.commit()
            except BaseException:
                self._db.rollback()
                raise
        assert updated is not None
        return self._case_payload(updated)

    def _build_promotion_plan(
        self,
        *,
        case: sqlite3.Row,
        confirmation: dict[str, object],
        client: sqlite3.Row,
        project: sqlite3.Row,
        message: sqlite3.Row,
        attachments: list[sqlite3.Row],
        actor: str,
    ) -> PromotionPlan:
        principal = _actor_principal(actor)
        client_segment = f"{client['slug']}--{client['id']}"
        project_segment = f"{project['slug']}--{project['id']}"
        client_root = Path("workspace") / "clients" / client_segment
        project_root = client_root / "projects" / project_segment
        mail_dir = project_root / "00-mail" / str(message["id"])
        canonical_path = str(mail_dir)

        raw = self._read_regular(message["raw_path"], message["raw_sha256"])
        attachment_manifest: list[dict[str, object]] = []
        attachment_content: list[tuple[str, bytes]] = []
        for attachment in attachments:
            content = self._read_regular(attachment["path"], attachment["sha256"])
            target = mail_dir / "attachments" / str(attachment["stored_name"])
            attachment_manifest.append(
                {
                    "id": attachment["id"],
                    "ordinal": attachment["ordinal"],
                    "name": attachment["original_name"],
                    "storedName": attachment["stored_name"],
                    "mimeType": attachment["mime_type"],
                    "disposition": attachment["disposition"],
                    "size": attachment["size"],
                    "sha256": attachment["sha256"],
                    "path": str(target),
                }
            )
            attachment_content.append((str(target), content))

        manifest = {
            "schemaVersion": PROMOTION_MANIFEST_VERSION,
            "caseId": case["id"],
            "caseVersion": case["version"],
            "messageId": message["id"],
            "clientId": client["id"],
            "projectId": project["id"],
            "routeHash": case["route_hash"],
            "routingConfirmationId": confirmation["id"],
            "routingEnvelopeSha256": confirmation["envelopeSha256"],
            "candidateSnapshotSha256": confirmation["candidateSnapshotSha256"],
            "sourceSha256": message["raw_sha256"],
            "rawSha256": message["raw_sha256"],
            "source": message["source"],
            "mailboxId": message["mailbox_id"],
            "uidValidity": message["uid_validity"],
            "uid": message["uid"],
            "providerMessageKey": message["provider_message_key"],
            "messageIdHeader": message["message_id_header"],
            "receivedAt": message["received_at"],
            "sentAt": message["sent_at"],
            "from": json.loads(message["from_json"]),
            "to": json.loads(message["to_json"]),
            "cc": json.loads(message["cc_json"]),
            "subject": message["subject"],
            "bodyText": message["body_text"],
            "createdAt": message["created_at"],
            "attachments": attachment_manifest,
        }
        manifest_bytes = _canonical_json(manifest)
        manifest_sha256 = _sha256_bytes(manifest_bytes)
        client_bytes = _canonical_json(
            {
                "id": client["id"],
                "version": client["version"],
                "displayName": client["display_name"],
                "legalName": client["legal_name"],
            }
        )
        project_bytes = _canonical_json(
            {
                "id": project["id"],
                "version": project["version"],
                "clientId": client["id"],
                "name": project["name"],
                "code": project["code"],
            }
        )
        planned_at = utc_now()
        promotion_evidence = self._build_promotion_evidence(
            promotion_id=None,
            case_id=case["id"],
            message_id=message["id"],
            case_version_before=case["version"],
            case_created_at=case["created_at"],
            case_updated_at_before=case["updated_at"],
            client_id=client["id"],
            project_id=project["id"],
            confirmation_id=confirmation["id"],
            confirmation_envelope_sha256=confirmation["envelopeSha256"],
            route_hash=confirmation["routeHash"],
            candidate_snapshot_sha256=confirmation["candidateSnapshotSha256"],
            confirmed_at=confirmation["createdAt"],
            actor=principal,
            promoted_at=planned_at,
            canonical_path=canonical_path,
            manifest_sha256=manifest_sha256,
            manifest=manifest,
        )
        promotion_evidence_bytes = _canonical_json(promotion_evidence)
        promotion_evidence_sha256 = _sha256_bytes(promotion_evidence_bytes)
        promotion_id = str(promotion_evidence["promotionId"])
        index_id = uuid.uuid5(
            uuid.NAMESPACE_URL,
            f"shinrai-index:{case['id']}:{message['raw_sha256']}",
        ).hex
        index_payload = {
            "tenant_id": "factory-default",
            "product": "factory",
            "client_id": client["id"],
            "project_id": project["id"],
            "case_id": case["id"],
            "message_id": message["id"],
            "source_sha256": message["raw_sha256"],
            "manifest_sha256": manifest_sha256,
            "routing_confirmation_id": confirmation["id"],
            "routing_envelope_sha256": confirmation["envelopeSha256"],
            "promotion_id": promotion_id,
            "promotion_evidence_sha256": promotion_evidence_sha256,
            "actor_principal": principal,
            "canonical_path": canonical_path,
            "evidence_status": "committed",
        }
        index_payload_bytes = _canonical_json(index_payload)
        index_payload_sha256 = _sha256_bytes(index_payload_bytes)

        file_content = [
            (
                "client_catalog",
                "catalog/client.json",
                str(client_root / "client.json"),
                client_bytes,
            ),
            (
                "project_catalog",
                "catalog/project.json",
                str(project_root / "project.json"),
                project_bytes,
            ),
            ("raw_message", "mail/original.eml", str(mail_dir / "original.eml"), raw),
        ]
        if len(attachment_manifest) != len(attachment_content):
            raise IntakeError("promotion attachment staging plan is inconsistent")
        for attachment, (_, content) in zip(
            attachment_manifest, attachment_content
        ):
            file_content.append(
                (
                    "attachment",
                    f"mail/attachments/{attachment['storedName']}",
                    str(attachment["path"]),
                    content,
                )
            )
        file_content.append(
            (
                "promotion_manifest",
                "mail/message.json",
                str(mail_dir / "message.json"),
                manifest_bytes,
            )
        )
        content_descriptor = [
            {
                "role": role,
                "stageRelativePath": stage_relative,
                "finalPath": final_path,
                "sha256": _sha256_bytes(content),
                "size": len(content),
                "mode": PROMOTION_FILE_MODE,
            }
            for role, stage_relative, final_path, content in file_content
        ]
        file_manifest_sha256 = _sha256_bytes(_canonical_json(content_descriptor))
        staging_root = f"{PROMOTION_STAGING_ROOT}/sha256-{file_manifest_sha256}"
        files = [
            {
                **entry,
                "stagingPath": str(Path(staging_root) / entry["stageRelativePath"]),
            }
            for entry in content_descriptor
        ]
        staged_content = {
            str(Path(staging_root) / stage_relative): content
            for _role, stage_relative, _final_path, content in file_content
        }
        nonce = uuid.uuid4().hex
        confirmation_envelope = confirmation.get("envelope")
        if not isinstance(confirmation_envelope, dict):
            raise IntakeError("routing confirmation envelope is unavailable")
        seed = {
            "schemaVersion": PROMOTION_INTENT_ENVELOPE_VERSION,
            "intendedAction": PROMOTION_INTENT_ACTION,
            "nonce": nonce,
            "createdAt": planned_at,
            "actorPrincipal": principal,
            "case": {
                "id": case["id"],
                "messageId": message["id"],
                "versionBefore": case["version"],
                "versionAfter": case["version"] + 1,
                "createdAt": case["created_at"],
                "updatedAtBefore": case["updated_at"],
            },
            "catalog": {
                "client": {
                    "id": client["id"],
                    "version": client["version"],
                    "updatedAt": client["updated_at"],
                    "snapshotSha256": _sha256_bytes(client_bytes),
                },
                "project": {
                    "id": project["id"],
                    "clientId": client["id"],
                    "version": project["version"],
                    "updatedAt": project["updated_at"],
                    "snapshotSha256": _sha256_bytes(project_bytes),
                },
            },
            "confirmation": {
                "id": confirmation["id"],
                "envelopeSha256": confirmation["envelopeSha256"],
                "snapshotSha256": confirmation["snapshotSha256"],
                "routeHash": confirmation["routeHash"],
                "candidateSnapshotSha256": confirmation[
                    "candidateSnapshotSha256"
                ],
                "confirmedAt": confirmation["createdAt"],
                "envelope": confirmation_envelope,
            },
            "publication": {
                "stagingRoot": staging_root,
                "stagingMailPath": str(Path(staging_root) / "mail"),
                "finalCanonicalPath": canonical_path,
                "fileManifestSha256": file_manifest_sha256,
                "files": files,
            },
            "source": {
                "sourceSha256": message["raw_sha256"],
                "rawSha256": message["raw_sha256"],
                "attachmentSha256s": [
                    attachment["sha256"] for attachment in attachment_manifest
                ],
            },
            "promotion": {
                "id": promotion_id,
                "evidenceSha256": promotion_evidence_sha256,
                "evidence": promotion_evidence,
            },
            "index": {
                "id": index_id,
                "payloadSha256": index_payload_sha256,
                "payload": index_payload,
            },
        }
        intent_id = _content_id("promotion_intent_", seed)
        return PromotionPlan(
            envelope={**seed, "intentId": intent_id},
            staged_content=staged_content,
        )

    def _validated_promotion_intent(self, row: sqlite3.Row) -> dict[str, object]:
        intent_bytes = self._envelope_bytes(row, "intent_bytes", "promotion intent")
        try:
            envelope = json.loads(intent_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise IntakeError("promotion intent is unreadable") from error
        if not isinstance(envelope, dict) or _canonical_json(envelope) != intent_bytes:
            raise IntakeError("promotion intent is not canonical")
        version = envelope.get("schemaVersion")
        if isinstance(version, int) and version > PROMOTION_INTENT_ENVELOPE_VERSION:
            raise IntakeError("future promotion intent is not supported")
        if version != PROMOTION_INTENT_ENVELOPE_VERSION:
            raise IntakeError("promotion intent version is unsupported")
        intent_sha256 = _sha256_bytes(intent_bytes)
        if not hmac.compare_digest(str(row["intent_sha256"]), intent_sha256):
            raise IntakeError("promotion intent integrity check failed")
        seed = dict(envelope)
        intent_id = str(seed.pop("intentId", ""))
        if not hmac.compare_digest(intent_id, _content_id("promotion_intent_", seed)):
            raise IntakeError("promotion intent id validation failed")
        if envelope.get("intendedAction") != PROMOTION_INTENT_ACTION:
            raise IntakeError("promotion intent action is invalid")
        principal = _actor_principal(envelope.get("actorPrincipal"))
        nonce = str(envelope.get("nonce") or "")
        if not re.fullmatch(r"[0-9a-f]{32}", nonce):
            raise IntakeError("promotion intent nonce is invalid")
        created_at = _timestamp(envelope.get("createdAt"), "intent createdAt")
        case = envelope.get("case")
        catalog = envelope.get("catalog")
        confirmation = envelope.get("confirmation")
        publication = envelope.get("publication")
        source = envelope.get("source")
        promotion = envelope.get("promotion")
        index = envelope.get("index")
        if not all(
            isinstance(value, dict)
            for value in (
                case,
                catalog,
                confirmation,
                publication,
                source,
                promotion,
                index,
            )
        ):
            raise IntakeError("promotion intent metadata is invalid")
        assert isinstance(case, dict)
        assert isinstance(catalog, dict)
        assert isinstance(confirmation, dict)
        assert isinstance(publication, dict)
        assert isinstance(source, dict)
        assert isinstance(promotion, dict)
        assert isinstance(index, dict)
        client = catalog.get("client")
        project = catalog.get("project")
        if not isinstance(client, dict) or not isinstance(project, dict):
            raise IntakeError("promotion intent catalog snapshot is invalid")
        case_id = _catalog_id(case.get("id"), "case")
        message_id = _bounded_text(case.get("messageId"), "messageId", maximum=160)
        client_id = _catalog_id(client.get("id"), "cli")
        project_id = _catalog_id(project.get("id"), "prj")
        if project.get("clientId") != client_id:
            raise IntakeError("promotion intent catalog binding is invalid")
        for version_value in (
            case.get("versionBefore"),
            case.get("versionAfter"),
            client.get("version"),
            project.get("version"),
        ):
            if (
                isinstance(version_value, bool)
                or not isinstance(version_value, int)
                or version_value < 1
            ):
                raise IntakeError("promotion intent version binding is invalid")
        if case["versionAfter"] != case["versionBefore"] + 1:
            raise IntakeError("promotion intent case transition is invalid")
        confirmation_envelope = confirmation.get("envelope")
        if not isinstance(confirmation_envelope, dict):
            raise IntakeError("promotion intent confirmation envelope is invalid")
        if not hmac.compare_digest(
            _sha256_bytes(_canonical_json(confirmation_envelope)),
            _sha256_digest(
                confirmation.get("envelopeSha256"),
                "confirmation envelope sha256",
            ),
        ):
            raise IntakeError("promotion intent confirmation envelope hash mismatch")
        staging_root = str(publication.get("stagingRoot") or "")
        final_path = str(publication.get("finalCanonicalPath") or "")
        self._promotion_relative_path(staging_root, "promotion staging root")
        self._promotion_relative_path(final_path, "promotion final path")
        file_manifest_sha256 = _sha256_digest(
            publication.get("fileManifestSha256"), "file manifest sha256"
        )
        if staging_root != f"{PROMOTION_STAGING_ROOT}/sha256-{file_manifest_sha256}":
            raise IntakeError("promotion staging path is not content-addressed")
        files = publication.get("files")
        if not isinstance(files, list) or len(files) < 4:
            raise IntakeError("promotion file manifest is invalid")
        content_descriptor: list[dict[str, object]] = []
        staging_paths: set[str] = set()
        final_paths: set[str] = set()
        for item in files:
            if not isinstance(item, dict):
                raise IntakeError("promotion file manifest entry is invalid")
            stage_relative = str(item.get("stageRelativePath") or "")
            staging_path = str(item.get("stagingPath") or "")
            final_file_path = str(item.get("finalPath") or "")
            self._promotion_relative_path(stage_relative, "staging relative path")
            self._promotion_relative_path(staging_path, "staging file path")
            self._promotion_relative_path(final_file_path, "final file path")
            if staging_path != str(Path(staging_root) / stage_relative):
                raise IntakeError("promotion staging file binding is invalid")
            if staging_path in staging_paths or final_file_path in final_paths:
                raise IntakeError("promotion file manifest contains duplicate paths")
            staging_paths.add(staging_path)
            final_paths.add(final_file_path)
            size = item.get("size")
            if isinstance(size, bool) or not isinstance(size, int) or size < 0:
                raise IntakeError("promotion file size is invalid")
            if item.get("mode") != PROMOTION_FILE_MODE:
                raise IntakeError("promotion file mode is invalid")
            content_descriptor.append(
                {
                    "role": _bounded_text(item.get("role"), "file role", maximum=80),
                    "stageRelativePath": stage_relative,
                    "finalPath": final_file_path,
                    "sha256": _sha256_digest(item.get("sha256"), "file sha256"),
                    "size": size,
                    "mode": PROMOTION_FILE_MODE,
                }
            )
        if not hmac.compare_digest(
            _sha256_bytes(_canonical_json(content_descriptor)), file_manifest_sha256
        ):
            raise IntakeError("promotion file manifest hash mismatch")
        if publication.get("stagingMailPath") != str(Path(staging_root) / "mail"):
            raise IntakeError("promotion staging mail path is invalid")
        final_root = Path(final_path)
        project_root = final_root.parent.parent
        client_root = project_root.parent.parent
        if (
            final_root.name != message_id
            or final_root.parent.name != "00-mail"
            or project_root.parent.name != "projects"
            or client_root.parent != Path("workspace/clients")
            or not project_root.name.endswith(f"--{project_id}")
            or not client_root.name.endswith(f"--{client_id}")
        ):
            raise IntakeError("promotion final canonical path binding is invalid")
        role_entries: dict[
            str, list[tuple[dict[str, object], dict[str, object]]]
        ] = {}
        for original, descriptor in zip(files, content_descriptor):
            role_entries.setdefault(str(descriptor["role"]), []).append(
                (original, descriptor)
            )
        required_roles = {
            "client_catalog",
            "project_catalog",
            "raw_message",
            "promotion_manifest",
        }
        if set(role_entries) - (required_roles | {"attachment"}) or any(
            len(role_entries.get(role, [])) != 1 for role in required_roles
        ):
            raise IntakeError("promotion file role manifest is invalid")
        expected_role_paths = {
            "client_catalog": ("catalog/client.json", client_root / "client.json"),
            "project_catalog": (
                "catalog/project.json",
                project_root / "project.json",
            ),
            "raw_message": ("mail/original.eml", final_root / "original.eml"),
            "promotion_manifest": (
                "mail/message.json",
                final_root / "message.json",
            ),
        }
        for role, (expected_stage, expected_final) in expected_role_paths.items():
            original, _descriptor = role_entries[role][0]
            if (
                original.get("stageRelativePath") != expected_stage
                or original.get("stagingPath")
                != str(Path(staging_root) / expected_stage)
                or original.get("finalPath") != str(expected_final)
            ):
                raise IntakeError("promotion file role path binding is invalid")
        for original, _descriptor in role_entries.get("attachment", []):
            stage_relative = Path(str(original["stageRelativePath"]))
            final_file = Path(str(original["finalPath"]))
            if (
                stage_relative.parent != Path("mail/attachments")
                or final_file.parent != final_root / "attachments"
                or stage_relative.name != final_file.name
            ):
                raise IntakeError("promotion attachment path binding is invalid")
        _timestamp(case.get("createdAt"), "intent case createdAt")
        _timestamp(case.get("updatedAtBefore"), "intent case updatedAtBefore")
        _timestamp(client.get("updatedAt"), "intent client updatedAt")
        _timestamp(project.get("updatedAt"), "intent project updatedAt")
        _timestamp(confirmation.get("confirmedAt"), "intent confirmedAt")
        client_snapshot_sha256 = _sha256_digest(
            client.get("snapshotSha256"), "intent client snapshot sha256"
        )
        project_snapshot_sha256 = _sha256_digest(
            project.get("snapshotSha256"), "intent project snapshot sha256"
        )
        source_sha256 = _sha256_digest(
            source.get("sourceSha256"), "intent source sha256"
        )
        raw_sha256 = _sha256_digest(source.get("rawSha256"), "intent raw sha256")
        attachment_sha256s = source.get("attachmentSha256s")
        if not isinstance(attachment_sha256s, list):
            raise IntakeError("promotion attachment hash manifest is invalid")
        attachment_sha256s = [
            _sha256_digest(value, "intent attachment sha256")
            for value in attachment_sha256s
        ]
        if not re.fullmatch(r"[0-9a-f]{32}", str(index.get("id") or "")):
            raise IntakeError("promotion index id is invalid")
        promotion_evidence = promotion.get("evidence")
        if not isinstance(promotion_evidence, dict):
            raise IntakeError("promotion intent evidence is invalid")
        if not hmac.compare_digest(
            _sha256_bytes(_canonical_json(promotion_evidence)),
            _sha256_digest(
                promotion.get("evidenceSha256"), "promotion evidence sha256"
            ),
        ):
            raise IntakeError("promotion intent evidence hash mismatch")
        index_payload = index.get("payload")
        if not isinstance(index_payload, dict):
            raise IntakeError("promotion index payload is invalid")
        if not hmac.compare_digest(
            _sha256_bytes(_canonical_json(index_payload)),
            _sha256_digest(index.get("payloadSha256"), "index payload sha256"),
        ):
            raise IntakeError("promotion index payload hash mismatch")
        canonical_evidence = promotion_evidence.get("evidence")
        if not isinstance(canonical_evidence, dict):
            raise IntakeError("promotion intent canonical evidence is invalid")
        role_sha256s = {
            role: str(entries[0][1]["sha256"])
            for role, entries in role_entries.items()
            if role != "attachment"
        }
        if (
            role_sha256s["client_catalog"] != client_snapshot_sha256
            or role_sha256s["project_catalog"] != project_snapshot_sha256
            or role_sha256s["raw_message"] != raw_sha256
            or source_sha256 != raw_sha256
            or role_sha256s["promotion_manifest"]
            != canonical_evidence.get("manifestSha256")
            or [str(entry[1]["sha256"]) for entry in role_entries.get("attachment", [])]
            != attachment_sha256s
        ):
            raise IntakeError("promotion file hash binding is invalid")
        expected_columns = {
            "id": intent_id,
            "case_id": case_id,
            "message_id": message_id,
            "client_id": client_id,
            "project_id": project_id,
            "staging_path": staging_root,
            "final_path": final_path,
            "actor": principal,
            "nonce": nonce,
            "created_at": created_at,
            "intent_version": PROMOTION_INTENT_ENVELOPE_VERSION,
            "action": PROMOTION_INTENT_ACTION,
            "intent_sha256": intent_sha256,
        }
        for column, expected in expected_columns.items():
            if row[column] != expected:
                raise IntakeError("promotion intent metadata mismatch")
        return envelope

    def _validated_promotion_journal(
        self, intent: dict[str, object]
    ) -> list[dict[str, object]]:
        intent_id = str(intent["intentId"])
        rows = self._db.execute(
            "SELECT * FROM promotion_journal WHERE intent_id = ? ORDER BY sequence",
            (intent_id,),
        ).fetchall()
        if not rows:
            raise IntakeError("promotion intent has no state journal")
        previous_sha256: str | None = None
        previous_state: str | None = None
        previous_occurred_at: datetime | None = None
        events: list[dict[str, object]] = []
        for expected_sequence, row in enumerate(rows, 1):
            event_bytes = self._envelope_bytes(
                row, "event_bytes", "promotion journal event"
            )
            try:
                envelope = json.loads(event_bytes.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as error:
                raise IntakeError("promotion journal event is unreadable") from error
            if not isinstance(envelope, dict) or _canonical_json(envelope) != event_bytes:
                raise IntakeError("promotion journal event is not canonical")
            version = envelope.get("schemaVersion")
            if isinstance(version, int) and version > PROMOTION_JOURNAL_EVENT_VERSION:
                raise IntakeError("future promotion journal event is not supported")
            if version != PROMOTION_JOURNAL_EVENT_VERSION:
                raise IntakeError("promotion journal event version is unsupported")
            event_sha256 = _sha256_bytes(event_bytes)
            if not hmac.compare_digest(str(row["event_sha256"]), event_sha256):
                raise IntakeError("promotion journal event integrity check failed")
            seed = dict(envelope)
            event_id = str(seed.pop("eventId", ""))
            if not hmac.compare_digest(
                event_id, _content_id("promotion_journal_", seed)
            ):
                raise IntakeError("promotion journal event id validation failed")
            sequence = envelope.get("sequence")
            state = envelope.get("state")
            from_state = envelope.get("fromState")
            if sequence != expected_sequence or state not in PROMOTION_STATES:
                raise IntakeError("promotion journal sequence or state is invalid")
            if from_state != previous_state or (from_state, state) not in PROMOTION_TRANSITIONS:
                raise IntakeError("promotion journal contains an impossible transition")
            if envelope.get("intentId") != intent_id:
                raise IntakeError("promotion journal intent binding mismatch")
            if envelope.get("previousEventSha256") != previous_sha256:
                raise IntakeError("promotion journal hash chain is invalid")
            details = envelope.get("details")
            if not isinstance(details, dict):
                raise IntakeError("promotion journal details are invalid")
            occurred_at = _timestamp(
                envelope.get("occurredAt"), "promotion journal occurredAt"
            )
            parsed_occurred_at = datetime.fromisoformat(
                occurred_at[:-1] + "+00:00"
            )
            if (
                previous_occurred_at is not None
                and parsed_occurred_at < previous_occurred_at
            ):
                raise IntakeError("promotion journal timestamps are not monotonic")
            expected_columns = {
                "id": event_id,
                "intent_id": intent_id,
                "sequence": sequence,
                "from_state": from_state,
                "state": state,
                "occurred_at": occurred_at,
                "event_version": PROMOTION_JOURNAL_EVENT_VERSION,
                "previous_event_sha256": previous_sha256,
                "event_sha256": event_sha256,
            }
            for column, expected in expected_columns.items():
                if row[column] != expected:
                    raise IntakeError("promotion journal metadata mismatch")
            events.append(envelope)
            previous_sha256 = event_sha256
            previous_state = str(state)
            previous_occurred_at = parsed_occurred_at
        return events

    def _append_promotion_journal(
        self,
        intent: dict[str, object],
        state: str,
        *,
        details: dict[str, object],
        occurred_at: str | None = None,
    ) -> dict[str, object]:
        intent_id = str(intent["intentId"])
        rows = self._db.execute(
            "SELECT * FROM promotion_journal WHERE intent_id = ? ORDER BY sequence",
            (intent_id,),
        ).fetchall()
        if rows:
            events = self._validated_promotion_journal(intent)
            previous = events[-1]
            previous_state = str(previous["state"])
            previous_sha256 = _sha256_bytes(_canonical_json(previous))
            sequence = int(previous["sequence"]) + 1
        else:
            previous_state = None
            previous_sha256 = None
            sequence = 1
        if (previous_state, state) not in PROMOTION_TRANSITIONS:
            raise IntakeError("promotion journal transition is invalid")
        event_time = _timestamp(
            occurred_at or utc_now(), "promotion journal occurredAt"
        )
        seed = {
            "schemaVersion": PROMOTION_JOURNAL_EVENT_VERSION,
            "intentId": intent_id,
            "sequence": sequence,
            "fromState": previous_state,
            "state": state,
            "occurredAt": event_time,
            "previousEventSha256": previous_sha256,
            "details": details,
        }
        event_id = _content_id("promotion_journal_", seed)
        envelope = {**seed, "eventId": event_id}
        event_bytes = _canonical_json(envelope)
        event_sha256 = _sha256_bytes(event_bytes)
        self._db.execute(
            """
            INSERT INTO promotion_journal (
                id, intent_id, sequence, from_state, state, occurred_at,
                event_version, previous_event_sha256, event_sha256, event_bytes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event_id,
                intent_id,
                sequence,
                previous_state,
                state,
                event_time,
                PROMOTION_JOURNAL_EVENT_VERSION,
                previous_sha256,
                event_sha256,
                event_bytes,
            ),
        )
        return envelope

    def _insert_promotion_intent(self, plan: PromotionPlan) -> dict[str, object]:
        envelope = plan.envelope
        case = envelope["case"]
        catalog = envelope["catalog"]
        publication = envelope["publication"]
        assert isinstance(case, dict)
        assert isinstance(catalog, dict)
        assert isinstance(publication, dict)
        client = catalog["client"]
        project = catalog["project"]
        assert isinstance(client, dict)
        assert isinstance(project, dict)
        intent_bytes = _canonical_json(envelope)
        intent_sha256 = _sha256_bytes(intent_bytes)
        self._db.execute(
            """
            INSERT INTO promotion_intents (
                id, case_id, message_id, client_id, project_id, staging_path,
                final_path, actor, nonce, created_at, intent_version, action,
                intent_sha256, intent_bytes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                envelope["intentId"],
                case["id"],
                case["messageId"],
                client["id"],
                project["id"],
                publication["stagingRoot"],
                publication["finalCanonicalPath"],
                envelope["actorPrincipal"],
                envelope["nonce"],
                envelope["createdAt"],
                PROMOTION_INTENT_ENVELOPE_VERSION,
                PROMOTION_INTENT_ACTION,
                intent_sha256,
                intent_bytes,
            ),
        )
        row = self._db.execute(
            "SELECT * FROM promotion_intents WHERE id = ?",
            (envelope["intentId"],),
        ).fetchone()
        assert row is not None
        intent = self._validated_promotion_intent(row)
        self._append_promotion_journal(
            intent,
            "prepared",
            occurred_at=str(envelope["createdAt"]),
            details={
                "intentSha256": intent_sha256,
                "stagingRoot": publication["stagingRoot"],
                "finalCanonicalPath": publication["finalCanonicalPath"],
                "fileManifestSha256": publication["fileManifestSha256"],
            },
        )
        return intent

    @staticmethod
    def _promotion_files(intent: dict[str, object]) -> list[dict[str, object]]:
        publication = intent.get("publication")
        if not isinstance(publication, dict) or not isinstance(
            publication.get("files"), list
        ):
            raise IntakeError("promotion intent file manifest is unavailable")
        files = publication["files"]
        if not all(isinstance(item, dict) for item in files):
            raise IntakeError("promotion intent file manifest is invalid")
        return files

    def _relative_entry_kind(self, relative: object) -> str:
        try:
            parent_fd, name = self._open_relative_parent(relative, create=False)
        except FileNotFoundError:
            return "missing"
        try:
            try:
                current = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
            except FileNotFoundError:
                return "missing"
            except OSError as error:
                raise IntakeError("promotion path could not be inspected safely") from error
            if current.st_dev != self._root_device or current.st_uid != os.geteuid():
                raise IntakeError("promotion path is on the wrong filesystem or owner")
            if stat.S_ISREG(current.st_mode):
                return "file"
            if stat.S_ISDIR(current.st_mode):
                return "directory"
            raise IntakeError("promotion path is a symlink or special file")
        finally:
            os.close(parent_fd)

    def _list_directory_entries(self, relative: object) -> list[tuple[str, str]]:
        try:
            directory_fd = self._open_relative_directory(relative, create=False)
        except FileNotFoundError:
            return []
        entries: list[tuple[str, str]] = []
        try:
            try:
                with os.scandir(directory_fd) as iterator:
                    ordered = sorted(iterator, key=lambda item: item.name)
            except OSError as error:
                raise IntakeError("promotion directory listing failed") from error
            for entry in ordered:
                try:
                    current = entry.stat(follow_symlinks=False)
                except OSError as error:
                    raise IntakeError("promotion directory entry is unavailable") from error
                if (
                    current.st_dev != self._root_device
                    or current.st_uid != os.geteuid()
                ):
                    raise IntakeError(
                        "promotion directory entry crossed a filesystem boundary"
                    )
                if stat.S_ISDIR(current.st_mode):
                    kind = "directory"
                elif stat.S_ISREG(current.st_mode):
                    kind = "file"
                else:
                    raise IntakeError(
                        "promotion directory contains a symlink or special file"
                    )
                entries.append((entry.name, kind))
            return entries
        finally:
            os.close(directory_fd)

    def _inventory_directory(self, relative: object) -> tuple[set[str], set[str]]:
        root_fd = self._open_relative_directory(relative, create=False)
        files: set[str] = set()
        directories: set[str] = set()
        directory_flags = (
            os.O_RDONLY
            | getattr(os, "O_DIRECTORY", 0)
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_CLOEXEC", 0)
        )

        def scan(fd: int, prefix: Path) -> None:
            try:
                with os.scandir(fd) as entries:
                    ordered = sorted(entries, key=lambda item: item.name)
            except OSError as error:
                raise IntakeError("promotion directory inventory failed") from error
            for entry in ordered:
                try:
                    current = entry.stat(follow_symlinks=False)
                except OSError as error:
                    raise IntakeError("promotion inventory entry is unavailable") from error
                child = prefix / entry.name
                child_text = str(child)
                if (
                    current.st_dev != self._root_device
                    or current.st_uid != os.geteuid()
                ):
                    raise IntakeError("promotion inventory crossed a filesystem boundary")
                if stat.S_ISREG(current.st_mode):
                    if (
                        current.st_nlink != 1
                        or stat.S_IMODE(current.st_mode) != PROMOTION_FILE_MODE
                    ):
                        raise IntakeError("promotion inventory contains an unsafe file")
                    files.add(child_text)
                    continue
                if not stat.S_ISDIR(current.st_mode):
                    raise IntakeError("promotion inventory contains a symlink or special file")
                if (
                    stat.S_IMODE(current.st_mode) & 0o022
                    or stat.S_IMODE(current.st_mode) & 0o500 != 0o500
                ):
                    raise IntakeError("promotion inventory contains an unsafe directory")
                directories.add(child_text)
                try:
                    child_fd = os.open(entry.name, directory_flags, dir_fd=fd)
                except OSError as error:
                    raise IntakeError("promotion inventory directory is unsafe") from error
                os.set_inheritable(child_fd, False)
                try:
                    self._validate_directory_descriptor(
                        child_fd, label="promotion inventory"
                    )
                    scan(child_fd, child)
                finally:
                    os.close(child_fd)

        try:
            scan(root_fd, Path())
            return files, directories
        finally:
            os.close(root_fd)

    def _validate_stage_inventory(
        self, intent: dict[str, object], *, require_complete: bool
    ) -> None:
        publication = intent["publication"]
        assert isinstance(publication, dict)
        staging_root = str(publication["stagingRoot"])
        if self._relative_entry_kind(staging_root) == "missing":
            if require_complete:
                raise IntakeError("promotion staging directory is missing")
            return
        actual_files, actual_directories = self._inventory_directory(staging_root)
        expected_files = {
            str(item["stageRelativePath"])
            for item in self._promotion_files(intent)
        }
        expected_directories: set[str] = set()
        for path_text in expected_files:
            path = Path(path_text).parent
            while path != Path("."):
                expected_directories.add(str(path))
                path = path.parent
        if not actual_files.issubset(expected_files):
            raise IntakeError("promotion staging contains unjournaled files")
        if not actual_directories.issubset(expected_directories):
            raise IntakeError("promotion staging contains unjournaled directories")
        if require_complete and (
            actual_files != expected_files or actual_directories != expected_directories
        ):
            raise IntakeError("promotion staging is incomplete")

    def _validate_final_mail_inventory(self, intent: dict[str, object]) -> None:
        publication = intent["publication"]
        assert isinstance(publication, dict)
        final_root = Path(str(publication["finalCanonicalPath"]))
        actual_files, actual_directories = self._inventory_directory(str(final_root))
        expected_files: set[str] = set()
        for item in self._promotion_files(intent):
            final_path = Path(str(item["finalPath"]))
            try:
                relative = final_path.relative_to(final_root)
            except ValueError:
                continue
            expected_files.add(str(relative))
        expected_directories: set[str] = set()
        for path_text in expected_files:
            path = Path(path_text).parent
            while path != Path("."):
                expected_directories.add(str(path))
                path = path.parent
        if actual_files != expected_files or actual_directories != expected_directories:
            raise IntakeError("published promotion directory contains unjournaled entries")

    @staticmethod
    def _stat_fingerprint(current: os.stat_result) -> tuple[int, ...]:
        return (
            int(current.st_dev),
            int(current.st_ino),
            int(current.st_uid),
            int(current.st_nlink),
            stat.S_IMODE(current.st_mode),
            int(current.st_size),
            int(current.st_mtime_ns),
            int(current.st_ctime_ns),
        )

    def _seal_published_mail_tree(self, intent: dict[str, object]) -> None:
        self._assert_publication_lease_held()
        publication = intent["publication"]
        assert isinstance(publication, dict)
        intent_id = str(intent["intentId"])
        final_root = str(publication["finalCanonicalPath"])
        root_fd = self._open_relative_directory(final_root, create=False)
        directory_flags = (
            os.O_RDONLY
            | getattr(os, "O_DIRECTORY", 0)
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_CLOEXEC", 0)
        )

        def seal(directory_fd: int) -> None:
            try:
                with os.scandir(directory_fd) as entries:
                    ordered = sorted(entries, key=lambda entry: entry.name)
            except OSError as error:
                raise IntakeError("published mail tree could not be sealed") from error
            for entry in ordered:
                try:
                    linked = entry.stat(follow_symlinks=False)
                except OSError as error:
                    raise IntakeError(
                        "published mail tree changed while sealing"
                    ) from error
                if stat.S_ISREG(linked.st_mode):
                    if (
                        linked.st_dev != self._root_device
                        or linked.st_uid != os.geteuid()
                        or linked.st_nlink != 1
                        or stat.S_IMODE(linked.st_mode) != PROMOTION_FILE_MODE
                    ):
                        raise IntakeError(
                            "published mail tree contains an unsafe file"
                        )
                    continue
                if not stat.S_ISDIR(linked.st_mode):
                    raise IntakeError(
                        "published mail tree contains a symlink or special file"
                    )
                try:
                    child_fd = os.open(
                        entry.name, directory_flags, dir_fd=directory_fd
                    )
                except OSError as error:
                    raise IntakeError(
                        "published mail directory changed while sealing"
                    ) from error
                os.set_inheritable(child_fd, False)
                try:
                    current_child = self._validate_directory_descriptor(
                        child_fd, label="published mail"
                    )
                    if (current_child.st_dev, current_child.st_ino) != (
                        linked.st_dev,
                        linked.st_ino,
                    ):
                        raise IntakeError(
                            "published mail directory changed while sealing"
                        )
                    seal(child_fd)
                finally:
                    os.close(child_fd)
            current = os.fstat(directory_fd)
            if stat.S_IMODE(current.st_mode) != PROMOTION_SEALED_DIRECTORY_MODE:
                os.fchmod(directory_fd, PROMOTION_SEALED_DIRECTORY_MODE)
            self._promotion_fsync(
                directory_fd, "published_mail_seal_fsync", intent_id
            )

        try:
            seal(root_fd)
        finally:
            os.close(root_fd)

    def _guarded_directory_from_descriptor(
        self,
        *,
        path: str,
        parent_path: str | None,
        name: str | None,
        descriptor: int,
        linked: os.stat_result,
    ) -> _GuardedDirectory:
        current = self._validate_directory_descriptor(
            descriptor, label=path or "mail data"
        )
        if self._stat_fingerprint(current) != self._stat_fingerprint(linked):
            raise IntakeError("promotion directory namespace changed")
        return _GuardedDirectory(
            path=path,
            parent_path=parent_path,
            name=name,
            descriptor=descriptor,
            device=int(current.st_dev),
            inode=int(current.st_ino),
            owner=int(current.st_uid),
            links=int(current.st_nlink),
            mode=stat.S_IMODE(current.st_mode),
            size=int(current.st_size),
            modified_ns=int(current.st_mtime_ns),
            changed_ns=int(current.st_ctime_ns),
        )

    @staticmethod
    def _guarded_directory_fingerprint(
        guarded: _GuardedDirectory,
    ) -> tuple[int, ...]:
        return (
            guarded.device,
            guarded.inode,
            guarded.owner,
            guarded.links,
            guarded.mode,
            guarded.size,
            guarded.modified_ns,
            guarded.changed_ns,
        )

    @staticmethod
    def _guarded_file_fingerprint(guarded: _GuardedFile) -> tuple[int, ...]:
        return (
            guarded.device,
            guarded.inode,
            guarded.owner,
            guarded.links,
            guarded.mode,
            guarded.size,
            guarded.modified_ns,
            guarded.changed_ns,
        )

    def _hash_guarded_file(self, descriptor: int) -> str:
        try:
            os.lseek(descriptor, 0, os.SEEK_SET)
            digest = hashlib.sha256()
            while True:
                chunk = os.read(descriptor, 1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
            return digest.hexdigest()
        except OSError as error:
            raise IntakeError("promotion final file changed during validation") from error

    def _capture_promotion_commit_guard(
        self, intent: dict[str, object]
    ) -> _PromotionCommitGuard:
        no_follow = getattr(os, "O_NOFOLLOW", None)
        close_on_exec = getattr(os, "O_CLOEXEC", None)
        if no_follow is None or close_on_exec is None:
            raise IntakeError("secure promotion commit validation is unavailable")
        directory_flags = (
            os.O_RDONLY
            | getattr(os, "O_DIRECTORY", 0)
            | no_follow
            | close_on_exec
        )
        file_flags = os.O_RDONLY | no_follow | close_on_exec
        final_files = self._promotion_files(intent)
        directory_paths: set[Path] = set()
        parsed_paths: list[tuple[dict[str, object], Path]] = []
        for item in final_files:
            final_path = self._promotion_relative_path(
                item["finalPath"], "promotion final file path"
            )
            parsed_paths.append((item, final_path))
            parent = final_path.parent
            while parent != Path("."):
                directory_paths.add(parent)
                parent = parent.parent

        directories: dict[str, _GuardedDirectory] = {}
        files: list[_GuardedFile] = []
        root_fd: int | None = None
        try:
            root_fd = os.dup(self._root_fd)
            os.set_inheritable(root_fd, False)
            linked_root = os.stat(self.root, follow_symlinks=False)
            directories[""] = self._guarded_directory_from_descriptor(
                path="",
                parent_path=None,
                name=None,
                descriptor=root_fd,
                linked=linked_root,
            )
            root_fd = None
            for path in sorted(directory_paths, key=lambda value: len(value.parts)):
                path_key = str(path)
                parent_key = "" if path.parent == Path(".") else str(path.parent)
                parent = directories.get(parent_key)
                if parent is None:
                    raise IntakeError("promotion directory guard is incomplete")
                descriptor: int | None = None
                try:
                    descriptor = os.open(
                        path.name, directory_flags, dir_fd=parent.descriptor
                    )
                    os.set_inheritable(descriptor, False)
                    linked = os.stat(
                        path.name,
                        dir_fd=parent.descriptor,
                        follow_symlinks=False,
                    )
                    directories[path_key] = self._guarded_directory_from_descriptor(
                        path=path_key,
                        parent_path=parent_key,
                        name=path.name,
                        descriptor=descriptor,
                        linked=linked,
                    )
                    descriptor = None
                except BaseException:
                    if descriptor is not None:
                        os.close(descriptor)
                    raise

            seen_paths: set[str] = set()
            for item, final_path in parsed_paths:
                path_key = str(final_path)
                if path_key in seen_paths:
                    raise IntakeError("promotion final file path is duplicated")
                seen_paths.add(path_key)
                parent_key = (
                    "" if final_path.parent == Path(".") else str(final_path.parent)
                )
                parent = directories.get(parent_key)
                if parent is None:
                    raise IntakeError("promotion file guard parent is unavailable")
                descriptor = None
                try:
                    descriptor = os.open(
                        final_path.name, file_flags, dir_fd=parent.descriptor
                    )
                    os.set_inheritable(descriptor, False)
                    before = os.fstat(descriptor)
                    linked = os.stat(
                        final_path.name,
                        dir_fd=parent.descriptor,
                        follow_symlinks=False,
                    )
                    expected_mode = int(item["mode"])
                    expected_size = int(item["size"])
                    if (
                        not stat.S_ISREG(before.st_mode)
                        or self._stat_fingerprint(before)
                        != self._stat_fingerprint(linked)
                        or before.st_dev != self._root_device
                        or before.st_uid != os.geteuid()
                        or before.st_nlink != 1
                        or stat.S_IMODE(before.st_mode) != expected_mode
                        or before.st_size != expected_size
                        or os.get_inheritable(descriptor)
                    ):
                        raise IntakeError(
                            "promotion final file inode or metadata is unsafe"
                        )
                    actual_sha256 = self._hash_guarded_file(descriptor)
                    after = os.fstat(descriptor)
                    linked_after = os.stat(
                        final_path.name,
                        dir_fd=parent.descriptor,
                        follow_symlinks=False,
                    )
                    if (
                        self._stat_fingerprint(after)
                        != self._stat_fingerprint(before)
                        or self._stat_fingerprint(linked_after)
                        != self._stat_fingerprint(before)
                        or not hmac.compare_digest(
                            actual_sha256,
                            _sha256_digest(item["sha256"], "file sha256"),
                        )
                    ):
                        raise IntakeError(
                            "promotion final file changed during validation"
                        )
                    files.append(
                        _GuardedFile(
                            path=path_key,
                            parent_path=parent_key,
                            name=final_path.name,
                            descriptor=descriptor,
                            device=int(before.st_dev),
                            inode=int(before.st_ino),
                            owner=int(before.st_uid),
                            links=int(before.st_nlink),
                            mode=stat.S_IMODE(before.st_mode),
                            size=int(before.st_size),
                            modified_ns=int(before.st_mtime_ns),
                            changed_ns=int(before.st_ctime_ns),
                            sha256=actual_sha256,
                        )
                    )
                    descriptor = None
                except BaseException:
                    if descriptor is not None:
                        os.close(descriptor)
                    raise
            return _PromotionCommitGuard(
                directories=directories, files=tuple(files)
            )
        except BaseException as error:
            if root_fd is not None:
                os.close(root_fd)
            for guarded_file in files:
                os.close(guarded_file.descriptor)
            for guarded_directory in directories.values():
                os.close(guarded_directory.descriptor)
            if isinstance(error, OSError):
                raise IntakeError(
                    "promotion final namespace changed during commit validation"
                ) from error
            raise

    def _guarded_link_stat(
        self,
        guarded: _GuardedDirectory | _GuardedFile,
        directories: dict[str, _GuardedDirectory],
    ) -> os.stat_result:
        try:
            if isinstance(guarded, _GuardedDirectory) and guarded.parent_path is None:
                return os.stat(self.root, follow_symlinks=False)
            parent = directories.get(guarded.parent_path or "")
            if parent is None or guarded.name is None:
                raise IntakeError("promotion commit guard parent is unavailable")
            return os.stat(
                guarded.name,
                dir_fd=parent.descriptor,
                follow_symlinks=False,
            )
        except OSError as error:
            raise IntakeError("promotion final namespace changed before commit") from error

    def _revalidate_promotion_commit_guard(
        self,
        intent: dict[str, object],
        guard: _PromotionCommitGuard,
    ) -> None:
        def verify_metadata() -> None:
            for guarded_directory in guard.directories.values():
                current = os.fstat(guarded_directory.descriptor)
                linked = self._guarded_link_stat(
                    guarded_directory, guard.directories
                )
                expected = self._guarded_directory_fingerprint(guarded_directory)
                if (
                    not stat.S_ISDIR(current.st_mode)
                    or self._stat_fingerprint(current) != expected
                    or self._stat_fingerprint(linked) != expected
                ):
                    raise IntakeError(
                        "promotion final directory namespace or metadata changed"
                    )
            for guarded_file in guard.files:
                current = os.fstat(guarded_file.descriptor)
                linked = self._guarded_link_stat(guarded_file, guard.directories)
                expected = self._guarded_file_fingerprint(guarded_file)
                if (
                    not stat.S_ISREG(current.st_mode)
                    or self._stat_fingerprint(current) != expected
                    or self._stat_fingerprint(linked) != expected
                ):
                    raise IntakeError(
                        "promotion final file inode or metadata changed before commit"
                    )

        verify_metadata()
        for guarded_file in guard.files:
            if not hmac.compare_digest(
                self._hash_guarded_file(guarded_file.descriptor),
                guarded_file.sha256,
            ):
                raise IntakeError("promotion final file bytes changed before commit")
        self._validate_final_mail_inventory(intent)
        verify_metadata()

    @staticmethod
    def _close_promotion_commit_guard(guard: _PromotionCommitGuard) -> None:
        for guarded_file in guard.files:
            os.close(guarded_file.descriptor)
        for guarded_directory in guard.directories.values():
            os.close(guarded_directory.descriptor)

    def _validate_publication_distribution(
        self, intent: dict[str, object], *, require_final: bool
    ) -> None:
        publication = intent["publication"]
        assert isinstance(publication, dict)
        final_root = str(publication["finalCanonicalPath"])
        final_kind = self._relative_entry_kind(final_root)
        if final_kind not in {"missing", "directory"}:
            raise IntakeError("promotion final canonical path is unsafe")
        if require_final and final_kind != "directory":
            raise IntakeError("published promotion directory is missing")
        for item in self._promotion_files(intent):
            staging_path = str(item["stagingPath"])
            final_path = str(item["finalPath"])
            stage_kind = self._relative_entry_kind(staging_path)
            destination_kind = self._relative_entry_kind(final_path)
            if stage_kind not in {"missing", "file"} or destination_kind not in {
                "missing",
                "file",
            }:
                raise IntakeError("promotion publication contains an unsafe target")
            if stage_kind == "missing" and destination_kind == "missing":
                raise IntakeError("promotion publication lost a journaled file")
            if require_final and destination_kind != "file":
                raise IntakeError("published promotion file is missing")
            for path_text, kind in (
                (staging_path, stage_kind),
                (final_path, destination_kind),
            ):
                if kind == "file":
                    self._secure_file_bytes(
                        path_text,
                        item["sha256"],
                        expected_size=int(item["size"]),
                        expected_mode=int(item["mode"]),
                    )
        self._validate_stage_inventory(intent, require_complete=False)
        if final_kind == "directory":
            self._validate_final_mail_inventory(intent)

    def _materialize_promotion_stage(self, plan: PromotionPlan) -> None:
        self._assert_publication_lease_held()
        intent = plan.envelope
        intent_id = str(intent["intentId"])
        self._promotion_boundary("before_stage_materialization", intent_id)
        for item in self._promotion_files(intent):
            staging_path = str(item["stagingPath"])
            content = plan.staged_content.get(staging_path)
            if content is None:
                raise IntakeError("promotion staging content is unavailable")
            if not hmac.compare_digest(_sha256_bytes(content), str(item["sha256"])):
                raise IntakeError("promotion staging plan hash mismatch")
            self._write_immutable_staged_file(
                staging_path, content, intent_id=intent_id
            )
        self._validate_stage_inventory(intent, require_complete=True)
        publication = intent["publication"]
        assert isinstance(publication, dict)
        stage_fd = self._open_relative_directory(
            publication["stagingRoot"], create=False
        )
        try:
            self._promotion_fsync(stage_fd, "staging_root_fsync", intent_id)
        finally:
            os.close(stage_fd)
        staging_parent_fd = self._open_relative_directory(
            PROMOTION_STAGING_ROOT, create=False
        )
        try:
            self._promotion_fsync(
                staging_parent_fd, "staging_parent_fsync", intent_id
            )
        finally:
            os.close(staging_parent_fd)
        self._promotion_boundary("after_stage_materialization", intent_id)

    def _unlink_verified_stage_file(
        self, item: dict[str, object], intent_id: str
    ) -> None:
        self._assert_publication_lease_held()
        staging_path = str(item["stagingPath"])
        if self._relative_entry_kind(staging_path) == "missing":
            return
        self._secure_file_bytes(
            staging_path,
            item["sha256"],
            expected_size=int(item["size"]),
            expected_mode=int(item["mode"]),
        )
        parent_fd, name = self._open_relative_parent(staging_path, create=False)
        try:
            self._promotion_boundary("before_verified_stage_unlink", intent_id)
            os.unlink(name, dir_fd=parent_fd)
            self._promotion_fsync(
                parent_fd, "verified_stage_unlink_parent_fsync", intent_id
            )
            self._promotion_boundary("after_verified_stage_unlink", intent_id)
        finally:
            os.close(parent_fd)

    def _publish_staged_file(
        self, item: dict[str, object], intent_id: str
    ) -> None:
        self._assert_publication_lease_held()
        staging_path = str(item["stagingPath"])
        final_path = str(item["finalPath"])
        destination_kind = self._relative_entry_kind(final_path)
        if destination_kind == "file":
            self._secure_file_bytes(
                final_path,
                item["sha256"],
                expected_size=int(item["size"]),
                expected_mode=int(item["mode"]),
            )
            destination_fd, _destination_name = self._open_relative_parent(
                final_path, create=False
            )
            try:
                self._promotion_fsync(
                    destination_fd, "file_publish_destination_fsync", intent_id
                )
            finally:
                os.close(destination_fd)
            self._unlink_verified_stage_file(item, intent_id)
            return
        if destination_kind != "missing":
            raise IntakeError("promotion publication target is unsafe")
        self._secure_file_bytes(
            staging_path,
            item["sha256"],
            expected_size=int(item["size"]),
            expected_mode=int(item["mode"]),
        )
        source_fd, source_name = self._open_relative_parent(
            staging_path, create=False
        )
        destination_fd, destination_name = self._open_relative_parent(
            final_path, create=True, intent_id=intent_id
        )
        try:
            source_descriptor = self._validate_directory_descriptor(
                source_fd, label="promotion staging parent"
            )
            destination_descriptor = self._validate_directory_descriptor(
                destination_fd, label="promotion final parent"
            )
            if source_descriptor.st_dev != destination_descriptor.st_dev:
                raise IntakeError("promotion staging and final paths use different filesystems")
            self._promotion_boundary("before_file_publish_rename", intent_id)
            try:
                _rename_no_replace_at(
                    source_fd,
                    source_name,
                    destination_fd,
                    destination_name,
                )
            except FileExistsError:
                self._secure_file_bytes(
                    final_path,
                    item["sha256"],
                    expected_size=int(item["size"]),
                    expected_mode=int(item["mode"]),
                )
                self._unlink_verified_stage_file(item, intent_id)
                return
            self._promotion_boundary("after_file_publish_rename", intent_id)
            self._promotion_fsync(
                destination_fd, "file_publish_destination_fsync", intent_id
            )
            self._promotion_fsync(
                source_fd, "file_publish_source_fsync", intent_id
            )
        finally:
            os.close(destination_fd)
            os.close(source_fd)
        self._secure_file_bytes(
            final_path,
            item["sha256"],
            expected_size=int(item["size"]),
            expected_mode=int(item["mode"]),
        )

    def _remove_empty_staging_directories(
        self, intent: dict[str, object]
    ) -> None:
        self._assert_publication_lease_held()
        publication = intent["publication"]
        assert isinstance(publication, dict)
        staging_root = Path(str(publication["stagingRoot"]))
        directories: set[Path] = set()
        for item in self._promotion_files(intent):
            path = Path(str(item["stagingPath"])).parent
            while path != staging_root.parent:
                directories.add(path)
                if path == staging_root:
                    break
                path = path.parent
        for directory in sorted(directories, key=lambda value: len(value.parts), reverse=True):
            try:
                parent_fd, name = self._open_relative_parent(
                    str(directory), create=False
                )
            except (FileNotFoundError, IntakeError):
                continue
            try:
                try:
                    os.rmdir(name, dir_fd=parent_fd)
                except FileNotFoundError:
                    continue
                except OSError as error:
                    if error.errno in {errno.ENOTEMPTY, errno.EEXIST}:
                        continue
                    raise IntakeError("promotion staging cleanup failed") from error
                self._promotion_fsync(
                    parent_fd,
                    "staging_cleanup_parent_fsync",
                    str(intent["intentId"]),
                )
            finally:
                os.close(parent_fd)

    def _publish_promotion_files(self, intent: dict[str, object]) -> None:
        self._assert_publication_lease_held()
        intent_id = str(intent["intentId"])
        self._promotion_boundary("before_files_publication", intent_id)
        self._validate_publication_distribution(intent, require_final=False)
        files = self._promotion_files(intent)
        for role in ("client_catalog", "project_catalog"):
            item = next(entry for entry in files if entry["role"] == role)
            self._publish_staged_file(item, intent_id)

        publication = intent["publication"]
        assert isinstance(publication, dict)
        staging_mail = str(publication["stagingMailPath"])
        final_mail = str(publication["finalCanonicalPath"])
        final_kind = self._relative_entry_kind(final_mail)
        if final_kind == "directory":
            self._validate_final_mail_inventory(intent)
        elif final_kind == "missing":
            if self._relative_entry_kind(staging_mail) != "directory":
                raise IntakeError("promotion staging mail directory is missing")
            source_fd, source_name = self._open_relative_parent(
                staging_mail, create=False
            )
            destination_fd, destination_name = self._open_relative_parent(
                final_mail, create=True, intent_id=intent_id
            )
            try:
                source_descriptor = self._validate_directory_descriptor(
                    source_fd, label="promotion staging mail parent"
                )
                destination_descriptor = self._validate_directory_descriptor(
                    destination_fd, label="promotion final mail parent"
                )
                if source_descriptor.st_dev != destination_descriptor.st_dev:
                    raise IntakeError(
                        "promotion staging and final paths use different filesystems"
                    )
                self._promotion_boundary("before_directory_publish_rename", intent_id)
                try:
                    _rename_no_replace_at(
                        source_fd,
                        source_name,
                        destination_fd,
                        destination_name,
                    )
                except FileExistsError:
                    self._validate_final_mail_inventory(intent)
                else:
                    self._promotion_boundary(
                        "after_directory_publish_rename", intent_id
                    )
                    self._promotion_fsync(
                        source_fd,
                        "directory_publish_source_fsync",
                        intent_id,
                    )
            finally:
                os.close(destination_fd)
                os.close(source_fd)
        else:
            raise IntakeError("promotion final canonical target is unsafe")
        final_directory_fd = self._open_relative_directory(final_mail, create=False)
        try:
            self._promotion_fsync(
                final_directory_fd, "published_mail_directory_fsync", intent_id
            )
        finally:
            os.close(final_directory_fd)
        final_parent_fd, _final_name = self._open_relative_parent(
            final_mail, create=False
        )
        try:
            self._promotion_fsync(
                final_parent_fd, "directory_publish_destination_fsync", intent_id
            )
        finally:
            os.close(final_parent_fd)
        for item in files:
            if str(item["stageRelativePath"]).startswith("mail/"):
                self._unlink_verified_stage_file(item, intent_id)
        self._validate_publication_distribution(intent, require_final=True)
        self._remove_empty_staging_directories(intent)
        self._seal_published_mail_tree(intent)
        self._validate_publication_distribution(intent, require_final=True)
        self._promotion_boundary("after_files_publication", intent_id)

    def _promotion_intent_by_id(self, intent_id: str) -> dict[str, object]:
        row = self._db.execute(
            "SELECT * FROM promotion_intents WHERE id = ?", (intent_id,)
        ).fetchone()
        if row is None:
            raise IntakeError("promotion intent is unavailable")
        return self._validated_promotion_intent(row)

    def _promotion_intent_state(self, intent: dict[str, object]) -> str:
        events = self._validated_promotion_journal(intent)
        return str(events[-1]["state"])

    def _validate_promotion_intent_bindings(
        self,
        intent: dict[str, object],
        *,
        committed: bool,
    ) -> None:
        case_snapshot = intent["case"]
        catalog = intent["catalog"]
        confirmation_snapshot = intent["confirmation"]
        source = intent["source"]
        promotion = intent["promotion"]
        index = intent["index"]
        publication = intent["publication"]
        assert isinstance(case_snapshot, dict)
        assert isinstance(catalog, dict)
        assert isinstance(confirmation_snapshot, dict)
        assert isinstance(source, dict)
        assert isinstance(promotion, dict)
        assert isinstance(index, dict)
        assert isinstance(publication, dict)
        client_snapshot = catalog["client"]
        project_snapshot = catalog["project"]
        assert isinstance(client_snapshot, dict)
        assert isinstance(project_snapshot, dict)

        case = self._db.execute(
            "SELECT * FROM intake_cases WHERE id = ?", (case_snapshot["id"],)
        ).fetchone()
        confirmation_row = self._db.execute(
            "SELECT * FROM routing_confirmations WHERE id = ?",
            (confirmation_snapshot["id"],),
        ).fetchone()
        client = self._db.execute(
            "SELECT * FROM clients WHERE id = ?", (client_snapshot["id"],)
        ).fetchone()
        project = self._db.execute(
            "SELECT * FROM projects WHERE id = ?", (project_snapshot["id"],)
        ).fetchone()
        message = self._db.execute(
            "SELECT * FROM messages WHERE id = ?", (case_snapshot["messageId"],)
        ).fetchone()
        if None in (case, confirmation_row, client, project, message):
            raise IntakeError("promotion intent references unavailable evidence")
        assert case is not None
        assert confirmation_row is not None
        assert client is not None
        assert project is not None
        assert message is not None
        confirmation = self._validated_confirmation_payload(confirmation_row)
        if (
            confirmation["id"] != confirmation_snapshot["id"]
            or confirmation["envelopeSha256"]
            != confirmation_snapshot["envelopeSha256"]
            or confirmation["snapshotSha256"]
            != confirmation_snapshot["snapshotSha256"]
            or confirmation["routeHash"] != confirmation_snapshot["routeHash"]
            or confirmation["candidateSnapshotSha256"]
            != confirmation_snapshot["candidateSnapshotSha256"]
            or confirmation["createdAt"] != confirmation_snapshot["confirmedAt"]
            or confirmation["envelope"] != confirmation_snapshot["envelope"]
        ):
            raise IntakeError("promotion intent confirmation changed")
        expected_case = {
            "message_id": case_snapshot["messageId"],
            "client_id": client_snapshot["id"],
            "project_id": project_snapshot["id"],
            "route_hash": confirmation_snapshot["routeHash"],
            "routing_confirmation_id": confirmation_snapshot["id"],
            "routing_snapshot_sha256": confirmation_snapshot["envelopeSha256"],
            "assigned_by": confirmation["actorPrincipal"],
        }
        for column, expected in expected_case.items():
            if case[column] != expected:
                raise IntakeError("promotion intent case binding changed")
        if committed:
            if (
                case["status"] != "promoted"
                or case["version"] != case_snapshot["versionAfter"]
            ):
                raise IntakeError("committed promotion case state is invalid")
        elif (
            case["status"] != "assigned"
            or case["version"] != case_snapshot["versionBefore"]
            or case["updated_at"] != case_snapshot["updatedAtBefore"]
        ):
            raise IntakeError("prepared promotion case state changed")
        if (
            client["version"] != client_snapshot["version"]
            or client["updated_at"] != client_snapshot["updatedAt"]
            or project["version"] != project_snapshot["version"]
            or project["updated_at"] != project_snapshot["updatedAt"]
            or project["client_id"] != client["id"]
        ):
            raise IntakeError("promotion intent catalog version changed")
        if (
            message["raw_sha256"] != source["rawSha256"]
            or source["sourceSha256"] != source["rawSha256"]
        ):
            raise IntakeError("promotion intent source hash changed")
        attachment_rows = self._db.execute(
            "SELECT sha256 FROM attachments WHERE message_id = ? ORDER BY ordinal",
            (message["id"],),
        ).fetchall()
        if [row["sha256"] for row in attachment_rows] != source[
            "attachmentSha256s"
        ]:
            raise IntakeError("promotion intent attachment hashes changed")
        promotion_evidence = promotion.get("evidence")
        if not isinstance(promotion_evidence, dict):
            raise IntakeError("promotion intent evidence is invalid")
        evidence = promotion_evidence.get("evidence")
        if not isinstance(evidence, dict):
            raise IntakeError("promotion intent canonical evidence is invalid")
        if (
            promotion_evidence.get("promotionId") != promotion.get("id")
            or evidence.get("canonicalPath")
            != publication.get("finalCanonicalPath")
            or evidence.get("sourceSha256") != source.get("sourceSha256")
            or evidence.get("rawSha256") != source.get("rawSha256")
            or evidence.get("attachmentSha256s")
            != source.get("attachmentSha256s")
        ):
            raise IntakeError("promotion intent evidence binding is invalid")
        index_payload = index.get("payload")
        if not isinstance(index_payload, dict) or (
            index_payload.get("promotion_id") != promotion.get("id")
            or index_payload.get("promotion_evidence_sha256")
            != promotion.get("evidenceSha256")
            or index_payload.get("canonical_path")
            != publication.get("finalCanonicalPath")
            or index_payload.get("evidence_status") != "committed"
        ):
            raise IntakeError("promotion intent index binding is invalid")

    def _publish_and_mark_promotion_files_published(
        self, intent_id: str
    ) -> dict[str, object]:
        self._db.execute("BEGIN IMMEDIATE")
        try:
            intent = self._promotion_intent_by_id(intent_id)
            state = self._promotion_intent_state(intent)
            if state == "prepared":
                self._validate_promotion_intent_bindings(intent, committed=False)
                self._publish_promotion_files(intent)
                self._validate_publication_distribution(intent, require_final=True)
                publication = intent["publication"]
                assert isinstance(publication, dict)
                self._append_promotion_journal(
                    intent,
                    "files_published",
                    details={
                        "finalCanonicalPath": publication["finalCanonicalPath"],
                        "fileManifestSha256": publication["fileManifestSha256"],
                    },
                )
                self._promotion_boundary(
                    "before_files_published_commit", intent_id
                )
                self._db.commit()
                self._promotion_boundary("after_files_published_commit", intent_id)
            elif state in {"files_published", "committed"}:
                self._db.rollback()
            else:
                raise IntakeError(
                    f"promotion intent cannot publish files from state {state}"
                )
            return intent
        except BaseException:
            if self._db.in_transaction:
                self._db.rollback()
            raise

    def _finalize_promotion_intent(self, intent_id: str) -> None:
        commit_guard: _PromotionCommitGuard | None = None
        self._db.execute("BEGIN IMMEDIATE")
        try:
            intent = self._promotion_intent_by_id(intent_id)
            state = self._promotion_intent_state(intent)
            if state == "committed":
                self._db.rollback()
                return
            if state != "files_published":
                raise IntakeError(
                    f"promotion intent cannot finalize from state {state}"
                )
            self._validate_promotion_intent_bindings(intent, committed=False)
            self._validate_publication_distribution(intent, require_final=True)
            case_snapshot = intent["case"]
            catalog = intent["catalog"]
            confirmation = intent["confirmation"]
            promotion = intent["promotion"]
            index = intent["index"]
            publication = intent["publication"]
            assert isinstance(case_snapshot, dict)
            assert isinstance(catalog, dict)
            assert isinstance(confirmation, dict)
            assert isinstance(promotion, dict)
            assert isinstance(index, dict)
            assert isinstance(publication, dict)
            client = catalog["client"]
            project = catalog["project"]
            promotion_evidence = promotion["evidence"]
            index_payload = index["payload"]
            assert isinstance(client, dict)
            assert isinstance(project, dict)
            assert isinstance(promotion_evidence, dict)
            assert isinstance(index_payload, dict)
            evidence = promotion_evidence["evidence"]
            assert isinstance(evidence, dict)
            promoted_at = str(promotion_evidence["promotedAt"])

            self._append_promotion_journal(
                intent,
                "committed",
                details={
                    "promotionId": promotion["id"],
                    "promotionEvidenceSha256": promotion["evidenceSha256"],
                    "indexJobId": index["id"],
                    "indexPayloadSha256": index["payloadSha256"],
                    "caseVersion": case_snapshot["versionAfter"],
                    "effectivePromotedAt": promoted_at,
                },
            )
            self._promotion_boundary("after_committed_journal_insert", intent_id)
            self._db.execute(
                """
                INSERT INTO promotions (
                    id, case_id, message_id, client_id, project_id, canonical_path,
                    manifest_sha256, route_hash, routing_confirmation_id,
                    routing_snapshot_sha256, created_at,
                    confirmation_envelope_sha256, case_version, actor, promoted_at,
                    evidence_version, action, evidence_sha256, evidence_bytes,
                    intent_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    promotion["id"],
                    case_snapshot["id"],
                    case_snapshot["messageId"],
                    client["id"],
                    project["id"],
                    publication["finalCanonicalPath"],
                    evidence["manifestSha256"],
                    confirmation["routeHash"],
                    confirmation["id"],
                    confirmation["envelopeSha256"],
                    promoted_at,
                    confirmation["envelopeSha256"],
                    case_snapshot["versionAfter"],
                    intent["actorPrincipal"],
                    promoted_at,
                    PROMOTION_EVIDENCE_VERSION,
                    PROMOTION_ACTION,
                    promotion["evidenceSha256"],
                    _canonical_json(promotion_evidence),
                    intent_id,
                ),
            )
            self._promotion_boundary("after_promotion_insert", intent_id)
            self._db.execute(
                """
                INSERT INTO evidence_index_queue (
                    id, case_id, client_id, project_id, source_sha256,
                    metadata_json, created_at, updated_at, promotion_id,
                    promotion_intent_id, payload_sha256
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    index["id"],
                    case_snapshot["id"],
                    client["id"],
                    project["id"],
                    index_payload["source_sha256"],
                    _canonical_json(index_payload).decode("utf-8").strip(),
                    promoted_at,
                    promoted_at,
                    promotion["id"],
                    intent_id,
                    index["payloadSha256"],
                ),
            )
            self._promotion_boundary("after_index_enqueue", intent_id)
            case_cursor = self._db.execute(
                """
                UPDATE intake_cases
                   SET status = 'promoted', version = version + 1,
                       promoted_at = ?, updated_at = ?
                 WHERE id = ? AND version = ? AND status = 'assigned'
                   AND routing_confirmation_id = ?
                   AND routing_snapshot_sha256 = ?
                   AND route_hash = ? AND client_id = ? AND project_id = ?
                """,
                (
                    promoted_at,
                    promoted_at,
                    case_snapshot["id"],
                    case_snapshot["versionBefore"],
                    confirmation["id"],
                    confirmation["envelopeSha256"],
                    confirmation["routeHash"],
                    client["id"],
                    project["id"],
                ),
            )
            if case_cursor.rowcount != 1:
                raise IntakeError("case changed before promotion finalization")
            self._promotion_boundary("after_case_cas", intent_id)
            message_cursor = self._db.execute(
                """
                UPDATE messages
                   SET status = 'promoted', project_id = ?, promoted_at = ?
                 WHERE id = ? AND status = 'new' AND project_id IS NULL
                """,
                (
                    project["id"],
                    promoted_at,
                    case_snapshot["messageId"],
                ),
            )
            if message_cursor.rowcount != 1:
                raise IntakeError("message changed before promotion finalization")
            self._promotion_boundary("after_message_cas", intent_id)
            self._audit(
                "case_promoted",
                "case",
                str(case_snapshot["id"]),
                str(intent["actorPrincipal"]),
                {
                    "promotionId": promotion["id"],
                    "promotionIntentId": intent_id,
                    "promotionEvidenceSha256": promotion["evidenceSha256"],
                    "canonicalPath": publication["finalCanonicalPath"],
                    "manifestSha256": evidence["manifestSha256"],
                    "indexJobId": index["id"],
                    "indexPayloadSha256": index["payloadSha256"],
                    "routingConfirmationId": confirmation["id"],
                    "routingEnvelopeSha256": confirmation["envelopeSha256"],
                },
                created_at=promoted_at,
            )
            self._promotion_boundary("after_promotion_audit_insert", intent_id)
            self._validate_publication_distribution(intent, require_final=True)
            commit_guard = self._capture_promotion_commit_guard(intent)
            self._promotion_boundary("after_final_bytes_revalidated", intent_id)
            self._promotion_boundary("before_promotion_finalize_commit", intent_id)
            self._revalidate_promotion_commit_guard(intent, commit_guard)
            self._db.commit()
            self._promotion_boundary("after_promotion_finalize_commit", intent_id)
        except BaseException:
            if self._db.in_transaction:
                self._db.rollback()
            raise
        finally:
            if commit_guard is not None:
                self._close_promotion_commit_guard(commit_guard)

    def _quarantine_promotion_intent(
        self, intent_id: str, error: IntakeError
    ) -> None:
        with self._publication_lease(), self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                intent = self._promotion_intent_by_id(intent_id)
                state = self._promotion_intent_state(intent)
                if (state, "quarantined") not in PROMOTION_TRANSITIONS:
                    self._db.rollback()
                    return
                reason = str(error)[:500]
                self._append_promotion_journal(
                    intent,
                    "quarantined",
                    details={
                        "reason": reason,
                        "reasonSha256": _sha256_bytes(reason.encode("utf-8")),
                    },
                )
                self._db.commit()
            except BaseException:
                if self._db.in_transaction:
                    self._db.rollback()
                raise

    def _resume_promotion_intent(self, intent_id: str) -> None:
        with self._publication_lease(), self._lock:
            try:
                intent = self._promotion_intent_by_id(intent_id)
                state = self._promotion_intent_state(intent)
                if state == "prepared":
                    self._publish_and_mark_promotion_files_published(intent_id)
                    state = self._promotion_intent_state(
                        self._promotion_intent_by_id(intent_id)
                    )
                if state == "files_published":
                    self._finalize_promotion_intent(intent_id)
                    state = self._promotion_intent_state(
                        self._promotion_intent_by_id(intent_id)
                    )
                if state != "committed":
                    raise IntakeError(
                        "promotion intent recovery stopped in terminal state "
                        f"{state}"
                    )
            except IntakeError as error:
                self._quarantine_promotion_intent(intent_id, error)
                raise

    def _validated_promotion_recovery_record(
        self, row: sqlite3.Row
    ) -> dict[str, object]:
        record_bytes = self._envelope_bytes(
            row, "record_bytes", "promotion recovery record"
        )
        try:
            envelope = json.loads(record_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise IntakeError("promotion recovery record is unreadable") from error
        if not isinstance(envelope, dict) or _canonical_json(envelope) != record_bytes:
            raise IntakeError("promotion recovery record is not canonical")
        version = envelope.get("schemaVersion")
        if isinstance(version, int) and version > PROMOTION_RECOVERY_RECORD_VERSION:
            raise IntakeError("future promotion recovery record is not supported")
        if version != PROMOTION_RECOVERY_RECORD_VERSION:
            raise IntakeError("promotion recovery record version is unsupported")
        record_sha256 = _sha256_bytes(record_bytes)
        if not hmac.compare_digest(str(row["record_sha256"]), record_sha256):
            raise IntakeError("promotion recovery record integrity check failed")
        seed = dict(envelope)
        record_id = str(seed.pop("recordId", ""))
        if not hmac.compare_digest(
            record_id, _content_id("promotion_recovery_", seed)
        ):
            raise IntakeError("promotion recovery record id validation failed")
        kind = str(envelope.get("kind") or "")
        if kind not in {"staging_orphan", "final_orphan"}:
            raise IntakeError("promotion recovery record kind is invalid")
        original_path = str(envelope.get("originalPath") or "")
        quarantine_path = str(envelope.get("quarantinePath") or "")
        self._promotion_relative_path(original_path, "recovery original path")
        self._promotion_relative_path(quarantine_path, "recovery quarantine path")
        if not quarantine_path.startswith(f"{PROMOTION_QUARANTINE_ROOT}/"):
            raise IntakeError("promotion recovery quarantine path is invalid")
        discovered_at = _timestamp(
            envelope.get("discoveredAt"), "recovery discoveredAt"
        )
        nonce = str(envelope.get("nonce") or "")
        if not re.fullmatch(r"[0-9a-f]{32}", nonce):
            raise IntakeError("promotion recovery nonce is invalid")
        expected_columns = {
            "id": record_id,
            "kind": kind,
            "original_path": original_path,
            "quarantine_path": quarantine_path,
            "discovered_at": discovered_at,
            "record_version": PROMOTION_RECOVERY_RECORD_VERSION,
            "record_sha256": record_sha256,
        }
        for column, expected in expected_columns.items():
            if row[column] != expected:
                raise IntakeError("promotion recovery record metadata mismatch")
        return envelope

    def _load_promotion_intents_in_transaction(self) -> list[dict[str, object]]:
        if not self._db.in_transaction:
            raise IntakeError("promotion intent reload requires a transaction")
        rows = self._db.execute(
            "SELECT * FROM promotion_intents ORDER BY created_at, id"
        ).fetchall()
        return [self._validated_promotion_intent(row) for row in rows]

    def _promotion_publication_claims_in_transaction(
        self, intents: list[dict[str, object]]
    ) -> tuple[set[str], set[str]]:
        if not self._db.in_transaction:
            raise IntakeError("promotion claim validation requires a transaction")
        staging_claims: set[str] = set()
        final_claims: set[str] = set()
        for intent in intents:
            publication = intent.get("publication")
            if not isinstance(publication, dict):
                raise IntakeError("promotion publication evidence is invalid")
            if self._promotion_intent_state(intent) != "aborted":
                staging_claims.add(str(publication["stagingRoot"]))
                final_claims.add(str(publication["finalCanonicalPath"]))
        final_claims.update(
            str(row["canonical_path"])
            for row in self._db.execute(
                "SELECT canonical_path FROM promotions"
            ).fetchall()
        )
        return staging_claims, final_claims

    def _ensure_promotion_recovery_record_in_transaction(
        self, kind: str, original_path: str
    ) -> dict[str, object]:
        if not self._db.in_transaction:
            raise IntakeError("promotion recovery classification requires a transaction")
        existing_rows = self._db.execute(
            "SELECT * FROM promotion_recovery_records WHERE original_path = ? "
            "ORDER BY discovered_at DESC, id DESC",
            (original_path,),
        ).fetchall()
        for existing in existing_rows:
            record = self._validated_promotion_recovery_record(existing)
            if self._relative_entry_kind(record["quarantinePath"]) == "missing":
                return record
        if kind not in {"staging_orphan", "final_orphan"}:
            raise IntakeError("promotion recovery kind is invalid")
        self._promotion_relative_path(original_path, "recovery original path")
        discovered_at = utc_now()
        nonce = uuid.uuid4().hex
        quarantine_token = _sha256_bytes(
            _canonical_json(
                {
                    "kind": kind,
                    "originalPath": original_path,
                    "discoveredAt": discovered_at,
                    "nonce": nonce,
                }
            )
        )
        quarantine_path = (
            f"{PROMOTION_QUARANTINE_ROOT}/recovery-{quarantine_token}"
        )
        seed = {
            "schemaVersion": PROMOTION_RECOVERY_RECORD_VERSION,
            "kind": kind,
            "originalPath": original_path,
            "quarantinePath": quarantine_path,
            "discoveredAt": discovered_at,
            "nonce": nonce,
            "reason": "unreferenced publication bytes are not authoritative",
        }
        record_id = _content_id("promotion_recovery_", seed)
        envelope = {**seed, "recordId": record_id}
        record_bytes = _canonical_json(envelope)
        record_sha256 = _sha256_bytes(record_bytes)
        self._db.execute(
            """
            INSERT INTO promotion_recovery_records (
                id, kind, original_path, quarantine_path, discovered_at,
                record_version, record_sha256, record_bytes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record_id,
                kind,
                original_path,
                quarantine_path,
                discovered_at,
                PROMOTION_RECOVERY_RECORD_VERSION,
                record_sha256,
                record_bytes,
            ),
        )
        row = self._db.execute(
            "SELECT * FROM promotion_recovery_records WHERE id = ?", (record_id,)
        ).fetchone()
        assert row is not None
        return self._validated_promotion_recovery_record(row)

    def _ensure_promotion_recovery_record(
        self, kind: str, original_path: str
    ) -> dict[str, object]:
        with self._publication_lease(), self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                intents = self._load_promotion_intents_in_transaction()
                staging_claims, final_claims = (
                    self._promotion_publication_claims_in_transaction(intents)
                )
                claims = staging_claims if kind == "staging_orphan" else final_claims
                if original_path in claims:
                    raise IntakeError(
                        "promotion recovery path is claimed by a current intent"
                    )
                record = self._ensure_promotion_recovery_record_in_transaction(
                    kind, original_path
                )
                self._db.commit()
                return record
            except BaseException:
                if self._db.in_transaction:
                    self._db.rollback()
                raise

    def _apply_promotion_recovery_record_in_transaction(
        self,
        record: dict[str, object],
        intents: list[dict[str, object]],
    ) -> None:
        self._assert_publication_lease_held()
        if not self._db.in_transaction:
            raise IntakeError("promotion quarantine requires a transaction")
        original_path = str(record["originalPath"])
        quarantine_path = str(record["quarantinePath"])
        staging_claims, final_claims = (
            self._promotion_publication_claims_in_transaction(intents)
        )
        kind = str(record["kind"])
        claims = staging_claims if kind == "staging_orphan" else final_claims
        original_kind = self._relative_entry_kind(original_path)
        quarantine_kind = self._relative_entry_kind(quarantine_path)
        if quarantine_kind == "directory":
            if original_kind == "missing" or original_path in claims:
                self._seal_promotion_recovery_directory(quarantine_path)
                return
            if original_kind != "missing":
                raise IntakeError(
                    "promotion recovery record has duplicate filesystem state"
                )
        if original_path in claims:
            raise IntakeError(
                "promotion recovery path became claimed by a current intent"
            )
        if original_kind != "directory" or quarantine_kind != "missing":
            raise IntakeError("promotion recovery record has an impossible filesystem state")
        original_fd = self._open_relative_directory(original_path, create=False)
        try:
            current_original = self._validate_directory_descriptor(
                original_fd, label="promotion recovery source"
            )
            if stat.S_IMODE(current_original.st_mode) != PROMOTION_DIRECTORY_MODE:
                os.fchmod(original_fd, PROMOTION_DIRECTORY_MODE)
                self._promotion_fsync(
                    original_fd, "recovery_source_unseal_fsync"
                )
        finally:
            os.close(original_fd)
        source_fd, source_name = self._open_relative_parent(
            original_path, create=False
        )
        destination_fd, destination_name = self._open_relative_parent(
            quarantine_path, create=True
        )
        try:
            source_descriptor = self._validate_directory_descriptor(
                source_fd, label="promotion recovery source parent"
            )
            destination_descriptor = self._validate_directory_descriptor(
                destination_fd, label="promotion recovery destination parent"
            )
            if source_descriptor.st_dev != destination_descriptor.st_dev:
                raise IntakeError("promotion quarantine is on the wrong filesystem")
            _rename_no_replace_at(
                source_fd,
                source_name,
                destination_fd,
                destination_name,
            )
            self._promotion_fsync(
                destination_fd, "recovery_destination_fsync"
            )
            self._promotion_fsync(source_fd, "recovery_source_fsync")
        finally:
            os.close(destination_fd)
            os.close(source_fd)
        self._seal_promotion_recovery_directory(quarantine_path)
        if (
            self._relative_entry_kind(original_path) != "missing"
            or self._relative_entry_kind(quarantine_path) != "directory"
        ):
            raise IntakeError("promotion orphan quarantine did not become durable")

    def _seal_promotion_recovery_directory(self, relative: str) -> None:
        self._assert_publication_lease_held()
        descriptor = self._open_relative_directory(relative, create=False)
        try:
            current = self._validate_directory_descriptor(
                descriptor, label="promotion recovery quarantine"
            )
            if stat.S_IMODE(current.st_mode) != PROMOTION_SEALED_DIRECTORY_MODE:
                os.fchmod(descriptor, PROMOTION_SEALED_DIRECTORY_MODE)
            self._promotion_fsync(
                descriptor, "recovery_quarantine_seal_fsync"
            )
        finally:
            os.close(descriptor)

    def _apply_promotion_recovery_record(
        self, record: dict[str, object]
    ) -> None:
        with self._publication_lease(), self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                row = self._db.execute(
                    "SELECT * FROM promotion_recovery_records WHERE id = ?",
                    (record.get("recordId"),),
                ).fetchone()
                if row is None:
                    raise IntakeError("promotion recovery record is unavailable")
                current_record = self._validated_promotion_recovery_record(row)
                if current_record != record:
                    raise IntakeError("promotion recovery record changed")
                intents = self._load_promotion_intents_in_transaction()
                self._apply_promotion_recovery_record_in_transaction(
                    current_record, intents
                )
                self._db.commit()
            except BaseException:
                if self._db.in_transaction:
                    self._db.rollback()
                raise

    def _reconcile_promotion_recovery_records(self) -> None:
        with self._publication_lease(), self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                intents = self._load_promotion_intents_in_transaction()
                rows = self._db.execute(
                    "SELECT * FROM promotion_recovery_records "
                    "ORDER BY discovered_at, id"
                ).fetchall()
                records = [
                    self._validated_promotion_recovery_record(row) for row in rows
                ]
                for record in records:
                    self._apply_promotion_recovery_record_in_transaction(
                        record, intents
                    )
                expected = {
                    Path(str(record["quarantinePath"])).name for record in records
                }
                for name, kind in self._list_directory_entries(
                    PROMOTION_QUARANTINE_ROOT
                ):
                    if kind != "directory" or name not in expected:
                        raise IntakeError(
                            "promotion quarantine contains unjournaled entries"
                        )
                self._db.commit()
            except BaseException:
                if self._db.in_transaction:
                    self._db.rollback()
                raise

    def _scan_promotion_staging_orphans(
        self, intents: list[dict[str, object]]
    ) -> list[dict[str, object]]:
        if not self._db.in_transaction:
            raise IntakeError("promotion orphan classification requires a transaction")
        known = {
            Path(str(intent["publication"]["stagingRoot"])).name
            for intent in intents
            if isinstance(intent.get("publication"), dict)
            and self._promotion_intent_state(intent) != "aborted"
        }
        records: list[dict[str, object]] = []
        for name, kind in self._list_directory_entries(PROMOTION_STAGING_ROOT):
            if name in known:
                continue
            if kind != "directory" or not re.fullmatch(r"sha256-[0-9a-f]{64}", name):
                raise IntakeError("promotion staging contains an unsafe orphan")
            original_path = f"{PROMOTION_STAGING_ROOT}/{name}"
            records.append(
                self._ensure_promotion_recovery_record_in_transaction(
                    "staging_orphan", original_path
                )
            )
        return records

    def _published_mail_directories(self) -> set[str]:
        discovered: set[str] = set()
        for client_name, client_kind in self._list_directory_entries(
            "workspace/clients"
        ):
            if client_kind != "directory":
                raise IntakeError("Factory client workspace contains an unsafe entry")
            projects_root = f"workspace/clients/{client_name}/projects"
            for project_name, project_kind in self._list_directory_entries(
                projects_root
            ):
                if project_kind != "directory":
                    raise IntakeError("Factory project workspace contains an unsafe entry")
                mail_root = f"{projects_root}/{project_name}/00-mail"
                for message_name, message_kind in self._list_directory_entries(
                    mail_root
                ):
                    if message_kind != "directory":
                        raise IntakeError("Factory mail workspace contains an unsafe entry")
                    discovered.add(f"{mail_root}/{message_name}")
        return discovered

    def _scan_promotion_final_orphans(
        self, intents: list[dict[str, object]]
    ) -> list[dict[str, object]]:
        if not self._db.in_transaction:
            raise IntakeError("promotion orphan classification requires a transaction")
        known = {
            str(intent["publication"]["finalCanonicalPath"])
            for intent in intents
            if isinstance(intent.get("publication"), dict)
            and self._promotion_intent_state(intent) != "aborted"
        }
        known.update(
            str(row["canonical_path"])
            for row in self._db.execute(
                "SELECT canonical_path FROM promotions"
            ).fetchall()
        )
        records: list[dict[str, object]] = []
        for original_path in sorted(self._published_mail_directories() - known):
            records.append(
                self._ensure_promotion_recovery_record_in_transaction(
                    "final_orphan", original_path
                )
            )
        return records

    def _classify_promotion_orphans(self) -> None:
        with self._publication_lease(), self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                intents = self._load_promotion_intents_in_transaction()
                self._promotion_boundary("after_orphan_intent_snapshot", None)
                self._scan_promotion_staging_orphans(intents)
                self._scan_promotion_final_orphans(intents)
                self._db.commit()
            except BaseException:
                if self._db.in_transaction:
                    self._db.rollback()
                raise

    def _reconcile_promotion_publications(self) -> None:
        with self._publication_lease(), self._lock:
            self._reconcile_promotion_recovery_records()
            self._db.execute("BEGIN IMMEDIATE")
            try:
                intents = self._load_promotion_intents_in_transaction()
                for intent in intents:
                    if self._promotion_intent_state(intent) == "quarantined":
                        raise IntakeError(
                            "quarantined promotion intent blocks startup"
                        )
                self._db.commit()
            except BaseException:
                if self._db.in_transaction:
                    self._db.rollback()
                raise
            for intent in intents:
                state = self._promotion_intent_state(intent)
                if state == "aborted":
                    continue
                if state != "committed":
                    self._resume_promotion_intent(str(intent["intentId"]))
                else:
                    self._publish_promotion_files(intent)
            self._classify_promotion_orphans()
            self._reconcile_promotion_recovery_records()

    def _build_promotion_evidence(
        self,
        *,
        promotion_id: str | None,
        case_id: object,
        message_id: object,
        case_version_before: object,
        case_created_at: object,
        case_updated_at_before: object,
        client_id: object,
        project_id: object,
        confirmation_id: object,
        confirmation_envelope_sha256: object,
        route_hash: object,
        candidate_snapshot_sha256: object,
        confirmed_at: object,
        actor: object,
        promoted_at: object,
        canonical_path: object,
        manifest_sha256: object,
        manifest: object,
    ) -> dict[str, object]:
        if (
            isinstance(case_version_before, bool)
            or not isinstance(case_version_before, int)
            or case_version_before < 1
        ):
            raise IntakeError("promotion case version is invalid")
        if not isinstance(manifest, dict):
            raise IntakeError("promotion manifest is invalid")
        if manifest.get("schemaVersion") != PROMOTION_MANIFEST_VERSION:
            raise IntakeError("promotion manifest version is unsupported")
        attachments = manifest.get("attachments")
        if not isinstance(attachments, list):
            raise IntakeError("promotion attachment evidence is invalid")
        path_value = str(canonical_path or "")
        path = Path(path_value)
        if (
            not path_value
            or path.is_absolute()
            or ".." in path.parts
            or str(path) != path_value
        ):
            raise IntakeError("promotion canonical path is invalid")
        confirmation_value = str(confirmation_id or "")
        if not re.fullmatch(r"routeconf_[0-9a-f]{64}", confirmation_value):
            raise IntakeError("promotion confirmation id is invalid")
        promotion_time = _timestamp(promoted_at, "promotedAt")
        seed = {
            "schemaVersion": PROMOTION_EVIDENCE_VERSION,
            "intendedAction": PROMOTION_ACTION,
            "case": {
                "id": _catalog_id(case_id, "case"),
                "messageId": _bounded_text(message_id, "messageId", maximum=160),
                "versionBefore": case_version_before,
                "versionAfter": case_version_before + 1,
                "createdAt": _timestamp(case_created_at, "case.createdAt"),
                "updatedAtBefore": _timestamp(
                    case_updated_at_before, "case.updatedAtBefore"
                ),
                "updatedAtAfter": promotion_time,
            },
            "selection": {
                "clientId": _catalog_id(client_id, "cli"),
                "projectId": _catalog_id(project_id, "prj"),
            },
            "confirmation": {
                "id": confirmation_value,
                "envelopeSha256": _sha256_digest(
                    confirmation_envelope_sha256,
                    "confirmationEnvelopeSha256",
                ),
                "routeHash": _sha256_digest(route_hash, "routeHash"),
                "candidateSnapshotSha256": _sha256_digest(
                    candidate_snapshot_sha256,
                    "candidateSnapshotSha256",
                ),
                "confirmedAt": _timestamp(confirmed_at, "confirmedAt"),
            },
            "actorPrincipal": _actor_principal(actor),
            "promotedAt": promotion_time,
            "evidence": {
                "canonicalPath": path_value,
                "manifestSha256": _sha256_digest(
                    manifest_sha256, "manifestSha256"
                ),
                "sourceSha256": _sha256_digest(
                    manifest.get("sourceSha256"), "sourceSha256"
                ),
                "rawSha256": _sha256_digest(
                    manifest.get("rawSha256"), "rawSha256"
                ),
                "attachmentSha256s": [
                    _sha256_digest(item.get("sha256"), "attachmentSha256")
                    if isinstance(item, dict)
                    else _sha256_digest(None, "attachmentSha256")
                    for item in attachments
                ],
                "manifest": manifest,
            },
        }
        expected_id = _content_id("promotion_", seed)
        if promotion_id is not None and not hmac.compare_digest(
            str(promotion_id), expected_id
        ):
            raise IntakeError("promotion id validation failed")
        return {**seed, "promotionId": expected_id}

    def _validated_promotion_payload(
        self,
        row: sqlite3.Row,
    ) -> dict[str, object]:
        evidence_bytes = self._envelope_bytes(row, "evidence_bytes", "promotion")
        try:
            envelope = json.loads(evidence_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise IntakeError("promotion evidence is unreadable") from error
        if not isinstance(envelope, dict) or _canonical_json(envelope) != evidence_bytes:
            raise IntakeError("promotion evidence is not canonical")
        version = envelope.get("schemaVersion")
        if isinstance(version, int) and version > PROMOTION_EVIDENCE_VERSION:
            raise IntakeError("future promotion evidence is not supported")
        if version != PROMOTION_EVIDENCE_VERSION:
            raise IntakeError("legacy promotion lacks complete canonical evidence")
        evidence_sha256 = _sha256_bytes(evidence_bytes)
        if not hmac.compare_digest(
            str(row["evidence_sha256"] or ""), evidence_sha256
        ):
            raise IntakeError("promotion evidence integrity check failed")
        case = envelope.get("case")
        selection = envelope.get("selection")
        confirmation_ref = envelope.get("confirmation")
        evidence = envelope.get("evidence")
        if not all(
            isinstance(value, dict)
            for value in (case, selection, confirmation_ref, evidence)
        ):
            raise IntakeError("promotion evidence metadata is invalid")
        assert isinstance(case, dict)
        assert isinstance(selection, dict)
        assert isinstance(confirmation_ref, dict)
        assert isinstance(evidence, dict)
        expected = self._build_promotion_evidence(
            promotion_id=envelope.get("promotionId"),
            case_id=case.get("id"),
            message_id=case.get("messageId"),
            case_version_before=case.get("versionBefore"),
            case_created_at=case.get("createdAt"),
            case_updated_at_before=case.get("updatedAtBefore"),
            client_id=selection.get("clientId"),
            project_id=selection.get("projectId"),
            confirmation_id=confirmation_ref.get("id"),
            confirmation_envelope_sha256=confirmation_ref.get("envelopeSha256"),
            route_hash=confirmation_ref.get("routeHash"),
            candidate_snapshot_sha256=confirmation_ref.get(
                "candidateSnapshotSha256"
            ),
            confirmed_at=confirmation_ref.get("confirmedAt"),
            actor=envelope.get("actorPrincipal"),
            promoted_at=envelope.get("promotedAt"),
            canonical_path=evidence.get("canonicalPath"),
            manifest_sha256=evidence.get("manifestSha256"),
            manifest=evidence.get("manifest"),
        )
        if expected != envelope:
            raise IntakeError("promotion evidence metadata mismatch")
        expected_columns = {
            "id": envelope["promotionId"],
            "case_id": case["id"],
            "message_id": case["messageId"],
            "client_id": selection["clientId"],
            "project_id": selection["projectId"],
            "canonical_path": evidence["canonicalPath"],
            "manifest_sha256": evidence["manifestSha256"],
            "route_hash": confirmation_ref["routeHash"],
            "routing_confirmation_id": confirmation_ref["id"],
            "routing_snapshot_sha256": confirmation_ref["envelopeSha256"],
            "created_at": envelope["promotedAt"],
            "confirmation_envelope_sha256": confirmation_ref["envelopeSha256"],
            "case_version": case["versionAfter"],
            "actor": envelope["actorPrincipal"],
            "promoted_at": envelope["promotedAt"],
            "evidence_version": PROMOTION_EVIDENCE_VERSION,
            "action": PROMOTION_ACTION,
            "evidence_sha256": evidence_sha256,
        }
        for column, expected_value in expected_columns.items():
            if row[column] != expected_value:
                raise IntakeError("promotion metadata mismatch")

        confirmation_row = self._db.execute(
            "SELECT * FROM routing_confirmations WHERE id = ?",
            (confirmation_ref["id"],),
        ).fetchone()
        if confirmation_row is None:
            raise IntakeError("promotion confirmation is unavailable")
        confirmation = self._validated_confirmation_payload(confirmation_row)
        if (
            confirmation["caseId"] != case["id"]
            or confirmation["messageId"] != case["messageId"]
            or confirmation["selectedClientId"] != selection["clientId"]
            or confirmation["selectedProjectId"] != selection["projectId"]
            or confirmation["routeHash"] != confirmation_ref["routeHash"]
            or confirmation["candidateSnapshotSha256"]
            != confirmation_ref["candidateSnapshotSha256"]
            or confirmation["envelopeSha256"]
            != confirmation_ref["envelopeSha256"]
            or confirmation["createdAt"] != confirmation_ref["confirmedAt"]
        ):
            raise IntakeError("promotion confirmation binding mismatch")

        manifest = evidence["manifest"]
        assert isinstance(manifest, dict)
        manifest_bindings = {
            "schemaVersion": PROMOTION_MANIFEST_VERSION,
            "caseId": case["id"],
            "caseVersion": case["versionBefore"],
            "messageId": case["messageId"],
            "clientId": selection["clientId"],
            "projectId": selection["projectId"],
            "routeHash": confirmation_ref["routeHash"],
            "candidateSnapshotSha256": confirmation_ref[
                "candidateSnapshotSha256"
            ],
            "routingConfirmationId": confirmation_ref["id"],
            "routingEnvelopeSha256": confirmation_ref["envelopeSha256"],
            "sourceSha256": evidence["sourceSha256"],
            "rawSha256": evidence["rawSha256"],
        }
        for key, expected_value in manifest_bindings.items():
            if manifest.get(key) != expected_value:
                raise IntakeError("promotion manifest binding mismatch")
        confirmation_routing = confirmation["envelope"].get("routing")
        if (
            not isinstance(confirmation_routing, dict)
            or confirmation_routing.get("sourceSha256") != evidence["sourceSha256"]
            or evidence["sourceSha256"] != evidence["rawSha256"]
        ):
            raise IntakeError("promotion source hash binding mismatch")
        message = self._db.execute(
            "SELECT * FROM messages WHERE id = ?", (case["messageId"],)
        ).fetchone()
        attachment_rows = self._db.execute(
            "SELECT * FROM attachments WHERE message_id = ? ORDER BY ordinal",
            (case["messageId"],),
        ).fetchall()
        if message is None:
            raise IntakeError("promotion source message is unavailable")
        message_mirrors = {
            "messageId": message["id"],
            "source": message["source"],
            "mailboxId": message["mailbox_id"],
            "uidValidity": message["uid_validity"],
            "uid": message["uid"],
            "sourceSha256": message["raw_sha256"],
            "rawSha256": message["raw_sha256"],
            "providerMessageKey": message["provider_message_key"],
            "messageIdHeader": message["message_id_header"],
            "receivedAt": message["received_at"],
            "sentAt": message["sent_at"],
            "from": json.loads(message["from_json"]),
            "to": json.loads(message["to_json"]),
            "cc": json.loads(message["cc_json"]),
            "subject": message["subject"],
            "bodyText": message["body_text"],
            "createdAt": message["created_at"],
        }
        for key, current in message_mirrors.items():
            if manifest.get(key) != current:
                raise IntakeError("promotion source metadata mismatch")
        expected_attachments = [
            {
                "id": item["id"],
                "ordinal": item["ordinal"],
                "name": item["original_name"],
                "storedName": item["stored_name"],
                "mimeType": item["mime_type"],
                "disposition": item["disposition"],
                "size": item["size"],
                "sha256": item["sha256"],
                "path": str(
                    Path(str(evidence["canonicalPath"]))
                    / "attachments"
                    / str(item["stored_name"])
                ),
            }
            for item in attachment_rows
        ]
        if manifest.get("attachments") != expected_attachments:
            raise IntakeError("promotion attachment metadata mismatch")
        if manifest.get("routingConfirmationId") != confirmation["id"] or manifest.get(
            "routingEnvelopeSha256"
        ) != confirmation["envelopeSha256"]:
            raise IntakeError("promotion manifest confirmation mismatch")

        manifest_bytes = _canonical_json(manifest)
        if not hmac.compare_digest(
            _sha256_bytes(manifest_bytes), str(evidence["manifestSha256"])
        ):
            raise IntakeError("promotion manifest hash mismatch")
        canonical_path = str(evidence["canonicalPath"])
        if self._read_regular(
            f"{canonical_path}/message.json", str(evidence["manifestSha256"])
        ) != manifest_bytes:
            raise IntakeError("promotion manifest bytes mismatch")
        self._read_regular(
            f"{canonical_path}/original.eml", str(evidence["rawSha256"])
        )
        for attachment in expected_attachments:
            self._read_regular(
                str(attachment["path"]), str(attachment["sha256"])
            )

        current_case = self._db.execute(
            "SELECT * FROM intake_cases WHERE id = ?", (case["id"],)
        ).fetchone()
        if current_case is None:
            raise IntakeError("promotion case is unavailable")
        committed_mirrors = {
            "message_id": case["messageId"],
            "status": "promoted",
            "client_id": selection["clientId"],
            "project_id": selection["projectId"],
            "route_hash": confirmation_ref["routeHash"],
            "routing_confirmation_id": confirmation_ref["id"],
            "routing_snapshot_sha256": confirmation_ref["envelopeSha256"],
            "version": case["versionAfter"],
            "assigned_by": confirmation["actorPrincipal"],
            "promoted_at": envelope["promotedAt"],
        }
        for column, expected_value in committed_mirrors.items():
            if current_case[column] != expected_value:
                raise IntakeError("promotion case pointer mismatch")
        if (
            message["status"] != "promoted"
            or message["project_id"] != selection["projectId"]
            or message["promoted_at"] != envelope["promotedAt"]
        ):
            raise IntakeError("promotion message pointer mismatch")
        intent_id_value = row["intent_id"]
        publication_state = "legacy_committed"
        if intent_id_value is not None:
            intent = self._promotion_intent_by_id(str(intent_id_value))
            if self._promotion_intent_state(intent) != "committed":
                raise IntakeError("promotion intent is not committed")
            intent_promotion = intent.get("promotion")
            if not isinstance(intent_promotion, dict) or (
                intent_promotion.get("id") != envelope["promotionId"]
                or intent_promotion.get("evidenceSha256") != evidence_sha256
                or intent_promotion.get("evidence") != envelope
            ):
                raise IntakeError("promotion intent evidence binding mismatch")
            self._validate_publication_distribution(intent, require_final=True)
            publication_state = "committed"
        return {
            "id": envelope["promotionId"],
            "caseId": case["id"],
            "messageId": case["messageId"],
            "clientId": selection["clientId"],
            "projectId": selection["projectId"],
            "caseVersion": case["versionAfter"],
            "actorPrincipal": envelope["actorPrincipal"],
            "promotedAt": envelope["promotedAt"],
            "canonicalPath": evidence["canonicalPath"],
            "manifestSha256": evidence["manifestSha256"],
            "sourceSha256": evidence["sourceSha256"],
            "rawSha256": evidence["rawSha256"],
            "attachments": manifest["attachments"],
            "manifest": manifest,
            "confirmationId": confirmation_ref["id"],
            "confirmationEnvelopeSha256": confirmation_ref["envelopeSha256"],
            "evidenceSha256": evidence_sha256,
            "intentId": intent_id_value,
            "publicationState": publication_state,
            "intendedAction": envelope["intendedAction"],
            "evidence": envelope,
        }

    def _promotion_for_case(self, case: sqlite3.Row) -> dict[str, object] | None:
        row = self._db.execute(
            "SELECT * FROM promotions WHERE case_id = ?", (case["id"],)
        ).fetchone()
        if row is None:
            return None
        promotion = self._validated_promotion_payload(row)
        if promotion["caseId"] != case["id"] or promotion["messageId"] != case["message_id"]:
            raise IntakeError("promotion case binding mismatch")
        return promotion

    def _validate_integrity_state(self, *, allow_incomplete: bool = False) -> None:
        confirmations = [
            self._validated_confirmation_payload(row)
            for row in self._db.execute(
                "SELECT * FROM routing_confirmations ORDER BY case_id, case_version, id"
            ).fetchall()
        ]
        for confirmation in confirmations:
            case = self._db.execute(
                "SELECT id, message_id FROM intake_cases WHERE id = ?",
                (confirmation["caseId"],),
            ).fetchone()
            if case is None or case["message_id"] != confirmation["messageId"]:
                raise IntakeError("routing confirmation case binding mismatch")

        cases = self._db.execute(
            "SELECT * FROM intake_cases ORDER BY id"
        ).fetchall()
        for case in cases:
            confirmation = self._confirmation_for_case(case)
            promotion = self._promotion_for_case(case)
            if case["status"] == "promoted" and promotion is None:
                raise IntakeError("promoted case lacks immutable promotion evidence")
            if case["status"] != "promoted" and promotion is not None:
                raise IntakeError("unpromoted case has immutable promotion evidence")
            if case["status"] == "needs_routing_review" and confirmation is not None:
                raise IntakeError("unassigned case has immutable confirmation evidence")

        for message in self._db.execute("SELECT * FROM messages ORDER BY id").fetchall():
            promotion = self._db.execute(
                "SELECT * FROM promotions WHERE message_id = ?", (message["id"],)
            ).fetchone()
            if message["status"] == "promoted" and promotion is None:
                raise IntakeError("promoted message lacks immutable promotion evidence")
            if message["status"] != "promoted" and promotion is not None:
                raise IntakeError("unpromoted message has immutable promotion evidence")

        intent_rows = self._db.execute(
            "SELECT * FROM promotion_intents ORDER BY created_at, id"
        ).fetchall()
        intents: dict[str, dict[str, object]] = {}
        states: dict[str, str] = {}
        for row in intent_rows:
            intent = self._validated_promotion_intent(row)
            intent_id = str(intent["intentId"])
            state = self._promotion_intent_state(intent)
            intents[intent_id] = intent
            states[intent_id] = state
            if state == "quarantined":
                raise IntakeError("quarantined promotion intent blocks evidence reads")
            if state in {"prepared", "files_published"}:
                if not allow_incomplete:
                    raise IntakeError("incomplete promotion intent blocks evidence reads")
                self._validate_promotion_intent_bindings(intent, committed=False)
                self._validate_publication_distribution(
                    intent, require_final=state == "files_published"
                )
            elif state == "committed":
                self._validate_promotion_intent_bindings(intent, committed=True)
                self._validate_publication_distribution(intent, require_final=True)
                promotion_row = self._db.execute(
                    "SELECT id FROM promotions WHERE intent_id = ?", (intent_id,)
                ).fetchone()
                queue_row = self._db.execute(
                    "SELECT id FROM evidence_index_queue "
                    "WHERE promotion_intent_id = ?",
                    (intent_id,),
                ).fetchone()
                if promotion_row is None or queue_row is None:
                    raise IntakeError(
                        "committed promotion intent lacks authoritative evidence"
                    )
            elif state == "aborted":
                if self._db.execute(
                    "SELECT 1 FROM promotions WHERE intent_id = ?", (intent_id,)
                ).fetchone() is not None or self._db.execute(
                    "SELECT 1 FROM evidence_index_queue "
                    "WHERE promotion_intent_id = ?",
                    (intent_id,),
                ).fetchone() is not None:
                    raise IntakeError("aborted promotion intent has authoritative evidence")
                publication = intent.get("publication")
                if not isinstance(publication, dict) or any(
                    self._relative_entry_kind(path) != "missing"
                    for path in (
                        publication.get("stagingRoot"),
                        publication.get("finalCanonicalPath"),
                    )
                ):
                    raise IntakeError("aborted promotion intent retains publication bytes")

        for row in self._db.execute(
            "SELECT * FROM evidence_index_queue ORDER BY id"
        ).fetchall():
            intent_id_value = row["promotion_intent_id"]
            if intent_id_value is None:
                if row["promotion_id"] is not None or row["payload_sha256"] is not None:
                    raise IntakeError("legacy index evidence has partial intent metadata")
                legacy_promotion_row = self._db.execute(
                    "SELECT * FROM promotions WHERE case_id = ?", (row["case_id"],)
                ).fetchone()
                if (
                    legacy_promotion_row is None
                    or legacy_promotion_row["intent_id"] is not None
                ):
                    raise IntakeError(
                        "legacy index evidence lacks committed promotion evidence"
                    )
                legacy_promotion = self._validated_promotion_payload(
                    legacy_promotion_row
                )
                if (
                    row["client_id"] != legacy_promotion["clientId"]
                    or row["project_id"] != legacy_promotion["projectId"]
                    or row["source_sha256"] != legacy_promotion["sourceSha256"]
                ):
                    raise IntakeError("legacy index evidence binding mismatch")
                try:
                    legacy_metadata = json.loads(str(row["metadata_json"]))
                except json.JSONDecodeError as error:
                    raise IntakeError("legacy index evidence is unreadable") from error
                if (
                    not isinstance(legacy_metadata, dict)
                    or _canonical_json(legacy_metadata).decode("utf-8").strip()
                    != row["metadata_json"]
                ):
                    raise IntakeError("legacy index evidence is not canonical")
                expected_legacy_metadata = {
                    "tenant_id": "factory-default",
                    "product": "factory",
                    "client_id": legacy_promotion["clientId"],
                    "project_id": legacy_promotion["projectId"],
                    "case_id": legacy_promotion["caseId"],
                    "message_id": legacy_promotion["messageId"],
                    "source_sha256": legacy_promotion["sourceSha256"],
                    "manifest_sha256": legacy_promotion["manifestSha256"],
                    "routing_confirmation_id": legacy_promotion["confirmationId"],
                    "routing_envelope_sha256": legacy_promotion[
                        "confirmationEnvelopeSha256"
                    ],
                    "promotion_id": legacy_promotion["id"],
                    "promotion_evidence_sha256": legacy_promotion[
                        "evidenceSha256"
                    ],
                    "actor_principal": legacy_promotion["actorPrincipal"],
                    "canonical_path": legacy_promotion["canonicalPath"],
                    "evidence_status": "immutable_received",
                }
                if legacy_metadata != expected_legacy_metadata:
                    raise IntakeError("legacy index evidence binding mismatch")
                continue
            intent_id = str(intent_id_value)
            intent = intents.get(intent_id)
            if intent is None or states.get(intent_id) != "committed":
                raise IntakeError("index queue references an uncommitted promotion")
            index = intent.get("index")
            promotion = intent.get("promotion")
            case_snapshot = intent.get("case")
            catalog = intent.get("catalog")
            if not all(
                isinstance(value, dict)
                for value in (index, promotion, case_snapshot, catalog)
            ):
                raise IntakeError("index queue intent metadata is invalid")
            assert isinstance(index, dict)
            assert isinstance(promotion, dict)
            assert isinstance(case_snapshot, dict)
            assert isinstance(catalog, dict)
            client = catalog.get("client")
            project = catalog.get("project")
            if not isinstance(client, dict) or not isinstance(project, dict):
                raise IntakeError("index queue catalog metadata is invalid")
            payload = index.get("payload")
            if not isinstance(payload, dict):
                raise IntakeError("index queue payload is invalid")
            payload_bytes = _canonical_json(payload)
            if (
                row["id"] != index.get("id")
                or row["case_id"] != case_snapshot.get("id")
                or row["client_id"] != client.get("id")
                or row["project_id"] != project.get("id")
                or row["promotion_id"] != promotion.get("id")
                or row["source_sha256"] != payload.get("source_sha256")
                or row["payload_sha256"] != index.get("payloadSha256")
                or row["metadata_json"] != payload_bytes.decode("utf-8").strip()
                or not hmac.compare_digest(
                    _sha256_bytes(payload_bytes), str(row["payload_sha256"])
                )
            ):
                raise IntakeError("index queue committed evidence mismatch")

        recovery_rows = self._db.execute(
            "SELECT * FROM promotion_recovery_records ORDER BY discovered_at, id"
        ).fetchall()
        for row in recovery_rows:
            record = self._validated_promotion_recovery_record(row)
            if self._relative_entry_kind(record["quarantinePath"]) != "directory":
                raise IntakeError("promotion recovery quarantine is unavailable")

        self._validated_audit_records()

    def promote_case(
        self,
        message_id: str,
        *,
        expected_version: object,
        routing_confirmation_id: object,
        routing_snapshot_sha256: object,
        actor: str,
    ) -> dict[str, object]:
        with self._publication_lease():
            self._reconcile_promotion_recovery_records()
            return self._promote_case_under_publication_lease(
                message_id,
                expected_version=expected_version,
                routing_confirmation_id=routing_confirmation_id,
                routing_snapshot_sha256=routing_snapshot_sha256,
                actor=actor,
            )

    def _promote_case_under_publication_lease(
        self,
        message_id: str,
        *,
        expected_version: object,
        routing_confirmation_id: object,
        routing_snapshot_sha256: object,
        actor: str,
    ) -> dict[str, object]:
        principal = _actor_principal(actor)
        if not isinstance(expected_version, int) or expected_version < 1:
            raise IntakeError("expectedVersion must be a positive integer")
        supplied_confirmation_id = str(routing_confirmation_id or "")
        supplied_snapshot_sha256 = str(routing_snapshot_sha256 or "")
        if not re.fullmatch(r"routeconf_[0-9a-f]{64}", supplied_confirmation_id):
            raise IntakeError("routingConfirmationId is invalid")
        if not SHA256_RE.fullmatch(supplied_snapshot_sha256):
            raise IntakeError("routingSnapshotSha256 must be a SHA-256 digest")

        intent_id: str | None = None
        confirmation: dict[str, object] | None = None
        prepared_new_intent = False
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                self._validate_integrity_state(allow_incomplete=True)
                case = self._db.execute(
                    "SELECT * FROM intake_cases WHERE message_id = ?", (message_id,)
                ).fetchone()
                if case is None:
                    raise KeyError(message_id)
                confirmation = self._confirmation_for_case(case)
                if confirmation is None:
                    raise IntakeError("case has no immutable routing confirmation")
                if not hmac.compare_digest(
                    supplied_confirmation_id, str(confirmation["id"])
                ) or not hmac.compare_digest(
                    supplied_snapshot_sha256, str(confirmation["snapshotSha256"])
                ):
                    raise IntakeError(
                        "routing confirmation changed; reload before filing"
                    )

                existing = self._db.execute(
                    "SELECT * FROM promotions WHERE case_id = ?", (case["id"],)
                ).fetchone()
                if existing is not None:
                    promotion = self._validated_promotion_payload(existing)
                    if promotion["actorPrincipal"] != principal:
                        raise IntakeError(
                            "promotion was committed by another operator"
                        )
                    queue = self._db.execute(
                        "SELECT id, status FROM evidence_index_queue WHERE case_id = ?",
                        (case["id"],),
                    ).fetchone()
                    self._db.rollback()
                    result = {
                        "case": self._case_payload(case),
                        "promotion": promotion,
                        "routingConfirmation": confirmation,
                    }
                    if queue is not None:
                        result["indexJob"] = {
                            "id": queue["id"],
                            "status": queue["status"],
                        }
                    return result

                intent_row = self._db.execute(
                    "SELECT * FROM promotion_intents WHERE case_id = ?",
                    (case["id"],),
                ).fetchone()
                if intent_row is not None:
                    intent = self._validated_promotion_intent(intent_row)
                    intent_confirmation = intent["confirmation"]
                    assert isinstance(intent_confirmation, dict)
                    if intent["actorPrincipal"] != principal:
                        raise IntakeError(
                            "promotion was prepared by another operator"
                        )
                    if (
                        intent_confirmation["id"] != supplied_confirmation_id
                        or intent_confirmation["snapshotSha256"]
                        != supplied_snapshot_sha256
                    ):
                        raise IntakeError(
                            "prepared promotion confirmation does not match"
                        )
                    intent_id = str(intent["intentId"])
                    self._db.rollback()
                else:
                    if (
                        case["status"] != "assigned"
                        or not case["client_id"]
                        or not case["project_id"]
                    ):
                        raise IntakeError("case must be assigned before filing")
                    if case["version"] != expected_version:
                        raise IntakeError("case changed; reload before filing")
                    current_routing = self._routing_context_in_transaction(message_id)
                    if not hmac.compare_digest(
                        str(confirmation["routeHash"]),
                        str(current_routing["routeHash"]),
                    ) or not hmac.compare_digest(
                        str(confirmation["candidateSnapshotSha256"]),
                        str(current_routing["candidateSnapshotSha256"]),
                    ):
                        raise IntakeError(
                            "routing evidence changed; review and confirm again before filing"
                        )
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
                        "SELECT * FROM attachments WHERE message_id = ? ORDER BY ordinal",
                        (message_id,),
                    ).fetchall()
                    if client is None or project is None or message is None:
                        raise IntakeError(
                            "assigned catalog records are unavailable"
                        )
                    plan = self._build_promotion_plan(
                        case=case,
                        confirmation=confirmation,
                        client=client,
                        project=project,
                        message=message,
                        attachments=attachments,
                        actor=principal,
                    )
                    self._materialize_promotion_stage(plan)
                    intent = self._insert_promotion_intent(plan)
                    intent_id = str(intent["intentId"])
                    prepared_new_intent = True
                    self._promotion_boundary(
                        "before_prepared_intent_commit", intent_id
                    )
                    self._db.commit()
            except BaseException:
                if self._db.in_transaction:
                    self._db.rollback()
                raise

        assert intent_id is not None
        assert confirmation is not None
        if prepared_new_intent:
            self._promotion_boundary("after_prepared_intent_commit", intent_id)
        self._resume_promotion_intent(intent_id)
        with self._lock:
            intent = self._promotion_intent_by_id(intent_id)
            if self._promotion_intent_state(intent) != "committed":
                raise IntakeError("promotion did not reach committed state")
            updated = self._db.execute(
                "SELECT * FROM intake_cases WHERE message_id = ?", (message_id,)
            ).fetchone()
            if updated is None:
                raise IntakeError("committed promotion case is unavailable")
            promotion = self._promotion_for_case(updated)
            if promotion is None:
                raise IntakeError("committed promotion evidence is unavailable")
            queue = self._db.execute(
                "SELECT id, status FROM evidence_index_queue "
                "WHERE promotion_intent_id = ?",
                (intent_id,),
            ).fetchone()
            if queue is None:
                raise IntakeError("committed promotion index evidence is unavailable")
            return {
                "case": self._case_payload(updated),
                "promotion": promotion,
                "indexJob": {"id": queue["id"], "status": queue["status"]},
                "routingConfirmation": confirmation,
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
            self._validate_integrity_state()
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
                    "SELECT COUNT(*) FROM committed_evidence_index_queue "
                    "WHERE status = 'queued'"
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
