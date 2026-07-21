from __future__ import annotations

import os
import base64
import errno
import hashlib
import json
import multiprocessing
import shutil
import sqlite3
import signal
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import uuid
from email.message import EmailMessage
from email.policy import SMTP
from multiprocessing.connection import Connection
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from unittest.mock import MagicMock, patch

MAIL_DIR = Path(__file__).resolve().parents[1] / "mail-intake"
sys.path.insert(0, str(MAIL_DIR))
ACTOR = "basic:test-operator"

import mail_intake as mail_intake_module  # noqa: E402
mail_module = mail_intake_module
from mail_intake import (  # noqa: E402
    GMAIL_CURSOR_VERSION,
    GMAIL_MAIL_POLICY,
    GMAIL_MAX_PENDING_MESSAGES,
    GMAIL_MAX_RECOVERY_RESTARTS,
    IMAP_MAX_UID,
    INTEGRATED_MAIL_SCHEMA_VERSION,
    MAIL_SCHEMA_VERSION,
    MAX_FETCH_PER_SYNC,
    MAX_RAW_BYTES,
    GmailAdapter,
    GmailConfig,
    ImapConfig,
    IntakeError,
    MailStore,
    EvidenceOrphanLimits,
    ProviderBatch,
    ProviderError,
    ProviderMessage,
    gmail_config_from_env,
    html_to_text,
    imap_config_from_env,
    inspect_evidence_orphans_offline,
    sync_provider_once,
    sync_imap_once,
)
import server as mail_server  # noqa: E402


def connect_mail_database(root: str | Path, *, timeout: float = 5) -> sqlite3.Connection:
    path = Path(root) / "mail.sqlite3"
    database = sqlite3.connect(path, timeout=timeout)
    os.chmod(path, 0o600)
    return database


def database_snapshot(root: str | Path) -> tuple[object, ...]:
    database = sqlite3.connect(Path(root) / "mail.sqlite3")
    try:
        schema = tuple(
            database.execute(
                "SELECT type, name, tbl_name, sql FROM sqlite_master "
                "ORDER BY type, name"
            ).fetchall()
        )
        tables = [
            row[0]
            for row in database.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
        ]
        rows = tuple(
            (
                table,
                tuple(
                    sorted(
                        database.execute(
                            f'SELECT * FROM "{table.replace(chr(34), chr(34) * 2)}"'
                        ).fetchall(),
                        key=repr,
                    )
                ),
            )
            for table in tables
        )
        return int(database.execute("PRAGMA user_version").fetchone()[0]), schema, rows
    finally:
        database.close()


def create_orphan_backup_bundle(
    base: Path,
    data: Path,
    report: dict[str, object],
) -> tuple[Path, Path]:
    report_path = base / "mail-orphans.json"
    report_content = json.dumps(
        report,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    report_path.write_bytes(report_content)
    archive = base / "data.tar.gz"
    with tarfile.open(archive, mode="w:gz") as bundle:
        bundle.add(data, arcname="mail-intake", recursive=True)
        bundle.add(report_path, arcname="mail-orphans.json", recursive=False)
    manifest = base / "manifest.txt"
    manifest.write_text(
        "\n".join(
            (
                f"sha256={hashlib.sha256(archive.read_bytes()).hexdigest()}",
                "mail_sqlite_integrity=ok",
                f"mail_orphan_report_sha256={hashlib.sha256(report_content).hexdigest()}",
            )
        )
        + "\n",
        encoding="utf-8",
    )
    return archive, manifest


def rewrite_mail_schema(root: str | Path, old: str, new: str) -> None:
    path = Path(root) / "mail.sqlite3"
    database = sqlite3.connect(path)
    try:
        dump = "\n".join(database.iterdump())
    finally:
        database.close()
    if old not in dump:
        raise AssertionError(f"schema mutation source not found: {old}")
    for suffix in ("", "-wal", "-shm", "-journal"):
        try:
            Path(f"{path}{suffix}").unlink()
        except FileNotFoundError:
            pass
    database = sqlite3.connect(path)
    try:
        database.executescript(dump.replace(old, new, 1))
        database.execute(f"PRAGMA user_version = {INTEGRATED_MAIL_SCHEMA_VERSION}")
        database.commit()
    finally:
        database.close()
    os.chmod(path, 0o600)


def versioned_gmail_cursor(history_id: str, *, generation: str = "a" * 32) -> str:
    return json.dumps(
        {
            "version": GMAIL_CURSOR_VERSION,
            "mailPolicy": GMAIL_MAIL_POLICY,
            "generation": generation,
            "mode": "history",
            "bootstrapComplete": True,
            "historyId": history_id,
            "restartCount": 0,
            "pageCount": 0,
            "evidenceCount": 0,
        },
        sort_keys=True,
        separators=(",", ":"),
    )


def sample_mail(*, subject: str = "製作依頼 J-204", html_only: bool = False) -> bytes:
    message = EmailMessage()
    message["From"] = "Design Desk <designer@example.jp>"
    message["To"] = "factory@example.test"
    message["Date"] = "Sun, 12 Jul 2026 03:04:05 +0900"
    message["Message-ID"] = "<j-204@example.jp>"
    message["Subject"] = subject
    if html_only:
        message.set_content(
            "<html><style>.secret{display:none}</style><script>steal()</script>"
            "<body><p>板厚は 3.2 mm です。</p></body></html>",
            subtype="html",
        )
    else:
        message.set_content("添付図面を確認してください。\n材質: SUS304\n")
    message.add_attachment(
        b"%PDF-1.4\nfactory drawing\n%%EOF\n",
        maintype="application",
        subtype="pdf",
        filename="../../部品図.pdf",
    )
    return message.as_bytes(policy=SMTP)


def import_message_id(raw: bytes) -> str:
    raw_sha256 = hashlib.sha256(raw).hexdigest()
    dedupe_key = hashlib.sha256(f"import\0{raw_sha256}".encode()).hexdigest()
    return str(
        uuid.uuid5(uuid.NAMESPACE_URL, f"shinrai-factory-mail:{dedupe_key}")
    )


def provider_message_id(source: str, mailbox_id: str, provider_key: str) -> str:
    dedupe_key = hashlib.sha256(
        f"{source}\0{mailbox_id}\0{provider_key}".encode()
    ).hexdigest()
    return str(
        uuid.uuid5(uuid.NAMESPACE_URL, f"shinrai-factory-mail:{dedupe_key}")
    )


def first_attachment_relative(raw: bytes) -> str:
    message_id = import_message_id(raw)
    parsed = mail_intake_module.parse_mail(raw, "2026-07-13T00:00:00Z")
    return str(MailStore._attachment_spec(message_id, parsed.attachments[0])["path"])


def over_attached_mail() -> bytes:
    message = EmailMessage()
    message["From"] = "client@example.test"
    message["To"] = "factory@example.test"
    message["Subject"] = "Too many attachments"
    message.set_content("bounded intake")
    for index in range(33):
        message.add_attachment(
            f"part-{index}".encode(),
            maintype="application",
            subtype="octet-stream",
            filename=f"part-{index}.bin",
        )
    return message.as_bytes(policy=SMTP)


def create_legacy_mail_database(root: str, version: int) -> None:
    """Materialize each released pre-v3 shape with a durable mail row."""
    store = MailStore(root)
    store.close()
    root_path = Path(root)
    for name in (
        "mail.sqlite3",
        "mail.sqlite3-wal",
        "mail.sqlite3-shm",
        "mail.sqlite3-journal",
    ):
        (root_path / name).unlink(missing_ok=True)
    database_path = root_path / "mail.sqlite3"
    database = sqlite3.connect(database_path)
    os.chmod(database_path, 0o600)
    try:
        database.execute("PRAGMA foreign_keys = OFF")
        mail_intake_module._execute_schema(
            database,
            mail_intake_module._MAIL_SCHEMA_V3,
        )
        if version == 0:
            database.executescript(
                """
                DROP TABLE evidence_index_queue;
                DROP TABLE promotions;
                DROP TABLE routing_candidates;
                DROP TABLE intake_cases;
                DROP TABLE project_aliases;
                DROP TABLE projects;
                DROP TABLE client_identities;
                DROP TABLE clients;
                DROP TABLE provider_cursors;
                DROP TABLE imap_unresolved_uids;
                DROP TABLE audit_events;
                DROP TABLE rejections;
                DROP TABLE attachments;
                DROP TABLE messages;
                DROP TABLE mailbox_state;
                CREATE TABLE mailbox_state (
                    mailbox_id TEXT PRIMARY KEY,
                    uid_validity INTEGER,
                    last_uid INTEGER NOT NULL DEFAULT 0,
                    last_sync_at TEXT,
                    last_error TEXT
                );
                CREATE TABLE messages (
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
                CREATE INDEX messages_received_idx ON messages(received_at DESC, id DESC);
                CREATE TABLE attachments (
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
                CREATE TABLE rejections (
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
        elif version in {1, 2}:
            database.executescript(
                """
                DROP TABLE provider_cursors;
                DROP TABLE mailbox_state;
                """
            )
            if version == 1:
                database.executescript(
                    """
                    DROP TABLE imap_unresolved_uids;
                    DROP TABLE intake_cases;
                    CREATE TABLE mailbox_state (
                        mailbox_id TEXT PRIMARY KEY,
                        uid_validity INTEGER,
                        last_uid INTEGER NOT NULL DEFAULT 0,
                        last_sync_at TEXT,
                        last_error TEXT
                    );
                    CREATE TABLE provider_cursors (
                        provider TEXT NOT NULL,
                        account_id TEXT NOT NULL,
                        cursor TEXT,
                        last_sync_at TEXT,
                        last_error TEXT,
                        PRIMARY KEY(provider, account_id)
                    );
                    CREATE TABLE intake_cases (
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
                    """
                )
            else:
                database.executescript(
                    """
                    CREATE TABLE mailbox_state (
                        mailbox_id TEXT PRIMARY KEY,
                        uid_validity INTEGER,
                        last_uid INTEGER NOT NULL DEFAULT 0,
                        cursor_generation INTEGER NOT NULL DEFAULT 0,
                        bootstrap_complete INTEGER NOT NULL DEFAULT 0
                            CHECK(bootstrap_complete IN (0, 1)),
                        last_sync_at TEXT,
                        last_error TEXT
                    );
                    CREATE TABLE provider_cursors (
                        provider TEXT NOT NULL,
                        account_id TEXT NOT NULL,
                        cursor TEXT,
                        last_sync_at TEXT,
                        last_error TEXT,
                        PRIMARY KEY(provider, account_id)
                    );
                    """
                )
        else:
            raise AssertionError(f"unsupported legacy version: {version}")

        message_columns = [
            "id", "dedupe_key", "source", "mailbox_id", "uid_validity", "uid"
        ]
        message_values: list[object] = [
            "legacy-message", "legacy-dedupe", "gmail", "legacy-account", None, None
        ]
        if version != 0:
            message_columns.append("provider_message_key")
            message_values.append("legacy-provider-message")
        message_columns.extend(
            [
                "message_id_header", "raw_sha256", "raw_path", "received_at", "sent_at",
                "from_json", "to_json", "cc_json", "subject", "body_text", "status",
                "project_id", "created_at", "promoted_at",
            ]
        )
        message_values.extend(
            [
                "<legacy@example.test>", "aa", "raw/legacy-message.eml",
                "2026-07-13T00:00:00Z", "2026-07-13T00:00:00Z", "[]", "[]", "[]",
                "Legacy evidence", "preserve this evidence", "new", None,
                "2026-07-13T00:00:00Z", None,
            ]
        )
        placeholders = ", ".join("?" for _ in message_columns)
        database.execute(
            f"INSERT INTO messages ({', '.join(message_columns)}) VALUES ({placeholders})",
            message_values,
        )
        database.execute(
            """
            INSERT INTO attachments (
                id, message_id, ordinal, original_name, stored_name, mime_type,
                disposition, size, sha256, path
            ) VALUES ('legacy-attachment', 'legacy-message', 0, 'drawing.pdf',
                      'drawing.pdf', 'application/pdf', 'attachment', 7, 'bb',
                      'attachments/legacy-attachment.pdf')
            """
        )
        if version in {1, 2}:
            database.execute(
                """
                INSERT INTO provider_cursors (
                    provider, account_id, cursor, last_sync_at, last_error
                ) VALUES ('gmail', 'legacy-account', 'legacy-cursor',
                          '2026-07-13T00:00:00Z', 'legacy failure')
                """
            )
        database.execute(f"PRAGMA user_version = {version}")
        database.commit()
    finally:
        database.close()


def create_released_v3_database(root: str | Path) -> None:
    path = Path(root) / "mail.sqlite3"
    database = sqlite3.connect(path)
    try:
        mail_intake_module._execute_schema(
            database,
            mail_intake_module._MAIL_SCHEMA_V3,
        )
        database.execute(f"PRAGMA user_version = {MAIL_SCHEMA_VERSION}")
        database.commit()
    finally:
        database.close()
    os.chmod(path, 0o600)


def create_current_main_promotion_database(root: str | Path) -> None:
    path = Path(root) / "mail.sqlite3"
    database = sqlite3.connect(path)
    database.row_factory = sqlite3.Row
    released_store = object.__new__(MailStore)
    released_store._db = database
    released_store._lock = threading.RLock()
    released_store._assert_publication_lease_held = lambda: None
    released_store._promotion_migration_boundary = lambda _phase: None
    try:
        MailStore._migrate_promotion_schema(released_store)
    finally:
        database.close()
    os.chmod(path, 0o600)


def assigned_evidence_fixture(temporary: str) -> tuple[MailStore, dict[str, object]]:
    store = MailStore(temporary)
    message = store.ingest(
        sample_mail(subject="RFQ J-204 製作依頼"),
        source="import",
        mailbox_id="manual-import",
    )
    client = store.create_client(
        "Evidence Client",
        identities=[{"kind": "email", "value": "designer@example.jp"}],
        actor=ACTOR,
    )
    project = store.create_project(
        client["id"],
        "J-204 Primary",
        code="J-204",
        aliases=[{"kind": "rfq", "value": "RFQ J-204"}],
        actor=ACTOR,
    )
    other_project = store.create_project(
        client["id"], "Unselected Project", code="ALT-900", actor=ACTOR
    )
    route = store.routing_context(str(message["id"]))
    assigned = store.assign_case(
        str(message["id"]),
        client_id=client["id"],
        project_id=project["id"],
        expected_version=route["case"]["version"],
        route_hash=route["routeHash"],
        candidate_snapshot_sha256=route["candidateSnapshotSha256"],
        actor=ACTOR,
    )
    return store, {
        "message": message,
        "client": client,
        "project": project,
        "otherProject": other_project,
        "route": route,
        "assigned": assigned,
    }

def promoted_evidence_fixture(temporary: str) -> tuple[MailStore, dict[str, object]]:
    store, evidence = assigned_evidence_fixture(temporary)
    assigned = evidence["assigned"]
    message = evidence["message"]
    assert isinstance(assigned, dict)
    assert isinstance(message, dict)
    promoted = store.promote_case(
        str(message["id"]),
        expected_version=assigned["version"],
        routing_confirmation_id=assigned["routingConfirmationId"],
        routing_snapshot_sha256=assigned["routingSnapshotSha256"],
        actor=ACTOR,
    )
    evidence["promoted"] = promoted
    return store, evidence

class FakeImap:
    def __init__(self, messages: dict[int, bytes], *, validity: int = 55) -> None:
        self.messages = messages
        self.validity = validity
        self.calls: list[tuple[object, ...]] = []

    def login(self, username: str, password: str):
        self.calls.append(("LOGIN", username, password))
        return "OK", []

    def select(self, mailbox: str, readonly: bool = False):
        self.calls.append(("SELECT", mailbox, readonly))
        return "OK", [str(len(self.messages)).encode()]

    def response(self, name: str):
        self.calls.append(("RESPONSE", name))
        return "UIDVALIDITY", [str(self.validity).encode()]

    def uid(self, command: str, *args: object):
        self.calls.append(("UID", command, *args))
        if command == "SEARCH":
            if args == (None, "ALL"):
                uids = sorted(self.messages)
            elif len(args) == 3 and args[:2] == (None, "UID"):
                start = int(str(args[2]).split(":", 1)[0])
                uids = [uid for uid in sorted(self.messages) if uid >= start]
            else:
                raise AssertionError(f"unexpected search: {args!r}")
            return "OK", [b" ".join(str(uid).encode() for uid in uids)]
        if command == "FETCH":
            uid = int(str(args[0]))
            expression = args[1]
            raw = self.messages[uid]
            if expression == "(RFC822.SIZE)":
                return "OK", [f"1 (UID {uid} RFC822.SIZE {len(raw)})".encode()]
            if expression == "(RFC822)":
                return "OK", [(f"1 (UID {uid} RFC822 {{{len(raw)}}}".encode(), raw), b")"]
        raise AssertionError(f"unexpected UID command: {command} {args!r}")

    def logout(self):
        self.calls.append(("LOGOUT",))
        return "BYE", []


class OrderedSearchImap(FakeImap):
    def __init__(
        self,
        messages: dict[int, bytes],
        search_order: list[int],
        *,
        validity: int = 55,
    ) -> None:
        super().__init__(messages, validity=validity)
        self.search_order = search_order

    def uid(self, command: str, *args: object):
        if command != "SEARCH":
            return super().uid(command, *args)
        self.calls.append(("UID", command, *args))
        if args == (None, "ALL"):
            uids = self.search_order
        elif len(args) == 3 and args[:2] == (None, "UID"):
            start = int(str(args[2]).split(":", 1)[0])
            uids = [uid for uid in self.search_order if uid >= start]
        else:
            raise AssertionError(f"unexpected search: {args!r}")
        return "OK", [b" ".join(str(uid).encode() for uid in uids)]


class FakeProvider:
    provider = "graph"
    account_id = "graph-account"
    mailbox_label = "factory@example.test"

    def __init__(self, batches: list[ProviderBatch]) -> None:
        self.batches = batches
        self.cursors: list[str | None] = []

    def fetch(self, cursor: str | None) -> ProviderBatch:
        self.cursors.append(cursor)
        return self.batches.pop(0)


class _PipeBlockingProvider:
    provider = "gmail"
    mailbox_label = "factory@example.test"

    def __init__(self, account_id: str, connection: Connection) -> None:
        self.account_id = account_id
        self.connection = connection

    def fetch(self, cursor: str | None) -> ProviderBatch:
        if cursor is None:
            raise AssertionError("blocking provider requires a durable cursor")
        self.connection.send(("blocked", cursor))
        if self.connection.recv() != "release":
            raise AssertionError("blocking provider received an invalid command")
        return ProviderBatch("delta", cursor, [])


def _configure_child_runtime(data_dir: str) -> None:
    provider_keys = (
        "FACTORY_MAIL_GMAIL_ACCESS_TOKEN",
        "FACTORY_MAIL_GMAIL_CLIENT_ID",
        "FACTORY_MAIL_GMAIL_CLIENT_SECRET",
        "FACTORY_MAIL_GMAIL_MAX_RESULTS",
        "FACTORY_MAIL_GMAIL_REFRESH_TOKEN",
        "FACTORY_MAIL_GMAIL_USER",
        "FACTORY_MAIL_IMAP_HOST",
        "FACTORY_MAIL_IMAP_MAILBOX",
        "FACTORY_MAIL_IMAP_PASSWORD",
        "FACTORY_MAIL_IMAP_PORT",
        "FACTORY_MAIL_IMAP_TIMEOUT",
        "FACTORY_MAIL_IMAP_USERNAME",
    )
    for key in provider_keys:
        os.environ.pop(key, None)
    os.environ["FACTORY_MAIL_INTERNAL_TOKEN"] = "test-token"
    os.environ["FACTORY_INDEXER_TOKEN"] = "test-indexer-token"
    os.environ["FACTORY_MAIL_DATA_DIR"] = data_dir
    os.environ["FACTORY_MAIL_SYNC_INTERVAL"] = "300"


def _run_blocked_runtime_sync(
    data_dir: str,
    account_id: str,
    connection: Connection,
) -> None:
    _configure_child_runtime(data_dir)
    runtime: mail_server.IntakeRuntime | None = None
    try:
        runtime = mail_server.IntakeRuntime()
        runtime.gmail = _PipeBlockingProvider(account_id, connection)
        result = runtime.sync()
        connection.send(("done", result["providers"][0]["mode"]))
    except BaseException as error:
        try:
            connection.send(("error", type(error).__name__, str(error)))
        except (BrokenPipeError, EOFError, OSError):
            pass
        raise
    finally:
        if runtime is not None:
            runtime.close()
        connection.close()


def _run_gate_contender(data_dir: str, connection: Connection) -> None:
    store: MailStore | None = None
    try:
        store = MailStore(data_dir)
        connection.send("ready")
        if connection.recv() != "start":
            raise AssertionError("gate contender received an invalid start command")
        with store.sync_gate.exclusive() as acquired:
            connection.send(("result", acquired))
            if acquired and connection.recv() != "release":
                raise AssertionError("gate winner received an invalid release command")
    finally:
        if store is not None:
            store.close()
        connection.close()


def _run_replaced_lockfile_contender(data_dir: str, connection: Connection) -> None:
    """Construct only after the parent replaces the actual data directory."""
    store: MailStore | None = None
    try:
        connection.send("ready")
        if connection.recv() != "start":
            raise AssertionError("replacement contender received an invalid start command")
        store = MailStore(data_dir)
        with store.sync_gate.exclusive() as acquired:
            connection.send(("result", acquired))
    except BaseException as error:
        try:
            connection.send(("error", type(error).__name__, str(error)))
        except (BrokenPipeError, EOFError, OSError):
            pass
    finally:
        if store is not None:
            store.close()
        connection.close()


def _run_forked_mail_store(
    data_dir: str,
    inherited_store: MailStore,
    connection: Connection,
) -> None:
    """Prove that forked children fail before new or inherited SQLite use."""
    original_connect = mail_intake_module.sqlite3.connect

    def forbidden_connect(*args: object, **kwargs: object) -> sqlite3.Connection:
        raise AssertionError("forked child attempted SQLite construction")

    mail_intake_module.sqlite3.connect = forbidden_connect
    operations: list[tuple[str, str, str]] = []
    try:
        for name, operation in (
            ("construct", lambda: MailStore(data_dir)),
            ("inherited-query", inherited_store.status),
            ("inherited-close", inherited_store.close),
        ):
            try:
                operation()
            except IntakeError as error:
                operations.append((name, type(error).__name__, str(error)))
            else:
                operations.append((name, "unexpected-success", ""))
        connection.send(("fork-denied", operations))
    finally:
        mail_intake_module.sqlite3.connect = original_connect
        connection.close()


def _run_guarded_store_action(
    data_dir: str,
    action: str,
    raw: bytes,
    provider_message_key: str,
    connection: Connection,
) -> None:
    store: MailStore | None = None
    try:
        if action != "open":
            store = MailStore(data_dir)
        connection.send("ready")
        if connection.recv() != "start":
            raise AssertionError("guarded store action received an invalid command")
        if action == "open":
            store = MailStore(data_dir)
            result: object = int(store.status()["messageCount"])
        elif action == "read":
            assert store is not None
            result = int(store.status()["messageCount"])
        elif action in {"write", "replay"}:
            assert store is not None
            result = store.ingest(
                raw,
                source="gmail",
                mailbox_id="guarded-account",
                provider_message_key=provider_message_key,
            )
        else:
            raise AssertionError(f"unsupported guarded store action: {action}")
        connection.send(("result", result))
    except BaseException as error:
        try:
            connection.send(("error", type(error).__name__, str(error)))
        except (BrokenPipeError, EOFError, OSError):
            pass
    finally:
        if store is not None:
            try:
                store.close()
            except IntakeError:
                pass
        connection.close()


def _run_replay_repair_boundary(
    data_dir: str,
    raw: bytes,
    provider_message_key: str,
    boundary: str,
    connection: Connection,
) -> None:
    store: MailStore | None = None
    try:
        store = MailStore(data_dir)
        original_boundary = store._repair_boundary
        paused = False

        def pause(phase: str) -> None:
            nonlocal paused
            original_boundary(phase)
            if phase == boundary and not paused:
                paused = True
                connection.send(("boundary", phase))
                if connection.recv() != "continue":
                    raise AssertionError("replay repair received an invalid command")

        store._repair_boundary = pause
        store.ingest(
            raw,
            source="gmail",
            mailbox_id="guarded-account",
            provider_message_key=provider_message_key,
        )
        connection.send(("result", "unexpected-success"))
    except BaseException as error:
        try:
            connection.send(("error", type(error).__name__, str(error)))
        except (BrokenPipeError, EOFError, OSError):
            pass
    finally:
        if store is not None:
            try:
                store.close()
            except IntakeError:
                pass
        connection.close()


def _run_initial_evidence_publish_crash(
    data_dir: str,
    raw: bytes,
    connection: Connection,
) -> None:
    store: MailStore | None = None
    try:
        store = MailStore(data_dir)
        original_boundary = store._initial_evidence_boundary
        paused = False

        def pause(phase: str, relative: str) -> None:
            nonlocal paused
            original_boundary(phase, relative)
            if (
                phase == "publish-parent-synced"
                and relative.startswith("raw/")
                and not paused
            ):
                paused = True
                connection.send(("raw-published-and-synced", relative))
                connection.recv()

        store._initial_evidence_boundary = pause
        store.ingest(raw, source="import", mailbox_id="manual-import")
        connection.send(("result", "unexpected-success"))
    except BaseException as error:
        try:
            connection.send(("error", type(error).__name__, str(error)))
        except (BrokenPipeError, EOFError, OSError):
            pass
        raise
    finally:
        if store is not None:
            try:
                store.close()
            except IntakeError:
                pass
        connection.close()


def _run_initial_evidence_temporary_crash(
    data_dir: str,
    raw: bytes,
    connection: Connection,
) -> None:
    store: MailStore | None = None
    try:
        store = MailStore(data_dir)
        original_boundary = store._initial_evidence_boundary
        paused = False

        def pause(phase: str, relative: str) -> None:
            nonlocal paused
            original_boundary(phase, relative)
            if phase == "temp-synced" and relative.startswith("raw/") and not paused:
                paused = True
                connection.send(("raw-temporary-synced", relative))
                connection.recv()

        store._initial_evidence_boundary = pause
        store.ingest(raw, source="import", mailbox_id="manual-import")
        connection.send(("result", "unexpected-success"))
    except BaseException as error:
        try:
            connection.send(("error", type(error).__name__, str(error)))
        except (BrokenPipeError, EOFError, OSError):
            pass
        raise
    finally:
        if store is not None:
            try:
                store.close()
            except IntakeError:
                pass
        connection.close()


def _run_final_schema_rejection(data_dir: str, connection: Connection) -> None:
    original_validation = MailStore._require_recognized_schema

    def reject_final(store: MailStore, version: int) -> None:
        original_validation(store, version)
        if version == MAIL_SCHEMA_VERSION:
            raise IntakeError("forced subprocess final semantic rejection")

    MailStore._require_recognized_schema = reject_final
    store: MailStore | None = None
    try:
        store = MailStore(data_dir)
        connection.send(("result", "unexpected-success"))
    except BaseException as error:
        connection.send(("error", type(error).__name__, str(error)))
    finally:
        MailStore._require_recognized_schema = original_validation
        if store is not None:
            store.close()
        connection.close()


class GmailAdapterTests(unittest.TestCase):
    def test_persisted_cursor_requires_exact_canonical_shape(self) -> None:
        canonical = versioned_gmail_cursor("200")
        valid_state = json.loads(canonical)

        def serialized(state: dict[str, object]) -> str:
            return json.dumps(
                state,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )

        cases: list[tuple[str, str, str]] = []
        missing = dict(valid_state)
        missing.pop("evidenceCount")
        cases.append(("missing-required", serialized(missing), "invalid"))
        extra = dict(valid_state)
        extra["unexpected"] = False
        cases.append(("extra-key", serialized(extra), "invalid"))
        leading_zero = dict(valid_state)
        leading_zero["historyId"] = "0200"
        cases.append(("leading-zero-history", serialized(leading_zero), "invalid"))
        zero_history = dict(valid_state)
        zero_history["historyId"] = "0"
        cases.append(("zero-history", serialized(zero_history), "invalid"))
        wrong_type = dict(valid_state)
        wrong_type["pageCount"] = "0"
        cases.append(("wrong-type", serialized(wrong_type), "invalid"))
        wrong_mode = dict(valid_state)
        wrong_mode["mode"] = "delta"
        cases.append(("wrong-mode", serialized(wrong_mode), "invalid"))
        wrong_policy = dict(valid_state)
        wrong_policy["mailPolicy"] = "all-mail-bootstrap+inbox-history-v1"
        cases.append(("old-policy", serialized(wrong_policy), "legacy"))
        wrong_version = dict(valid_state)
        wrong_version["version"] = GMAIL_CURSOR_VERSION - 1
        cases.append(("old-version", serialized(wrong_version), "legacy"))
        cases.extend(
            [
                ("truncated-json", canonical[:-1], "legacy"),
                ("noncanonical-whitespace", json.dumps(valid_state, indent=2), "invalid"),
            ]
        )

        self.assertTrue(GmailAdapter.cursor_is_drained(canonical))
        for name, cursor, classification in cases:
            with self.subTest(cursor=name):
                self.assertFalse(GmailAdapter.cursor_is_drained(cursor))
                if classification == "legacy":
                    self.assertIsNone(GmailAdapter._parse_cursor(cursor))
                else:
                    with self.assertRaises(ProviderError):
                        GmailAdapter._parse_cursor(cursor)

    def test_full_partial_and_stale_history_recovery(self) -> None:
        raw_one = sample_mail(subject="Gmail one")
        raw_two = sample_mail(subject="Gmail two")
        calls: list[str] = []
        stale = False

        def transport(method: str, url: str, headers: dict[str, str], body: object):
            del method, headers, body
            calls.append(url)
            if url.endswith("/profile"):
                return 200, {"historyId": "100"}
            if "/history?" in url:
                if stale:
                    raise ProviderError("stale", status=404)
                return 200, {
                    "historyId": "103",
                    "history": [
                        {
                            "messagesAdded": [
                                {"message": {"id": "m2", "labelIds": ["INBOX"]}}
                            ]
                        }
                    ],
                }
            if url.endswith("/messages?maxResults=40"):
                return 200, {"messages": [{"id": "m1"}]}
            if "/messages/m1?format=raw" in url:
                return 200, {
                    "raw": base64.urlsafe_b64encode(raw_one).decode().rstrip("="),
                    "historyId": "101",
                    "internalDate": "1783818245000",
                }
            if "/messages/m2?format=raw" in url:
                return 200, {
                    "raw": base64.urlsafe_b64encode(raw_two).decode().rstrip("="),
                    "historyId": "103",
                    "internalDate": "1783818246000",
                }
            raise AssertionError(url)

        adapter = GmailAdapter(
            GmailConfig("factory@example.test", access_token="token"),
            transport=transport,
        )
        full = adapter.fetch(None)
        full_cursor = json.loads(full.cursor)
        self.assertEqual(full.mode, "full")
        self.assertEqual(full_cursor["version"], GMAIL_CURSOR_VERSION)
        self.assertTrue(full_cursor["bootstrapComplete"])
        self.assertEqual(full_cursor["historyId"], "100")
        self.assertEqual(full.messages[0].raw, raw_one)

        partial = adapter.fetch(full.cursor)
        partial_cursor = json.loads(partial.cursor)
        self.assertEqual(partial.mode, "partial")
        self.assertTrue(partial_cursor["bootstrapComplete"])
        self.assertEqual(partial_cursor["historyId"], "103")
        self.assertEqual(partial.messages[0].key, "m2")

        stale = True
        recovered = adapter.fetch(partial.cursor)
        recovered_cursor = json.loads(recovered.cursor)
        self.assertEqual(recovered.mode, "recovery")
        self.assertIsNotNone(recovered.error)
        self.assertFalse(recovered_cursor["bootstrapComplete"])
        self.assertEqual(recovered_cursor["historyId"], "100")
        restarted = adapter.fetch(recovered.cursor)
        self.assertEqual(restarted.mode, "full")
        self.assertTrue(json.loads(restarted.cursor)["bootstrapComplete"])
        self.assertTrue(any("startHistoryId=103" in url for url in calls))

    def test_bootstrap_paginates_at_the_batch_limit_without_losing_evidence(self) -> None:
        message_ids = [f"m{index}" for index in range(MAX_FETCH_PER_SYNC + 1)]
        raw_messages = {
            message_id: sample_mail(subject=f"Gmail bootstrap {message_id}")
            for message_id in message_ids
        }
        list_queries: list[dict[str, list[str]]] = []

        def transport(method: str, url: str, headers: dict[str, str], body: object):
            del method, headers, body
            if url.endswith("/profile"):
                return 200, {"historyId": "900"}
            if "/messages?" in url:
                query = parse_qs(urlparse(url).query)
                list_queries.append(query)
                if query.get("pageToken") == ["page-2"]:
                    return 200, {"messages": [{"id": message_ids[-1]}]}
                return 200, {
                    "messages": [{"id": message_id} for message_id in message_ids[:-1]],
                    "nextPageToken": "page-2",
                }
            if "/messages/" in url:
                message_id = url.split("/messages/", 1)[1].split("?", 1)[0]
                raw = raw_messages[message_id]
                return 200, {
                    "raw": base64.urlsafe_b64encode(raw).decode().rstrip("="),
                    "historyId": "900",
                    "internalDate": "1783818245000",
                }
            raise AssertionError(url)

        adapter = GmailAdapter(
            GmailConfig(
                "factory@example.test",
                access_token="token",
                max_results=MAX_FETCH_PER_SYNC,
            ),
            transport=transport,
        )
        with tempfile.TemporaryDirectory() as temporary:
            store = MailStore(temporary)
            first = sync_provider_once(store, adapter)
            pending_cursor = store.provider_cursor(adapter.provider, adapter.account_id)
            second = sync_provider_once(store, adapter)
            self.assertEqual(first["messagesSynced"], MAX_FETCH_PER_SYNC)
            self.assertEqual(second["messagesSynced"], 1)
            self.assertEqual(store.status()["messageCount"], MAX_FETCH_PER_SYNC + 1)
            completed_cursor = json.loads(
                str(store.provider_cursor(adapter.provider, adapter.account_id))
            )
            pending_state = json.loads(str(pending_cursor))
            self.assertEqual(completed_cursor["historyId"], "900")
            self.assertTrue(completed_cursor["bootstrapComplete"])
            self.assertFalse(pending_state["bootstrapComplete"])
            self.assertEqual(pending_state["pageToken"], "page-2")
            self.assertEqual(pending_state["generation"], completed_cursor["generation"])
            self.assertEqual(
                [query["maxResults"] for query in list_queries],
                [[str(MAX_FETCH_PER_SYNC)], [str(MAX_FETCH_PER_SYNC)]],
            )
            store.close()

    def test_legacy_cursor_shapes_restart_a_versioned_full_bootstrap(self) -> None:
        legacy_cursors = (
            "100",
            json.dumps({"historyId": "100", "pending": ["legacy-message"]}),
            json.dumps(
                {"mode": "full", "historyId": "100", "pageToken": "legacy-page"}
            ),
        )
        for legacy_cursor in legacy_cursors:
            with self.subTest(cursor=legacy_cursor):
                calls: list[str] = []

                def transport(
                    method: str,
                    url: str,
                    headers: dict[str, str],
                    body: object,
                ):
                    del method, headers, body
                    calls.append(url)
                    if url.endswith("/profile"):
                        return 200, {"historyId": "500"}
                    if "/messages?" in url:
                        return 200, {"messages": []}
                    raise AssertionError(url)

                adapter = GmailAdapter(
                    GmailConfig("factory@example.test", access_token="token"),
                    transport=transport,
                )
                batch = adapter.fetch(legacy_cursor)
                state = json.loads(batch.cursor)
                self.assertEqual(batch.mode, "full")
                self.assertEqual(state["version"], GMAIL_CURSOR_VERSION)
                self.assertTrue(state["bootstrapComplete"])
                self.assertEqual(state["historyId"], "500")
                self.assertFalse(any("/history?" in url for url in calls))

    def test_legacy_gmail_cursor_recovers_sixty_missing_messages(self) -> None:
        message_ids = [f"m{index:03d}" for index in range(1, 101)]
        raw_messages = {
            message_id: sample_mail(subject=f"Legacy Gmail {message_id}")
            for message_id in message_ids
        }
        profile_calls = 0

        def transport(method: str, url: str, headers: dict[str, str], body: object):
            nonlocal profile_calls
            del method, headers, body
            if url.endswith("/profile"):
                profile_calls += 1
                return 200, {"historyId": "500"}
            if "/messages?" in url:
                page_token = parse_qs(urlparse(url).query).get("pageToken")
                if page_token == ["page-2"]:
                    return 200, {
                        "messages": [{"id": value} for value in message_ids[40:80]],
                        "nextPageToken": "page-3",
                    }
                if page_token == ["page-3"]:
                    return 200, {
                        "messages": [{"id": value} for value in message_ids[80:]],
                    }
                return 200, {
                    "messages": [{"id": value} for value in message_ids[:40]],
                    "nextPageToken": "page-2",
                }
            if "/messages/" in url:
                message_id = url.split("/messages/", 1)[1].split("?", 1)[0]
                return 200, {
                    "raw": base64.urlsafe_b64encode(raw_messages[message_id])
                    .decode()
                    .rstrip("="),
                    "historyId": "500",
                    "internalDate": "1783818245000",
                }
            raise AssertionError(url)

        adapter = GmailAdapter(
            GmailConfig("factory@example.test", access_token="token"),
            transport=transport,
        )
        with tempfile.TemporaryDirectory() as temporary:
            store = MailStore(temporary)
            for message_id in message_ids[:40]:
                store.ingest(
                    raw_messages[message_id],
                    source="gmail",
                    mailbox_id=adapter.account_id,
                    provider_message_key=message_id,
                    received_at="2026-07-13T00:00:00Z",
                )
            store.set_provider_cursor(
                adapter.provider,
                adapter.account_id,
                cursor="100",
                error=None,
            )
            results: list[dict[str, object]] = []
            states: list[dict[str, object]] = []
            for _ in range(3):
                results.append(sync_provider_once(store, adapter))
                states.append(
                    json.loads(str(store.provider_cursor(adapter.provider, adapter.account_id)))
                )
            self.assertEqual(profile_calls, 1)
            self.assertEqual(results[0]["duplicates"], 40)
            self.assertEqual(sum(int(result["messagesSynced"]) for result in results), 60)
            self.assertEqual(store.status()["messageCount"], 100)
            self.assertEqual({state["version"] for state in states}, {GMAIL_CURSOR_VERSION})
            self.assertEqual(len({state["generation"] for state in states}), 1)
            self.assertFalse(states[0]["bootstrapComplete"])
            self.assertFalse(states[1]["bootstrapComplete"])
            self.assertTrue(states[2]["bootstrapComplete"])
            self.assertEqual(states[2]["historyId"], "500")
            store.close()

    def test_expired_full_page_tokens_restart_until_a_generation_completes(self) -> None:
        raw_messages = {
            message_id: sample_mail(subject=f"Token recovery {message_id}")
            for message_id in ("m1", "m2", "m3")
        }
        first_page_tokens = ["expired-400", "expired-404", "final-page"]
        profile_calls = 0
        first_page_calls = 0

        def transport(method: str, url: str, headers: dict[str, str], body: object):
            nonlocal profile_calls, first_page_calls
            del method, headers, body
            if url.endswith("/profile"):
                profile_calls += 1
                return 200, {"historyId": str(700 + profile_calls)}
            if "/messages?" in url:
                page_token = parse_qs(urlparse(url).query).get("pageToken")
                if page_token == ["expired-400"]:
                    raise ProviderError("expired page", status=400)
                if page_token == ["expired-404"]:
                    raise ProviderError("expired page", status=404)
                if page_token == ["final-page"]:
                    return 200, {"messages": [{"id": "m3"}]}
                token = first_page_tokens[first_page_calls]
                first_page_calls += 1
                return 200, {
                    "messages": [{"id": "m1"}, {"id": "m2"}],
                    "nextPageToken": token,
                }
            if "/messages/" in url:
                message_id = url.split("/messages/", 1)[1].split("?", 1)[0]
                return 200, {
                    "raw": base64.urlsafe_b64encode(raw_messages[message_id])
                    .decode()
                    .rstrip("="),
                    "historyId": "999",
                    "internalDate": "1783818245000",
                }
            raise AssertionError(url)

        adapter = GmailAdapter(
            GmailConfig("factory@example.test", access_token="token"),
            transport=transport,
        )
        with tempfile.TemporaryDirectory() as temporary:
            store = MailStore(temporary)
            results: list[dict[str, object]] = []
            states: list[dict[str, object]] = []
            errors: list[str] = []
            for _ in range(6):
                try:
                    results.append(sync_provider_once(store, adapter))
                except ProviderError as error:
                    errors.append(str(error))
                states.append(
                    json.loads(str(store.provider_cursor(adapter.provider, adapter.account_id)))
                )
            final_state = states[-1]
            self.assertEqual(profile_calls, 3)
            self.assertEqual(len(errors), 4)
            self.assertTrue(
                all(
                    "reconciliation restart" in error
                    or "previously completed first page" in error
                    for error in errors
                )
            )
            self.assertEqual(sum(int(result["messagesSynced"]) for result in results), 3)
            self.assertEqual(sum(int(result["duplicates"]) for result in results), 0)
            self.assertEqual(store.status()["messageCount"], 3)
            self.assertEqual(len({state["generation"] for state in states}), 3)
            self.assertTrue(all(not state["bootstrapComplete"] for state in states[:-1]))
            self.assertTrue(final_state["bootstrapComplete"])
            self.assertEqual(final_state["historyId"], "703")
            store.close()

    def test_expired_history_page_token_restarts_a_safe_full_bootstrap(self) -> None:
        raw_messages = {
            message_id: sample_mail(subject=f"History recovery {message_id}")
            for message_id in ("m1", "m2")
        }

        def transport(method: str, url: str, headers: dict[str, str], body: object):
            del method, headers, body
            if url.endswith("/profile"):
                return 200, {"historyId": "700"}
            if "/history?" in url:
                page_token = parse_qs(urlparse(url).query).get("pageToken")
                if page_token == ["expired-history"]:
                    raise ProviderError("expired page", status=404)
                return 200, {
                    "historyId": "650",
                    "history": [
                        {
                            "messagesAdded": [
                                {"message": {"id": "m1", "labelIds": ["INBOX"]}}
                            ]
                        }
                    ],
                    "nextPageToken": "expired-history",
                }
            if "/messages?" in url:
                return 200, {"messages": [{"id": "m1"}, {"id": "m2"}]}
            if "/messages/" in url:
                message_id = url.split("/messages/", 1)[1].split("?", 1)[0]
                return 200, {
                    "raw": base64.urlsafe_b64encode(raw_messages[message_id])
                    .decode()
                    .rstrip("="),
                    "historyId": "700",
                    "internalDate": "1783818245000",
                }
            raise AssertionError(url)

        adapter = GmailAdapter(
            GmailConfig("factory@example.test", access_token="token"),
            transport=transport,
        )
        with tempfile.TemporaryDirectory() as temporary:
            store = MailStore(temporary)
            store.set_provider_cursor(
                adapter.provider,
                adapter.account_id,
                cursor=versioned_gmail_cursor("600"),
                error=None,
            )
            first = sync_provider_once(store, adapter)
            with self.assertRaisesRegex(ProviderError, "reconciliation restart"):
                sync_provider_once(store, adapter)
            second = sync_provider_once(store, adapter)
            final_state = json.loads(
                str(store.provider_cursor(adapter.provider, adapter.account_id))
            )
            self.assertEqual(first["messagesSynced"], 1)
            self.assertEqual(second["messagesSynced"], 1)
            self.assertEqual(second["duplicates"], 1)
            self.assertEqual(store.status()["messageCount"], 2)
            self.assertTrue(final_state["bootstrapComplete"])
            self.assertEqual(final_state["historyId"], "700")
            self.assertNotEqual(final_state["generation"], "a" * 32)
            store.close()

    def test_configuration_is_complete_and_read_only_runtime_safe(self) -> None:
        self.assertIsNone(gmail_config_from_env({}))
        with self.assertRaises(IntakeError):
            gmail_config_from_env({"FACTORY_MAIL_GMAIL_USER": "factory@example.test"})
        config = gmail_config_from_env(
            {
                "FACTORY_MAIL_GMAIL_USER": "factory@example.test",
                "FACTORY_MAIL_GMAIL_ACCESS_TOKEN": "test-only",
            }
        )
        assert config is not None
        self.assertTrue(config.account_id.startswith("gmail-"))

    def test_partial_sync_persists_a_bounded_pending_queue_without_loss(self) -> None:
        raw = sample_mail(subject="Pending")

        def transport(method: str, url: str, headers: dict[str, str], body: object):
            del method, headers, body
            if "/history?" in url:
                return 200, {
                    "historyId": "205",
                    "history": [
                        {
                            "messagesAdded": [
                                {"message": {"id": "m1", "labelIds": ["INBOX"]}},
                                {"message": {"id": "m2", "labelIds": ["INBOX"]}},
                            ]
                        }
                    ],
                }
            if "/messages/" in url:
                return 200, {
                    "raw": base64.urlsafe_b64encode(raw).decode().rstrip("="),
                    "historyId": "205",
                    "internalDate": "1783818245000",
                }
            raise AssertionError(url)

        adapter = GmailAdapter(
            GmailConfig("factory@example.test", access_token="token", max_results=1),
            transport=transport,
        )
        first = adapter.fetch(versioned_gmail_cursor("200"))
        self.assertEqual(first.messages[0].key, "m1")
        self.assertTrue(first.cursor.startswith("{"))
        second = adapter.fetch(first.cursor)
        completed = json.loads(second.cursor)
        self.assertEqual(second.mode, "pending")
        self.assertEqual(second.messages[0].key, "m2")
        self.assertTrue(completed["bootstrapComplete"])
        self.assertEqual(completed["historyId"], "205")

    def test_message_added_without_inbox_is_ingested_before_cursor_advance(self) -> None:
        raw_messages = {
            "archived": sample_mail(subject="Skip Inbox delivery"),
            "inbox-label": sample_mail(subject="Added to Inbox"),
        }

        def transport(method: str, url: str, headers: dict[str, str], body: object):
            del method, headers, body
            if "/history?" in url:
                start = parse_qs(urlparse(url).query)["startHistoryId"][0]
                history_id = "501" if start == "500" else "502"
                return 200, {
                    "historyId": history_id,
                    "history": [
                        {
                            "messagesAdded": [
                                {
                                    "message": {
                                        "id": "archived",
                                        "labelIds": ["UNREAD"],
                                    }
                                },
                                {
                                    "message": {
                                        "id": "archived",
                                        "labelIds": ["UNREAD"],
                                    }
                                },
                            ],
                            "labelsAdded": [
                                {
                                    "message": {"id": "inbox-label"},
                                    "labelIds": ["INBOX"],
                                }
                            ]
                            if start == "500"
                            else [],
                        }
                    ],
                }
            if "/messages/" in url:
                message_id = url.split("/messages/", 1)[1].split("?", 1)[0]
                return 200, {
                    "raw": base64.urlsafe_b64encode(raw_messages[message_id])
                    .decode()
                    .rstrip("="),
                    "historyId": "502",
                    "internalDate": "1783818245000",
                }
            raise AssertionError(url)

        adapter = GmailAdapter(
            GmailConfig("factory@example.test", access_token="token"),
            transport=transport,
        )
        with tempfile.TemporaryDirectory() as temporary:
            store = MailStore(temporary)
            store.set_provider_cursor(
                adapter.provider,
                adapter.account_id,
                cursor=versioned_gmail_cursor("500"),
                error=None,
            )
            first = sync_provider_once(store, adapter)
            keys_after_first = {
                row[0]
                for row in store._db.execute(
                    "SELECT provider_message_key FROM messages ORDER BY provider_message_key"
                ).fetchall()
            }
            self.assertEqual(first["messagesSynced"], 2)
            self.assertEqual(keys_after_first, {"archived", "inbox-label"})
            self.assertEqual(
                json.loads(
                    str(store.provider_cursor(adapter.provider, adapter.account_id))
                )["historyId"],
                "501",
            )
            second = sync_provider_once(store, adapter)
            self.assertEqual(second["messagesSynced"], 0)
            self.assertEqual(second["duplicates"], 1)
            self.assertEqual(store.status()["messageCount"], 2)
            self.assertEqual(
                json.loads(
                    str(store.provider_cursor(adapter.provider, adapter.account_id))
                )["historyId"],
                "502",
            )
            store.close()

    def test_perpetual_expired_continuations_become_persistently_unhealthy(self) -> None:
        raw = sample_mail(subject="Perpetual continuation")
        profile_calls = 0
        first_page_calls = 0
        expiration_statuses = [400, 404, 400]

        def transport(method: str, url: str, headers: dict[str, str], body: object):
            nonlocal profile_calls, first_page_calls
            del method, headers, body
            if url.endswith("/profile"):
                profile_calls += 1
                return 200, {"historyId": str(700 + profile_calls)}
            if "/messages?" in url:
                token = parse_qs(urlparse(url).query).get("pageToken")
                if token:
                    status = expiration_statuses[int(token[0].rsplit("-", 1)[1]) - 1]
                    raise ProviderError("expired continuation", status=status)
                first_page_calls += 1
                return 200, {
                    "messages": [{"id": "m1"}],
                    "nextPageToken": f"expired-{first_page_calls}",
                }
            if "/messages/m1?format=raw" in url:
                return 200, {
                    "raw": base64.urlsafe_b64encode(raw).decode().rstrip("="),
                    "historyId": "999",
                    "internalDate": "1783818245000",
                }
            raise AssertionError(url)

        adapter = GmailAdapter(
            GmailConfig("factory@example.test", access_token="token"),
            transport=transport,
        )
        with tempfile.TemporaryDirectory() as temporary:
            store = MailStore(temporary)
            successes: list[dict[str, object]] = []
            errors: list[str] = []
            for _ in range(GMAIL_MAX_RECOVERY_RESTARTS * 2):
                try:
                    successes.append(sync_provider_once(store, adapter))
                except ProviderError as error:
                    errors.append(str(error))
            cursor = str(store.provider_cursor(adapter.provider, adapter.account_id))
            state = json.loads(cursor)
            generation = state["generation"]
            self.assertEqual(profile_calls, GMAIL_MAX_RECOVERY_RESTARTS + 1)
            self.assertEqual(len(successes), 1)
            self.assertEqual(len(errors), GMAIL_MAX_RECOVERY_RESTARTS * 2 - 1)
            self.assertEqual(sum(int(item["messagesSynced"]) for item in successes), 1)
            self.assertEqual(state["mode"], "unhealthy")
            self.assertEqual(state["restartCount"], GMAIL_MAX_RECOVERY_RESTARTS)
            self.assertIn("operator reset required", state["lastError"])
            provider_row = store.status()["providerCursors"][0]
            self.assertIn("unhealthy", provider_row["last_error"])
            self.assertEqual(provider_row["health_status"], "unhealthy")
            self.assertGreaterEqual(provider_row["error_count"], 1)
            with self.assertRaisesRegex(ProviderError, "operator reset required"):
                sync_provider_once(store, adapter)
            self.assertEqual(
                json.loads(
                    str(store.provider_cursor(adapter.provider, adapter.account_id))
                )["generation"],
                generation,
            )
            self.assertEqual(store.status()["messageCount"], 1)
            store.close()

    def test_cyclic_successful_page_tokens_restart_without_advancing_over_evidence(self) -> None:
        raw_messages = {
            message_id: sample_mail(subject=f"Cycle {message_id}")
            for message_id in ("m1", "m2", "m3")
        }
        cycle_seen = False

        def transport(method: str, url: str, headers: dict[str, str], body: object):
            nonlocal cycle_seen
            del method, headers, body
            if url.endswith("/profile"):
                return 200, {"historyId": "800"}
            if "/messages?" in url:
                token = parse_qs(urlparse(url).query).get("pageToken")
                if cycle_seen and not token:
                    return 200, {
                        "messages": [{"id": value} for value in ("m1", "m2", "m3")]
                    }
                if token == ["token-a"]:
                    return 200, {
                        "messages": [{"id": "m2"}],
                        "nextPageToken": "token-b",
                    }
                if token == ["token-b"]:
                    cycle_seen = True
                    return 200, {
                        "messages": [{"id": "m3"}],
                        "nextPageToken": "token-a",
                    }
                return 200, {
                    "messages": [{"id": "m1"}],
                    "nextPageToken": "token-a",
                }
            if "/messages/" in url:
                message_id = url.split("/messages/", 1)[1].split("?", 1)[0]
                return 200, {
                    "raw": base64.urlsafe_b64encode(raw_messages[message_id])
                    .decode()
                    .rstrip("="),
                    "historyId": "800",
                    "internalDate": "1783818245000",
                }
            raise AssertionError(url)

        adapter = GmailAdapter(
            GmailConfig("factory@example.test", access_token="token"),
            transport=transport,
        )
        with tempfile.TemporaryDirectory() as temporary:
            store = MailStore(temporary)
            sync_provider_once(store, adapter)
            sync_provider_once(store, adapter)
            with self.assertRaisesRegex(ProviderError, "cyclic continuation token"):
                sync_provider_once(store, adapter)
            self.assertEqual(store.status()["messageCount"], 2)
            recovery = sync_provider_once(store, adapter)
            self.assertEqual(recovery["messagesSynced"], 1)
            self.assertEqual(recovery["duplicates"], 2)
            state = json.loads(
                str(store.provider_cursor(adapter.provider, adapter.account_id))
            )
            self.assertTrue(state["bootstrapComplete"])
            self.assertEqual(store.status()["messageCount"], 3)
            store.close()

    def test_http_410_continuation_restarts_a_captured_full_reconciliation(self) -> None:
        raw_messages = {
            message_id: sample_mail(subject=f"Gone {message_id}")
            for message_id in ("m1", "m2")
        }
        expired = False
        profile_calls = 0

        def transport(method: str, url: str, headers: dict[str, str], body: object):
            nonlocal expired, profile_calls
            del method, headers, body
            if url.endswith("/profile"):
                profile_calls += 1
                return 200, {"historyId": str(900 + profile_calls)}
            if "/messages?" in url:
                token = parse_qs(urlparse(url).query).get("pageToken")
                if token == ["gone"]:
                    expired = True
                    raise ProviderError("gone", status=410)
                if expired:
                    return 200, {"messages": [{"id": "m1"}, {"id": "m2"}]}
                return 200, {
                    "messages": [{"id": "m1"}],
                    "nextPageToken": "gone",
                }
            if "/messages/" in url:
                message_id = url.split("/messages/", 1)[1].split("?", 1)[0]
                return 200, {
                    "raw": base64.urlsafe_b64encode(raw_messages[message_id])
                    .decode()
                    .rstrip("="),
                    "historyId": "999",
                    "internalDate": "1783818245000",
                }
            raise AssertionError(url)

        adapter = GmailAdapter(
            GmailConfig("factory@example.test", access_token="token"),
            transport=transport,
        )
        with tempfile.TemporaryDirectory() as temporary:
            store = MailStore(temporary)
            sync_provider_once(store, adapter)
            with self.assertRaisesRegex(ProviderError, "HTTP 410"):
                sync_provider_once(store, adapter)
            recovered = sync_provider_once(store, adapter)
            self.assertEqual(profile_calls, 2)
            self.assertEqual(recovered["messagesSynced"], 1)
            self.assertEqual(recovered["duplicates"], 1)
            self.assertEqual(store.status()["messageCount"], 2)
            store.close()

    def test_history_page_with_2001_additions_chunks_across_changing_batch_sizes(self) -> None:
        message_ids = [f"m{index:04d}" for index in range(2001)]
        raw = sample_mail(subject="Large history page")
        history_calls = 0

        def transport(method: str, url: str, headers: dict[str, str], body: object):
            nonlocal history_calls
            del method, headers, body
            if "/history?" in url:
                history_calls += 1
                return 200, {
                    "historyId": "500",
                    "history": [
                        {
                            "messagesAdded": [
                                {"message": {"id": value, "labelIds": ["INBOX"]}}
                                for value in message_ids
                            ]
                        }
                    ],
                }
            if "/messages/" in url:
                return 200, {
                    "raw": base64.urlsafe_b64encode(raw).decode().rstrip("="),
                    "historyId": "500",
                    "internalDate": "1783818245000",
                }
            raise AssertionError(url)

        cursor = versioned_gmail_cursor("400")
        collected: list[str] = []
        batch_sizes = [100, 37, 83]
        for index in range(100):
            adapter = GmailAdapter(
                GmailConfig(
                    "factory@example.test",
                    access_token="token",
                    max_results=batch_sizes[index % len(batch_sizes)],
                ),
                transport=transport,
            )
            batch = adapter.fetch(cursor)
            collected.extend(message.key for message in batch.messages)
            cursor = batch.cursor
            state = json.loads(cursor)
            if state["bootstrapComplete"] and state["historyId"] == "500":
                break
        self.assertEqual(history_calls, 1)
        self.assertEqual(collected, message_ids)
        self.assertEqual(len(set(collected)), 2001)
        self.assertNotIn("pending", json.loads(cursor))

    def test_oversized_history_page_enters_safe_reconciliation_without_ingestion(self) -> None:
        additions = [
            {"message": {"id": f"m{index}", "labelIds": ["INBOX"]}}
            for index in range(GMAIL_MAX_PENDING_MESSAGES + 1)
        ]

        def transport(method: str, url: str, headers: dict[str, str], body: object):
            del method, headers, body
            if "/history?" in url:
                return 200, {"historyId": "600", "history": [{"messagesAdded": additions}]}
            if url.endswith("/profile"):
                return 200, {"historyId": "601"}
            raise AssertionError(url)

        adapter = GmailAdapter(
            GmailConfig("factory@example.test", access_token="token"),
            transport=transport,
        )
        with tempfile.TemporaryDirectory() as temporary:
            store = MailStore(temporary)
            original = versioned_gmail_cursor("500")
            store.set_provider_cursor(
                adapter.provider, adapter.account_id, cursor=original, error=None
            )
            with self.assertRaisesRegex(ProviderError, "bounded evidence queue"):
                sync_provider_once(store, adapter)
            state = json.loads(
                str(store.provider_cursor(adapter.provider, adapter.account_id))
            )
            self.assertEqual(state["mode"], "full")
            self.assertEqual(state["historyId"], "601")
            self.assertEqual(state["restartCount"], 1)
            self.assertEqual(store.status()["messageCount"], 0)
            store.close()

    def test_malformed_full_and_history_collections_preserve_the_frontier(self) -> None:
        def full_transport(
            method: str, url: str, headers: dict[str, str], body: object
        ):
            del method, headers, body
            if url.endswith("/profile"):
                return 200, {"historyId": "700"}
            if "/messages?" in url:
                return 200, {"messages": {"id": "not-a-list"}}
            raise AssertionError(url)

        full_adapter = GmailAdapter(
            GmailConfig("factory@example.test", access_token="token"),
            transport=full_transport,
        )
        with tempfile.TemporaryDirectory() as temporary:
            store = MailStore(temporary)
            store.set_provider_cursor(
                full_adapter.provider,
                full_adapter.account_id,
                cursor="legacy-cursor",
                error=None,
            )
            with self.assertRaisesRegex(ProviderError, "messages collection"):
                sync_provider_once(store, full_adapter)
            self.assertEqual(
                store.provider_cursor(full_adapter.provider, full_adapter.account_id),
                "legacy-cursor",
            )
            self.assertIn("malformed", store.status()["providerCursors"][0]["last_error"])
            store.close()

        malformed_histories: list[object] = [
            {"not": "a list"},
            [None],
            [{"messagesAdded": {"not": "a list"}}],
            [{"messagesAdded": [None]}],
            [
                {
                    "messagesAdded": [
                        {"message": {"id": "m1", "labelIds": "INBOX"}}
                    ]
                }
            ],
            [
                {
                    "labelsAdded": [
                        {"message": {"id": "m1"}, "labelIds": "INBOX"}
                    ]
                }
            ],
        ]
        for malformed in malformed_histories:
            with self.subTest(history=malformed):
                def history_transport(
                    method: str,
                    url: str,
                    headers: dict[str, str],
                    body: object,
                    _malformed: object = malformed,
                ):
                    del method, headers, body
                    if "/history?" in url:
                        return 200, {"historyId": "701", "history": _malformed}
                    raise AssertionError(url)

                adapter = GmailAdapter(
                    GmailConfig("factory@example.test", access_token="token"),
                    transport=history_transport,
                )
                with self.assertRaises(ProviderError):
                    adapter.fetch(versioned_gmail_cursor("700"))

        def malformed_history_transport(
            method: str, url: str, headers: dict[str, str], body: object
        ):
            del method, headers, body
            if "/history?" in url:
                return 200, {"historyId": "701", "history": {"not": "a list"}}
            raise AssertionError(url)

        history_adapter = GmailAdapter(
            GmailConfig("factory@example.test", access_token="token"),
            transport=malformed_history_transport,
        )
        with tempfile.TemporaryDirectory() as temporary:
            store = MailStore(temporary)
            frontier = versioned_gmail_cursor("700")
            store.set_provider_cursor(
                history_adapter.provider,
                history_adapter.account_id,
                cursor=frontier,
                error=None,
            )
            with self.assertRaisesRegex(ProviderError, "history collection"):
                sync_provider_once(store, history_adapter)
            self.assertEqual(
                store.provider_cursor(history_adapter.provider, history_adapter.account_id),
                frontier,
            )
            self.assertEqual(store.status()["messageCount"], 0)
            store.close()

    def test_legacy_all_mail_reconciliation_recovers_archived_evidence_idempotently(self) -> None:
        raw = sample_mail(subject="Archived evidence")
        list_queries: list[dict[str, list[str]]] = []

        def transport(method: str, url: str, headers: dict[str, str], body: object):
            del method, headers, body
            if url.endswith("/profile"):
                return 200, {"historyId": "800"}
            if "/messages?" in url:
                list_queries.append(parse_qs(urlparse(url).query))
                return 200, {"messages": [{"id": "archived-1"}]}
            if "/messages/archived-1?format=raw" in url:
                return 200, {
                    "raw": base64.urlsafe_b64encode(raw).decode().rstrip("="),
                    "historyId": "800",
                    "internalDate": "1783818245000",
                }
            raise AssertionError(url)

        adapter = GmailAdapter(
            GmailConfig("factory@example.test", access_token="token"),
            transport=transport,
        )
        with tempfile.TemporaryDirectory() as temporary:
            store = MailStore(temporary)
            store.ingest(
                raw,
                source="gmail",
                mailbox_id=adapter.account_id,
                provider_message_key="archived-1",
                received_at="2026-07-13T00:00:00Z",
            )
            inbox_only_policy_cursor = json.dumps(
                {
                    "version": GMAIL_CURSOR_VERSION,
                    "mailPolicy": "all-mail-bootstrap+inbox-history-v1",
                    "generation": "b" * 32,
                    "mode": "history",
                    "bootstrapComplete": True,
                    "historyId": "700",
                    "restartCount": 0,
                    "pageCount": 0,
                    "evidenceCount": 0,
                }
            )
            store.set_provider_cursor(
                adapter.provider,
                adapter.account_id,
                cursor=inbox_only_policy_cursor,
                error=None,
            )
            result = sync_provider_once(store, adapter)
            self.assertEqual(result["duplicates"], 1)
            self.assertEqual(result["messagesSynced"], 0)
            self.assertEqual(store.status()["messageCount"], 1)
            self.assertNotIn("labelIds", list_queries[0])
            self.assertEqual(json.loads(result["cursor"])["mailPolicy"], GMAIL_MAIL_POLICY)
            store.close()

    def test_label_added_to_inbox_is_active_evidence_and_deduplicated(self) -> None:
        raw = sample_mail(subject="Activated evidence")

        def transport(method: str, url: str, headers: dict[str, str], body: object):
            del method, headers, body
            if "/history?" in url:
                return 200, {
                    "historyId": "905",
                    "history": [
                        {
                            "messagesAdded": [
                                {"message": {"id": "m1", "labelIds": ["ALL"]}}
                            ],
                            "labelsAdded": [
                                {"message": {"id": "m1"}, "labelIds": ["INBOX"]},
                                {"message": {"id": "m1"}, "labelIds": ["INBOX"]},
                            ],
                        }
                    ],
                }
            if "/messages/m1?format=raw" in url:
                return 200, {
                    "raw": base64.urlsafe_b64encode(raw).decode().rstrip("="),
                    "historyId": "905",
                    "internalDate": "1783818245000",
                }
            raise AssertionError(url)

        adapter = GmailAdapter(
            GmailConfig("factory@example.test", access_token="token"),
            transport=transport,
        )
        batch = adapter.fetch(versioned_gmail_cursor("900"))
        self.assertEqual([message.key for message in batch.messages], ["m1"])
        self.assertEqual(json.loads(batch.cursor)["historyId"], "905")


class ProviderContractTests(unittest.TestCase):
    def test_provider_cursor_advances_only_after_immutable_ingest(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = MailStore(temporary)
            raw = sample_mail()
            provider = FakeProvider(
                [
                    ProviderBatch(
                        "full",
                        "delta-1",
                        [ProviderMessage("graph-message-1", raw, "2026-07-13T00:00:00Z")],
                    ),
                    ProviderBatch(
                        "delta",
                        "delta-2",
                        [ProviderMessage("graph-message-1", raw, "2026-07-13T00:00:00Z")],
                    ),
                ]
            )
            first = sync_provider_once(store, provider)
            second = sync_provider_once(store, provider)
            self.assertEqual(first["messagesSynced"], 1)
            self.assertEqual(second["duplicates"], 1)
            self.assertEqual(provider.cursors, [None, "delta-1"])
            self.assertEqual(store.provider_cursor("graph", "graph-account"), "delta-2")
            store.close()

    def test_provider_cursor_stays_before_unprocessed_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = MailStore(temporary)
            provider = FakeProvider(
                [
                    ProviderBatch(
                        "full",
                        "delta-1",
                        [
                            ProviderMessage("graph-message-1", sample_mail(), "2026-07-13T00:00:00Z"),
                            ProviderMessage("graph-message-2", b"", "2026-07-13T00:01:00Z"),
                        ],
                    )
                ]
            )
            with self.assertRaises(IntakeError):
                sync_provider_once(store, provider)
            self.assertIsNone(store.provider_cursor("graph", "graph-account"))
            self.assertEqual(store.status()["messageCount"], 1)
            store.close()

    def test_provider_key_with_different_bytes_is_corruption_and_preserves_cursor(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = MailStore(temporary)
            first_raw = sample_mail(subject="Original provider evidence")
            changed_raw = sample_mail(subject="Changed provider evidence")
            provider = FakeProvider(
                [
                    ProviderBatch(
                        "full",
                        "delta-1",
                        [
                            ProviderMessage(
                                "graph-message-1", first_raw, "2026-07-13T00:00:00Z"
                            )
                        ],
                    ),
                    ProviderBatch(
                        "delta",
                        "delta-2",
                        [
                            ProviderMessage(
                                "graph-message-1", changed_raw, "2026-07-13T00:01:00Z"
                            )
                        ],
                    ),
                ]
            )
            sync_provider_once(store, provider)
            with self.assertRaisesRegex(IntakeError, "different source bytes"):
                sync_provider_once(store, provider)
            self.assertEqual(store.provider_cursor("graph", "graph-account"), "delta-1")
            self.assertEqual(store.status()["messageCount"], 1)
            audit = store._db.execute(
                "SELECT * FROM audit_events WHERE event_type = 'evidence_replay_corruption'"
            ).fetchall()
            self.assertEqual(len(audit), 1)
            store.close()

    def test_cursor_write_crash_replays_exact_evidence_before_advancing(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = MailStore(temporary)
            raw = sample_mail(subject="Cursor boundary")
            provider = FakeProvider(
                [
                    ProviderBatch(
                        "full",
                        "delta-1",
                        [ProviderMessage("graph-message-1", raw, "2026-07-13T00:00:00Z")],
                    ),
                    ProviderBatch(
                        "full",
                        "delta-1",
                        [ProviderMessage("graph-message-1", raw, "2026-07-13T00:00:00Z")],
                    ),
                ]
            )
            original_set_cursor = store.set_provider_cursor
            failed = False

            def fail_first_cursor_write(
                provider_name: str,
                account_id: str,
                *,
                cursor: str | None,
                error: str | None,
            ) -> None:
                nonlocal failed
                if cursor == "delta-1" and error is None and not failed:
                    failed = True
                    raise OSError("simulated cursor persistence crash")
                original_set_cursor(
                    provider_name,
                    account_id,
                    cursor=cursor,
                    error=error,
                )

            with patch.object(store, "set_provider_cursor", side_effect=fail_first_cursor_write):
                with self.assertRaisesRegex(OSError, "cursor persistence crash"):
                    sync_provider_once(store, provider)
            self.assertIsNone(store.provider_cursor("graph", "graph-account"))
            self.assertEqual(store.status()["messageCount"], 1)
            replay = sync_provider_once(store, provider)
            self.assertEqual(replay["duplicates"], 1)
            self.assertEqual(replay["messagesSynced"], 0)
            self.assertEqual(store.provider_cursor("graph", "graph-account"), "delta-1")
            self.assertEqual(provider.cursors, [None, None])
            store.close()

    def test_repaired_replay_requires_a_clean_retry_before_cursor_advance(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = MailStore(temporary)
            raw = sample_mail(subject="Repair frontier")
            provider = FakeProvider(
                [
                    ProviderBatch(
                        "full",
                        "delta-1",
                        [ProviderMessage("graph-message-1", raw, "2026-07-13T00:00:00Z")],
                    ),
                    ProviderBatch(
                        "delta",
                        "delta-2",
                        [ProviderMessage("graph-message-1", raw, "2026-07-13T00:00:00Z")],
                    ),
                    ProviderBatch(
                        "delta",
                        "delta-2",
                        [ProviderMessage("graph-message-1", raw, "2026-07-13T00:00:00Z")],
                    ),
                ]
            )
            first = sync_provider_once(store, provider)
            message_id = str(store.list_messages()[0]["id"])
            raw_path = Path(temporary) / str(
                store._db.execute(
                    "SELECT raw_path FROM messages WHERE id = ?", (message_id,)
                ).fetchone()[0]
            )
            raw_path.unlink()
            with self.assertRaisesRegex(IntakeError, "repaired.*cursor advance"):
                sync_provider_once(store, provider)
            self.assertEqual(first["messagesSynced"], 1)
            self.assertEqual(store.provider_cursor("graph", "graph-account"), "delta-1")
            self.assertEqual(store.read_raw(message_id), raw)
            clean_retry = sync_provider_once(store, provider)
            self.assertEqual(clean_retry["duplicates"], 1)
            self.assertEqual(store.provider_cursor("graph", "graph-account"), "delta-2")
            store.close()


class MailStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.store = MailStore(self.temporary.name)

    def tearDown(self) -> None:
        self.store.close()
        self.temporary.cleanup()

    def assert_message_not_exposed(
        self, store: MailStore, message_id: str
    ) -> None:
        self.assertEqual(store.list_messages(), [])
        self.assertIsNone(store.get_message(message_id))
        with self.assertRaises(KeyError):
            store.read_raw(message_id)

    def test_invalid_orphan_limits_do_not_register_a_store_runtime(self) -> None:
        active_before = mail_intake_module._MAIL_RUNTIME_ACTIVE_STORES
        with tempfile.TemporaryDirectory() as base_name, patch.dict(
            os.environ,
            {"FACTORY_MAIL_ORPHAN_MAX_COUNT": "not-an-integer"},
        ):
            with self.assertRaisesRegex(IntakeError, "must be an integer"):
                MailStore(base_name)
        self.assertEqual(mail_intake_module._MAIL_RUNTIME_ACTIVE_STORES, active_before)

    def test_preserves_raw_and_content_addressed_attachment(self) -> None:
        raw = sample_mail()
        result = self.store.ingest(raw, source="import", mailbox_id="manual-import")
        self.assertFalse(result["duplicate"])
        self.assertEqual(result["subject"], "製作依頼 J-204")
        self.assertEqual(result["from"], ["designer@example.jp"])
        self.assertEqual(self.store.read_raw(str(result["id"])), raw)

        detail = self.store.get_message(str(result["id"]))
        assert detail is not None
        attachment = detail["attachments"][0]
        self.assertEqual(attachment["name"], "../../部品図.pdf")
        self.assertNotIn("..", attachment["storedName"])
        metadata, content = self.store.read_attachment(
            str(result["id"]), str(attachment["id"])
        )
        self.assertEqual(content, b"%PDF-1.4\nfactory drawing\n%%EOF\n")
        self.assertEqual(metadata["sha256"], attachment["sha256"])

    def test_initial_materialization_fully_writes_and_syncs_immutable_leaves(self) -> None:
        raw = sample_mail(subject="Partial write durability")
        original_write = os.write
        original_fsync = os.fsync
        write_calls = 0
        syncs: list[tuple[str, int]] = []

        def partial_write(descriptor: int, content: bytes) -> int:
            nonlocal write_calls
            write_calls += 1
            return original_write(descriptor, content[:17])

        def record_sync(descriptor: int) -> None:
            descriptor_stat = os.fstat(descriptor)
            kind = "directory" if stat.S_ISDIR(descriptor_stat.st_mode) else "file"
            syncs.append((kind, stat.S_IMODE(descriptor_stat.st_mode)))
            original_fsync(descriptor)

        with patch.object(mail_intake_module.os, "write", side_effect=partial_write), patch.object(
            mail_intake_module.os, "fsync", side_effect=record_sync
        ):
            result = self.store.ingest(
                raw, source="import", mailbox_id="manual-import"
            )

        self.assertGreater(write_calls, 2)
        self.assertIn(("file", 0o600), syncs)
        self.assertIn(("file", 0o400), syncs)
        self.assertGreaterEqual(
            sum(kind == "directory" for kind, _ in syncs),
            4,
        )
        message_id = str(result["id"])
        evidence_paths = [Path(self.temporary.name) / "raw" / f"{message_id}.eml"]
        evidence_paths.extend(
            Path(self.temporary.name) / str(row[0])
            for row in self.store._db.execute(
                "SELECT path FROM attachments WHERE message_id = ?", (message_id,)
            ).fetchall()
        )
        for path in evidence_paths:
            leaf = path.stat()
            self.assertTrue(stat.S_ISREG(leaf.st_mode))
            self.assertEqual(stat.S_IMODE(leaf.st_mode), 0o400)
            self.assertEqual(leaf.st_nlink, 1)
        self.assertEqual(self.store.read_raw(message_id), raw)

    def test_replay_is_idempotent(self) -> None:
        raw = sample_mail()
        first = self.store.ingest(raw, source="import", mailbox_id="manual-import")
        second = self.store.ingest(raw, source="import", mailbox_id="manual-import")
        self.assertEqual(first["id"], second["id"])
        self.assertTrue(second["duplicate"])
        self.assertEqual(self.store.status()["messageCount"], 1)
        self.assertEqual(self.store.status()["needsRoutingCount"], 1)

    @unittest.skipUnless(hasattr(os, "symlink"), "symbolic links are unavailable")
    def test_initial_raw_parent_symlink_fails_closed_without_external_write(self) -> None:
        raw = sample_mail(subject="Coordinator raw parent reproducer")
        with tempfile.TemporaryDirectory() as outside_name:
            outside = Path(outside_name)
            raw_parent = Path(self.temporary.name) / "raw"
            raw_parent.symlink_to(outside, target_is_directory=True)

            with self.assertRaisesRegex(IntakeError, "unavailable|unsafe"):
                self.store.ingest(
                    raw, source="import", mailbox_id="manual-import"
                )

            self.assertEqual(list(outside.iterdir()), [])
            self.assertEqual(self.store.status()["messageCount"], 0)

    @unittest.skipUnless(hasattr(os, "symlink"), "symbolic links are unavailable")
    def test_initial_attachment_parent_and_nested_symlinks_never_escape(self) -> None:
        raw = sample_mail(subject="Attachment parent symlink")
        message_id = import_message_id(raw)
        for variant in ("parent", "nested"):
            with self.subTest(variant=variant), tempfile.TemporaryDirectory() as base_name:
                base = Path(base_name)
                data = base / "data"
                outside = base / "outside"
                outside.mkdir(mode=0o700)
                store = MailStore(data)
                try:
                    attachments = data / "attachments"
                    if variant == "parent":
                        attachments.symlink_to(outside, target_is_directory=True)
                    else:
                        attachments.mkdir(mode=0o700)
                        (attachments / message_id).symlink_to(
                            outside, target_is_directory=True
                        )

                    with self.assertRaisesRegex(IntakeError, "unavailable|unsafe"):
                        store.ingest(
                            raw, source="import", mailbox_id="manual-import"
                        )

                    self.assertEqual(list(outside.iterdir()), [])
                    raw_orphan = data / "raw" / f"{message_id}.eml"
                    self.assertEqual(raw_orphan.read_bytes(), raw)
                    self.assertEqual(stat.S_IMODE(raw_orphan.stat().st_mode), 0o400)
                    self.assertEqual(raw_orphan.stat().st_nlink, 1)
                    self.assertEqual(store.status()["messageCount"], 0)
                    self.assert_message_not_exposed(store, message_id)
                finally:
                    store.close()

    @unittest.skipUnless(hasattr(os, "symlink"), "symbolic links are unavailable")
    def test_initial_raw_and_attachment_leaf_links_are_never_read_or_replaced(self) -> None:
        raw = sample_mail(subject="Unsafe initial evidence leaf")
        message_id = import_message_id(raw)
        attachment_relative = first_attachment_relative(raw)
        for location in ("raw", "attachment"):
            for variant in ("symlink", "hardlink"):
                with self.subTest(
                    location=location, variant=variant
                ), tempfile.TemporaryDirectory() as base_name:
                    base = Path(base_name)
                    data = base / "data"
                    outside = base / f"outside-{location}.bin"
                    outside_content = f"outside-{location}-{variant}".encode()
                    outside.write_bytes(outside_content)
                    outside.chmod(0o400)
                    store = MailStore(data)
                    try:
                        relative = (
                            f"raw/{message_id}.eml"
                            if location == "raw"
                            else attachment_relative
                        )
                        target = data / relative
                        if location == "raw":
                            target.parent.mkdir(mode=0o700)
                        else:
                            (data / "attachments").mkdir(mode=0o700)
                            target.parent.mkdir(mode=0o700)
                        if variant == "symlink":
                            target.symlink_to(outside)
                        else:
                            os.link(outside, target)

                        with self.assertRaisesRegex(
                            IntakeError, "unavailable|unsafe"
                        ):
                            store.ingest(
                                raw,
                                source="import",
                                mailbox_id="manual-import",
                            )

                        self.assertEqual(outside.read_bytes(), outside_content)
                        self.assertTrue(target.exists() or target.is_symlink())
                        if location == "attachment":
                            self.assertEqual(
                                (data / "raw" / f"{message_id}.eml").read_bytes(),
                                raw,
                            )
                        self.assertEqual(store.status()["messageCount"], 0)
                        self.assert_message_not_exposed(store, message_id)
                    finally:
                        store.close()

    def test_initial_raw_parent_rename_recreate_fails_at_each_boundary(self) -> None:
        raw = sample_mail(subject="Raw parent identity race")
        boundaries = (
            "parent-opened",
            "temp-created",
            "publish-parent-synced",
            "database-write-before",
        )
        for boundary in boundaries:
            with self.subTest(boundary=boundary), tempfile.TemporaryDirectory() as base_name:
                data = Path(base_name) / "data"
                store = MailStore(data)
                original_boundary = store._initial_evidence_boundary
                retired = data / f"raw-retired-{boundary}"
                replacement_marker = b"replacement-parent-must-survive"
                mutated = False

                def replace_parent(phase: str, relative: str) -> None:
                    nonlocal mutated
                    original_boundary(phase, relative)
                    if (
                        phase == boundary
                        and relative.startswith("raw/")
                        and not mutated
                    ):
                        mutated = True
                        raw_parent = data / "raw"
                        raw_parent.rename(retired)
                        raw_parent.mkdir(mode=0o700)
                        marker = raw_parent / "replacement-marker"
                        marker.write_bytes(replacement_marker)
                        marker.chmod(0o400)

                store._initial_evidence_boundary = replace_parent
                try:
                    with self.assertRaisesRegex(IntakeError, "identity|unsafe"):
                        store.ingest(
                            raw, source="import", mailbox_id="manual-import"
                        )
                    self.assertTrue(mutated)
                    self.assertEqual(
                        (data / "raw" / "replacement-marker").read_bytes(),
                        replacement_marker,
                    )
                    retained = list(retired.iterdir())
                    if boundary == "parent-opened":
                        self.assertEqual(retained, [])
                    elif boundary == "temp-created":
                        self.assertEqual(len(retained), 1)
                        self.assertTrue(
                            retained[0].name.startswith(
                                mail_intake_module._INITIAL_EVIDENCE_ORPHAN_PREFIX
                            )
                        )
                    else:
                        self.assertEqual(len(retained), 1)
                        self.assertEqual(retained[0].read_bytes(), raw)
                    self.assertEqual(store.status()["messageCount"], 0)
                    self.assert_message_not_exposed(store, import_message_id(raw))
                finally:
                    store.close()

    def test_initial_nested_attachment_parent_rename_recreate_fails_closed(self) -> None:
        raw = sample_mail(subject="Nested attachment identity race")
        attachment_relative = first_attachment_relative(raw)
        with tempfile.TemporaryDirectory() as base_name:
            data = Path(base_name) / "data"
            store = MailStore(data)
            original_boundary = store._initial_evidence_boundary
            nested_parent = data / Path(attachment_relative).parent
            retired = nested_parent.with_name(f"{nested_parent.name}-retired")
            replacement_marker = b"nested-replacement-must-survive"
            mutated = False

            def replace_nested_parent(phase: str, relative: str) -> None:
                nonlocal mutated
                original_boundary(phase, relative)
                if (
                    phase == "parent-opened"
                    and relative == attachment_relative
                    and not mutated
                ):
                    mutated = True
                    nested_parent.rename(retired)
                    nested_parent.mkdir(mode=0o700)
                    marker = nested_parent / "replacement-marker"
                    marker.write_bytes(replacement_marker)
                    marker.chmod(0o400)

            store._initial_evidence_boundary = replace_nested_parent
            try:
                with self.assertRaisesRegex(IntakeError, "identity|unsafe"):
                    store.ingest(
                        raw, source="import", mailbox_id="manual-import"
                    )
                self.assertTrue(mutated)
                self.assertEqual(
                    (nested_parent / "replacement-marker").read_bytes(),
                    replacement_marker,
                )
                self.assertEqual(list(retired.iterdir()), [])
                message_id = import_message_id(raw)
                self.assertEqual(
                    (data / "raw" / f"{message_id}.eml").read_bytes(), raw
                )
                self.assertEqual(store.status()["messageCount"], 0)
                self.assert_message_not_exposed(store, message_id)
            finally:
                store.close()

    def test_existing_initial_leaf_compare_detects_post_open_replacement(self) -> None:
        raw = sample_mail(subject="Existing compare race")
        message_id = import_message_id(raw)
        for boundary in ("existing-opened", "existing-read"):
            with self.subTest(boundary=boundary), tempfile.TemporaryDirectory() as base_name:
                data = Path(base_name) / "data"
                store = MailStore(data)
                raw_parent = data / "raw"
                raw_parent.mkdir(mode=0o700)
                target = raw_parent / f"{message_id}.eml"
                target.write_bytes(raw)
                target.chmod(0o400)
                retired = raw_parent / f"retired-{boundary}.eml"
                replacement = f"replacement-after-{boundary}".encode()
                original_boundary = store._initial_evidence_boundary
                mutated = False

                def replace_existing(phase: str, relative: str) -> None:
                    nonlocal mutated
                    original_boundary(phase, relative)
                    if phase == boundary and not mutated:
                        mutated = True
                        target.rename(retired)
                        target.write_bytes(replacement)
                        target.chmod(0o400)

                store._initial_evidence_boundary = replace_existing
                try:
                    with self.assertRaisesRegex(IntakeError, "unavailable|unsafe"):
                        store.ingest(
                            raw, source="import", mailbox_id="manual-import"
                        )
                    self.assertTrue(mutated)
                    self.assertEqual(target.read_bytes(), replacement)
                    self.assertEqual(retired.read_bytes(), raw)
                    self.assertEqual(store.status()["messageCount"], 0)
                finally:
                    store.close()

    def test_initial_publication_never_calls_unlink(self) -> None:
        raw = sample_mail(subject="No cleanup dependency")
        with patch.object(
            mail_intake_module.os,
            "unlink",
            side_effect=AssertionError("initial intake attempted unlink"),
        ):
            result = self.store.ingest(
                raw, source="import", mailbox_id="manual-import"
            )
        self.assertEqual(self.store.read_raw(str(result["id"])), raw)

    def test_same_uid_temporary_publish_replacement_is_retained_not_exposed(self) -> None:
        raw = sample_mail(subject="Temporary publish replacement")
        message_id = import_message_id(raw)
        raw_parent = Path(self.temporary.name) / "raw"
        target = raw_parent / f"{message_id}.eml"
        retired = raw_parent / "retired-original-temporary"
        replacement = b"same-uid-temporary-replacement"
        original_boundary = self.store._initial_evidence_boundary
        raced = False

        def replace_validated_source(phase: str, relative: str) -> None:
            nonlocal raced
            original_boundary(phase, relative)
            if (
                phase == "publish-source-validated"
                and relative.startswith("raw/")
                and not raced
            ):
                raced = True
                candidates = [
                    path
                    for path in raw_parent.iterdir()
                    if path.name.startswith(
                        mail_intake_module._INITIAL_EVIDENCE_ORPHAN_PREFIX
                    )
                ]
                self.assertEqual(len(candidates), 1)
                candidates[0].rename(retired)
                candidates[0].write_bytes(replacement)
                candidates[0].chmod(0o400)

        self.store._initial_evidence_boundary = replace_validated_source
        with patch.object(
            mail_intake_module.os,
            "unlink",
            side_effect=AssertionError("initial intake attempted unlink"),
        ):
            with self.assertRaisesRegex(IntakeError, "unavailable|unsafe"):
                self.store.ingest(
                    raw, source="import", mailbox_id="manual-import"
                )

        self.assertTrue(raced)
        self.assertEqual(target.read_bytes(), replacement)
        self.assertEqual(retired.read_bytes(), raw)
        self.assertEqual(target.stat().st_nlink, 1)
        self.assertEqual(retired.stat().st_nlink, 1)
        self.assert_message_not_exposed(self.store, message_id)

    def test_lost_publish_race_retains_temporary_and_competing_target(self) -> None:
        raw = sample_mail(subject="Lost no-replace publication")
        message_id = import_message_id(raw)
        for variant in ("exact", "unrelated"):
            with self.subTest(variant=variant), tempfile.TemporaryDirectory() as base_name:
                data = Path(base_name) / "data"
                store = MailStore(data)
                raw_parent = data / "raw"
                target = raw_parent / f"{message_id}.eml"
                competing = raw if variant == "exact" else b"same-uid-competing-target"
                original_boundary = store._initial_evidence_boundary
                raced = False

                def create_competing_target(phase: str, relative: str) -> None:
                    nonlocal raced
                    original_boundary(phase, relative)
                    if (
                        phase == "publish-source-validated"
                        and relative.startswith("raw/")
                        and not raced
                    ):
                        raced = True
                        target.write_bytes(competing)
                        target.chmod(0o400)

                store._initial_evidence_boundary = create_competing_target
                try:
                    with patch.object(
                        mail_intake_module.os,
                        "unlink",
                        side_effect=AssertionError("initial intake attempted unlink"),
                    ):
                        if variant == "exact":
                            result = store.ingest(
                                raw,
                                source="import",
                                mailbox_id="manual-import",
                            )
                        else:
                            with self.assertRaisesRegex(
                                IntakeError, "refusing to replace immutable evidence"
                            ):
                                store.ingest(
                                    raw,
                                    source="import",
                                    mailbox_id="manual-import",
                                )

                    self.assertTrue(raced)
                    self.assertEqual(target.read_bytes(), competing)
                    retained = [
                        path
                        for path in raw_parent.iterdir()
                        if path.name.startswith(
                            mail_intake_module._INITIAL_EVIDENCE_ORPHAN_PREFIX
                        )
                    ]
                    self.assertEqual(len(retained), 1)
                    self.assertEqual(retained[0].read_bytes(), raw)
                    self.assertEqual(stat.S_IMODE(retained[0].stat().st_mode), 0o400)
                    if variant == "exact":
                        self.assertEqual(store.read_raw(str(result["id"])), raw)
                    else:
                        self.assert_message_not_exposed(store, message_id)
                finally:
                    store.close()

    def test_initial_publish_platform_and_offline_orphan_policy_are_explicit(self) -> None:
        expected_platform = (
            "linux-renameat2-production"
            if sys.platform.startswith("linux")
            else "darwin-renameatx_np-test"
        )
        self.assertEqual(
            mail_intake_module._INITIAL_EVIDENCE_PUBLISH_PLATFORM,
            expected_platform,
        )
        policy = mail_intake_module._INITIAL_EVIDENCE_ORPHAN_POLICY
        self.assertIn("never removed online", policy)
        self.assertIn("offline, quiesced", policy)
        self.assertIn("API reads remain database-keyed", policy)

        raw = sample_mail(subject="Unsupported publication platform")
        message_id = import_message_id(raw)
        with patch.object(
            mail_intake_module,
            "_INITIAL_EVIDENCE_PUBLISH_PLATFORM",
            "unsupported",
        ), patch.object(
            mail_intake_module.os,
            "unlink",
            side_effect=AssertionError("initial intake attempted unlink"),
        ):
            with self.assertRaisesRegex(
                IntakeError, "requires Linux renameat2.*Darwin renameatx_np"
            ):
                self.store.ingest(
                    raw, source="import", mailbox_id="manual-import"
                )

        raw_parent = Path(self.temporary.name) / "raw"
        retained = [
            path
            for path in raw_parent.iterdir()
            if path.name.startswith(
                mail_intake_module._INITIAL_EVIDENCE_ORPHAN_PREFIX
            )
        ]
        self.assertEqual(len(retained), 1)
        self.assertEqual(retained[0].read_bytes(), raw)
        self.assert_message_not_exposed(self.store, message_id)

    def test_database_failure_orphans_are_adopted_by_exact_retry(self) -> None:
        raw = sample_mail(subject="Exact orphan adoption")
        message_id = import_message_id(raw)
        attachment_relative = first_attachment_relative(raw)
        original_boundary = self.store._initial_evidence_boundary
        forced = False

        def fail_database_once(phase: str, relative: str) -> None:
            nonlocal forced
            original_boundary(phase, relative)
            if phase == "database-write-before" and not forced:
                forced = True
                raise RuntimeError("forced orphan-producing database failure")

        self.store._initial_evidence_boundary = fail_database_once
        with patch.object(
            mail_intake_module.os,
            "unlink",
            side_effect=AssertionError("initial intake attempted unlink"),
        ):
            with self.assertRaisesRegex(
                RuntimeError, "forced orphan-producing database failure"
            ):
                self.store.ingest(
                    raw, source="import", mailbox_id="manual-import"
                )

        raw_path = Path(self.temporary.name) / "raw" / f"{message_id}.eml"
        attachment_path = Path(self.temporary.name) / attachment_relative
        raw_identity = (raw_path.stat().st_dev, raw_path.stat().st_ino)
        attachment_identity = (
            attachment_path.stat().st_dev,
            attachment_path.stat().st_ino,
        )
        self.assertEqual(raw_path.read_bytes(), raw)
        self.assertEqual(
            attachment_path.read_bytes(),
            b"%PDF-1.4\nfactory drawing\n%%EOF\n",
        )
        self.assert_message_not_exposed(self.store, message_id)

        self.store._initial_evidence_boundary = original_boundary
        with patch.object(
            mail_intake_module.os,
            "unlink",
            side_effect=AssertionError("exact orphan adoption attempted unlink"),
        ):
            result = self.store.ingest(
                raw, source="import", mailbox_id="manual-import"
            )
        self.assertFalse(result["duplicate"])
        self.assertEqual(self.store.read_raw(message_id), raw)
        self.assertEqual(
            (raw_path.stat().st_dev, raw_path.stat().st_ino), raw_identity
        )
        self.assertEqual(
            (attachment_path.stat().st_dev, attachment_path.stat().st_ino),
            attachment_identity,
        )

    def test_exact_retry_adopts_a_byte_identical_hidden_orphan(self) -> None:
        raw = sample_mail(subject="Hidden exact orphan adoption")
        message_id = import_message_id(raw)
        original_boundary = self.store._initial_evidence_boundary
        failed = False

        def fail_after_temporary_sync(phase: str, relative: str) -> None:
            nonlocal failed
            original_boundary(phase, relative)
            if phase == "temp-synced" and relative.startswith("raw/") and not failed:
                failed = True
                raise RuntimeError("forced retained temporary")

        self.store._initial_evidence_boundary = fail_after_temporary_sync
        with self.assertRaisesRegex(RuntimeError, "forced retained temporary"):
            self.store.ingest(raw, source="import", mailbox_id="manual-import")

        raw_parent = Path(self.temporary.name) / "raw"
        hidden = [
            path
            for path in raw_parent.iterdir()
            if path.name.startswith(mail_intake_module._INITIAL_EVIDENCE_ORPHAN_PREFIX)
        ]
        self.assertEqual(len(hidden), 1)
        retained_identity = (hidden[0].stat().st_dev, hidden[0].stat().st_ino)
        self.assertEqual(hidden[0].read_bytes(), raw)
        status = self.store.status()["evidenceOrphans"]
        self.assertEqual(status["hiddenCount"], 1)
        self.assertEqual(status["bytes"], len(raw))

        self.store._initial_evidence_boundary = original_boundary
        with patch.object(
            mail_intake_module.os,
            "unlink",
            side_effect=AssertionError("exact orphan adoption attempted unlink"),
        ):
            result = self.store.ingest(
                raw, source="import", mailbox_id="manual-import"
            )

        target = raw_parent / f"{message_id}.eml"
        self.assertEqual(result["id"], message_id)
        self.assertEqual((target.stat().st_dev, target.stat().st_ino), retained_identity)
        self.assertEqual(target.read_bytes(), raw)
        self.assertEqual(
            [
                path
                for path in raw_parent.iterdir()
                if path.name.startswith(
                    mail_intake_module._INITIAL_EVIDENCE_ORPHAN_PREFIX
                )
            ],
            [],
        )
        self.assertEqual(self.store.status()["evidenceOrphans"]["count"], 0)

    def test_hidden_orphan_adoption_is_scoped_to_the_exact_provider_record(self) -> None:
        raw = sample_mail(subject="Provider-scoped hidden orphan")
        mailbox_id = "graph-account"
        first_key = "provider-record-a"
        second_key = "provider-record-b"
        first_id = provider_message_id("graph", mailbox_id, first_key)
        second_id = provider_message_id("graph", mailbox_id, second_key)
        original_boundary = self.store._initial_evidence_boundary
        failed = False

        def retain_first_record(phase: str, relative: str) -> None:
            nonlocal failed
            original_boundary(phase, relative)
            if phase == "temp-synced" and relative == f"raw/{first_id}.eml" and not failed:
                failed = True
                raise RuntimeError("retain first provider record")

        self.store._initial_evidence_boundary = retain_first_record
        with self.assertRaisesRegex(RuntimeError, "retain first provider record"):
            self.store.ingest(
                raw,
                source="graph",
                mailbox_id=mailbox_id,
                provider_message_key=first_key,
            )

        raw_parent = Path(self.temporary.name) / "raw"
        hidden = [
            path
            for path in raw_parent.iterdir()
            if path.name.startswith(
                mail_intake_module._initial_evidence_orphan_record_prefix(
                    f"raw/{first_id}.eml"
                )
            )
        ]
        self.assertEqual(len(hidden), 1)
        retained_identity = (hidden[0].stat().st_dev, hidden[0].stat().st_ino)

        self.store._initial_evidence_boundary = original_boundary
        second = self.store.ingest(
            raw,
            source="graph",
            mailbox_id=mailbox_id,
            provider_message_key=second_key,
        )
        second_path = raw_parent / f"{second_id}.eml"
        self.assertEqual(second["id"], second_id)
        self.assertNotEqual(
            (second_path.stat().st_dev, second_path.stat().st_ino), retained_identity
        )
        self.assertTrue(hidden[0].exists())

        first = self.store.ingest(
            raw,
            source="graph",
            mailbox_id=mailbox_id,
            provider_message_key=first_key,
        )
        first_path = raw_parent / f"{first_id}.eml"
        self.assertEqual(first["id"], first_id)
        self.assertEqual(
            (first_path.stat().st_dev, first_path.stat().st_ino), retained_identity
        )
        self.assertEqual(self.store.status()["messageCount"], 2)
        self.assertEqual(self.store.status()["evidenceOrphans"]["count"], 0)

    def test_orphan_count_and_bytes_are_bounded_before_new_write(self) -> None:
        limits = EvidenceOrphanLimits(
            max_count=2,
            max_bytes=64 * 1024,
            warning_count=1,
            warning_bytes=1,
            scan_max_entries=20,
            min_free_bytes=0,
        )
        with tempfile.TemporaryDirectory() as base_name:
            store = MailStore(base_name, orphan_limits=limits)
            original_boundary = store._initial_evidence_boundary

            def retain_temporary(phase: str, relative: str) -> None:
                original_boundary(phase, relative)
                if phase == "temp-synced" and relative.startswith("raw/"):
                    raise RuntimeError("retain bounded temporary")

            store._initial_evidence_boundary = retain_temporary
            try:
                for ordinal in range(2):
                    with self.assertRaisesRegex(
                        RuntimeError, "retain bounded temporary"
                    ):
                        store.ingest(
                            sample_mail(subject=f"Bounded orphan {ordinal}"),
                            source="import",
                            mailbox_id="manual-import",
                        )

                status = store.status()["evidenceOrphans"]
                self.assertEqual(status["state"], "blocked")
                self.assertFalse(status["ready"])
                self.assertEqual(status["count"], 2)
                self.assertGreater(status["bytes"], 0)
                self.assertIn("orphan_count_blocked", status["alerts"])
                retained_before = sorted(
                    path.name
                    for path in (Path(base_name) / "raw").iterdir()
                )

                with self.assertRaisesRegex(
                    IntakeError, "orphan capacity is unavailable"
                ):
                    store.ingest(
                        sample_mail(subject="Bounded orphan rejected"),
                        source="import",
                        mailbox_id="manual-import",
                    )
                self.assertEqual(
                    sorted(path.name for path in (Path(base_name) / "raw").iterdir()),
                    retained_before,
                )
                self.assertEqual(store.status()["evidenceOrphans"]["count"], 2)
            finally:
                store.close()

        first_raw = sample_mail(subject="Byte-bounded orphan one")
        byte_limits = EvidenceOrphanLimits(
            max_count=10,
            max_bytes=len(first_raw) + 1,
            warning_count=1,
            warning_bytes=1,
            scan_max_entries=20,
            min_free_bytes=0,
        )
        with tempfile.TemporaryDirectory() as base_name:
            store = MailStore(base_name, orphan_limits=byte_limits)
            original_boundary = store._initial_evidence_boundary

            def retain_first(phase: str, relative: str) -> None:
                original_boundary(phase, relative)
                if phase == "temp-synced" and relative.startswith("raw/"):
                    raise RuntimeError("retain byte-bounded temporary")

            store._initial_evidence_boundary = retain_first
            try:
                with self.assertRaisesRegex(
                    RuntimeError, "retain byte-bounded temporary"
                ):
                    store.ingest(
                        first_raw,
                        source="import",
                        mailbox_id="manual-import",
                    )
                before = store.status()["evidenceOrphans"]
                self.assertEqual(before["bytes"], len(first_raw))
                with self.assertRaisesRegex(
                    IntakeError, "orphan capacity is unavailable"
                ):
                    store.ingest(
                        sample_mail(subject="Byte-bounded orphan two"),
                        source="import",
                        mailbox_id="manual-import",
                    )
                after = store.status()["evidenceOrphans"]
                self.assertEqual(after["count"], 1)
                self.assertEqual(after["bytes"], len(first_raw))
            finally:
                store.close()

    def test_offline_reconcile_requires_quiescence_and_matching_backup(self) -> None:
        raw = sample_mail(subject="Backup-gated offline reconcile")
        message_id = import_message_id(raw)
        original_boundary = self.store._initial_evidence_boundary
        failed = False

        def fail_before_database_write(phase: str, relative: str) -> None:
            nonlocal failed
            original_boundary(phase, relative)
            if phase == "database-write-before" and not failed:
                failed = True
                raise RuntimeError("retain canonical offline orphans")

        self.store._initial_evidence_boundary = fail_before_database_write
        with self.assertRaisesRegex(RuntimeError, "retain canonical offline orphans"):
            self.store.ingest(raw, source="import", mailbox_id="manual-import")
        self.assertEqual(self.store.status()["evidenceOrphans"]["canonicalCount"], 2)

        command = [
            sys.executable,
            str(MAIL_DIR / "orphan_maintenance.py"),
            "inspect",
            "--data-dir",
            self.temporary.name,
        ]
        active = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        )
        self.assertEqual(active.returncode, 2)
        self.assertIn("requires quiescence", active.stderr)

        self.store.close()
        inspected = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        )
        self.assertEqual(inspected.returncode, 0, inspected.stderr)
        report = json.loads(inspected.stdout)
        self.assertEqual(report["format"], "factory-mail-orphan-inventory-v1")
        self.assertEqual(report["evidenceOrphans"]["canonicalCount"], 2)
        self.assertTrue(all(entry["sha256"] for entry in report["entries"]))

        with tempfile.TemporaryDirectory() as backup_name:
            archive, manifest = create_orphan_backup_bundle(
                Path(backup_name),
                Path(self.temporary.name),
                report,
            )
            invalid_manifest = Path(backup_name) / "invalid-manifest.txt"
            report_content = json.dumps(
                report,
                ensure_ascii=True,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
            invalid_manifest.write_text(
                manifest.read_text(encoding="utf-8").replace(
                    "mail_orphan_report_sha256="
                    f"{hashlib.sha256(report_content).hexdigest()}",
                    f"mail_orphan_report_sha256={'0' * 64}",
                ),
                encoding="utf-8",
            )
            refused = subprocess.run(
                [
                    sys.executable,
                    str(MAIL_DIR / "orphan_maintenance.py"),
                    "reconcile",
                    "--data-dir",
                    self.temporary.name,
                    "--backup-archive",
                    str(archive),
                    "--backup-manifest",
                    str(invalid_manifest),
                ],
                check=False,
                capture_output=True,
                text=True,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            )
            self.assertEqual(refused.returncode, 2)
            self.assertIn("inventory hash does not match", refused.stderr)
            retained = inspect_evidence_orphans_offline(
                self.temporary.name,
            )
            self.assertEqual(retained["evidenceOrphans"]["count"], 2)
            reconcile = subprocess.run(
                [
                    sys.executable,
                    str(MAIL_DIR / "orphan_maintenance.py"),
                    "reconcile",
                    "--data-dir",
                    self.temporary.name,
                    "--backup-archive",
                    str(archive),
                    "--backup-manifest",
                    str(manifest),
                ],
                check=False,
                capture_output=True,
                text=True,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            )
        self.assertEqual(reconcile.returncode, 0, reconcile.stderr)
        result = json.loads(reconcile.stdout)
        self.assertTrue(result["backupMatched"])
        self.assertEqual(result["removedCount"], 2)
        self.assertGreater(result["removedBytes"], 0)
        self.assertEqual(result["after"]["evidenceOrphans"]["count"], 0)

        self.store = MailStore(self.temporary.name)
        self.assertEqual(self.store.status()["messageCount"], 0)
        self.assertEqual(self.store.status()["evidenceOrphans"]["count"], 0)
        self.assert_message_not_exposed(self.store, message_id)

    def test_detached_snapshot_normalizes_legacy_read_only_database_modes(self) -> None:
        for mode in (0o640, 0o644):
            with self.subTest(mode=oct(mode)), tempfile.TemporaryDirectory() as temporary:
                store = MailStore(temporary)
                store.close()
                database_path = Path(temporary) / "mail.sqlite3"
                database_path.chmod(mode)

                report = inspect_evidence_orphans_offline(
                    temporary,
                    snapshot_copy=True,
                )

                self.assertEqual(
                    report["format"],
                    "factory-mail-orphan-inventory-v1",
                )
                self.assertEqual(stat.S_IMODE(database_path.stat().st_mode), 0o600)

    def test_detached_snapshot_normalizes_legacy_evidence_directory_modes(self) -> None:
        for mode in (0o750, 0o755):
            with self.subTest(mode=oct(mode)), tempfile.TemporaryDirectory() as temporary:
                store = MailStore(temporary)
                store.close()
                evidence_roots = (
                    Path(temporary) / "raw",
                    Path(temporary) / "attachments",
                )
                for evidence_root in evidence_roots:
                    evidence_root.mkdir(mode=0o700)
                    evidence_root.chmod(mode)

                report = inspect_evidence_orphans_offline(
                    temporary,
                    snapshot_copy=True,
                )

                self.assertEqual(report["evidenceOrphans"]["state"], "clean")
                self.assertEqual(report["evidenceOrphans"]["unsafeCount"], 0)
                for evidence_root in evidence_roots:
                    self.assertEqual(
                        stat.S_IMODE(evidence_root.stat().st_mode),
                        0o700,
                    )

    def test_detached_snapshot_rejects_cross_device_database_before_chmod(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = MailStore(temporary)
            store.close()
            database_path = Path(temporary) / "mail.sqlite3"
            database_path.chmod(0o644)
            database_status = database_path.stat()
            database_identity = (database_status.st_dev, database_status.st_ino)
            foreign_device = database_status.st_dev + 1
            original_fstat = mail_intake_module.os.fstat
            original_stat = mail_intake_module.os.stat

            def on_foreign_device(current: os.stat_result) -> os.stat_result:
                values = list(current)
                values[2] = foreign_device
                return os.stat_result(values)

            def foreign_database_fstat(fd: int) -> os.stat_result:
                current = original_fstat(fd)
                if (
                    stat.S_ISREG(current.st_mode)
                    and (current.st_dev, current.st_ino) == database_identity
                ):
                    return on_foreign_device(current)
                return current

            def foreign_database_stat(*args: object, **kwargs: object) -> os.stat_result:
                current = original_stat(*args, **kwargs)
                if (
                    stat.S_ISREG(current.st_mode)
                    and (current.st_dev, current.st_ino) == database_identity
                ):
                    return on_foreign_device(current)
                return current

            with (
                patch.object(
                    mail_intake_module.os,
                    "fstat",
                    side_effect=foreign_database_fstat,
                ),
                patch.object(
                    mail_intake_module.os,
                    "stat",
                    side_effect=foreign_database_stat,
                ),
            ):
                with self.assertRaisesRegex(
                    IntakeError,
                    "offline mail database is unsafe",
                ):
                    inspect_evidence_orphans_offline(
                        temporary,
                        snapshot_copy=True,
                    )

            self.assertEqual(stat.S_IMODE(database_path.stat().st_mode), 0o644)

    def test_offline_reconcile_rejects_backup_after_catalog_state_changes(self) -> None:
        raw = sample_mail(subject="Full database backup binding")
        original_boundary = self.store._initial_evidence_boundary
        failed = False

        def retain_orphans(phase: str, relative: str) -> None:
            nonlocal failed
            original_boundary(phase, relative)
            if phase == "database-write-before" and not failed:
                failed = True
                raise RuntimeError("retain full-state fingerprint orphans")

        self.store._initial_evidence_boundary = retain_orphans
        with self.assertRaisesRegex(
            RuntimeError, "retain full-state fingerprint orphans"
        ):
            self.store.ingest(raw, source="import", mailbox_id="manual-import")
        self.store.close()

        backup_report = inspect_evidence_orphans_offline(self.temporary.name)
        self.assertEqual(backup_report["evidenceOrphans"]["count"], 2)
        self.assertEqual(
            backup_report["databaseFingerprintAlgorithm"],
            mail_intake_module._MAIL_DATABASE_FINGERPRINT_ALGORITHM,
        )

        self.store = MailStore(self.temporary.name)
        self.store.create_client("Catalog mutation after backup", actor=ACTOR)
        self.store.close()

        with self.assertRaisesRegex(
            IntakeError, "does not match the quiesced data volume"
        ):
            mail_intake_module.reconcile_evidence_orphans_offline(
                self.temporary.name,
                backup_report,
            )
        current = inspect_evidence_orphans_offline(self.temporary.name)
        self.assertNotEqual(
            current["databaseFingerprint"], backup_report["databaseFingerprint"]
        )
        self.assertEqual(current["evidenceOrphans"]["count"], 2)
        self.store = MailStore(self.temporary.name)

    def test_final_validation_rejects_path_swap_during_descriptor_read(self) -> None:
        raw = sample_mail(subject="Final descriptor read TOCTOU")
        message_id = import_message_id(raw)
        raw_parent = Path(self.temporary.name) / "raw"
        target = raw_parent / f"{message_id}.eml"
        retired = raw_parent / "retired-final-read.eml"
        replacement = b"replacement-after-final-descriptor-read"
        original_boundary = self.store._initial_evidence_boundary
        original_read = self.store._read_initial_evidence_descriptor
        at_commit_boundary = False
        replaced = False

        def observe_boundary(phase: str, relative: str) -> None:
            nonlocal at_commit_boundary
            original_boundary(phase, relative)
            if phase == "database-commit-before":
                at_commit_boundary = True

        def replace_after_read(descriptor: int) -> bytes:
            nonlocal replaced
            content = original_read(descriptor)
            if at_commit_boundary and not replaced:
                replaced = True
                target.rename(retired)
                target.write_bytes(replacement)
                target.chmod(0o400)
            return content

        self.store._initial_evidence_boundary = observe_boundary
        self.store._read_initial_evidence_descriptor = replace_after_read
        with self.assertRaisesRegex(IntakeError, "unavailable or unsafe"):
            self.store.ingest(raw, source="import", mailbox_id="manual-import")

        self.assertTrue(replaced)
        self.assertEqual(target.read_bytes(), replacement)
        self.assertEqual(retired.read_bytes(), raw)
        self.assertEqual(self.store.status()["messageCount"], 0)
        self.assert_message_not_exposed(self.store, message_id)

    def test_initial_rollback_never_unlinks_a_replacement_leaf(self) -> None:
        raw = sample_mail(subject="Rollback cleanup race")
        message_id = import_message_id(raw)
        raw_relative = f"raw/{message_id}.eml"
        attachment_relative = first_attachment_relative(raw)
        attachment_content = b"%PDF-1.4\nfactory drawing\n%%EOF\n"
        for location, target_relative, expected_content in (
            ("raw", raw_relative, raw),
            ("attachment", attachment_relative, attachment_content),
        ):
            with self.subTest(location=location), tempfile.TemporaryDirectory() as base_name:
                data = Path(base_name) / "data"
                store = MailStore(data)
                original_boundary = store._initial_evidence_boundary
                original_orphan_boundary = store._initial_evidence_orphan_boundary
                replacement = f"same-uid-{location}-replacement".encode()
                retired = data / Path(target_relative).parent / "retired-created"
                forced_failure = False
                raced_retention = False

                def fail_database(phase: str, relative: str) -> None:
                    nonlocal forced_failure
                    original_boundary(phase, relative)
                    if phase == "database-write-before" and not forced_failure:
                        forced_failure = True
                        raise RuntimeError("forced database boundary failure")

                def replace_after_failure(phase: str, relative: str) -> None:
                    nonlocal raced_retention
                    original_orphan_boundary(phase, relative)
                    if (
                        phase == "database-failure-retain-before-close"
                        and relative == target_relative
                        and not raced_retention
                    ):
                        raced_retention = True
                        target = data / relative
                        target.rename(retired)
                        target.write_bytes(replacement)
                        target.chmod(0o400)

                store._initial_evidence_boundary = fail_database
                store._initial_evidence_orphan_boundary = replace_after_failure
                try:
                    with patch.object(
                        mail_intake_module.os,
                        "unlink",
                        side_effect=AssertionError("initial intake attempted unlink"),
                    ):
                        with self.assertRaisesRegex(
                            RuntimeError, "forced database boundary failure"
                        ):
                            store.ingest(
                                raw,
                                source="import",
                                mailbox_id="manual-import",
                            )

                    target = data / target_relative
                    self.assertTrue(forced_failure)
                    self.assertTrue(raced_retention)
                    self.assertEqual(target.read_bytes(), replacement)
                    self.assertEqual(retired.read_bytes(), expected_content)
                    self.assertEqual(store.status()["messageCount"], 0)
                    self.assert_message_not_exposed(store, message_id)
                finally:
                    store.close()

    def test_sigkill_after_raw_publish_preserves_replayable_durable_leaf(self) -> None:
        raw = sample_mail(subject="Initial publish crash durability")
        message_id = import_message_id(raw)
        self.store.close()
        context = multiprocessing.get_context("spawn")
        parent_connection, child_connection = context.Pipe()
        process = context.Process(
            target=_run_initial_evidence_publish_crash,
            args=(self.temporary.name, raw, child_connection),
        )
        try:
            process.start()
            child_connection.close()
            self.assertTrue(parent_connection.poll(15))
            self.assertEqual(
                parent_connection.recv(),
                ("raw-published-and-synced", f"raw/{message_id}.eml"),
            )
            process.kill()
            process.join(timeout=10)
            self.assertFalse(process.is_alive())
            self.assertEqual(process.exitcode, -signal.SIGKILL)

            raw_path = Path(self.temporary.name) / "raw" / f"{message_id}.eml"
            raw_stat = raw_path.stat()
            self.assertTrue(stat.S_ISREG(raw_stat.st_mode))
            self.assertEqual(stat.S_IMODE(raw_stat.st_mode), 0o400)
            self.assertEqual(raw_stat.st_nlink, 1)
            self.assertEqual(raw_path.read_bytes(), raw)
            self.assertEqual(
                [
                    path
                    for path in raw_path.parent.iterdir()
                    if path.name.startswith(
                        mail_intake_module._INITIAL_EVIDENCE_ORPHAN_PREFIX
                    )
                ],
                [],
            )

            self.store = MailStore(self.temporary.name)
            result = self.store.ingest(
                raw, source="import", mailbox_id="manual-import"
            )
            self.assertFalse(result["duplicate"])
            self.assertEqual(self.store.read_raw(message_id), raw)
            self.assertEqual(self.store.status()["messageCount"], 1)
        finally:
            if process.is_alive():
                process.kill()
                process.join(timeout=10)
            parent_connection.close()
            if process.exitcode is not None:
                process.close()
            if self.store._closed:
                self.store = MailStore(self.temporary.name)

    def test_sigkill_after_temporary_sync_is_adopted_by_exact_retry(self) -> None:
        raw = sample_mail(subject="Temporary crash exact retry")
        message_id = import_message_id(raw)
        self.store.close()
        context = multiprocessing.get_context("spawn")
        parent_connection, child_connection = context.Pipe()
        process = context.Process(
            target=_run_initial_evidence_temporary_crash,
            args=(self.temporary.name, raw, child_connection),
        )
        try:
            process.start()
            child_connection.close()
            self.assertTrue(parent_connection.poll(15))
            self.assertEqual(
                parent_connection.recv(),
                ("raw-temporary-synced", f"raw/{message_id}.eml"),
            )
            process.kill()
            process.join(timeout=10)
            self.assertFalse(process.is_alive())
            self.assertEqual(process.exitcode, -signal.SIGKILL)

            raw_parent = Path(self.temporary.name) / "raw"
            hidden = [
                path
                for path in raw_parent.iterdir()
                if path.name.startswith(
                    mail_intake_module._INITIAL_EVIDENCE_ORPHAN_PREFIX
                )
            ]
            self.assertEqual(len(hidden), 1)
            retained_identity = (hidden[0].stat().st_dev, hidden[0].stat().st_ino)
            self.assertEqual(hidden[0].read_bytes(), raw)

            self.store = MailStore(self.temporary.name)
            result = self.store.ingest(
                raw, source="import", mailbox_id="manual-import"
            )
            target = raw_parent / f"{message_id}.eml"
            self.assertEqual(result["id"], message_id)
            self.assertEqual(
                (target.stat().st_dev, target.stat().st_ino), retained_identity
            )
            self.assertEqual(self.store.status()["evidenceOrphans"]["count"], 0)
        finally:
            if process.is_alive():
                process.kill()
                process.join(timeout=10)
            parent_connection.close()
            if process.exitcode is not None:
                process.close()
            if self.store._closed:
                self.store = MailStore(self.temporary.name)

    def test_volume_gate_coordinates_store_instances_in_one_process(self) -> None:
        for descriptor in (
            self.store._data_fd,
            self.store._database_fd,
            self.store.sync_gate._state.runtime_fd,
            self.store.sync_gate._state.runtime_binding_fd,
            self.store.sync_gate._state.anchor_fd,
            self.store.sync_gate._state.intent_fd,
            self.store.sync_gate._state.readiness_fd,
        ):
            self.assertFalse(os.get_inheritable(descriptor))
        second_store = MailStore(self.temporary.name)
        try:
            with self.store.sync_gate.exclusive() as first_acquired:
                self.assertTrue(first_acquired)
                self.assertTrue(second_store.sync_gate.sync_in_progress())
                with second_store.sync_gate.exclusive() as second_acquired:
                    self.assertFalse(second_acquired)
                with second_store.sync_gate.snapshot() as snapshot_acquired:
                    self.assertFalse(snapshot_acquired)
            self.assertFalse(second_store.sync_gate.sync_in_progress())
            with second_store.sync_gate.snapshot() as snapshot_acquired:
                self.assertTrue(snapshot_acquired)
        finally:
            second_store.close()

        def descriptor_count() -> int:
            return len(os.listdir("/dev/fd"))

        baseline_descriptors = descriptor_count()
        for round_number in range(6):
            with self.subTest(close_retry_round=round_number), tempfile.TemporaryDirectory() as root:
                store = MailStore(root)
                state = store.sync_gate._state
                key = store.sync_gate._key
                descriptor = state.fd
                references = state.references
                lease_started = threading.Event()
                release_lease = threading.Event()
                status_done = threading.Event()
                errors: list[BaseException] = []
                status_results: list[int] = []

                def hold_lease() -> None:
                    try:
                        with store.sync_gate.exclusive() as acquired:
                            if not acquired:
                                raise AssertionError("test lease was unexpectedly contended")
                            lease_started.set()
                            if not release_lease.wait(timeout=10):
                                raise AssertionError("timed out holding the mail sync lease")
                    except BaseException as error:
                        errors.append(error)

                def read_status() -> None:
                    try:
                        status_results.append(int(store.status()["messageCount"]))
                    except BaseException as error:
                        errors.append(error)
                    finally:
                        status_done.set()

                holder = threading.Thread(target=hold_lease)
                reader = threading.Thread(target=read_status)
                holder.start()
                try:
                    self.assertTrue(lease_started.wait(timeout=5))
                    with self.assertRaisesRegex(IntakeError, "cannot close an active mail sync gate"):
                        store.close()
                    self.assertFalse(store._closed)
                    self.assertFalse(store.sync_gate._closed)
                    self.assertIs(mail_intake_module._SYNC_GATE_REGISTRY[key], state)
                    self.assertEqual(state.references, references)
                    os.fstat(descriptor)
                    reader.start()
                    self.assertFalse(status_done.wait(timeout=0.1))

                    release_lease.set()
                    holder.join(timeout=5)
                    reader.join(timeout=5)
                    self.assertFalse(holder.is_alive())
                    self.assertFalse(reader.is_alive())
                    self.assertEqual(errors, [])
                    self.assertEqual(status_results, [0])

                    store.close()
                    self.assertTrue(store._closed)
                    self.assertTrue(store.sync_gate._closed)
                    self.assertNotIn(key, mail_intake_module._SYNC_GATE_REGISTRY)
                    with self.assertRaises(OSError):
                        os.fstat(descriptor)
                    store.close()
                finally:
                    release_lease.set()
                    holder.join(timeout=5)
                    if reader.ident is not None:
                        reader.join(timeout=5)
                    if not store._closed:
                        store.close()
        self.assertLessEqual(descriptor_count(), baseline_descriptors)

    @unittest.skipUnless(hasattr(os, "symlink"), "symbolic links are unavailable")
    def test_sync_gate_fails_closed_for_unsafe_or_unavailable_directories(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root)
            target = directory / "target"
            target.mkdir()
            unsafe_root = directory / "mail-data"
            unsafe_root.symlink_to(target, target_is_directory=True)
            with self.assertRaisesRegex(IntakeError, "mail data directory is unsafe"):
                MailStore(unsafe_root)

        with tempfile.TemporaryDirectory() as root:
            directory = Path(root)
            real_parent = directory / "real-parent"
            real_parent.mkdir(mode=0o700)
            alias = directory / "parent-alias"
            alias.symlink_to(real_parent, target_is_directory=True)
            with self.assertRaisesRegex(IntakeError, "parent directory is unsafe"):
                MailStore(alias / "mail-data")

        with tempfile.TemporaryDirectory() as root:
            original_open = mail_intake_module.os.open
            open_attempted = False

            def failed_open(path: object, *args: object, **kwargs: object) -> int:
                nonlocal open_attempted
                if not open_attempted:
                    open_attempted = True
                    raise OSError(5, "simulated sync gate I/O failure")
                return original_open(path, *args, **kwargs)

            with patch.object(
                mail_intake_module.os, "open", side_effect=failed_open
            ):
                with self.assertRaises(IntakeError):
                    MailStore(root)

        with tempfile.TemporaryDirectory() as root:
            with patch.object(mail_intake_module.os, "O_DIRECTORY", None):
                with self.assertRaisesRegex(IntakeError, "single-host POSIX"):
                    MailStore(root)

    def test_mail_store_normalizes_an_existing_owned_volume_leaf(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            data = Path(root) / "mail-data"
            data.mkdir(mode=0o755)
            os.chmod(data, 0o755)
            store = MailStore(data)
            try:
                self.assertEqual(stat.S_IMODE(data.stat().st_mode), 0o700)
            finally:
                store.close()

    def test_runtime_directory_replacement_cannot_create_a_second_gate_domain(self) -> None:
        with tempfile.TemporaryDirectory() as parent:
            parent_path = Path(parent)
            data = parent_path / "mail-data"
            store = MailStore(data)
            runtime_root = store.sync_gate._state.runtime_root
            retired = parent_path / "runtime-retired"
            runtime_root.rename(retired)
            runtime_root.mkdir(mode=0o700)
            try:
                with self.assertRaisesRegex(IntakeError, "runtime directory identity drift"):
                    MailStore(data)
                with self.assertRaisesRegex(IntakeError, "runtime.*unsafe|identity drift"):
                    with store.sync_gate.exclusive():
                        self.fail("the holder must reject a replaced runtime directory")
                self.assertEqual(list(runtime_root.iterdir()), [])
            finally:
                store.close()

    def test_sync_gate_revalidates_directory_after_flock(self) -> None:
        original_flock = mail_intake_module.fcntl.flock
        changed_mode = False

        def change_directory_mode_after_lock(fd: int, operation: int) -> object:
            nonlocal changed_mode
            result = original_flock(fd, operation)
            if (
                not changed_mode
                and operation & mail_intake_module.fcntl.LOCK_EX
                and operation & mail_intake_module.fcntl.LOCK_NB
            ):
                os.chmod(self.temporary.name, 0o755)
                changed_mode = True
            return result

        try:
            with patch.object(
                mail_intake_module.fcntl,
                "flock",
                side_effect=change_directory_mode_after_lock,
            ):
                with self.assertRaisesRegex(IntakeError, "directory is unsafe"):
                    with self.store.sync_gate.exclusive():
                        self.fail("post-acquire directory validation must fail")
        finally:
            os.chmod(self.temporary.name, 0o700)
        self.assertTrue(changed_mode)

    def test_data_directory_rename_recreate_cannot_split_the_stable_gate(self) -> None:
        with tempfile.TemporaryDirectory() as parent:
            data_dir = Path(parent) / "mail-data"
            data_dir.mkdir(mode=0o700)
            store = MailStore(data_dir)
            retired = Path(parent) / "mail-data-retired"
            context = multiprocessing.get_context("spawn")
            parent_connection, child_connection = context.Pipe()
            process = context.Process(
                target=_run_replaced_lockfile_contender,
                args=(str(data_dir), child_connection),
            )
            try:
                process.start()
                child_connection.close()
                self.assertTrue(parent_connection.poll(15))
                self.assertEqual(parent_connection.recv(), "ready")

                with self.assertRaisesRegex(IntakeError, "directory identity drift"):
                    with store.sync_gate.exclusive() as acquired:
                        self.assertTrue(acquired)
                        os.rename(data_dir, retired)
                        data_dir.mkdir(mode=0o700)
                        parent_connection.send("start")
                        self.assertTrue(parent_connection.poll(15))
                        self.assertEqual(
                            parent_connection.recv(),
                            ("error", "IntakeError", "mail data directory identity drift"),
                        )

                process.join(timeout=10)
                self.assertFalse(process.is_alive())
                self.assertEqual(process.exitcode, 0)
            finally:
                if process.is_alive():
                    process.kill()
                    process.join(timeout=10)
                parent_connection.close()
                if process.exitcode is not None:
                    process.close()
                store.close()

    def test_every_store_operation_and_initialization_share_one_process_gate(self) -> None:
        context = multiprocessing.get_context("spawn")
        raw = sample_mail(subject="Guard every store path")
        for action in ("open", "read", "write", "replay"):
            with self.subTest(action=action), tempfile.TemporaryDirectory() as parent:
                root = Path(parent) / "data"
                store = MailStore(root)
                provider_key = f"guarded-{action}"
                if action == "replay":
                    first = store.ingest(
                        raw,
                        source="gmail",
                        mailbox_id="guarded-account",
                        provider_message_key=provider_key,
                    )
                    message = store._db.execute(
                        "SELECT raw_path FROM messages WHERE id = ?", (first["id"],)
                    ).fetchone()
                    assert message is not None
                    (root / str(message["raw_path"])).unlink()

                parent_connection, child_connection = context.Pipe()
                process = context.Process(
                    target=_run_guarded_store_action,
                    args=(str(root), action, raw, provider_key, child_connection),
                )
                try:
                    process.start()
                    child_connection.close()
                    self.assertTrue(parent_connection.poll(15))
                    self.assertEqual(parent_connection.recv(), "ready")
                    with store._lock:
                        parent_connection.send("start")
                        self.assertFalse(parent_connection.poll(0.15))
                    self.assertTrue(parent_connection.poll(15))
                    event = parent_connection.recv()
                    if action == "replay":
                        self.assertEqual(event[0:2], ("error", "EvidenceReplayRequired"))
                    else:
                        self.assertEqual(event[0], "result")
                    process.join(timeout=10)
                    self.assertFalse(process.is_alive())
                    self.assertEqual(process.exitcode, 0)
                finally:
                    if process.is_alive():
                        process.kill()
                        process.join(timeout=10)
                    parent_connection.close()
                    if process.exitcode is not None:
                        process.close()
                    store.close()

    def test_recreated_lock_path_cannot_bypass_a_real_store_operation(self) -> None:
        context = multiprocessing.get_context("spawn")
        with tempfile.TemporaryDirectory() as temporary:
            store = MailStore(temporary)
            runtime_root = store.sync_gate._state.runtime_root
            parent_connection, child_connection = context.Pipe()
            process = context.Process(
                target=_run_guarded_store_action,
                args=(temporary, "read", b"unused", "unused", child_connection),
            )
            try:
                process.start()
                child_connection.close()
                self.assertTrue(parent_connection.poll(15))
                self.assertEqual(parent_connection.recv(), "ready")
                with self.assertRaisesRegex(IntakeError, "unsafe|identity drift"):
                    with store._lock:
                        for name in (
                            mail_intake_module._SYNC_GATE_INTENT_FILE,
                            mail_intake_module._SYNC_GATE_READINESS_FILE,
                        ):
                            path = runtime_root / name
                            path.unlink()
                            descriptor = os.open(
                                path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600
                            )
                            os.close(descriptor)
                        parent_connection.send("start")
                        self.assertTrue(parent_connection.poll(15))
                        event = parent_connection.recv()
                        self.assertEqual(event[0:2], ("error", "IntakeError"))
                        self.assertIn("identity drift", event[2])
                process.join(timeout=10)
                self.assertFalse(process.is_alive())
                self.assertEqual(process.exitcode, 0)
            finally:
                if process.is_alive():
                    process.kill()
                    process.join(timeout=10)
                parent_connection.close()
                if process.exitcode is not None:
                    process.close()
                store.close()

    def test_subprocess_replay_repair_rejects_recreated_data_directory(self) -> None:
        context = multiprocessing.get_context("spawn")
        raw = sample_mail(subject="Subprocess replay boundary")
        for boundary in ("file-replace-before", "database-commit-before"):
            with self.subTest(boundary=boundary), tempfile.TemporaryDirectory() as parent:
                parent_path = Path(parent)
                root = parent_path / "data"
                retired = parent_path / "retired"
                provider_key = f"replay-{boundary}"
                store = MailStore(root)
                first = store.ingest(
                    raw,
                    source="gmail",
                    mailbox_id="guarded-account",
                    provider_message_key=provider_key,
                )
                message = store._db.execute(
                    "SELECT raw_path FROM messages WHERE id = ?", (first["id"],)
                ).fetchone()
                assert message is not None
                (root / str(message["raw_path"])).unlink()
                store.close()

                parent_connection, child_connection = context.Pipe()
                process = context.Process(
                    target=_run_replay_repair_boundary,
                    args=(
                        str(root),
                        raw,
                        provider_key,
                        boundary,
                        child_connection,
                    ),
                )
                try:
                    process.start()
                    child_connection.close()
                    self.assertTrue(parent_connection.poll(15))
                    self.assertEqual(
                        parent_connection.recv(), ("boundary", boundary)
                    )
                    root.rename(retired)
                    root.mkdir(mode=0o700)
                    sentinel = root / "replacement-sentinel"
                    sentinel.write_bytes(b"replacement-tree-must-remain-untouched")
                    sentinel.chmod(0o600)
                    parent_connection.send("continue")
                    self.assertTrue(parent_connection.poll(15))
                    event = parent_connection.recv()
                    self.assertEqual(event[0:2], ("error", "IntakeError"))
                    self.assertIn("directory", event[2])
                    process.join(timeout=10)
                    self.assertFalse(process.is_alive())
                    self.assertEqual(process.exitcode, 0)
                    self.assertEqual(
                        sorted(path.name for path in root.iterdir()),
                        ["replacement-sentinel"],
                    )
                    self.assertFalse((root / "mail.sqlite3").exists())
                finally:
                    if process.is_alive():
                        process.kill()
                        process.join(timeout=10)
                    parent_connection.close()
                    if process.exitcode is not None:
                        process.close()

    def test_lock_inode_replacement_is_anchored_before_and_during_every_lease(self) -> None:
        replacement_sets = (
            (mail_intake_module._SYNC_GATE_INTENT_FILE,),
            (mail_intake_module._SYNC_GATE_READINESS_FILE,),
            (
                mail_intake_module._SYNC_GATE_INTENT_FILE,
                mail_intake_module._SYNC_GATE_READINESS_FILE,
            ),
        )
        context = multiprocessing.get_context("spawn")
        for phase in ("before", "during"):
            for mode in ("exclusive", "snapshot"):
                for names in replacement_sets:
                    with (
                        self.subTest(phase=phase, mode=mode, names=names),
                        tempfile.TemporaryDirectory() as temporary,
                    ):
                        store = MailStore(temporary)
                        runtime_root = store.sync_gate._state.runtime_root
                        parent_connection, child_connection = context.Pipe()
                        process = context.Process(
                            target=_run_replaced_lockfile_contender,
                            args=(temporary, child_connection),
                        )

                        def replace_locks() -> None:
                            for name in names:
                                path = runtime_root / name
                                path.unlink()
                                descriptor = os.open(
                                    path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600
                                )
                                os.close(descriptor)

                        try:
                            process.start()
                            child_connection.close()
                            self.assertTrue(parent_connection.poll(15))
                            self.assertEqual(parent_connection.recv(), "ready")
                            lease = (
                                store.sync_gate.exclusive
                                if mode == "exclusive"
                                else store.sync_gate.snapshot
                            )
                            if phase == "before":
                                replace_locks()
                                parent_connection.send("start")
                                with self.assertRaisesRegex(IntakeError, "unsafe|identity drift"):
                                    with lease():
                                        self.fail("a replaced lock inode must not acquire")
                            else:
                                with self.assertRaisesRegex(IntakeError, "unsafe|identity drift"):
                                    with lease() as acquired:
                                        self.assertTrue(acquired)
                                        replace_locks()
                                        parent_connection.send("start")

                            self.assertTrue(parent_connection.poll(15))
                            event = parent_connection.recv()
                            self.assertEqual(event[0:2], ("error", "IntakeError"))
                            self.assertIn("coordination anchor identity drift", event[2])
                            process.join(timeout=10)
                            self.assertFalse(process.is_alive())
                            self.assertEqual(process.exitcode, 0)
                        finally:
                            if process.is_alive():
                                process.kill()
                                process.join(timeout=10)
                            parent_connection.close()
                            if process.exitcode is not None:
                                process.close()
                            store.close()

    @unittest.skipUnless(
        hasattr(os, "register_at_fork")
        and "fork" in multiprocessing.get_all_start_methods(),
        "POSIX fork is unavailable",
    )
    def test_fork_child_cannot_escape_through_replaced_lock_inodes(self) -> None:
        context = multiprocessing.get_context("fork")
        parent_connection, child_connection = context.Pipe()
        process = context.Process(
            target=_run_forked_mail_store,
            args=(self.temporary.name, self.store, child_connection),
        )
        runtime_root = self.store.sync_gate._state.runtime_root
        expected_error = mail_intake_module._FORKED_MAIL_RUNTIME_ERROR
        try:
            with self.assertRaisesRegex(IntakeError, "unsafe|identity drift"):
                with self.store.sync_gate.exclusive() as acquired:
                    self.assertTrue(acquired)
                    for name in (
                        mail_intake_module._SYNC_GATE_INTENT_FILE,
                        mail_intake_module._SYNC_GATE_READINESS_FILE,
                    ):
                        path = runtime_root / name
                        path.unlink()
                        descriptor = os.open(
                            path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600
                        )
                        os.close(descriptor)
                    process.start()
                    child_connection.close()
                    self.assertTrue(parent_connection.poll(10))
                    event, operations = parent_connection.recv()
                    self.assertEqual(event, "fork-denied")
                    self.assertEqual(
                        operations,
                        [
                            ("construct", "IntakeError", expected_error),
                            ("inherited-query", "IntakeError", expected_error),
                            ("inherited-close", "IntakeError", expected_error),
                        ],
                    )
            process.join(timeout=10)
            self.assertFalse(process.is_alive())
            self.assertEqual(process.exitcode, 0)
        finally:
            if process.is_alive():
                process.kill()
                process.join(timeout=10)
            parent_connection.close()
            if process.exitcode is not None:
                process.close()

    def test_exclusive_intent_rejects_before_a_short_real_operation_releases(self) -> None:
        context = multiprocessing.get_context("spawn")
        parent_connection, child_connection = context.Pipe()
        process = context.Process(
            target=_run_gate_contender,
            args=(self.temporary.name, child_connection),
        )
        try:
            process.start()
            child_connection.close()
            self.assertTrue(parent_connection.poll(15))
            self.assertEqual(parent_connection.recv(), "ready")
            parent_connection.send("start")
            self.assertTrue(parent_connection.poll(15))
            self.assertEqual(parent_connection.recv(), ("result", True))
            release = threading.Timer(0.05, lambda: parent_connection.send("release"))
            release.start()
            with self.store.sync_gate.exclusive() as acquired:
                self.assertFalse(acquired)
            release.join(timeout=5)

            process.join(timeout=10)
            self.assertFalse(process.is_alive())
            self.assertEqual(process.exitcode, 0)
        finally:
            if process.is_alive():
                process.kill()
                process.join(timeout=10)
            parent_connection.close()
            if process.exitcode is not None:
                process.close()

    @unittest.skipUnless(
        hasattr(os, "register_at_fork")
        and "fork" in multiprocessing.get_all_start_methods(),
        "POSIX fork is unavailable",
    )
    def test_forked_mail_runtime_fails_before_sqlite_construction_or_use(self) -> None:
        context = multiprocessing.get_context("fork")
        parent_connection, child_connection = context.Pipe()
        process = context.Process(
            target=_run_forked_mail_store,
            args=(self.temporary.name, self.store, child_connection),
        )
        expected_error = mail_intake_module._FORKED_MAIL_RUNTIME_ERROR
        lock_held = threading.Event()
        release_lock = threading.Event()

        def hold_runtime_lock() -> None:
            with mail_intake_module._MAIL_RUNTIME_LOCK:
                lock_held.set()
                if not release_lock.wait(timeout=10):
                    raise AssertionError("timed out holding the mail runtime lock")

        holder = threading.Thread(target=hold_runtime_lock)
        try:
            holder.start()
            self.assertTrue(lock_held.wait(timeout=5))
            process.start()
            child_connection.close()
            self.assertTrue(parent_connection.poll(10))
            self.assertEqual(
                parent_connection.recv(),
                (
                    "fork-denied",
                    [
                        ("construct", "IntakeError", expected_error),
                        ("inherited-query", "IntakeError", expected_error),
                        ("inherited-close", "IntakeError", expected_error),
                    ],
                ),
            )
            process.join(timeout=10)
            self.assertFalse(process.is_alive())
            self.assertEqual(process.exitcode, 0)
            self.assertEqual(self.store.status()["messageCount"], 0)
        finally:
            release_lock.set()
            holder.join(timeout=5)
            self.assertFalse(holder.is_alive())
            if process.is_alive():
                process.kill()
                process.join(timeout=10)
            parent_connection.close()
            if process.exitcode is not None:
                process.close()

    def test_sigkill_releases_interprocess_sync_gate(self) -> None:
        account_id = "gmail-crash-account"
        self.store.set_provider_cursor(
            "gmail",
            account_id,
            cursor=versioned_gmail_cursor("700"),
            error=None,
        )
        context = multiprocessing.get_context("spawn")
        parent_connection, child_connection = context.Pipe()
        process = context.Process(
            target=_run_blocked_runtime_sync,
            args=(self.temporary.name, account_id, child_connection),
        )
        try:
            process.start()
            child_connection.close()
            self.assertTrue(parent_connection.poll(15))
            event = parent_connection.recv()
            self.assertEqual(event, ("blocked", versioned_gmail_cursor("700")))
            self.assertTrue(self.store.sync_gate.sync_in_progress())

            process.kill()
            process.join(timeout=10)
            self.assertFalse(process.is_alive())
            self.assertEqual(process.exitcode, -signal.SIGKILL)

            with self.store.sync_gate.exclusive() as acquired:
                self.assertTrue(acquired)
            self.assertFalse(self.store.sync_gate.sync_in_progress())
        finally:
            if process.is_alive():
                process.kill()
                process.join(timeout=10)
            parent_connection.close()
            if process.exitcode is not None:
                process.close()

    def test_concurrent_process_contenders_have_exactly_one_winner(self) -> None:
        context = multiprocessing.get_context("spawn")
        contenders: list[tuple[multiprocessing.Process, Connection]] = []
        try:
            for _ in range(4):
                parent_connection, child_connection = context.Pipe()
                process = context.Process(
                    target=_run_gate_contender,
                    args=(self.temporary.name, child_connection),
                )
                process.start()
                contenders.append((process, parent_connection))
                child_connection.close()

            for _, connection in contenders:
                self.assertTrue(connection.poll(15))
                self.assertEqual(connection.recv(), "ready")
            for _, connection in contenders:
                connection.send("start")

            results: list[bool] = []
            for _, connection in contenders:
                self.assertTrue(connection.poll(15))
                event, acquired = connection.recv()
                self.assertEqual(event, "result")
                results.append(bool(acquired))
            self.assertEqual(results.count(True), 1)
            winner = results.index(True)
            contenders[winner][1].send("release")

            for process, _ in contenders:
                process.join(timeout=10)
                self.assertFalse(process.is_alive())
                self.assertEqual(process.exitcode, 0)
        finally:
            for process, connection in contenders:
                if process.is_alive():
                    process.kill()
                    process.join(timeout=10)
                connection.close()
                if process.exitcode is not None:
                    process.close()

    def test_same_bytes_with_different_provider_keys_remain_distinct(self) -> None:
        raw = sample_mail(subject="Shared bytes")
        first = self.store.ingest(
            raw,
            source="gmail",
            mailbox_id="gmail-account",
            provider_message_key="provider-key-1",
        )
        second = self.store.ingest(
            raw,
            source="gmail",
            mailbox_id="gmail-account",
            provider_message_key="provider-key-2",
        )
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(first["rawSha256"], second["rawSha256"])
        self.assertEqual(self.store.status()["messageCount"], 2)
        self.assertEqual(self.store.read_raw(str(first["id"])), raw)
        self.assertEqual(self.store.read_raw(str(second["id"])), raw)

    def test_concurrent_duplicate_insert_preserves_winning_evidence(self) -> None:
        raw = sample_mail(subject="Concurrent duplicate")
        second_store = MailStore(self.temporary.name)
        start = threading.Barrier(2)
        results: list[dict[str, object]] = []
        errors: list[BaseException] = []
        result_lock = threading.Lock()

        def ingest(store: MailStore) -> None:
            try:
                start.wait(timeout=5)
                result = store.ingest(
                    raw,
                    source="gmail",
                    mailbox_id="gmail-account",
                    provider_message_key="concurrent-key",
                )
                with result_lock:
                    results.append(result)
            except BaseException as error:
                with result_lock:
                    errors.append(error)

        try:
            threads = [
                threading.Thread(target=ingest, args=(store,))
                for store in (self.store, second_store)
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=10)
            self.assertFalse(any(thread.is_alive() for thread in threads))
            self.assertEqual(errors, [])
            self.assertEqual(sorted(bool(item["duplicate"]) for item in results), [False, True])
            self.assertEqual(self.store.status()["messageCount"], 1)
            message = self.store.list_messages()[0]
            message_id = str(message["id"])
            self.assertEqual(self.store.read_raw(message_id), raw)
            detail = self.store.get_message(message_id)
            assert detail is not None
            attachment = detail["attachments"][0]
            metadata, content = self.store.read_attachment(
                message_id, str(attachment["id"])
            )
            self.assertEqual(content, b"%PDF-1.4\nfactory drawing\n%%EOF\n")
            self.assertEqual(
                metadata["sha256"], hashlib.sha256(content).hexdigest()
            )
            evidence_rows = self.store._db.execute(
                "SELECT raw_path, raw_sha256 FROM messages"
            ).fetchall()
            self.assertEqual(len(evidence_rows), 1)
            self.assertTrue((Path(self.temporary.name) / evidence_rows[0]["raw_path"]).is_file())
            self.assertEqual(evidence_rows[0]["raw_sha256"], hashlib.sha256(raw).hexdigest())
        finally:
            second_store.close()

    def test_concurrent_exact_repair_preserves_and_verifies_evidence(self) -> None:
        raw = sample_mail(subject="Concurrent repair")
        first = self.store.ingest(
            raw,
            source="gmail",
            mailbox_id="gmail-account",
            provider_message_key="repair-key",
        )
        message_id = str(first["id"])
        message_row = self.store._db.execute(
            "SELECT * FROM messages WHERE id = ?", (message_id,)
        ).fetchone()
        attachment_row = self.store._db.execute(
            "SELECT * FROM attachments WHERE message_id = ?", (message_id,)
        ).fetchone()
        assert message_row is not None
        assert attachment_row is not None
        raw_path = Path(self.temporary.name) / str(message_row["raw_path"])
        attachment_path = Path(self.temporary.name) / str(attachment_row["path"])
        raw_path.unlink()
        attachment_path.chmod(0o600)
        attachment_path.write_bytes(b"damaged")

        second_store = MailStore(self.temporary.name)
        start = threading.Barrier(2)
        results: list[dict[str, object]] = []
        errors: list[BaseException] = []
        result_lock = threading.Lock()

        def replay(store: MailStore) -> None:
            try:
                start.wait(timeout=5)
                result = store.ingest(
                    raw,
                    source="gmail",
                    mailbox_id="gmail-account",
                    provider_message_key="repair-key",
                )
                with result_lock:
                    results.append(result)
            except BaseException as error:
                with result_lock:
                    errors.append(error)

        try:
            threads = [
                threading.Thread(target=replay, args=(store,))
                for store in (self.store, second_store)
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=10)
            self.assertFalse(any(thread.is_alive() for thread in threads))
            self.assertEqual(len(results), 1)
            self.assertTrue(results[0]["duplicate"])
            self.assertEqual(len(errors), 1)
            self.assertIsInstance(
                errors[0], mail_intake_module.EvidenceReplayRequired
            )
            clean = self.store.ingest(
                raw,
                source="gmail",
                mailbox_id="gmail-account",
                provider_message_key="repair-key",
            )
            self.assertTrue(clean["duplicate"])
            self.assertEqual(self.store.read_raw(message_id), raw)
            _, content = self.store.read_attachment(
                message_id, str(attachment_row["id"])
            )
            self.assertEqual(content, b"%PDF-1.4\nfactory drawing\n%%EOF\n")
            self.assertEqual(self.store.status()["messageCount"], 1)
        finally:
            second_store.close()

    def test_concurrent_missing_attachment_row_repair_is_idempotent(self) -> None:
        raw = sample_mail(subject="Concurrent missing row")
        first = self.store.ingest(
            raw,
            source="gmail",
            mailbox_id="gmail-account",
            provider_message_key="missing-row-key",
        )
        message_id = str(first["id"])
        attachment_row = self.store._db.execute(
            "SELECT * FROM attachments WHERE message_id = ?", (message_id,)
        ).fetchone()
        assert attachment_row is not None
        attachment_id = str(attachment_row["id"])
        attachment_path = Path(self.temporary.name) / str(attachment_row["path"])
        attachment_path.unlink()
        with self.store._db:
            self.store._db.execute(
                "DELETE FROM attachments WHERE id = ?", (attachment_id,)
            )

        second_store = MailStore(self.temporary.name)
        start = threading.Barrier(2)
        results: list[dict[str, object]] = []
        errors: list[BaseException] = []
        result_lock = threading.Lock()

        def replay(store: MailStore) -> None:
            try:
                start.wait(timeout=5)
                result = store.ingest(
                    raw,
                    source="gmail",
                    mailbox_id="gmail-account",
                    provider_message_key="missing-row-key",
                )
                with result_lock:
                    results.append(result)
            except BaseException as error:
                with result_lock:
                    errors.append(error)

        try:
            threads = [
                threading.Thread(target=replay, args=(store,))
                for store in (self.store, second_store)
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=10)
            self.assertFalse(any(thread.is_alive() for thread in threads))
            self.assertEqual(len(results), 1)
            self.assertTrue(results[0]["duplicate"])
            self.assertEqual(len(errors), 1)
            self.assertIsInstance(
                errors[0], mail_intake_module.EvidenceReplayRequired
            )
            restored_rows = self.store._db.execute(
                "SELECT * FROM attachments WHERE message_id = ? ORDER BY ordinal",
                (message_id,),
            ).fetchall()
            self.assertEqual(len(restored_rows), 1)
            restored = restored_rows[0]
            self.assertEqual(restored["id"], attachment_id)
            self.assertEqual(restored["path"], attachment_row["path"])
            expected_content = b"%PDF-1.4\nfactory drawing\n%%EOF\n"
            self.assertEqual(
                restored["sha256"], hashlib.sha256(expected_content).hexdigest()
            )
            metadata, content = self.store.read_attachment(message_id, attachment_id)
            self.assertEqual(content, expected_content)
            self.assertEqual(metadata["sha256"], restored["sha256"])
            self.assertEqual(
                hashlib.sha256(attachment_path.read_bytes()).hexdigest(),
                restored["sha256"],
            )
            self.assertEqual(
                self.store._db.execute(
                    "SELECT COUNT(*) FROM audit_events "
                    "WHERE event_type = 'evidence_replay_repaired'"
                ).fetchone()[0],
                1,
            )
            clean = self.store.ingest(
                raw,
                source="gmail",
                mailbox_id="gmail-account",
                provider_message_key="missing-row-key",
            )
            self.assertTrue(clean["duplicate"])
            message_row = self.store._db.execute(
                "SELECT * FROM messages WHERE id = ?", (message_id,)
            ).fetchone()
            assert message_row is not None
            self.assertTrue(self.store._stored_evidence_is_intact(message_row))
        finally:
            second_store.close()

    def test_replay_repair_contention_is_bounded_and_domain_typed(self) -> None:
        raw = sample_mail(subject="Bounded repair contention")
        first = self.store.ingest(
            raw,
            source="gmail",
            mailbox_id="gmail-account",
            provider_message_key="contention-key",
        )
        message_id = str(first["id"])
        attachment = self.store._db.execute(
            "SELECT * FROM attachments WHERE message_id = ?", (message_id,)
        ).fetchone()
        assert attachment is not None
        attachment_id = str(attachment["id"])
        with self.store._db:
            self.store._db.execute(
                "DELETE FROM attachments WHERE id = ?", (attachment_id,)
            )

        holder = sqlite3.connect(Path(self.temporary.name) / "mail.sqlite3", timeout=1)
        errors: list[BaseException] = []

        def replay() -> None:
            try:
                self.store.ingest(
                    raw,
                    source="gmail",
                    mailbox_id="gmail-account",
                    provider_message_key="contention-key",
                )
            except BaseException as error:
                errors.append(error)

        try:
            holder.execute("BEGIN IMMEDIATE")
            started = time.monotonic()
            worker = threading.Thread(target=replay)
            worker.start()
            worker.join(timeout=3)
            elapsed = time.monotonic() - started
            self.assertFalse(worker.is_alive())
            self.assertLess(elapsed, 2)
            self.assertEqual(len(errors), 1)
            self.assertIsInstance(errors[0], IntakeError)
            self.assertNotIsInstance(errors[0], sqlite3.Error)
            self.assertIn("database contention", str(errors[0]))
            self.assertIsNone(
                self.store._db.execute(
                    "SELECT id FROM attachments WHERE id = ?", (attachment_id,)
                ).fetchone()
            )
        finally:
            holder.rollback()
            holder.close()

        with self.assertRaises(mail_intake_module.EvidenceReplayRequired):
            self.store.ingest(
                raw,
                source="gmail",
                mailbox_id="gmail-account",
                provider_message_key="contention-key",
            )
        clean = self.store.ingest(
            raw,
            source="gmail",
            mailbox_id="gmail-account",
            provider_message_key="contention-key",
        )
        self.assertTrue(clean["duplicate"])
        message = self.store._db.execute(
            "SELECT * FROM messages WHERE id = ?", (message_id,)
        ).fetchone()
        assert message is not None
        self.assertTrue(self.store._stored_evidence_is_intact(message))

    def test_replay_repair_never_writes_a_recreated_data_tree_at_any_boundary(self) -> None:
        raw = sample_mail(subject="Replay boundary race")

        def prepare(root: Path) -> tuple[MailStore, str]:
            store = MailStore(root)
            first = store.ingest(
                raw,
                source="gmail",
                mailbox_id="gmail-account",
                provider_message_key="boundary-race-key",
            )
            message_id = str(first["id"])
            message = store._db.execute(
                "SELECT raw_path FROM messages WHERE id = ?", (message_id,)
            ).fetchone()
            attachment = store._db.execute(
                "SELECT id, path FROM attachments WHERE message_id = ?", (message_id,)
            ).fetchone()
            assert message is not None and attachment is not None
            (root / str(message["raw_path"])).unlink()
            (root / str(attachment["path"])).unlink()
            with store._db:
                store._db.execute(
                    "DELETE FROM attachments WHERE id = ?", (attachment["id"],)
                )
            return store, message_id

        with tempfile.TemporaryDirectory() as parent:
            root = Path(parent) / "observe"
            store, _message_id = prepare(root)
            phases: list[str] = []
            original_boundary = store._repair_boundary

            def observe(phase: str) -> None:
                phases.append(phase)
                original_boundary(phase)

            try:
                with patch.object(store, "_repair_boundary", side_effect=observe):
                    with self.assertRaises(mail_intake_module.EvidenceReplayRequired):
                        store.ingest(
                            raw,
                            source="gmail",
                            mailbox_id="gmail-account",
                            provider_message_key="boundary-race-key",
                        )
            finally:
                store.close()

        boundaries = tuple(dict.fromkeys(phases))
        self.assertGreaterEqual(len(boundaries), 12)
        self.assertIn("file-replace-before", boundaries)
        self.assertIn("database-commit-before", boundaries)

        for boundary in boundaries:
            with self.subTest(boundary=boundary), tempfile.TemporaryDirectory() as parent:
                parent_path = Path(parent)
                root = parent_path / "data"
                retired = parent_path / "retired"
                store, _message_id = prepare(root)
                original_boundary = store._repair_boundary
                raced = False

                def replace_after_validation(phase: str) -> None:
                    nonlocal raced
                    original_boundary(phase)
                    if phase == boundary and not raced:
                        raced = True
                        root.rename(retired)
                        root.mkdir(mode=0o700)
                        sentinel = root / "replacement-sentinel"
                        sentinel.write_bytes(b"replacement-tree-must-remain-untouched")
                        sentinel.chmod(0o600)

                try:
                    with patch.object(
                        store,
                        "_repair_boundary",
                        side_effect=replace_after_validation,
                    ):
                        with self.assertRaises(IntakeError):
                            store.ingest(
                                raw,
                                source="gmail",
                                mailbox_id="gmail-account",
                                provider_message_key="boundary-race-key",
                            )
                    self.assertTrue(raced)
                    self.assertEqual(
                        sorted(path.name for path in root.iterdir()),
                        ["replacement-sentinel"],
                    )
                    self.assertEqual(
                        (root / "replacement-sentinel").read_bytes(),
                        b"replacement-tree-must-remain-untouched",
                    )
                finally:
                    store.close()

    def test_exact_replay_repairs_missing_raw_and_modified_attachment_files(self) -> None:
        raw = sample_mail(subject="Repairable replay")
        first = self.store.ingest(
            raw,
            source="gmail",
            mailbox_id="gmail-account",
            provider_message_key="provider-1",
        )
        message_id = str(first["id"])
        message_row = self.store._db.execute(
            "SELECT * FROM messages WHERE id = ?", (message_id,)
        ).fetchone()
        attachment_row = self.store._db.execute(
            "SELECT * FROM attachments WHERE message_id = ?", (message_id,)
        ).fetchone()
        assert message_row is not None
        assert attachment_row is not None
        raw_path = Path(self.temporary.name) / str(message_row["raw_path"])
        attachment_path = Path(self.temporary.name) / str(attachment_row["path"])
        raw_path.unlink()
        attachment_path.chmod(0o600)
        attachment_path.write_bytes(b"corrupted attachment")

        with self.assertRaisesRegex(IntakeError, "repaired.*cursor advance"):
            self.store.ingest(
                raw,
                source="gmail",
                mailbox_id="gmail-account",
                provider_message_key="provider-1",
            )
        replay = self.store.ingest(
            raw,
            source="gmail",
            mailbox_id="gmail-account",
            provider_message_key="provider-1",
        )
        self.assertTrue(replay["duplicate"])
        self.assertEqual(self.store.read_raw(message_id), raw)
        _, attachment = self.store.read_attachment(message_id, str(attachment_row["id"]))
        self.assertEqual(attachment, b"%PDF-1.4\nfactory drawing\n%%EOF\n")
        audit = self.store._db.execute(
            "SELECT payload_json FROM audit_events "
            "WHERE event_type = 'evidence_replay_repaired'"
        ).fetchone()
        assert audit is not None
        repair_kinds = {item["kind"] for item in json.loads(audit[0])["repairs"]}
        self.assertEqual(repair_kinds, {"raw_file", "attachment_file"})

    def test_exact_replay_reconstructs_a_missing_attachment_row_and_file(self) -> None:
        raw = sample_mail(subject="Missing attachment inventory")
        first = self.store.ingest(
            raw,
            source="gmail",
            mailbox_id="gmail-account",
            provider_message_key="provider-2",
        )
        message_id = str(first["id"])
        attachment_row = self.store._db.execute(
            "SELECT * FROM attachments WHERE message_id = ?", (message_id,)
        ).fetchone()
        assert attachment_row is not None
        attachment_id = str(attachment_row["id"])
        attachment_path = Path(self.temporary.name) / str(attachment_row["path"])
        attachment_path.unlink()
        with self.store._db:
            self.store._db.execute(
                "DELETE FROM attachments WHERE id = ?", (attachment_id,)
            )

        with self.assertRaisesRegex(IntakeError, "repaired.*cursor advance"):
            self.store.ingest(
                raw,
                source="gmail",
                mailbox_id="gmail-account",
                provider_message_key="provider-2",
            )
        replay = self.store.ingest(
            raw,
            source="gmail",
            mailbox_id="gmail-account",
            provider_message_key="provider-2",
        )
        self.assertTrue(replay["duplicate"])
        restored = self.store._db.execute(
            "SELECT * FROM attachments WHERE id = ?", (attachment_id,)
        ).fetchone()
        self.assertIsNotNone(restored)
        _, content = self.store.read_attachment(message_id, attachment_id)
        self.assertEqual(content, b"%PDF-1.4\nfactory drawing\n%%EOF\n")
        payload = json.loads(
            self.store._db.execute(
                "SELECT payload_json FROM audit_events "
                "WHERE event_type = 'evidence_replay_repaired'"
            ).fetchone()[0]
        )
        repair_kinds = {item["kind"] for item in payload["repairs"]}
        self.assertEqual(repair_kinds, {"attachment_file", "attachment_row"})

    def test_replay_fails_closed_on_attachment_metadata_mismatch(self) -> None:
        raw = sample_mail(subject="Metadata mismatch")
        first = self.store.ingest(
            raw,
            source="gmail",
            mailbox_id="gmail-account",
            provider_message_key="provider-3",
        )
        message_id = str(first["id"])
        with self.store._db:
            self.store._db.execute(
                "UPDATE attachments SET stored_name = 'tampered.bin' WHERE message_id = ?",
                (message_id,),
            )
        with self.assertRaisesRegex(IntakeError, "metadata failed"):
            self.store.ingest(
                raw,
                source="gmail",
                mailbox_id="gmail-account",
                provider_message_key="provider-3",
            )
        self.assertEqual(self.store.status()["messageCount"], 1)
        self.assertEqual(
            self.store._db.execute(
                "SELECT COUNT(*) FROM audit_events "
                "WHERE event_type = 'evidence_replay_corruption'"
            ).fetchone()[0],
            1,
        )

    def test_html_body_suppresses_active_content(self) -> None:
        result = self.store.ingest(
            sample_mail(html_only=True), source="import", mailbox_id="manual-import"
        )
        self.assertIn("板厚は 3.2 mm", result["bodyText"])
        self.assertNotIn("steal", result["bodyText"])
        self.assertNotIn("secret", result["bodyText"])
        self.assertEqual(html_to_text("<p>A</p><script>B</script><p>C</p>"), "A\n\nC")

    def test_rejects_empty_and_oversized_source(self) -> None:
        with self.assertRaises(IntakeError):
            self.store.ingest(b"", source="import", mailbox_id="manual-import")
        with self.assertRaises(IntakeError):
            self.store.ingest(
                b"x" * (MAX_RAW_BYTES + 1), source="import", mailbox_id="manual-import"
            )

    def test_legacy_mark_promoted_bypass_is_removed(self) -> None:
        self.assertFalse(hasattr(self.store, "mark_promoted"))

    @unittest.skipUnless(hasattr(os, "symlink"), "symbolic links are unavailable")
    def test_refuses_symlinked_evidence(self) -> None:
        raw = sample_mail()
        result = self.store.ingest(
            raw, source="import", mailbox_id="manual-import"
        )
        message_id = str(result["id"])
        raw_path = Path(self.temporary.name) / "raw" / f"{message_id}.eml"
        outside = Path(self.temporary.name) / "outside.eml"
        outside.write_bytes(b"outside")
        raw_path.unlink()
        raw_path.symlink_to(outside)
        with self.assertRaises(IntakeError):
            self.store.read_raw(message_id)
        with self.assertRaises(IntakeError):
            self.store.ingest(
                raw, source="import", mailbox_id="manual-import"
            )
        self.assertEqual(outside.read_bytes(), b"outside")

    def test_detects_modified_evidence_on_read(self) -> None:
        result = self.store.ingest(
            sample_mail(), source="import", mailbox_id="manual-import"
        )
        message_id = str(result["id"])
        raw_path = Path(self.temporary.name) / "raw" / f"{message_id}.eml"
        raw_path.chmod(0o600)
        raw_path.write_bytes(b"modified")
        raw_path.chmod(0o400)
        with self.assertRaisesRegex(IntakeError, "integrity"):
            self.store.read_raw(message_id)

    def test_read_raw_rejects_canonical_replacement_immediately_after_eof(self) -> None:
        raw = sample_mail(subject="Read EOF replacement")
        result = self.store.ingest(
            raw, source="import", mailbox_id="manual-import"
        )
        message_id = str(result["id"])
        raw_path = Path(self.temporary.name) / "raw" / f"{message_id}.eml"
        retired = raw_path.with_name(f"{raw_path.name}.retired")
        replacement = b"same-owner-read-replacement"
        expected_identity = (raw_path.stat().st_dev, raw_path.stat().st_ino)
        original_read = os.read
        replaced = False

        def replace_after_eof(descriptor: int, size: int) -> bytes:
            nonlocal replaced
            chunk = original_read(descriptor, size)
            descriptor_stat = os.fstat(descriptor)
            if (
                not chunk
                and not replaced
                and (descriptor_stat.st_dev, descriptor_stat.st_ino)
                == expected_identity
            ):
                replaced = True
                raw_path.rename(retired)
                raw_path.write_bytes(replacement)
                raw_path.chmod(0o400)
            return chunk

        with patch.object(
            mail_intake_module.os, "read", side_effect=replace_after_eof
        ):
            with self.assertRaisesRegex(IntakeError, "changed during read"):
                self.store.read_raw(message_id)

        self.assertTrue(replaced)
        self.assertEqual(retired.read_bytes(), raw)
        self.assertEqual(raw_path.read_bytes(), replacement)

    def test_storage_has_no_direct_promotion_bypass(self) -> None:
        self.assertFalse(hasattr(self.store, "mark_promoted"))



class CatalogRoutingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.store = MailStore(self.temporary.name)
        self.message = self.store.ingest(
            sample_mail(subject="RFQ J-204 製作依頼"),
            source="import",
            mailbox_id="manual-import",
        )

    def tearDown(self) -> None:
        self.store.close()
        self.temporary.cleanup()

    def create_catalog(self):
        client = self.store.create_client(
            "Example Manufacturing",
            legal_name="Example Manufacturing K.K.",
            identities=[{"kind": "email", "value": "designer@example.jp"}],
            actor=ACTOR,
        )
        project = self.store.create_project(
            client["id"],
            "J-204 Plate",
            code="J-204",
            aliases=[{"kind": "rfq", "value": "RFQ J-204"}],
            actor=ACTOR,
        )
        return client, project

    def test_exact_evidence_assignment_and_immutable_promotion(self) -> None:
        client, project = self.create_catalog()
        context = self.store.routing_context(str(self.message["id"]))
        self.assertTrue(context["requiresHumanReview"])
        self.assertEqual(context["recommended"]["clientId"], client["id"])
        self.assertEqual(context["recommended"]["projectId"], project["id"])
        self.assertIn("verified_email:designer@example.jp", context["recommended"]["evidence"])

        assigned = self.store.assign_case(
            str(self.message["id"]),
            client_id=client["id"],
            project_id=project["id"],
            expected_version=context["case"]["version"],
            route_hash=context["routeHash"],
            candidate_snapshot_sha256=context["candidateSnapshotSha256"],
            actor=ACTOR,
        )
        self.assertEqual(assigned["status"], "assigned")
        promoted = self.store.promote_case(
            str(self.message["id"]),
            expected_version=assigned["version"],
            routing_confirmation_id=assigned["routingConfirmationId"],
            routing_snapshot_sha256=assigned["routingSnapshotSha256"],
            actor=ACTOR,
        )
        self.assertEqual(promoted["case"]["status"], "promoted")
        self.assertEqual(promoted["indexJob"]["status"], "queued")
        canonical = Path(self.temporary.name) / promoted["promotion"]["canonicalPath"]
        manifest_path = canonical / "message.json"
        manifest = json.loads(manifest_path.read_text())
        self.assertEqual(manifest["clientId"], client["id"])
        self.assertEqual(manifest["projectId"], project["id"])
        self.assertEqual(manifest["rawSha256"], self.message["rawSha256"])
        self.assertEqual(oct(manifest_path.stat().st_mode & 0o777), "0o400")
        replay = self.store.promote_case(
            str(self.message["id"]),
            expected_version=promoted["case"]["version"],
            routing_confirmation_id=promoted["case"]["routingConfirmationId"],
            routing_snapshot_sha256=promoted["case"]["routingSnapshotSha256"],
            actor=ACTOR,
        )
        self.assertEqual(replay["promotion"]["manifestSha256"], promoted["promotion"]["manifestSha256"])

    def test_multiple_messages_can_be_filed_into_one_project(self) -> None:
        client, project = self.create_catalog()
        second = self.store.ingest(
            sample_mail(subject="RFQ J-204 追送"),
            source="gmail",
            mailbox_id="gmail-account",
            provider_message_key="gmail-message-2",
        )
        canonical_paths: list[str] = []
        for message in (self.message, second):
            context = self.store.routing_context(str(message["id"]))
            assigned = self.store.assign_case(
                str(message["id"]),
                client_id=client["id"],
                project_id=project["id"],
                expected_version=context["case"]["version"],
                route_hash=context["routeHash"],
                candidate_snapshot_sha256=context["candidateSnapshotSha256"],
                actor=ACTOR,
            )
            promoted = self.store.promote_case(
                str(message["id"]),
                expected_version=assigned["version"],
                routing_confirmation_id=assigned["routingConfirmationId"],
                routing_snapshot_sha256=assigned["routingSnapshotSha256"],
                actor=ACTOR,
            )
            canonical_paths.append(promoted["promotion"]["canonicalPath"])
        self.assertEqual(len(set(canonical_paths)), 2)
        self.assertTrue(all("/00-mail/" in path for path in canonical_paths))
        self.assertEqual(self.store.status()["queuedIndexCount"], 2)

    def test_stale_version_cross_client_and_identity_collision_fail_closed(self) -> None:
        client, project = self.create_catalog()
        other = self.store.create_client(
            "Other Client",
            identities=[{"kind": "email", "value": "other@example.net"}],
            actor=ACTOR,
        )
        other_project = self.store.create_project(
            other["id"], "Other Project", code="O-1", actor=ACTOR
        )
        context = self.store.routing_context(str(self.message["id"]))
        with self.assertRaisesRegex(IntakeError, "does not belong"):
            self.store.assign_case(
                str(self.message["id"]),
                client_id=client["id"],
                project_id=other_project["id"],
                expected_version=context["case"]["version"],
                route_hash=context["routeHash"],
                candidate_snapshot_sha256=context["candidateSnapshotSha256"],
                actor=ACTOR,
            )
        assigned = self.store.assign_case(
            str(self.message["id"]),
            client_id=client["id"],
            project_id=project["id"],
            expected_version=context["case"]["version"],
            route_hash=context["routeHash"],
            candidate_snapshot_sha256=context["candidateSnapshotSha256"],
            actor=ACTOR,
        )
        with self.assertRaisesRegex(IntakeError, "changed"):
            self.store.promote_case(
                str(self.message["id"]),
                expected_version=context["case"]["version"],
                routing_confirmation_id=assigned["routingConfirmationId"],
                routing_snapshot_sha256=assigned["routingSnapshotSha256"],
                actor=ACTOR,
            )
        self.assertEqual(assigned["version"], context["case"]["version"] + 1)
        with self.assertRaisesRegex(IntakeError, "belongs to another client"):
            self.store.create_client(
                "Collision",
                identities=[{"kind": "email", "value": "designer@example.jp"}],
                actor=ACTOR,
            )

    def test_assignment_serializes_route_hash_with_catalog_writes_across_connections(self) -> None:
        client, project = self.create_catalog()
        context = self.store.routing_context(str(self.message["id"]))
        routing_ready = threading.Event()
        release_routing = threading.Event()
        catalog_write_done = threading.Event()
        assignment_errors: list[BaseException] = []
        catalog_errors: list[BaseException] = []
        concurrent_store = MailStore(self.temporary.name)
        original_routing_context = self.store._routing_context_in_transaction

        def paused_routing_context(message_id: str) -> dict[str, object]:
            result = original_routing_context(message_id)
            routing_ready.set()
            if not release_routing.wait(2):
                raise RuntimeError("route validation test timed out")
            return result

        def assign() -> None:
            try:
                self.store.assign_case(
                    str(self.message["id"]),
                    client_id=client["id"],
                    project_id=project["id"],
                    expected_version=context["case"]["version"],
                    route_hash=context["routeHash"],
                    candidate_snapshot_sha256=context["candidateSnapshotSha256"],
                    actor=ACTOR,
                )
            except BaseException as error:  # pragma: no cover - asserted below
                assignment_errors.append(error)

        def mutate_catalog() -> None:
            try:
                concurrent_store.create_project(
                    client["id"], "Concurrent Project", code="C-1", actor=ACTOR
                )
                catalog_write_done.set()
            except BaseException as error:  # pragma: no cover - asserted below
                catalog_errors.append(error)

        self.store._routing_context_in_transaction = (  # type: ignore[method-assign]
            paused_routing_context
        )
        assignment_thread = threading.Thread(target=assign)
        catalog_thread = threading.Thread(target=mutate_catalog)
        try:
            assignment_thread.start()
            self.assertTrue(routing_ready.wait(1))
            catalog_thread.start()
            self.assertFalse(
                catalog_write_done.wait(0.15),
                "catalog write bypassed the assignment route-validation lock",
            )
        finally:
            release_routing.set()
            assignment_thread.join(2)
            catalog_thread.join(2)
            self.store._routing_context_in_transaction = (  # type: ignore[method-assign]
                original_routing_context
            )
            concurrent_store.close()

        self.assertFalse(assignment_thread.is_alive())
        self.assertFalse(catalog_thread.is_alive())
        self.assertEqual(assignment_errors, [])
        self.assertEqual(catalog_errors, [])
        self.assertTrue(catalog_write_done.is_set())

    def test_refresh_retains_confirmation_and_blocks_stale_project_filing(self) -> None:
        client, project_a = self.create_catalog()
        route_a = self.store.routing_context(str(self.message["id"]))
        self.assertEqual(route_a["recommended"]["projectId"], project_a["id"])
        assigned_a = self.store.assign_case(
            str(self.message["id"]),
            client_id=client["id"],
            project_id=project_a["id"],
            expected_version=route_a["case"]["version"],
            route_hash=route_a["routeHash"],
            candidate_snapshot_sha256=route_a["candidateSnapshotSha256"],
            actor=ACTOR,
        )
        audit_a = self.store.routing_audit(str(self.message["id"]))
        self.assertEqual(len(audit_a["confirmations"]), 1)
        confirmation_a = audit_a["confirmations"][0]
        self.assertEqual(confirmation_a["selectedProjectId"], project_a["id"])
        self.assertEqual(
            confirmation_a["snapshot"]["routing"]["candidates"],
            route_a["candidates"],
        )

        project_b = self.store.create_project(
            client["id"],
            "J-204 Priority Revision",
            code="REV-B",
            aliases=[
                {"kind": "rfq", "value": "RFQ J-204"},
                {"kind": "po", "value": "J-204"},
                {"kind": "alias", "value": "製作依頼"},
            ],
            actor=ACTOR,
        )
        route_b = self.store.routing_context(str(self.message["id"]))
        self.assertNotEqual(route_b["routeHash"], route_a["routeHash"])
        self.assertNotEqual(
            route_b["candidateSnapshotSha256"], route_a["candidateSnapshotSha256"]
        )
        self.assertEqual(route_b["recommended"]["projectId"], project_b["id"])
        self.assertEqual(route_b["confirmedRouting"], confirmation_a)
        current_candidate_hashes = {
            row[0]
            for row in self.store._db.execute(
                "SELECT DISTINCT route_hash FROM routing_candidates WHERE case_id = ?",
                (route_b["case"]["id"],),
            ).fetchall()
        }
        self.assertEqual(current_candidate_hashes, {route_b["routeHash"]})
        self.assertEqual(
            self.store.routing_audit(str(self.message["id"]))["confirmations"],
            [confirmation_a],
        )

        with self.assertRaisesRegex(IntakeError, "review and confirm again"):
            self.store.promote_case(
                str(self.message["id"]),
                expected_version=assigned_a["version"],
                routing_confirmation_id=assigned_a["routingConfirmationId"],
                routing_snapshot_sha256=assigned_a["routingSnapshotSha256"],
                actor=ACTOR,
            )
        self.assertEqual(
            self.store._db.execute("SELECT COUNT(*) FROM promotions").fetchone()[0], 0
        )
        self.assertEqual(
            self.store._db.execute("SELECT COUNT(*) FROM evidence_index_queue").fetchone()[0],
            0,
        )

        assigned_b = self.store.assign_case(
            str(self.message["id"]),
            client_id=client["id"],
            project_id=project_b["id"],
            expected_version=route_b["case"]["version"],
            route_hash=route_b["routeHash"],
            candidate_snapshot_sha256=route_b["candidateSnapshotSha256"],
            actor=ACTOR,
        )
        promoted = self.store.promote_case(
            str(self.message["id"]),
            expected_version=assigned_b["version"],
            routing_confirmation_id=assigned_b["routingConfirmationId"],
            routing_snapshot_sha256=assigned_b["routingSnapshotSha256"],
            actor=ACTOR,
        )
        self.assertEqual(promoted["case"]["projectId"], project_b["id"])
        confirmations = self.store.routing_audit(str(self.message["id"]))[
            "confirmations"
        ]
        self.assertEqual(confirmations[0], confirmation_a)
        self.assertEqual(confirmations[1]["selectedProjectId"], project_b["id"])

    def test_routing_confirmation_tamper_fails_hash_validation(self) -> None:
        client, project = self.create_catalog()
        route = self.store.routing_context(str(self.message["id"]))
        assigned = self.store.assign_case(
            str(self.message["id"]),
            client_id=client["id"],
            project_id=project["id"],
            expected_version=route["case"]["version"],
            route_hash=route["routeHash"],
            candidate_snapshot_sha256=route["candidateSnapshotSha256"],
            actor=ACTOR,
        )
        with self.assertRaisesRegex(sqlite3.IntegrityError, "immutable"):
            self.store._db.execute(
                "UPDATE routing_confirmations SET snapshot_json = ? WHERE id = ?",
                ("{}\n", assigned["routingConfirmationId"]),
            )
        self.store._db.rollback()
        with self.assertRaisesRegex(sqlite3.IntegrityError, "immutable"):
            self.store._db.execute(
                "DELETE FROM routing_confirmations WHERE id = ?",
                (assigned["routingConfirmationId"],),
            )
        self.store._db.rollback()
        self.store._db.execute("DROP TRIGGER routing_confirmations_no_update")
        self.store._db.execute(
            "UPDATE routing_confirmations SET snapshot_json = ? WHERE id = ?",
            ("{}\n", assigned["routingConfirmationId"]),
        )
        self.store._db.commit()
        with self.assertRaisesRegex(IntakeError, "integrity|unsupported|metadata"):
            self.store.routing_audit(str(self.message["id"]))
        with self.assertRaisesRegex(IntakeError, "integrity|unsupported|metadata"):
            self.store.promote_case(
                str(self.message["id"]),
                expected_version=assigned["version"],
                routing_confirmation_id=assigned["routingConfirmationId"],
                routing_snapshot_sha256=assigned["routingSnapshotSha256"],
                actor=ACTOR,
            )

    def test_public_mail_domain_cannot_be_business_identity(self) -> None:
        with self.assertRaisesRegex(IntakeError, "public mailbox"):
            self.store.create_client(
                "Unsafe",
                identities=[{"kind": "domain", "value": "gmail.com"}],
                actor=ACTOR,
            )

    def test_catalog_tree_has_stable_os_paths(self) -> None:
        client, project = self.create_catalog()
        tree = self.store.list_catalog()
        self.assertEqual(tree[0]["id"], client["id"])
        self.assertTrue(tree[0]["path"].startswith("clients/"))
        self.assertEqual(tree[0]["projects"][0]["id"], project["id"])
        self.assertTrue(tree[0]["projects"][0]["path"].startswith("projects/"))

    def test_project_code_matching_uses_token_boundaries(self) -> None:
        client = self.store.create_client(
            "Example Manufacturing",
            identities=[{"kind": "email", "value": "designer@example.jp"}],
            actor=ACTOR,
        )
        wrong = self.store.create_project(
            client["id"], "Short code", code="J-20", actor=ACTOR
        )
        correct = self.store.create_project(
            client["id"], "Exact code", code="J-204", actor=ACTOR
        )
        context = self.store.routing_context(str(self.message["id"]))
        project_ids = {candidate["projectId"] for candidate in context["candidates"]}
        self.assertIn(correct["id"], project_ids)
        self.assertNotIn(wrong["id"], project_ids)

    def test_promotion_rejects_canonical_replacement_immediately_after_eof(self) -> None:
        client, project = self.create_catalog()
        message_id = str(self.message["id"])
        context = self.store.routing_context(message_id)
        assigned = self.store.assign_case(
            message_id,
            client_id=client["id"],
            project_id=project["id"],
            expected_version=context["case"]["version"],
            route_hash=context["routeHash"],
            candidate_snapshot_sha256=context["candidateSnapshotSha256"],
            actor=ACTOR,
        )
        raw_path = Path(self.temporary.name) / "raw" / f"{message_id}.eml"
        retired = raw_path.with_name(f"{raw_path.name}.promotion-retired")
        replacement = b"same-owner-promotion-replacement"
        original = raw_path.read_bytes()
        expected_identity = (raw_path.stat().st_dev, raw_path.stat().st_ino)
        original_read = os.read
        replaced = False

        def replace_after_eof(descriptor: int, size: int) -> bytes:
            nonlocal replaced
            chunk = original_read(descriptor, size)
            descriptor_stat = os.fstat(descriptor)
            if (
                not chunk
                and not replaced
                and (descriptor_stat.st_dev, descriptor_stat.st_ino)
                == expected_identity
            ):
                replaced = True
                raw_path.rename(retired)
                raw_path.write_bytes(replacement)
                raw_path.chmod(0o400)
            return chunk

        with patch.object(
            mail_intake_module.os, "read", side_effect=replace_after_eof
        ):
            with self.assertRaisesRegex(IntakeError, "changed during read"):
                self.store.promote_case(
                    message_id,
                    expected_version=assigned["version"],
                    routing_confirmation_id=assigned["routingConfirmationId"],
                    routing_snapshot_sha256=assigned["routingSnapshotSha256"],
                    actor=ACTOR,
                )

        self.assertTrue(replaced)
        self.assertEqual(retired.read_bytes(), original)
        self.assertEqual(raw_path.read_bytes(), replacement)
        case = self.store.routing_context(message_id)["case"]
        self.assertEqual(case["status"], "assigned")
        self.assertEqual(
            self.store._db.execute("SELECT COUNT(*) FROM promotions").fetchone()[0],
            0,
        )
        self.assertEqual(
            self.store._db.execute(
                "SELECT COUNT(*) FROM evidence_index_queue"
            ).fetchone()[0],
            0,
        )

    def test_route_hash_is_stable_with_reverse_unordered_selects(self) -> None:
        self.create_catalog()
        first = self.store.routing_context(str(self.message["id"]))
        self.store._db.execute("PRAGMA reverse_unordered_selects = ON")
        second = self.store.routing_context(str(self.message["id"]))
        self.assertEqual(second["candidates"], first["candidates"])
        self.assertEqual(second["routeHash"], first["routeHash"])



class MailStoreMigrationTests(unittest.TestCase):
    def test_existing_slice_a_database_is_migrated_in_place(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            database = connect_mail_database(temporary)
            database.executescript(
                """
                CREATE TABLE messages (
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
                CREATE INDEX messages_received_idx ON messages(received_at DESC, id DESC);
                """
            )
            database.execute(
                """
                CREATE TABLE mailbox_state (
                    mailbox_id TEXT PRIMARY KEY,
                    uid_validity INTEGER,
                    last_uid INTEGER NOT NULL DEFAULT 0,
                    last_sync_at TEXT,
                    last_error TEXT
                )
                """
            )
            database.execute(
                """
                CREATE TABLE attachments (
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
                )
                """
            )
            database.execute(
                """
                CREATE TABLE rejections (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    mailbox_id TEXT NOT NULL,
                    uid_validity INTEGER NOT NULL,
                    uid INTEGER NOT NULL,
                    reason TEXT NOT NULL,
                    size INTEGER,
                    created_at TEXT NOT NULL,
                    UNIQUE(mailbox_id, uid_validity, uid)
                )
                """
            )
            database.execute(
                """
                INSERT INTO mailbox_state (
                    mailbox_id, uid_validity, last_uid, last_sync_at, last_error
                ) VALUES ('legacy-mailbox', 55, 100, '2026-07-13T00:00:00Z', NULL)
                """
            )
            database.execute(
                """
                INSERT INTO messages (
                    id, dedupe_key, source, mailbox_id, uid_validity, uid,
                    message_id_header, raw_sha256, raw_path, received_at, sent_at,
                    from_json, to_json, cc_json, subject, body_text, status,
                    project_id, created_at, promoted_at
                ) VALUES (
                    'legacy-message', 'legacy-dedupe', 'gmail', 'legacy-account',
                    NULL, NULL, '<legacy@example.test>', 'a' || 'a',
                    'raw/legacy-message.eml', '2026-07-13T00:00:00Z',
                    '2026-07-13T00:00:00Z', '[]', '[]', '[]', 'Legacy evidence',
                    'preserve this evidence', 'new', NULL, '2026-07-13T00:00:00Z', NULL
                )
                """
            )
            database.execute(
                """
                INSERT INTO attachments (
                    id, message_id, ordinal, original_name, stored_name, mime_type,
                    disposition, size, sha256, path
                ) VALUES (
                    'legacy-attachment', 'legacy-message', 0, 'drawing.pdf',
                    'drawing.pdf', 'application/pdf', 'attachment', 7, 'b' || 'b',
                    'attachments/legacy-attachment.pdf'
                )
                """
            )
            database.commit()
            database.close()
            store = MailStore(temporary)
            columns = {
                row[1]
                for row in store._db.execute("PRAGMA table_info(messages)").fetchall()
            }
            self.assertIn("provider_message_key", columns)
            mailbox_columns = {
                row[1]
                for row in store._db.execute("PRAGMA table_info(mailbox_state)").fetchall()
            }
            mailbox_state = store.mailbox_state("legacy-mailbox")
            assert mailbox_state is not None
            self.assertIn("cursor_generation", mailbox_columns)
            self.assertIn("bootstrap_complete", mailbox_columns)
            self.assertIn("reconcile_required", mailbox_columns)
            self.assertEqual(mailbox_state["cursor_generation"], 0)
            self.assertEqual(mailbox_state["bootstrap_complete"], 0)
            self.assertEqual(mailbox_state["reconcile_required"], 0)
            self.assertEqual(
                store._db.execute("PRAGMA user_version").fetchone()[0],
                INTEGRATED_MAIL_SCHEMA_VERSION,
            )
            self.assertIsNotNone(
                store._db.execute(
                    "SELECT 1 FROM sqlite_master "
                    "WHERE type = 'table' AND name = 'imap_unresolved_uids'"
                ).fetchone()
            )
            preserved_message = store._db.execute(
                "SELECT subject, body_text FROM messages WHERE id = 'legacy-message'"
            ).fetchone()
            assert preserved_message is not None
            self.assertEqual(preserved_message["subject"], "Legacy evidence")
            self.assertEqual(preserved_message["body_text"], "preserve this evidence")
            preserved_attachment = store._db.execute(
                "SELECT path, sha256 FROM attachments WHERE id = 'legacy-attachment'"
            ).fetchone()
            assert preserved_attachment is not None
            self.assertEqual(
                preserved_attachment["path"], "attachments/legacy-attachment.pdf"
            )
            self.assertEqual(preserved_attachment["sha256"], "bb")
            self.assertEqual(store.list_catalog(), [])
            store.close()

    def test_schema_user_version_is_monotonic_and_rejects_future_databases(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = MailStore(temporary)
            self.assertEqual(
                store._db.execute("PRAGMA user_version").fetchone()[0],
                INTEGRATED_MAIL_SCHEMA_VERSION,
            )
            store.close()

            database = connect_mail_database(temporary)
            database.execute(
                f"PRAGMA user_version = {INTEGRATED_MAIL_SCHEMA_VERSION + 1}"
            )
            database.close()
            with self.assertRaisesRegex(IntakeError, "newer than supported"):
                MailStore(temporary)

    def test_real_v0_v1_and_v2_evidence_migrate_to_exact_v3(self) -> None:
        for version in (0, 1, 2):
            with self.subTest(version=version), tempfile.TemporaryDirectory() as temporary:
                create_legacy_mail_database(temporary, version)
                store = MailStore(temporary)
                self.assertEqual(
                    store._db.execute("PRAGMA user_version").fetchone()[0],
                    INTEGRATED_MAIL_SCHEMA_VERSION,
                )
                message = store._db.execute(
                    "SELECT subject, body_text FROM messages WHERE id = 'legacy-message'"
                ).fetchone()
                attachment = store._db.execute(
                    "SELECT path, sha256 FROM attachments WHERE id = 'legacy-attachment'"
                ).fetchone()
                cursor = store._db.execute(
                    "SELECT cursor, health_status, error_count FROM provider_cursors "
                    "WHERE provider = 'gmail' AND account_id = 'legacy-account'"
                ).fetchone()
                assert message is not None and attachment is not None
                self.assertEqual(tuple(message), ("Legacy evidence", "preserve this evidence"))
                self.assertEqual(tuple(attachment), ("attachments/legacy-attachment.pdf", "bb"))
                if version == 0:
                    self.assertIsNone(cursor)
                else:
                    assert cursor is not None
                    self.assertEqual(tuple(cursor), ("legacy-cursor", "error", 1))
                store._validate_integrated_schema()
                store.close()

    def test_zero_version_requires_recognized_schema(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            database = connect_mail_database(temporary)
            database.execute("CREATE TABLE unrelated_state (id TEXT PRIMARY KEY)")
            database.close()

            with self.assertRaisesRegex(IntakeError, "version 0 is unrecognized"):
                MailStore(temporary)

            database = connect_mail_database(temporary)
            self.assertEqual(database.execute("PRAGMA user_version").fetchone()[0], 0)
            self.assertIsNotNone(
                database.execute(
                    "SELECT 1 FROM sqlite_master "
                    "WHERE type = 'table' AND name = 'unrelated_state'"
                ).fetchone()
            )
            database.close()

    def test_malformed_legacy_table_rolls_back_without_stamping_v3(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            create_legacy_mail_database(temporary, 1)
            database = connect_mail_database(temporary)
            database.executescript(
                """
                DROP TABLE evidence_index_queue;
                CREATE TABLE evidence_index_queue (id TEXT PRIMARY KEY);
                """
            )
            database.execute("PRAGMA user_version = 1")
            database.close()

            with self.assertRaisesRegex(IntakeError, "version 1 is unrecognized"):
                MailStore(temporary)

            database = connect_mail_database(temporary)
            self.assertEqual(database.execute("PRAGMA user_version").fetchone()[0], 1)
            self.assertEqual(
                database.execute(
                    "SELECT subject FROM messages WHERE id = 'legacy-message'"
                ).fetchone()[0],
                "Legacy evidence",
            )
            self.assertEqual(
                [
                    row[1]
                    for row in database.execute(
                        "PRAGMA table_info(evidence_index_queue)"
                    )
                ],
                ["id"],
            )
            database.close()

    def test_final_schema_rejection_rolls_back_version_ddl_data_and_indexes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            create_legacy_mail_database(temporary, 1)
            before = database_snapshot(temporary)
            original_validation = MailStore._require_recognized_schema

            def reject_final(store: MailStore, version: int) -> None:
                original_validation(store, version)
                if version == MAIL_SCHEMA_VERSION:
                    raise IntakeError("forced final material validation failure")

            with patch.object(
                MailStore, "_require_recognized_schema", new=reject_final
            ):
                with self.assertRaisesRegex(IntakeError, "forced final"):
                    MailStore(temporary)
            self.assertEqual(database_snapshot(temporary), before)

    def test_every_migration_fault_boundary_restores_the_exact_pre_state(self) -> None:
        original_boundary = MailStore._migration_boundary
        for version in (0, 1, 2):
            with self.subTest(version=version), tempfile.TemporaryDirectory() as observed:
                create_legacy_mail_database(observed, version)
                phases: list[str] = []

                def observe(store: MailStore, phase: str) -> None:
                    original_boundary(store, phase)
                    phases.append(phase)

                with patch.object(MailStore, "_migration_boundary", new=observe):
                    migrated = MailStore(observed)
                    migrated.close()

            unique_phases = tuple(dict.fromkeys(phases))
            self.assertIn("transaction-begun", unique_phases)
            self.assertIn("user-version-set", unique_phases)
            self.assertIn("final-schema-validated", unique_phases)
            self.assertIn("commit-before", unique_phases)
            for phase in unique_phases:
                with (
                    self.subTest(version=version, phase=phase),
                    tempfile.TemporaryDirectory() as temporary,
                ):
                    create_legacy_mail_database(temporary, version)
                    before = database_snapshot(temporary)

                    def fail_at_boundary(store: MailStore, current: str) -> None:
                        original_boundary(store, current)
                        if current == phase:
                            raise IntakeError(f"forced migration fault at {current}")

                    with patch.object(
                        MailStore,
                        "_migration_boundary",
                        new=fail_at_boundary,
                    ):
                        with self.assertRaisesRegex(IntakeError, "forced migration fault"):
                            MailStore(temporary)
                    self.assertEqual(database_snapshot(temporary), before)

    def test_subprocess_final_semantic_failure_restores_exact_pre_state(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            create_legacy_mail_database(temporary, 1)
            before = database_snapshot(temporary)
            context = multiprocessing.get_context("spawn")
            parent_connection, child_connection = context.Pipe()
            process = context.Process(
                target=_run_final_schema_rejection,
                args=(temporary, child_connection),
            )
            try:
                process.start()
                child_connection.close()
                self.assertTrue(parent_connection.poll(15))
                event = parent_connection.recv()
                self.assertEqual(event[0:2], ("error", "IntakeError"))
                self.assertIn("final semantic rejection", event[2])
                process.join(timeout=10)
                self.assertFalse(process.is_alive())
                self.assertEqual(process.exitcode, 0)
            finally:
                if process.is_alive():
                    process.kill()
                    process.join(timeout=10)
                parent_connection.close()
                if process.exitcode is not None:
                    process.close()
            self.assertEqual(database_snapshot(temporary), before)

    def test_unrelated_v0_view_is_rejected_without_any_logical_change(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            database = connect_mail_database(temporary)
            database.executescript(
                """
                CREATE TABLE unrelated_state (id TEXT PRIMARY KEY, value TEXT NOT NULL);
                INSERT INTO unrelated_state VALUES ('preserve-me', 'exactly');
                CREATE VIEW unrelated_view AS SELECT id, value FROM unrelated_state;
                """
            )
            database.commit()
            database.close()
            before = database_snapshot(temporary)

            with self.assertRaisesRegex(IntakeError, "version 0 is unrecognized"):
                MailStore(temporary)
            self.assertEqual(database_snapshot(temporary), before)

    def test_semantically_hostile_checks_foreign_keys_and_indexes_are_rejected(self) -> None:
        mutations = (
            (
                "extra-check",
                "promoted_at TEXT\n        )",
                "promoted_at TEXT, CHECK(1 = 0)\n        )",
            ),
            (
                "comment-hidden-check",
                "CHECK(status IN ('active', 'inactive'))",
                "CHECK(1) /* CHECK(status IN ('active', 'inactive')) */",
            ),
            (
                "replaced-check",
                "CHECK(status IN ('active', 'inactive'))",
                "CHECK(status IS NOT NULL)",
            ),
            (
                "tautological-check",
                "CHECK(status IN ('active', 'inactive'))",
                "CHECK(status IN ('active', 'inactive') OR 1 = 1)",
            ),
            (
                "reordered-equivalent-check",
                "CHECK(status IN ('active', 'inactive'))",
                "CHECK(status IN ('inactive', 'active'))",
            ),
            (
                "strengthened-but-noncanonical-check",
                "CHECK(status IN ('active', 'inactive'))",
                "CHECK(status IN ('active', 'inactive') AND status IS NOT NULL)",
            ),
            (
                "foreign-key-on-update",
                "REFERENCES messages(id) ON DELETE CASCADE",
                "REFERENCES messages(id) ON UPDATE CASCADE ON DELETE CASCADE",
            ),
            (
                "foreign-key-match",
                "REFERENCES messages(id) ON DELETE CASCADE",
                "REFERENCES messages(id) ON DELETE CASCADE MATCH FULL",
            ),
            (
                "foreign-key-deferrable",
                "REFERENCES messages(id) ON DELETE CASCADE",
                "REFERENCES messages(id) ON DELETE CASCADE "
                "DEFERRABLE INITIALLY DEFERRED",
            ),
            (
                "foreign-key-explicit-default-deferrability",
                "REFERENCES messages(id) ON DELETE CASCADE",
                "REFERENCES messages(id) ON DELETE CASCADE "
                "NOT DEFERRABLE INITIALLY IMMEDIATE",
            ),
            (
                "foreign-key-delete-action",
                "REFERENCES messages(id) ON DELETE CASCADE",
                "REFERENCES messages(id) ON DELETE SET NULL",
            ),
            (
                "partial-index",
                "ON messages(received_at DESC, id DESC);",
                "ON messages(received_at DESC, id DESC) WHERE 1;",
            ),
            (
                "index-sort-order",
                "ON messages(received_at DESC, id DESC);",
                "ON messages(received_at ASC, id DESC);",
            ),
            (
                "index-collation",
                "ON messages(received_at DESC, id DESC);",
                "ON messages(received_at COLLATE NOCASE DESC, id DESC);",
            ),
            (
                "index-expression",
                "ON messages(received_at DESC, id DESC);",
                "ON messages((received_at || ''), id DESC);",
            ),
            (
                "index-uniqueness",
                "CREATE INDEX messages_received_idx",
                "CREATE UNIQUE INDEX messages_received_idx",
            ),
            (
                "index-extra-column",
                "ON messages(received_at DESC, id DESC);",
                "ON messages(received_at DESC, id DESC, subject);",
            ),
        )
        for name, old, new in mutations:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as temporary:
                store = MailStore(temporary)
                store.close()
                rewrite_mail_schema(temporary, old, new)
                before = database_snapshot(temporary)
                with self.assertRaisesRegex(
                    IntakeError,
                    "version 3 is unrecognized|"
                    "integrated mail database schema is unrecognized",
                ):
                    MailStore(temporary)
                self.assertEqual(database_snapshot(temporary), before)

    @unittest.skipUnless(hasattr(os, "symlink"), "symbolic links are unavailable")
    def test_database_leaf_and_sidecars_reject_unsafe_material_without_external_writes(self) -> None:
        with tempfile.TemporaryDirectory() as parent:
            parent_path = Path(parent)
            data = parent_path / "data"
            data.mkdir(mode=0o700)
            external = parent_path / "external.sqlite3"
            external.touch(mode=0o600)
            before = external.read_bytes()
            (data / "mail.sqlite3").symlink_to(external)
            with self.assertRaisesRegex(
                IntakeError,
                "mail database.*safely|SQLite store file.*unsafe",
            ):
                MailStore(data)
            self.assertEqual(external.read_bytes(), before)

        for unsafe_kind in ("directory", "permissions", "link-count", "owner"):
            with self.subTest(unsafe_kind=unsafe_kind), tempfile.TemporaryDirectory() as parent:
                parent_path = Path(parent)
                data = parent_path / "data"
                data.mkdir(mode=0o700)
                path = data / "mail.sqlite3"
                if unsafe_kind == "directory":
                    path.mkdir(mode=0o700)
                else:
                    path.touch(mode=0o600)
                if unsafe_kind == "permissions":
                    path.chmod(0o666)
                elif unsafe_kind == "link-count":
                    os.link(path, parent_path / "mail-hardlink.sqlite3")

                if unsafe_kind == "owner":
                    original_fstat = mail_intake_module.os.fstat
                    identity = (path.stat().st_dev, path.stat().st_ino)

                    def wrong_owner(fd: int) -> os.stat_result:
                        result = original_fstat(fd)
                        if (result.st_dev, result.st_ino) == identity:
                            values = list(result)
                            values[4] = result.st_uid + 1
                            return os.stat_result(values)
                        return result

                    context = patch.object(
                        mail_intake_module.os, "fstat", side_effect=wrong_owner
                    )
                else:
                    context = patch.object(
                        mail_intake_module.os,
                        "fstat",
                        side_effect=mail_intake_module.os.fstat,
                    )
                with context:
                    with self.assertRaisesRegex(IntakeError, "mail database.*unsafe|safely"):
                        MailStore(data)

        for sidecar in mail_intake_module._MAIL_DATABASE_SIDECARS:
            with self.subTest(sidecar=sidecar), tempfile.TemporaryDirectory() as parent:
                parent_path = Path(parent)
                data = parent_path / "data"
                store = MailStore(data)
                store.close()
                for suffix in mail_intake_module._MAIL_DATABASE_SIDECARS:
                    try:
                        (data / suffix).unlink()
                    except FileNotFoundError:
                        pass
                external = parent_path / f"external-{sidecar}"
                external.write_bytes(b"external-sidecar-must-not-change")
                external.chmod(0o600)
                before = external.read_bytes()
                (data / sidecar).symlink_to(external)
                with self.assertRaisesRegex(IntakeError, "sidecar.*safely"):
                    MailStore(data)
                self.assertEqual(external.read_bytes(), before)

    @unittest.skipUnless(hasattr(os, "symlink"), "symbolic links are unavailable")
    def test_database_replacement_races_never_modify_the_external_target(self) -> None:
        for initial in ("new", "existing"):
            for boundary in mail_intake_module._MAIL_DATABASE_OPEN_BOUNDARIES:
                with (
                    self.subTest(initial=initial, boundary=boundary),
                    tempfile.TemporaryDirectory() as parent,
                ):
                    parent_path = Path(parent)
                    data = parent_path / "data"
                    data.mkdir(mode=0o700)
                    path = data / "mail.sqlite3"
                    if initial == "existing":
                        path.touch(mode=0o600)
                    external = parent_path / "external.sqlite3"
                    database = sqlite3.connect(external)
                    database.execute("CREATE TABLE marker (value TEXT NOT NULL)")
                    database.execute("INSERT INTO marker VALUES ('untouched')")
                    database.commit()
                    database.close()
                    external.chmod(0o600)
                    before = external.read_bytes()
                    original_boundary = MailStore._database_open_boundary
                    raced = False

                    def replace_database(store: MailStore, phase: str) -> None:
                        nonlocal raced
                        original_boundary(store, phase)
                        if phase == boundary and not raced:
                            raced = True
                            path.unlink()
                            path.symlink_to(external)

                    with patch.object(
                        MailStore, "_database_open_boundary", new=replace_database
                    ):
                        with self.assertRaisesRegex(IntakeError, "identity|unsafe"):
                            MailStore(data)
                    self.assertTrue(raced)
                    self.assertEqual(external.read_bytes(), before)
                    database = sqlite3.connect(external)
                    self.assertEqual(
                        database.execute("SELECT value FROM marker").fetchone()[0],
                        "untouched",
                    )
                    self.assertEqual(database.execute("PRAGMA user_version").fetchone()[0], 0)
                    database.close()

    def test_live_database_and_wal_sidecar_replacement_fail_identity_checks(self) -> None:
        for name in ("mail.sqlite3", "mail.sqlite3-wal", "mail.sqlite3-shm"):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as temporary:
                store = MailStore(temporary)
                path = Path(temporary) / name
                self.assertTrue(path.is_file())
                retired = Path(temporary) / f"retired-{name}"
                path.rename(retired)
                marker = f"replacement:{name}".encode("ascii")
                path.write_bytes(marker)
                path.chmod(0o600)
                try:
                    with self.assertRaisesRegex(
                        IntakeError, "database.*(unsafe|identity drift)"
                    ):
                        store.status()
                    self.assertEqual(path.read_bytes(), marker)
                finally:
                    store.close()

    def test_wal_checkpoint_restore_and_clean_reopen_preserve_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as parent:
            parent_path = Path(parent)
            source = parent_path / "source"
            store = MailStore(source)
            raw = sample_mail(subject="WAL restore evidence")
            result = store.ingest(raw, source="import", mailbox_id="manual-import")
            store._db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            store.close()

            restored = parent_path / "restored"
            restored.mkdir(mode=0o700)
            shutil.copy2(source / "mail.sqlite3", restored / "mail.sqlite3")
            os.chmod(restored / "mail.sqlite3", 0o600)
            shutil.copytree(source / "raw", restored / "raw")
            shutil.copytree(source / "attachments", restored / "attachments")

            for reopen in range(2):
                with self.subTest(reopen=reopen):
                    restored_store = MailStore(restored)
                    self.assertEqual(restored_store.status()["messageCount"], 1)
                    self.assertEqual(restored_store.read_raw(str(result["id"])), raw)
                    restored_store.close()

    def test_concurrent_database_openers_serialize_schema_initialization(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            opener_count = 12
            barrier = threading.Barrier(opener_count)
            errors: list[BaseException] = []
            versions: list[int] = []
            result_lock = threading.Lock()

            def open_store() -> None:
                try:
                    barrier.wait(timeout=5)
                    store = MailStore(temporary)
                    version = int(store._db.execute("PRAGMA user_version").fetchone()[0])
                    self.assertIsNotNone(
                        store._db.execute(
                            "SELECT 1 FROM sqlite_master "
                            "WHERE type = 'table' AND name = 'imap_unresolved_uids'"
                        ).fetchone()
                    )
                    store.close()
                    with result_lock:
                        versions.append(version)
                except BaseException as error:
                    with result_lock:
                        errors.append(error)

            threads = [threading.Thread(target=open_store) for _ in range(opener_count)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=15)
            self.assertFalse(any(thread.is_alive() for thread in threads))
            self.assertEqual(errors, [])
            self.assertEqual(
                versions,
                [INTEGRATED_MAIL_SCHEMA_VERSION] * opener_count,
            )

    def test_database_close_keeps_constructor_gate_through_wal_teardown(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            closing_store = MailStore(temporary)
            closing_connection = closing_store._db
            close_started = threading.Event()
            release_close = threading.Event()
            opener_finished = threading.Event()
            errors: list[BaseException] = []
            opened: list[MailStore] = []
            original_close = mail_intake_module._GuardedSQLiteConnection.close

            def blocking_close(connection: object) -> None:
                if connection is closing_connection:
                    close_started.set()
                    if not release_close.wait(timeout=5):
                        raise AssertionError("timed out holding SQLite close")
                original_close(connection)

            def close_store() -> None:
                try:
                    closing_store.close()
                except BaseException as error:
                    errors.append(error)

            def open_store() -> None:
                try:
                    opened.append(MailStore(temporary))
                except BaseException as error:
                    errors.append(error)
                finally:
                    opener_finished.set()

            closer = threading.Thread(target=close_store)
            opener = threading.Thread(target=open_store)
            try:
                with patch.object(
                    mail_intake_module._GuardedSQLiteConnection,
                    "close",
                    new=blocking_close,
                ):
                    closer.start()
                    self.assertTrue(close_started.wait(timeout=5))
                    opener.start()
                    self.assertFalse(opener_finished.wait(timeout=0.1))
                    release_close.set()
                    closer.join(timeout=5)
                    opener.join(timeout=5)
                self.assertFalse(closer.is_alive())
                self.assertFalse(opener.is_alive())
                self.assertEqual(errors, [])
                self.assertEqual(len(opened), 1)
                self.assertEqual(
                    int(opened[0]._db.execute("PRAGMA user_version").fetchone()[0]),
                    INTEGRATED_MAIL_SCHEMA_VERSION,
                )
            finally:
                release_close.set()
                closer.join(timeout=5)
                opener.join(timeout=5)
                for store in opened:
                    store.close()
                if not closing_store._closed:
                    closing_store.close()

    def test_database_close_waits_for_constructor_publication_lease(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            closing_store = MailStore(temporary)
            constructor_entered = threading.Event()
            release_constructor = threading.Event()
            close_finished = threading.Event()
            errors: list[BaseException] = []
            opened: list[MailStore] = []
            original_prepare = MailStore._prepare_sqlite_store_file

            def blocking_prepare(store: MailStore, name: str, *, create: bool) -> None:
                if store is not closing_store and name == "mail.sqlite3":
                    constructor_entered.set()
                    if not release_constructor.wait(timeout=5):
                        raise AssertionError("timed out holding constructor publication lease")
                original_prepare(store, name, create=create)

            def open_store() -> None:
                try:
                    opened.append(MailStore(temporary))
                except BaseException as error:
                    errors.append(error)

            def close_store() -> None:
                try:
                    closing_store.close()
                except BaseException as error:
                    errors.append(error)
                finally:
                    close_finished.set()

            opener = threading.Thread(target=open_store)
            closer = threading.Thread(target=close_store)
            try:
                with patch.object(
                    MailStore,
                    "_prepare_sqlite_store_file",
                    new=blocking_prepare,
                ):
                    opener.start()
                    self.assertTrue(constructor_entered.wait(timeout=5))
                    closer.start()
                    self.assertFalse(close_finished.wait(timeout=0.1))
                    release_constructor.set()
                    opener.join(timeout=5)
                    closer.join(timeout=5)
                self.assertFalse(opener.is_alive())
                self.assertFalse(closer.is_alive())
                self.assertEqual(errors, [])
                self.assertEqual(len(opened), 1)
                self.assertTrue(closing_store._closed)
            finally:
                release_constructor.set()
                opener.join(timeout=5)
                closer.join(timeout=5)
                for store in opened:
                    store.close()
                if not closing_store._closed:
                    closing_store.close()

    def test_concurrent_close_is_idempotent_for_one_store(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = MailStore(temporary)
            barrier = threading.Barrier(2)
            errors: list[BaseException] = []

            def close_store() -> None:
                try:
                    barrier.wait(timeout=5)
                    store.close()
                except BaseException as error:
                    errors.append(error)

            closers = [threading.Thread(target=close_store) for _ in range(2)]
            for closer in closers:
                closer.start()
            for closer in closers:
                closer.join(timeout=5)
            self.assertFalse(any(closer.is_alive() for closer in closers))
            self.assertEqual(errors, [])
            self.assertTrue(store._closed)
            store.close()

    def test_existing_routing_database_adds_immutable_confirmation_columns(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            database = sqlite3.connect(Path(temporary) / "mail.sqlite3")
            database.executescript(
                """
                CREATE TABLE intake_cases (
                    id TEXT PRIMARY KEY,
                    message_id TEXT NOT NULL UNIQUE,
                    status TEXT NOT NULL DEFAULT 'needs_routing_review',
                    client_id TEXT,
                    project_id TEXT,
                    route_hash TEXT,
                    version INTEGER NOT NULL DEFAULT 1,
                    assigned_by TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    promoted_at TEXT
                );
                CREATE TABLE promotions (
                    id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL UNIQUE,
                    message_id TEXT NOT NULL UNIQUE,
                    client_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    canonical_path TEXT NOT NULL UNIQUE,
                    manifest_sha256 TEXT NOT NULL,
                    route_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )
            database.commit()
            database.close()
            os.chmod(Path(temporary) / "mail.sqlite3", 0o600)

            store = MailStore(temporary)
            case_columns = {
                row[1]
                for row in store._db.execute("PRAGMA table_info(intake_cases)").fetchall()
            }
            promotion_columns = {
                row[1]
                for row in store._db.execute("PRAGMA table_info(promotions)").fetchall()
            }
            self.assertIn("routing_confirmation_id", case_columns)
            self.assertIn("routing_snapshot_sha256", case_columns)
            self.assertIn("routing_confirmation_id", promotion_columns)
            self.assertIn("routing_snapshot_sha256", promotion_columns)
            self.assertIn("evidence_bytes", promotion_columns)
            confirmation_columns = {
                row[1]
                for row in store._db.execute(
                    "PRAGMA table_info(routing_confirmations)"
                ).fetchall()
            }
            self.assertIn("envelope_bytes", confirmation_columns)
            store.close()

    def test_current_main_promotion_schema_converges_to_integrated_v4(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            create_current_main_promotion_database(temporary)
            database = sqlite3.connect(Path(temporary) / "mail.sqlite3")
            try:
                self.assertEqual(
                    mail_intake_module._sqlite_schema_sha256(database),
                    mail_intake_module.CURRENT_MAIN_PROMOTION_SCHEMA_SHA256,
                )
                self.assertEqual(database.execute("PRAGMA user_version").fetchone()[0], 0)
            finally:
                database.close()

            store = MailStore(temporary)
            try:
                self.assertEqual(
                    store._db.execute("PRAGMA user_version").fetchone()[0],
                    INTEGRATED_MAIL_SCHEMA_VERSION,
                )
                self.assertEqual(
                    mail_intake_module._sqlite_schema_sha256(store._db),
                    "3eec87158a3e543b957fc529509dbb82b1d758c636edc949e91e7981e2bfbcb1",
                )
                self.assertIsNotNone(
                    store._db.execute(
                        "SELECT 1 FROM sqlite_master "
                        "WHERE type = 'table' AND name = 'imap_unresolved_uids'"
                    ).fetchone()
                )
            finally:
                store.close()

            reopened = MailStore(temporary)
            reopened.close()

    def test_promotion_schema_fault_boundaries_are_atomic_and_resumable(self) -> None:
        original_boundary = MailStore._promotion_migration_boundary
        with tempfile.TemporaryDirectory() as observed:
            create_released_v3_database(observed)
            phases: list[str] = []

            def observe(store: MailStore, phase: str) -> None:
                original_boundary(store, phase)
                phases.append(phase)

            with patch.object(
                MailStore,
                "_promotion_migration_boundary",
                new=observe,
            ):
                migrated = MailStore(observed)
                migrated.close()

        unique_phases = tuple(dict.fromkeys(phases))
        self.assertEqual(
            unique_phases,
            (
                "base-schema-created",
                "columns-and-indexes-upgraded",
                "hardening-schema-created",
                "cases-backfilled",
                "metadata-updated",
                "commit-before",
            ),
        )
        for phase in unique_phases:
            with self.subTest(phase=phase), tempfile.TemporaryDirectory() as temporary:
                create_released_v3_database(temporary)
                before = database_snapshot(temporary)

                def fail_at_boundary(store: MailStore, current: str) -> None:
                    original_boundary(store, current)
                    if current == phase:
                        raise IntakeError(
                            f"forced promotion migration fault at {current}"
                        )

                with patch.object(
                    MailStore,
                    "_promotion_migration_boundary",
                    new=fail_at_boundary,
                ):
                    with self.assertRaisesRegex(
                        IntakeError, "forced promotion migration fault"
                    ):
                        MailStore(temporary)
                self.assertEqual(database_snapshot(temporary), before)

                resumed = MailStore(temporary)
                self.assertEqual(
                    resumed._db.execute("PRAGMA user_version").fetchone()[0],
                    INTEGRATED_MAIL_SCHEMA_VERSION,
                )
                resumed.close()

    def test_current_main_v3_stage_is_resumable_after_process_stop(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            create_current_main_promotion_database(temporary)
            database = sqlite3.connect(Path(temporary) / "mail.sqlite3")
            database.row_factory = sqlite3.Row
            try:
                mail_intake_module._upgrade_schema_material(database, 0)
                database.execute(f"PRAGMA user_version = {MAIL_SCHEMA_VERSION}")
                database.commit()
                self.assertEqual(
                    mail_intake_module._sqlite_schema_sha256(database),
                    "3eec87158a3e543b957fc529509dbb82b1d758c636edc949e91e7981e2bfbcb1",
                )
            finally:
                database.close()

            resumed = MailStore(temporary)
            try:
                self.assertEqual(
                    resumed._db.execute("PRAGMA user_version").fetchone()[0],
                    INTEGRATED_MAIL_SCHEMA_VERSION,
                )
                resumed._validate_integrated_schema()
            finally:
                resumed.close()

    def test_legacy_read_only_database_modes_normalize_before_main_migration(self) -> None:
        for mode in (0o640, 0o644):
            with self.subTest(mode=oct(mode)), tempfile.TemporaryDirectory() as temporary:
                create_current_main_promotion_database(temporary)
                database_path = Path(temporary) / "mail.sqlite3"
                database_path.chmod(mode)

                store = MailStore(temporary)
                try:
                    self.assertEqual(
                        store._db.execute("PRAGMA user_version").fetchone()[0],
                        INTEGRATED_MAIL_SCHEMA_VERSION,
                    )
                    self.assertEqual(
                        stat.S_IMODE(database_path.stat().st_mode),
                        0o600,
                    )
                finally:
                    store.close()

    def test_legacy_evidence_directory_modes_normalize_before_main_migration(self) -> None:
        for mode in (0o750, 0o755):
            with self.subTest(mode=oct(mode)), tempfile.TemporaryDirectory() as temporary:
                create_current_main_promotion_database(temporary)
                evidence_roots = (
                    Path(temporary) / "raw",
                    Path(temporary) / "attachments",
                )
                for evidence_root in evidence_roots:
                    evidence_root.mkdir(mode=0o700)
                    evidence_root.chmod(mode)

                store = MailStore(temporary)
                try:
                    self.assertEqual(
                        store._db.execute("PRAGMA user_version").fetchone()[0],
                        INTEGRATED_MAIL_SCHEMA_VERSION,
                    )
                    self.assertEqual(store.status()["evidenceOrphans"]["unsafeCount"], 0)
                    for evidence_root in evidence_roots:
                        self.assertEqual(
                            stat.S_IMODE(evidence_root.stat().st_mode),
                            0o700,
                        )
                finally:
                    store.close()

    def test_writable_legacy_evidence_directory_mode_fails_closed(self) -> None:
        for evidence_name in ("raw", "attachments"):
            with self.subTest(evidence_name=evidence_name), tempfile.TemporaryDirectory() as temporary:
                create_current_main_promotion_database(temporary)
                evidence_root = Path(temporary) / evidence_name
                evidence_root.mkdir(mode=0o700)
                evidence_root.chmod(0o777)

                with self.assertRaisesRegex(
                    IntakeError,
                    f"legacy {evidence_name} evidence directory.*unsafe",
                ):
                    MailStore(temporary)

    @unittest.skipUnless(hasattr(os, "symlink"), "symbolic links are unavailable")
    def test_legacy_evidence_directory_normalization_rejects_path_replacement(self) -> None:
        with tempfile.TemporaryDirectory() as parent:
            data = Path(parent) / "data"
            data.mkdir(mode=0o700)
            create_current_main_promotion_database(data)
            raw = data / "raw"
            raw.mkdir(mode=0o700)
            raw.chmod(0o755)
            raw_identity = (raw.stat().st_dev, raw.stat().st_ino)
            retired = data / "retired-raw"
            external = Path(parent) / "external"
            external.mkdir(mode=0o700)
            external_mode = stat.S_IMODE(external.stat().st_mode)
            original_fchmod = mail_intake_module.os.fchmod
            replaced = False

            def replace_after_normalization(fd: int, mode: int) -> None:
                nonlocal replaced
                original_fchmod(fd, mode)
                descriptor = os.fstat(fd)
                if (
                    not replaced
                    and stat.S_ISDIR(descriptor.st_mode)
                    and (descriptor.st_dev, descriptor.st_ino) == raw_identity
                ):
                    replaced = True
                    raw.rename(retired)
                    raw.symlink_to(external, target_is_directory=True)

            with patch.object(
                mail_intake_module.os,
                "fchmod",
                side_effect=replace_after_normalization,
            ):
                with self.assertRaisesRegex(
                    IntakeError,
                    "legacy raw evidence directory.*changed",
                ):
                    MailStore(data)
            self.assertTrue(replaced)
            self.assertEqual(stat.S_IMODE(external.stat().st_mode), external_mode)

    @unittest.skipUnless(hasattr(os, "symlink"), "symbolic links are unavailable")
    def test_legacy_mode_normalization_rejects_path_replacement(self) -> None:
        with tempfile.TemporaryDirectory() as parent:
            data = Path(parent) / "data"
            data.mkdir(mode=0o700)
            create_current_main_promotion_database(data)
            database_path = data / "mail.sqlite3"
            database_path.chmod(0o644)
            database_identity = (
                database_path.stat().st_dev,
                database_path.stat().st_ino,
            )
            retired = data / "retired-mail.sqlite3"
            external = Path(parent) / "external.sqlite3"
            external.write_bytes(b"external database must remain untouched")
            external.chmod(0o600)
            external_before = external.read_bytes()
            original_fchmod = mail_intake_module.os.fchmod
            replaced = False

            def replace_after_normalization(fd: int, mode: int) -> None:
                nonlocal replaced
                original_fchmod(fd, mode)
                descriptor = os.fstat(fd)
                if (
                    not replaced
                    and (descriptor.st_dev, descriptor.st_ino) == database_identity
                ):
                    replaced = True
                    database_path.rename(retired)
                    database_path.symlink_to(external)

            with patch.object(
                mail_intake_module.os,
                "fchmod",
                side_effect=replace_after_normalization,
            ):
                with self.assertRaisesRegex(IntakeError, "mail database.*unsafe"):
                    MailStore(data)
            self.assertTrue(replaced)
            self.assertEqual(external.read_bytes(), external_before)
            self.assertEqual(stat.S_IMODE(external.stat().st_mode), 0o600)

    def test_evidence_migration_is_idempotent_across_restart(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store, evidence = promoted_evidence_fixture(temporary)
            confirmation_id = evidence["assigned"]["routingConfirmationId"]
            promotion_id = evidence["promoted"]["promotion"]["id"]
            store.close()

            for _restart in range(2):
                reopened = MailStore(temporary)
                self.assertEqual(
                    reopened._db.execute(
                        "SELECT value FROM schema_metadata "
                        "WHERE key = 'evidence_schema_version'"
                    ).fetchone()[0],
                    "3",
                )
                self.assertEqual(
                    reopened._db.execute(
                        "SELECT id FROM routing_confirmations"
                    ).fetchone()[0],
                    confirmation_id,
                )
                self.assertEqual(
                    reopened._db.execute("SELECT id FROM promotions").fetchone()[0],
                    promotion_id,
                )
                trigger_names = {
                    row[0]
                    for row in reopened._db.execute(
                        "SELECT name FROM sqlite_master WHERE type = 'trigger'"
                    ).fetchall()
                }
                self.assertTrue(
                    {
                        "routing_confirmations_no_update",
                        "routing_confirmations_no_delete",
                        "promotions_no_update",
                        "promotions_no_delete",
                        "audit_events_no_update",
                        "audit_events_no_delete",
                    }.issubset(trigger_names)
                )
                reopened.close()

    def test_v2_promotion_migration_does_not_fabricate_publication_history(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store, evidence = promoted_evidence_fixture(temporary)
            promotion = evidence["promoted"]["promotion"]
            promotion_id = promotion["id"]
            legacy_metadata = {
                "tenant_id": "factory-default",
                "product": "factory",
                "client_id": promotion["clientId"],
                "project_id": promotion["projectId"],
                "case_id": promotion["caseId"],
                "message_id": promotion["messageId"],
                "source_sha256": promotion["sourceSha256"],
                "manifest_sha256": promotion["manifestSha256"],
                "routing_confirmation_id": promotion["confirmationId"],
                "routing_envelope_sha256": promotion[
                    "confirmationEnvelopeSha256"
                ],
                "promotion_id": promotion["id"],
                "promotion_evidence_sha256": promotion["evidenceSha256"],
                "actor_principal": promotion["actorPrincipal"],
                "canonical_path": promotion["canonicalPath"],
                "evidence_status": "immutable_received",
            }
            store._db.executescript(
                """
                DROP TRIGGER promotions_no_update;
                DROP TRIGGER promotion_journal_no_delete;
                DROP TRIGGER promotion_intents_no_delete;
                DROP TRIGGER evidence_index_queue_evidence_no_update;
                DROP TRIGGER evidence_index_queue_no_delete;
                UPDATE evidence_index_queue
                   SET promotion_id = NULL,
                       promotion_intent_id = NULL,
                       payload_sha256 = NULL;
                UPDATE promotions SET intent_id = NULL;
                DELETE FROM promotion_journal;
                DELETE FROM promotion_intents;
                UPDATE schema_metadata
                   SET value = '2'
                 WHERE key = 'evidence_schema_version';
                """
            )
            store._db.execute(
                "UPDATE evidence_index_queue SET metadata_json = ?",
                (
                    mail_module._canonical_json(legacy_metadata)
                    .decode("utf-8")
                    .strip(),
                ),
            )
            store._db.commit()
            store.close()

            reopened = MailStore(temporary)
            try:
                self.assertEqual(
                    reopened._db.execute(
                        "SELECT value FROM schema_metadata "
                        "WHERE key = 'evidence_schema_version'"
                    ).fetchone()[0],
                    "3",
                )
                self.assertEqual(
                    reopened._db.execute(
                        "SELECT COUNT(*) FROM promotion_intents"
                    ).fetchone()[0],
                    0,
                )
                self.assertEqual(
                    reopened._db.execute(
                        "SELECT COUNT(*) FROM promotion_journal"
                    ).fetchone()[0],
                    0,
                )
                row = reopened._db.execute(
                    "SELECT * FROM promotions WHERE id = ?", (promotion_id,)
                ).fetchone()
                self.assertIsNotNone(row)
                self.assertEqual(
                    reopened._validated_promotion_payload(row)["publicationState"],
                    "legacy_committed",
                )
                self.assertEqual(
                    reopened._db.execute(
                        "SELECT COUNT(*) FROM committed_evidence_index_queue"
                    ).fetchone()[0],
                    1,
                )
            finally:
                reopened.close()

    def test_future_store_and_envelope_versions_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            database = sqlite3.connect(Path(temporary) / "mail.sqlite3")
            database.executescript(
                """
                CREATE TABLE schema_metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                INSERT INTO schema_metadata (key, value)
                VALUES ('evidence_schema_version', '999');
                """
            )
            database.close()
            os.chmod(Path(temporary) / "mail.sqlite3", 0o600)
            with self.assertRaisesRegex(IntakeError, "future evidence schema"):
                MailStore(temporary)
            database = sqlite3.connect(Path(temporary) / "mail.sqlite3")
            self.assertIsNone(
                database.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'messages'"
                ).fetchone()
            )
            database.close()

        with tempfile.TemporaryDirectory() as temporary:
            store, _evidence = promoted_evidence_fixture(temporary)
            store._db.execute("DROP TRIGGER promotions_no_update")
            store._db.execute("UPDATE promotions SET evidence_version = 999")
            store._db.commit()
            store.close()
            with self.assertRaisesRegex(IntakeError, "future promotions evidence"):
                MailStore(temporary)

    def test_legacy_confirmation_evidence_fails_without_fabricating_history(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            database = sqlite3.connect(Path(temporary) / "mail.sqlite3")
            database.executescript(
                """
                CREATE TABLE routing_confirmations (
                    id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL,
                    case_version INTEGER NOT NULL,
                    route_hash TEXT NOT NULL,
                    candidate_snapshot_sha256 TEXT NOT NULL,
                    snapshot_sha256 TEXT NOT NULL,
                    snapshot_json TEXT NOT NULL,
                    selected_client_id TEXT NOT NULL,
                    selected_project_id TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(case_id, case_version)
                );
                INSERT INTO routing_confirmations (
                    id, case_id, case_version, route_hash,
                    candidate_snapshot_sha256, snapshot_sha256, snapshot_json,
                    selected_client_id, selected_project_id, actor, created_at
                ) VALUES (
                    'routeconf_legacy', 'case_legacy', 2,
                    'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',
                    'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb',
                    'cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc',
                    '{}', 'cli_legacy', 'prj_legacy', 'basic:legacy-operator',
                    '2026-07-01T00:00:00Z'
                );
                """
            )
            database.close()
            os.chmod(Path(temporary) / "mail.sqlite3", 0o600)
            with self.assertRaisesRegex(
                IntakeError,
                "legacy routing confirmation|mail database schema version 0 is unrecognized",
            ):
                MailStore(temporary)

            database = sqlite3.connect(Path(temporary) / "mail.sqlite3")
            self.assertEqual(
                database.execute(
                    "SELECT snapshot_json, actor FROM routing_confirmations"
                ).fetchone(),
                ("{}", "basic:legacy-operator"),
            )
            columns = {
                row[1]
                for row in database.execute(
                    "PRAGMA table_info(routing_confirmations)"
                ).fetchall()
            }
            if "envelope_bytes" in columns:
                self.assertIsNone(
                    database.execute(
                        "SELECT envelope_bytes FROM routing_confirmations"
                    ).fetchone()[0]
                )
            if database.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'audit_events'"
            ).fetchone():
                self.assertEqual(
                    database.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0],
                    0,
                )
            database.close()



class ImapSyncTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.store = MailStore(self.temporary.name)
        self.config = ImapConfig("imap.example.test", 993, "factory@example.test", "secret")

    def tearDown(self) -> None:
        self.store.close()
        self.temporary.cleanup()

    def test_uid_parser_accepts_only_the_rfc_unsigned_32_bit_range(self) -> None:
        valid, fingerprints, invalid_count = mail_intake_module._parse_imap_search(
            [
                b"1 4294967295 0 -1 +1 4294967296 not-a-uid",
            ]
        )
        self.assertEqual(valid, [1, IMAP_MAX_UID])
        self.assertEqual(invalid_count, 5)
        self.assertEqual(len(fingerprints), 5)

    def test_bootstrap_delta_and_uidvalidity_reset(self) -> None:
        messages = {7: sample_mail(subject="Seven"), 8: sample_mail(subject="Eight")}
        first_client = FakeImap(messages, validity=55)
        first = sync_imap_once(
            self.store, self.config, client_factory=lambda *args, **kwargs: first_client
        )
        self.assertEqual(first["mode"], "bootstrap")
        self.assertEqual(first["messagesSynced"], 2)
        self.assertIn(("UID", "SEARCH", None, "ALL"), first_client.calls)

        messages[9] = sample_mail(subject="Nine")
        second_client = FakeImap(messages, validity=55)
        second = sync_imap_once(
            self.store, self.config, client_factory=lambda *args, **kwargs: second_client
        )
        self.assertEqual(second["mode"], "delta")
        self.assertEqual(second["messagesSynced"], 1)
        self.assertIn(("UID", "SEARCH", None, "UID", "9:*"), second_client.calls)

        reset_client = FakeImap({1: sample_mail(subject="Reset")}, validity=56)
        reset = sync_imap_once(
            self.store, self.config, client_factory=lambda *args, **kwargs: reset_client
        )
        self.assertEqual(reset["mode"], "bootstrap")
        self.assertEqual(reset["uidValidity"], 56)
        self.assertEqual(self.store.status()["messageCount"], 4)

    def test_bootstrap_processes_the_oldest_uid_frontier_without_skipping(self) -> None:
        messages = {
            uid: sample_mail(subject=f"Bootstrap UID {uid}")
            for uid in range(1, MAX_FETCH_PER_SYNC + 2)
        }
        first = sync_imap_once(
            self.store,
            self.config,
            client_factory=lambda *args, **kwargs: FakeImap(messages, validity=55),
        )
        second = sync_imap_once(
            self.store,
            self.config,
            client_factory=lambda *args, **kwargs: FakeImap(messages, validity=55),
        )
        stored_uids = {
            int(row[0])
            for row in self.store._db.execute(
                "SELECT uid FROM messages WHERE source = 'imap'"
            ).fetchall()
        }
        self.assertEqual(first["messagesSynced"], MAX_FETCH_PER_SYNC)
        self.assertEqual(second["messagesSynced"], 1)
        self.assertEqual(first["lastUid"], MAX_FETCH_PER_SYNC)
        self.assertEqual(second["lastUid"], MAX_FETCH_PER_SYNC + 1)
        self.assertEqual(stored_uids, set(range(1, MAX_FETCH_PER_SYNC + 2)))

    def test_adversarial_uid_order_is_normalized_across_two_syncs(self) -> None:
        messages = {
            uid: sample_mail(subject=f"Adversarial UID {uid}") for uid in range(1, 101)
        }
        adversarial_order = [100, *range(1, 100)]
        with patch.object(mail_intake_module, "MAX_FETCH_PER_SYNC", 50):
            first = sync_imap_once(
                self.store,
                self.config,
                client_factory=lambda *args, **kwargs: OrderedSearchImap(
                    messages, adversarial_order, validity=55
                ),
            )
            first_state = self.store.mailbox_state(self.config.mailbox_id)
            second = sync_imap_once(
                self.store,
                self.config,
                client_factory=lambda *args, **kwargs: OrderedSearchImap(
                    messages, adversarial_order, validity=55
                ),
            )
            second_state = self.store.mailbox_state(self.config.mailbox_id)
        assert first_state is not None
        assert second_state is not None
        stored_uids = {
            int(row[0])
            for row in self.store._db.execute(
                "SELECT uid FROM messages WHERE source = 'imap'"
            ).fetchall()
        }
        self.assertEqual(adversarial_order, [100, *range(1, 100)])
        self.assertEqual(first["lastUid"], 50)
        self.assertEqual(first_state["bootstrap_complete"], 0)
        self.assertEqual(second["lastUid"], 100)
        self.assertEqual(second_state["bootstrap_complete"], 1)
        self.assertEqual(stored_uids, set(range(1, 101)))

    def test_legacy_imap_cursor_recovers_sixty_missing_messages_once(self) -> None:
        messages = {
            uid: sample_mail(subject=f"Legacy IMAP UID {uid}") for uid in range(1, 101)
        }
        for uid in range(1, 41):
            self.store.ingest(
                messages[uid],
                source="imap",
                mailbox_id=self.config.mailbox_id,
                uid_validity=55,
                uid=uid,
            )
        with self.store._db:
            self.store._db.execute(
                """
                INSERT INTO mailbox_state (
                    mailbox_id, uid_validity, last_uid, cursor_generation,
                    bootstrap_complete, last_sync_at, last_error
                ) VALUES (?, 55, 100, 0, 0, '2026-07-13T00:00:00Z', NULL)
                """,
                (self.config.mailbox_id,),
            )
        clients: list[FakeImap] = []
        results: list[dict[str, object]] = []
        for _ in range(4):
            client = FakeImap(messages, validity=55)
            clients.append(client)
            results.append(
                sync_imap_once(
                    self.store,
                    self.config,
                    client_factory=lambda *args, _client=client, **kwargs: _client,
                )
            )
        state = self.store.mailbox_state(self.config.mailbox_id)
        assert state is not None
        stored_uids = {
            int(row[0])
            for row in self.store._db.execute(
                "SELECT uid FROM messages WHERE source = 'imap'"
            ).fetchall()
        }
        self.assertEqual(results[0]["messagesSynced"], 40)
        self.assertEqual(sum(int(result["messagesSynced"]) for result in results), 60)
        self.assertEqual(stored_uids, set(range(1, 101)))
        self.assertEqual(state["cursor_generation"], 1)
        self.assertEqual(state["last_uid"], 100)
        self.assertEqual(state["bootstrap_complete"], 1)
        self.assertEqual(results[3]["mode"], "delta")
        self.assertIn(("UID", "SEARCH", None, "UID", "101:*"), clients[3].calls)
        self.assertNotIn(("UID", "SEARCH", None, "ALL"), clients[3].calls)

    def test_unprocessed_imap_evidence_does_not_advance_the_cursor(self) -> None:
        messages = {1: sample_mail(subject="One"), 2: sample_mail(subject="Two")}

        class FailingImap(FakeImap):
            def uid(self, command: str, *args: object):
                if command == "FETCH" and args == ("2", "(RFC822)"):
                    raise OSError("temporary fetch failure")
                return super().uid(command, *args)

        first = sync_imap_once(
            self.store,
            self.config,
            client_factory=lambda *args, **kwargs: FailingImap(messages, validity=55),
        )
        state = self.store.mailbox_state(self.config.mailbox_id)
        assert state is not None
        self.assertEqual(state["last_uid"], 2)
        self.assertEqual(self.store.status()["messageCount"], 1)
        self.assertFalse(first["healthy"])
        self.assertEqual(first["unresolvedUids"], 1)
        recovered = sync_imap_once(
            self.store,
            self.config,
            client_factory=lambda *args, **kwargs: FakeImap(messages, validity=55),
        )
        self.assertEqual(recovered["lastUid"], 2)
        self.assertEqual(recovered["resolvedUids"], 1)
        self.assertTrue(recovered["healthy"])
        self.assertEqual(self.store.status()["messageCount"], 2)

    def test_committed_uid_with_corrupt_files_requires_refetch_and_clean_retry(self) -> None:
        raw = sample_mail(subject="Committed but corrupt")
        first_ingest = self.store.ingest(
            raw,
            source="imap",
            mailbox_id=self.config.mailbox_id,
            uid_validity=55,
            uid=1,
        )
        message_id = str(first_ingest["id"])
        message_row = self.store._db.execute(
            "SELECT * FROM messages WHERE id = ?", (message_id,)
        ).fetchone()
        attachment_row = self.store._db.execute(
            "SELECT * FROM attachments WHERE message_id = ?", (message_id,)
        ).fetchone()
        assert message_row is not None
        assert attachment_row is not None
        raw_path = Path(self.temporary.name) / str(message_row["raw_path"])
        attachment_path = Path(self.temporary.name) / str(attachment_row["path"])
        raw_path.unlink()
        attachment_path.chmod(0o600)
        attachment_path.write_bytes(b"corrupt attachment")

        first_client = FakeImap({1: raw}, validity=55)
        first = sync_imap_once(
            self.store,
            self.config,
            client_factory=lambda *args, **kwargs: first_client,
        )
        first_state = self.store.mailbox_state(self.config.mailbox_id)
        assert first_state is not None
        self.assertEqual(first["lastUid"], 0)
        self.assertFalse(first["healthy"])
        self.assertEqual(first_state["bootstrap_complete"], 0)
        self.assertEqual(first_state["reconcile_required"], 1)
        self.assertEqual(self.store.read_raw(message_id), raw)
        _, repaired_attachment = self.store.read_attachment(
            message_id, str(attachment_row["id"])
        )
        self.assertEqual(
            repaired_attachment, b"%PDF-1.4\nfactory drawing\n%%EOF\n"
        )
        self.assertIn(("UID", "FETCH", "1", "(RFC822)"), first_client.calls)

        second_client = FakeImap({1: raw}, validity=55)
        second = sync_imap_once(
            self.store,
            self.config,
            client_factory=lambda *args, **kwargs: second_client,
        )
        second_state = self.store.mailbox_state(self.config.mailbox_id)
        assert second_state is not None
        self.assertEqual(second["lastUid"], 1)
        self.assertEqual(second["resolvedUids"], 1)
        self.assertTrue(second["healthy"])
        self.assertEqual(second_state["bootstrap_complete"], 1)
        self.assertEqual(second_state["reconcile_required"], 0)
        self.assertIn(("UID", "FETCH", "1", "(RFC822.SIZE)"), second_client.calls)
        self.assertIn(("UID", "FETCH", "1", "(RFC822)"), second_client.calls)
        self.assertEqual(self.store.read_raw(message_id), raw)
        _, verified_attachment = self.store.read_attachment(
            message_id, str(attachment_row["id"])
        )
        self.assertEqual(verified_attachment, repaired_attachment)

    def test_operator_requeue_rewinds_and_recovers_quarantined_uid(self) -> None:
        messages = {
            uid: sample_mail(subject=f"Recovered UID {uid}") for uid in range(1, 4)
        }
        self.store.set_mailbox_state(
            self.config.mailbox_id,
            uid_validity=55,
            last_uid=3,
            cursor_generation=1,
            bootstrap_complete=True,
            reconcile_required=False,
            error="1 quarantined UID(s)",
        )
        self.store.record_imap_failure(
            self.config.mailbox_id,
            uid_validity=55,
            uid=1,
            reason="persistent provider failure",
            size=None,
            permanent=True,
        )
        self.assertFalse(
            self.store.configured_evidence_ready(
                gmail_account_id=None,
                imap_mailbox_id=self.config.mailbox_id,
            )
        )
        requeued = self.store.requeue_quarantined_imap_uids(
            self.config.mailbox_id,
            uid_validity=55,
            uids=[1],
            actor=ACTOR,
        )
        rewound = self.store.mailbox_state(self.config.mailbox_id)
        gap = self.store._db.execute(
            "SELECT * FROM imap_unresolved_uids WHERE mailbox_id = ? AND uid = 1",
            (self.config.mailbox_id,),
        ).fetchone()
        assert rewound is not None
        assert gap is not None
        self.assertEqual(requeued, 1)
        self.assertEqual(rewound["last_uid"], 0)
        self.assertEqual(rewound["bootstrap_complete"], 0)
        self.assertEqual(rewound["reconcile_required"], 1)
        self.assertEqual(gap["status"], "pending")
        self.assertEqual(gap["attempts"], 1)
        audit = self.store._db.execute(
            "SELECT * FROM audit_events WHERE event_type = 'imap_uid_requeued'"
        ).fetchone()
        assert audit is not None
        self.assertEqual(audit["actor"], ACTOR)

        result = sync_imap_once(
            self.store,
            self.config,
            client_factory=lambda *args, **kwargs: FakeImap(messages, validity=55),
        )
        self.assertEqual(result["messagesSynced"], 3)
        self.assertEqual(result["lastUid"], 3)
        self.assertTrue(result["healthy"])
        self.assertEqual(
            {
                int(row[0])
                for row in self.store._db.execute(
                    "SELECT uid FROM messages WHERE source = 'imap' ORDER BY uid"
                ).fetchall()
            },
            {1, 2, 3},
        )
        self.assertTrue(
            self.store.configured_evidence_ready(
                gmail_account_id=None,
                imap_mailbox_id=self.config.mailbox_id,
            )
        )

    def test_persistent_size_and_raw_failures_quarantine_without_starving_later_uids(self) -> None:
        for failed_expression in ("(RFC822.SIZE)", "(RFC822)"):
            with self.subTest(expression=failed_expression), tempfile.TemporaryDirectory() as temporary:
                store = MailStore(temporary)
                messages = {
                    1: sample_mail(subject="Poison"),
                    2: sample_mail(subject="Later two"),
                    3: sample_mail(subject="Later three"),
                }

                class PersistentFailureImap(FakeImap):
                    def uid(self, command: str, *args: object):
                        if command == "FETCH" and args == ("1", failed_expression):
                            raise OSError(f"persistent failure for {failed_expression}")
                        return super().uid(command, *args)

                results = [
                    sync_imap_once(
                        store,
                        self.config,
                        client_factory=lambda *args, **kwargs: PersistentFailureImap(
                            messages, validity=55
                        ),
                    )
                    for _ in range(3)
                ]
                gap = store._db.execute(
                    "SELECT * FROM imap_unresolved_uids "
                    "WHERE mailbox_id = ? AND uid_validity = 55 AND uid = 1",
                    (self.config.mailbox_id,),
                ).fetchone()
                assert gap is not None
                stored_uids = {
                    int(row[0])
                    for row in store._db.execute(
                        "SELECT uid FROM messages WHERE source = 'imap'"
                    ).fetchall()
                }
                self.assertEqual(results[0]["messagesSynced"], 2)
                self.assertEqual(results[0]["lastUid"], 3)
                self.assertEqual(stored_uids, {2, 3})
                self.assertEqual(gap["attempts"], 3)
                self.assertEqual(gap["status"], "quarantined")
                self.assertEqual(gap["failure_kind"], "transient")
                self.assertEqual(results[-1]["quarantinedUids"], 1)
                self.assertFalse(results[-1]["healthy"])
                self.assertEqual(
                    store._db.execute(
                        "SELECT COUNT(*) FROM audit_events "
                        "WHERE event_type IN ('imap_uid_unresolved', 'imap_uid_quarantined')"
                    ).fetchone()[0],
                    3,
                )
                store.close()

    def test_repeated_malformed_and_out_of_range_search_tokens_do_not_starve_valid_uids(self) -> None:
        messages = {
            1: sample_mail(subject="One"),
            2: sample_mail(subject="Two"),
        }

        class MalformedSearchImap(FakeImap):
            def uid(self, command: str, *args: object):
                if command == "SEARCH" and args == (None, "ALL"):
                    self.calls.append(("UID", command, *args))
                    valid = b" ".join(str(uid).encode() for uid in reversed(sorted(self.messages)))
                    return "OK", [
                        b"bad 0 " + str(IMAP_MAX_UID + 1).encode() + b" " + valid
                    ]
                return super().uid(command, *args)

        first = sync_imap_once(
            self.store,
            self.config,
            client_factory=lambda *args, **kwargs: MalformedSearchImap(
                messages, validity=55
            ),
        )
        messages[3] = sample_mail(subject="Three")
        second = sync_imap_once(
            self.store,
            self.config,
            client_factory=lambda *args, **kwargs: MalformedSearchImap(
                messages, validity=55
            ),
        )
        degraded_state = self.store.mailbox_state(self.config.mailbox_id)
        third = sync_imap_once(
            self.store,
            self.config,
            client_factory=lambda *args, **kwargs: FakeImap(messages, validity=55),
        )
        state = self.store.mailbox_state(self.config.mailbox_id)
        assert degraded_state is not None
        assert state is not None
        stored_uids = {
            int(row[0])
            for row in self.store._db.execute(
                "SELECT uid FROM messages WHERE source = 'imap'"
            ).fetchall()
        }
        self.assertEqual(first["messagesSynced"], 2)
        self.assertEqual(second["messagesSynced"], 1)
        self.assertEqual(first["malformedUidTokens"], 3)
        self.assertEqual(second["malformedUidTokens"], 3)
        self.assertEqual(stored_uids, {1, 2, 3})
        self.assertEqual(degraded_state["reconcile_required"], 1)
        self.assertEqual(degraded_state["bootstrap_complete"], 0)
        self.assertIn("malformed UID", degraded_state["last_error"])
        self.assertTrue(third["healthy"])
        self.assertEqual(state["reconcile_required"], 0)
        self.assertEqual(state["bootstrap_complete"], 1)
        self.assertEqual(
            self.store._db.execute(
                "SELECT COUNT(*) FROM audit_events "
                "WHERE event_type = 'imap_search_tokens_rejected'"
            ).fetchone()[0],
            2,
        )

    def test_delta_search_filters_rfc_reversed_range_results_below_frontier(self) -> None:
        messages = {
            uid: sample_mail(subject=f"UID {uid}") for uid in range(1, 4)
        }
        sync_imap_once(
            self.store,
            self.config,
            client_factory=lambda *args, **kwargs: FakeImap(messages, validity=55),
        )
        messages[4] = sample_mail(subject="UID 4")

        class ReversedDeltaImap(FakeImap):
            def uid(self, command: str, *args: object):
                if command == "SEARCH" and args == (None, "UID", "4:*"):
                    self.calls.append(("UID", command, *args))
                    return "OK", [b"2 4 1 3"]
                return super().uid(command, *args)

        client = ReversedDeltaImap(messages, validity=55)
        result = sync_imap_once(
            self.store,
            self.config,
            client_factory=lambda *args, **kwargs: client,
        )
        fetched_uids = {
            int(str(call[2]))
            for call in client.calls
            if len(call) >= 4 and call[:2] == ("UID", "FETCH")
        }
        self.assertEqual(result["messagesSynced"], 1)
        self.assertEqual(result["lastUid"], 4)
        self.assertEqual(fetched_uids, {4})

    def test_pending_uid_is_researched_and_marked_vanished(self) -> None:
        messages = {1: sample_mail(subject="Gone"), 2: sample_mail(subject="Present")}

        class FailingRawImap(FakeImap):
            def uid(self, command: str, *args: object):
                if command == "FETCH" and args == ("1", "(RFC822)"):
                    raise OSError("temporary raw failure")
                return super().uid(command, *args)

        first = sync_imap_once(
            self.store,
            self.config,
            client_factory=lambda *args, **kwargs: FailingRawImap(
                messages, validity=55
            ),
        )
        self.assertEqual(first["unresolvedUids"], 1)
        second = sync_imap_once(
            self.store,
            self.config,
            client_factory=lambda *args, **kwargs: FakeImap(
                {2: messages[2]}, validity=55
            ),
        )
        gap = self.store._db.execute(
            "SELECT * FROM imap_unresolved_uids "
            "WHERE mailbox_id = ? AND uid_validity = 55 AND uid = 1",
            (self.config.mailbox_id,),
        ).fetchone()
        assert gap is not None
        self.assertEqual(second["vanishedUids"], 1)
        self.assertEqual(second["unresolvedUids"], 0)
        self.assertEqual(gap["status"], "vanished")
        self.assertEqual(
            self.store._db.execute(
                "SELECT COUNT(*) FROM audit_events "
                "WHERE event_type = 'imap_uid_vanished'"
            ).fetchone()[0],
            1,
        )

    def test_uidvalidity_rollover_retires_old_pending_uids_and_bootstraps_new_evidence(self) -> None:
        old_messages = {
            1: sample_mail(subject="Old failed"),
            2: sample_mail(subject="Old valid"),
        }

        class FailingOldImap(FakeImap):
            def uid(self, command: str, *args: object):
                if command == "FETCH" and args == ("1", "(RFC822)"):
                    raise OSError("old UID failed")
                return super().uid(command, *args)

        sync_imap_once(
            self.store,
            self.config,
            client_factory=lambda *args, **kwargs: FailingOldImap(
                old_messages, validity=55
            ),
        )
        reset = sync_imap_once(
            self.store,
            self.config,
            client_factory=lambda *args, **kwargs: FakeImap(
                {1: sample_mail(subject="New validity")}, validity=56
            ),
        )
        old_gap = self.store._db.execute(
            "SELECT * FROM imap_unresolved_uids "
            "WHERE mailbox_id = ? AND uid_validity = 55 AND uid = 1",
            (self.config.mailbox_id,),
        ).fetchone()
        state = self.store.mailbox_state(self.config.mailbox_id)
        assert old_gap is not None
        assert state is not None
        self.assertEqual(old_gap["status"], "vanished")
        self.assertEqual(reset["mode"], "bootstrap")
        self.assertEqual(reset["messagesSynced"], 1)
        self.assertEqual(state["uid_validity"], 56)
        self.assertEqual(state["cursor_generation"], 2)
        self.assertEqual(self.store.status()["messageCount"], 2)

    def test_mailbox_state_write_crash_replays_ingested_bytes_without_loss(self) -> None:
        messages = {1: sample_mail(subject="One"), 2: sample_mail(subject="Two")}
        original_set_state = self.store.set_mailbox_state
        failed = False

        def fail_first_frontier_write(mailbox_id: str, **kwargs: object) -> None:
            nonlocal failed
            if kwargs.get("last_uid") == 2 and kwargs.get("error") is None and not failed:
                failed = True
                raise OSError("simulated mailbox frontier crash")
            original_set_state(mailbox_id, **kwargs)

        with patch.object(
            self.store, "set_mailbox_state", side_effect=fail_first_frontier_write
        ):
            with self.assertRaisesRegex(OSError, "mailbox frontier crash"):
                sync_imap_once(
                    self.store,
                    self.config,
                    client_factory=lambda *args, **kwargs: FakeImap(
                        messages, validity=55
                    ),
                )
        crashed_state = self.store.mailbox_state(self.config.mailbox_id)
        assert crashed_state is not None
        self.assertEqual(crashed_state["last_uid"], 0)
        self.assertEqual(self.store.status()["messageCount"], 2)
        recovered = sync_imap_once(
            self.store,
            self.config,
            client_factory=lambda *args, **kwargs: FakeImap(messages, validity=55),
        )
        self.assertEqual(recovered["messagesSynced"], 0)
        self.assertEqual(recovered["lastUid"], 2)
        self.assertEqual(self.store.status()["messageCount"], 2)

    def test_oversized_imap_message_is_recorded(self) -> None:
        fake = FakeImap({1: b"x" * (MAX_RAW_BYTES + 1)})
        result = sync_imap_once(
            self.store, self.config, client_factory=lambda *args, **kwargs: fake
        )
        self.assertEqual(result["skippedLarge"], 1)
        self.assertEqual(self.store.status()["rejectedCount"], 1)

    def test_rejected_message_does_not_poison_the_sync_cursor(self) -> None:
        fake = FakeImap({1: over_attached_mail(), 2: sample_mail(subject="Valid")})
        result = sync_imap_once(
            self.store, self.config, client_factory=lambda *args, **kwargs: fake
        )
        self.assertEqual(result["skippedInvalid"], 1)
        self.assertEqual(result["messagesSynced"], 1)
        self.assertEqual(result["lastUid"], 2)
        self.assertEqual(self.store.status()["rejectedCount"], 1)
        self.assertEqual(result["quarantinedUids"], 1)
        self.assertFalse(result["healthy"])
        permanent_gap = self.store._db.execute(
            "SELECT * FROM imap_unresolved_uids "
            "WHERE mailbox_id = ? AND uid_validity = 55 AND uid = 1",
            (self.config.mailbox_id,),
        ).fetchone()
        assert permanent_gap is not None
        self.assertEqual(permanent_gap["status"], "quarantined")
        self.assertEqual(permanent_gap["failure_kind"], "permanent")

    def test_environment_requires_complete_tls_configuration(self) -> None:
        self.assertIsNone(imap_config_from_env({}))
        with self.assertRaises(IntakeError):
            imap_config_from_env({"FACTORY_MAIL_IMAP_HOST": "imap.example.test"})
        with self.assertRaisesRegex(IntakeError, "ALLOWED_IMAP_HOSTS"):
            imap_config_from_env(
                {
                    "FACTORY_MAIL_IMAP_HOST": "127.0.0.1",
                    "FACTORY_MAIL_ALLOWED_IMAP_HOSTS": "127.0.0.1",
                    "FACTORY_MAIL_IMAP_USERNAME": "factory@example.test",
                    "FACTORY_MAIL_IMAP_PASSWORD": "secret",
                }
            )
        config = imap_config_from_env(
            {
                "FACTORY_MAIL_IMAP_HOST": "imap.example.test",
                "FACTORY_MAIL_ALLOWED_IMAP_HOSTS": "imap.example.test",
                "FACTORY_MAIL_IMAP_USERNAME": "factory@example.test",
                "FACTORY_MAIL_IMAP_PASSWORD": "secret",
            }
        )
        assert config is not None
        self.assertEqual(config.port, 993)


class MailHttpTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.environment = patch.dict(
            os.environ,
            {
                "FACTORY_MAIL_INTERNAL_TOKEN": "test-token",
                "FACTORY_INDEXER_TOKEN": "test-indexer-token",
                "FACTORY_MAIL_DATA_DIR": self.temporary.name,
                "FACTORY_MAIL_SYNC_INTERVAL": "300",
            },
            clear=True,
        )
        self.environment.start()
        self.runtime = mail_server.IntakeRuntime()
        mail_server.RUNTIME = self.runtime
        self.http = mail_server.ThreadingHTTPServer(
            ("127.0.0.1", 0), mail_server.IntakeHandler
        )
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.http.server_port}"

    def tearDown(self) -> None:
        self.http.shutdown()
        self.thread.join(timeout=5)
        self.http.server_close()
        self.runtime.close()
        mail_server.RUNTIME = None
        self.environment.stop()
        self.temporary.cleanup()

    def request(
        self,
        path: str,
        *,
        method: str = "GET",
        body: bytes | None = None,
        authenticated: bool = True,
        indexer: bool = False,
        content_type: str | None = None,
        actor_principal: str | None = ACTOR,
    ):
        headers = {}
        if authenticated:
            headers["Authorization"] = "Bearer test-indexer-token" if indexer else "Bearer test-token"
        if actor_principal is not None:
            headers["X-Shinrai-Actor-Principal"] = actor_principal
        if content_type:
            headers["Content-Type"] = content_type
        return urllib.request.urlopen(
            urllib.request.Request(
                f"{self.base}{path}",
                method=method,
                data=body,
                headers=headers,
            ),
            timeout=5,
        )

    def assert_unready_response(
        self, response: urllib.error.HTTPError, reason: str
    ) -> None:
        self.assertEqual(response.code, 503)
        payload = json.loads(response.read())
        self.assertEqual(payload, {"ready": False, "reason": reason})
        self.assertIs(payload["ready"], False)
        self.assertIn(payload["reason"], mail_server.READINESS_DIAGNOSTICS)
        self.assertLessEqual(len(payload["reason"]), 32)

    def test_health_is_open_but_mailbox_data_requires_auth(self) -> None:
        with self.request("/health", authenticated=False) as response:
            self.assertEqual(response.status, 200)
        with self.request("/ready", authenticated=False) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(json.loads(response.read()), {"ready": True})
        with patch.object(
            self.runtime, "_evidence_ready", side_effect=OSError("database busy")
        ):
            with self.assertRaises(urllib.error.HTTPError) as unavailable:
                self.request("/ready", authenticated=False)
        self.assert_unready_response(unavailable.exception, "readiness_error")
        self.assertEqual(self.runtime._operation_mode, "idle")
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request("/v1/status", authenticated=False)
        self.assertEqual(caught.exception.code, 401)

    def test_ready_uses_boolean_payloads_and_bounded_diagnostics(self) -> None:
        with patch.object(self.runtime, "_evidence_ready", return_value=1):
            with self.request("/ready", authenticated=False) as response:
                payload = json.loads(response.read())
        self.assertEqual(payload, {"ready": True})
        self.assertIs(payload["ready"], True)

        with patch.object(self.runtime, "_evidence_ready", return_value=0):
            with self.assertRaises(urllib.error.HTTPError) as not_ready:
                self.request("/ready", authenticated=False)
        self.assert_unready_response(not_ready.exception, "evidence_not_ready")

        with patch.object(
            self.runtime, "_evidence_ready", side_effect=OSError("database busy")
        ):
            with self.assertRaises(urllib.error.HTTPError) as failed:
                self.request("/ready", authenticated=False)
        self.assert_unready_response(failed.exception, "readiness_error")

    def test_orphan_warning_is_visible_and_removes_readiness_before_capacity(self) -> None:
        self.runtime.store._orphan_limits = EvidenceOrphanLimits(
            max_count=2,
            max_bytes=64 * 1024,
            warning_count=1,
            warning_bytes=1,
            scan_max_entries=20,
            min_free_bytes=0,
        )
        raw_parent = Path(self.temporary.name) / "raw"
        raw_parent.mkdir(mode=0o700)
        orphan = raw_parent / (
            f"{mail_intake_module._INITIAL_EVIDENCE_ORPHAN_PREFIX}readiness"
        )
        orphan.write_bytes(b"retained evidence")
        orphan.chmod(0o400)

        with self.request("/health", authenticated=False) as response:
            self.assertEqual(response.status, 200)
        with self.assertRaises(urllib.error.HTTPError) as unavailable:
            self.request("/ready", authenticated=False)
        self.assert_unready_response(unavailable.exception, "orphan_pressure")
        with self.request("/v1/status") as response:
            status = json.loads(response.read())["evidenceOrphans"]
        self.assertEqual(status["state"], "warning")
        self.assertFalse(status["ready"])
        self.assertEqual(status["count"], 1)
        self.assertEqual(status["bytes"], len(b"retained evidence"))
        self.assertIn("orphan_count_warning", status["alerts"])
        self.assertIn("orphan_bytes_warning", status["alerts"])

    def test_ready_is_locked_through_sync_commit_and_recovers_after_failure(self) -> None:
        raw_messages = {
            "m1": sample_mail(subject="In-flight first"),
            "m2": sample_mail(subject="In-flight pending"),
        }
        fail_history = False

        def transport(method: str, url: str, headers: dict[str, str], body: object):
            del method, headers, body
            if "/history?" in url:
                start = parse_qs(urlparse(url).query)["startHistoryId"][0]
                if start == "205":
                    if fail_history:
                        raise ProviderError("transient history failure", status=500)
                    return 200, {"historyId": "206", "history": []}
                self.assertEqual(start, "200")
                return 200, {
                    "historyId": "205",
                    "history": [
                        {
                            "messagesAdded": [
                                {"message": {"id": "m1", "labelIds": ["INBOX"]}},
                                {"message": {"id": "m2", "labelIds": ["INBOX"]}},
                            ]
                        }
                    ],
                }
            if "/messages/" in url:
                message_id = url.split("/messages/", 1)[1].split("?", 1)[0]
                return 200, {
                    "raw": base64.urlsafe_b64encode(raw_messages[message_id])
                    .decode()
                    .rstrip("="),
                    "historyId": "205",
                    "internalDate": "1783818245000",
                }
            raise AssertionError(url)

        self.runtime.gmail = GmailAdapter(
            GmailConfig(
                "factory@example.test", access_token="token", max_results=1
            ),
            transport=transport,
        )
        self.runtime.store.set_provider_cursor(
            "gmail",
            self.runtime.gmail.account_id,
            cursor=versioned_gmail_cursor("200"),
            error=None,
        )
        reached_cursor_commit = threading.Event()
        release_cursor_commit = threading.Event()
        original_set_cursor = self.runtime.store.set_provider_cursor
        sync_errors: list[BaseException] = []
        status_errors: list[BaseException] = []
        status_results: list[int] = []
        status_done = threading.Event()

        def blocking_set_cursor(
            provider: str,
            account_id: str,
            *,
            cursor: str | None,
            error: str | None,
        ) -> None:
            if cursor is not None and json.loads(cursor).get("pending") == ["m2"]:
                reached_cursor_commit.set()
                if not release_cursor_commit.wait(timeout=5):
                    raise AssertionError("timed out waiting to release cursor commit")
            original_set_cursor(
                provider, account_id, cursor=cursor, error=error
            )

        def run_sync() -> None:
            try:
                self.runtime.sync()
            except BaseException as error:
                sync_errors.append(error)

        def read_status() -> None:
            try:
                status_results.append(
                    int(self.runtime.store.status()["messageCount"])
                )
            except BaseException as error:
                status_errors.append(error)
            finally:
                status_done.set()

        with patch.object(
            self.runtime.store,
            "set_provider_cursor",
            side_effect=blocking_set_cursor,
        ):
            worker = threading.Thread(target=run_sync)
            status_worker = threading.Thread(target=read_status)
            worker.start()
            self.assertTrue(reached_cursor_commit.wait(timeout=5))
            status_worker.start()
            self.assertFalse(status_done.wait(timeout=0.1))
            for operation in (
                self.runtime.sync,
                lambda: self.runtime.recover({"provider": "gmail"}, actor=ACTOR),
            ):
                started = time.monotonic()
                with self.assertRaisesRegex(IntakeError, "already running"):
                    operation()
                self.assertLess(time.monotonic() - started, 1)
            with self.assertRaises(urllib.error.HTTPError) as in_flight:
                self.request("/ready", authenticated=False)
            self.assert_unready_response(
                in_flight.exception, "operation_in_progress"
            )
            release_cursor_commit.set()
            worker.join(timeout=5)
            status_worker.join(timeout=5)

        self.assertFalse(worker.is_alive())
        self.assertFalse(status_worker.is_alive())
        self.assertEqual(sync_errors, [])
        self.assertEqual(status_errors, [])
        self.assertEqual(status_results, [1])
        self.assertEqual(self.runtime._operation_mode, "idle")
        with self.assertRaises(urllib.error.HTTPError) as pending:
            self.request("/ready", authenticated=False)
        self.assert_unready_response(pending.exception, "evidence_not_ready")

        self.runtime.sync()
        self.assertEqual(self.runtime._operation_mode, "idle")
        with self.request("/ready", authenticated=False) as response:
            self.assertEqual(json.loads(response.read()), {"ready": True})

        fail_history = True
        with self.assertRaisesRegex(ProviderError, "transient history failure"):
            self.runtime.sync()
        self.assertEqual(self.runtime._operation_mode, "idle")
        with self.assertRaises(urllib.error.HTTPError) as failed:
            self.request("/ready", authenticated=False)
        self.assert_unready_response(failed.exception, "evidence_not_ready")

        fail_history = False
        self.runtime.sync()
        self.assertEqual(self.runtime._operation_mode, "idle")
        with self.request("/ready", authenticated=False) as response:
            self.assertEqual(json.loads(response.read()), {"ready": True})

    def test_interprocess_sync_blocks_ready_status_and_other_syncs(self) -> None:
        def unexpected_transport(*args: object) -> tuple[int, dict[str, object]]:
            raise AssertionError(f"unexpected parent provider call: {args}")

        self.runtime.gmail = GmailAdapter(
            GmailConfig("factory@example.test", access_token="token"),
            transport=unexpected_transport,
        )
        completed_cursor = versioned_gmail_cursor("800")
        self.runtime.store.set_provider_cursor(
            "gmail",
            self.runtime.gmail.account_id,
            cursor=completed_cursor,
            error=None,
        )
        context = multiprocessing.get_context("spawn")
        parent_connection, child_connection = context.Pipe()
        process = context.Process(
            target=_run_blocked_runtime_sync,
            args=(
                self.temporary.name,
                self.runtime.gmail.account_id,
                child_connection,
            ),
        )
        try:
            process.start()
            child_connection.close()
            self.assertTrue(parent_connection.poll(15))
            self.assertEqual(
                parent_connection.recv(), ("blocked", completed_cursor)
            )

            with self.assertRaises(urllib.error.HTTPError) as unavailable:
                self.request("/ready", authenticated=False)
            self.assert_unready_response(unavailable.exception, "sync_in_progress")
            status_done = threading.Event()
            status_results: list[dict[str, object]] = []
            status_errors: list[BaseException] = []

            def request_status() -> None:
                try:
                    with self.request("/v1/status") as response:
                        status_results.append(json.loads(response.read()))
                except BaseException as error:
                    status_errors.append(error)
                finally:
                    status_done.set()

            status_worker = threading.Thread(target=request_status)
            status_worker.start()
            self.assertFalse(status_done.wait(timeout=0.1))
            started = time.monotonic()
            with self.assertRaisesRegex(IntakeError, "another process"):
                self.runtime.sync()
            self.assertLess(time.monotonic() - started, 1)
            self.assertEqual(self.runtime._operation_mode, "idle")

            parent_connection.send("release")
            self.assertTrue(parent_connection.poll(15))
            self.assertEqual(parent_connection.recv(), ("done", "delta"))
            process.join(timeout=10)
            self.assertFalse(process.is_alive())
            self.assertEqual(process.exitcode, 0)
            status_worker.join(timeout=5)
            self.assertFalse(status_worker.is_alive())
            self.assertEqual(status_errors, [])
            self.assertEqual(len(status_results), 1)
            self.assertFalse(status_results[0]["syncInProgress"])

            with self.request("/ready", authenticated=False) as response:
                self.assertEqual(json.loads(response.read()), {"ready": True})
            with self.request("/v1/status") as response:
                status = json.loads(response.read())
            self.assertFalse(status["syncInProgress"])
        finally:
            if process.is_alive():
                try:
                    parent_connection.send("release")
                except (BrokenPipeError, EOFError, OSError):
                    pass
                process.join(timeout=2)
            if process.is_alive():
                process.kill()
                process.join(timeout=10)
            parent_connection.close()
            if process.exitcode is not None:
                process.close()

    def test_ready_response_holds_interprocess_snapshot_lease(self) -> None:
        context = multiprocessing.get_context("spawn")
        parent_connection, child_connection = context.Pipe()
        process = context.Process(
            target=_run_gate_contender,
            args=(self.temporary.name, child_connection),
        )
        response_written = threading.Event()
        release_response = threading.Event()
        request_results: list[dict[str, object]] = []
        request_errors: list[BaseException] = []
        original_json = mail_server.IntakeHandler._json

        def blocking_json(
            handler: mail_server.IntakeHandler,
            status: int,
            payload: object,
        ) -> None:
            original_json(handler, status, payload)
            if handler.path == "/ready" and payload == {"ready": True}:
                response_written.set()
                if not release_response.wait(timeout=5):
                    raise AssertionError("timed out holding ready response lease")

        def request_ready() -> None:
            try:
                with self.request("/ready", authenticated=False) as response:
                    request_results.append(json.loads(response.read()))
            except BaseException as error:
                request_errors.append(error)

        request_thread = threading.Thread(target=request_ready)
        try:
            process.start()
            child_connection.close()
            self.assertTrue(parent_connection.poll(15))
            self.assertEqual(parent_connection.recv(), "ready")

            with patch.object(mail_server.IntakeHandler, "_json", new=blocking_json):
                request_thread.start()
                self.assertTrue(response_written.wait(timeout=5))
                parent_connection.send("start")
                self.assertFalse(parent_connection.poll(0.1))
                release_response.set()
                self.assertTrue(parent_connection.poll(15))
                self.assertEqual(parent_connection.recv(), ("result", True))
                parent_connection.send("release")
                request_thread.join(timeout=5)

            self.assertFalse(request_thread.is_alive())
            self.assertEqual(request_errors, [])
            self.assertEqual(request_results, [{"ready": True}])
            process.join(timeout=10)
            self.assertFalse(process.is_alive())
            self.assertEqual(process.exitcode, 0)
            with self.runtime.store.sync_gate.exclusive() as acquired:
                self.assertTrue(acquired)
        finally:
            release_response.set()
            if request_thread.is_alive():
                request_thread.join(timeout=5)
            if process.is_alive():
                process.kill()
                process.join(timeout=10)
            parent_connection.close()
            if process.exitcode is not None:
                process.close()

    def test_sync_waits_for_response_held_readiness_snapshot(self) -> None:
        def transport(method: str, url: str, headers: dict[str, str], body: object):
            del method, headers, body
            if "/history?" in url:
                self.assertEqual(
                    parse_qs(urlparse(url).query)["startHistoryId"], ["300"]
                )
                return 200, {"historyId": "301", "history": []}
            raise AssertionError(url)

        self.runtime.gmail = GmailAdapter(
            GmailConfig("factory@example.test", access_token="token"),
            transport=transport,
        )
        self.runtime.store.set_provider_cursor(
            "gmail",
            self.runtime.gmail.account_id,
            cursor=versioned_gmail_cursor("300"),
            error=None,
        )
        response_written = threading.Event()
        response_received = threading.Event()
        release_response = threading.Event()
        sync_started = threading.Event()
        sync_finished = threading.Event()
        request_results: list[dict[str, object]] = []
        request_errors: list[BaseException] = []
        sync_results: list[dict[str, object]] = []
        sync_errors: list[BaseException] = []
        original_json = mail_server.IntakeHandler._json

        def blocking_json(
            handler: mail_server.IntakeHandler,
            status: int,
            payload: object,
        ) -> None:
            original_json(handler, status, payload)
            if handler.path == "/ready" and payload == {"ready": True}:
                response_written.set()
                if not release_response.wait(timeout=5):
                    raise AssertionError("timed out holding ready response lease")

        def request_ready() -> None:
            try:
                with self.request("/ready", authenticated=False) as response:
                    request_results.append(json.loads(response.read()))
                    response_received.set()
            except BaseException as error:
                request_errors.append(error)

        def run_sync() -> None:
            sync_started.set()
            try:
                sync_results.append(self.runtime.sync())
            except BaseException as error:
                sync_errors.append(error)
            finally:
                sync_finished.set()

        request_thread = threading.Thread(target=request_ready)
        sync_thread = threading.Thread(target=run_sync)
        try:
            with patch.object(mail_server.IntakeHandler, "_json", new=blocking_json):
                request_thread.start()
                self.assertTrue(response_written.wait(timeout=5))
                self.assertTrue(response_received.wait(timeout=5))
                self.assertEqual(request_results, [{"ready": True}])
                self.assertEqual(self.runtime._operation_mode, "readiness")

                sync_thread.start()
                self.assertTrue(sync_started.wait(timeout=5))
                self.assertFalse(sync_finished.wait(timeout=0.05))
                release_response.set()
                request_thread.join(timeout=5)
                sync_thread.join(timeout=5)

            self.assertFalse(request_thread.is_alive())
            self.assertFalse(sync_thread.is_alive())
            self.assertEqual(request_errors, [])
            self.assertEqual(sync_errors, [])
            self.assertEqual(len(sync_results), 1)
            provider_result = sync_results[0]["providers"]
            self.assertEqual(len(provider_result), 1)
            self.assertEqual(provider_result[0]["mode"], "partial")
            self.assertEqual(provider_result[0]["messagesSynced"], 0)
            self.assertEqual(provider_result[0]["duplicates"], 0)
            self.assertEqual(provider_result[0]["cursor"], versioned_gmail_cursor("301"))
            self.assertEqual(self.runtime._operation_mode, "idle")
        finally:
            release_response.set()
            request_thread.join(timeout=5)
            sync_thread.join(timeout=5)

    def test_gmail_terminal_recovery_is_authenticated_audited_and_full(self) -> None:
        calls: list[str] = []

        def transport(method: str, url: str, headers: dict[str, str], body: object):
            del method, headers, body
            calls.append(url)
            if url.endswith("/profile"):
                return 200, {"historyId": "901"}
            if "/messages?" in url:
                return 200, {"messages": []}
            raise AssertionError(url)

        self.runtime.gmail = GmailAdapter(
            GmailConfig("factory@example.test", access_token="token"),
            transport=transport,
        )
        with self.assertRaises(urllib.error.HTTPError) as unsynced:
            self.request("/ready", authenticated=False)
        self.assert_unready_response(unsynced.exception, "evidence_not_ready")
        terminal = json.dumps(
            {
                "version": GMAIL_CURSOR_VERSION,
                "mailPolicy": GMAIL_MAIL_POLICY,
                "generation": "f" * 32,
                "mode": "unhealthy",
                "bootstrapComplete": False,
                "historyId": "900",
                "restartCount": GMAIL_MAX_RECOVERY_RESTARTS,
                "pageCount": 3,
                "evidenceCount": 1,
                "lastError": "operator reset required",
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        self.runtime.store.set_provider_cursor(
            "gmail",
            self.runtime.gmail.account_id,
            cursor=terminal,
            error="terminal Gmail frontier",
        )
        with self.assertRaises(urllib.error.HTTPError) as not_ready:
            self.request("/ready", authenticated=False)
        self.assert_unready_response(not_ready.exception, "evidence_not_ready")
        recovery_body = json.dumps({"provider": "gmail"}).encode()
        with self.assertRaises(urllib.error.HTTPError) as unauthorized:
            self.request(
                "/v1/recovery",
                method="POST",
                body=recovery_body,
                authenticated=False,
                content_type="application/json",
            )
        self.assertEqual(unauthorized.exception.code, 401)

        with self.request(
            "/v1/recovery",
            method="POST",
            body=recovery_body,
            content_type="application/json",
        ) as response:
            self.assertEqual(
                json.loads(response.read()),
                {"recovery": {"provider": "gmail", "accepted": True}},
            )
        provider_state = self.runtime.store._db.execute(
            "SELECT * FROM provider_cursors WHERE provider = 'gmail' AND account_id = ?",
            (self.runtime.gmail.account_id,),
        ).fetchone()
        assert provider_state is not None
        self.assertIsNone(provider_state["cursor"])
        self.assertEqual(provider_state["health_status"], "recovering")
        audit = self.runtime.store._db.execute(
            "SELECT * FROM audit_events "
            "WHERE event_type = 'gmail_frontier_recovery_requested'"
        ).fetchone()
        assert audit is not None
        self.assertEqual(audit["actor"], ACTOR)
        with self.assertRaises(urllib.error.HTTPError) as recovering:
            self.request("/ready", authenticated=False)
        self.assert_unready_response(recovering.exception, "evidence_not_ready")

        result = self.runtime.sync()
        self.assertEqual(result["providers"][0]["mode"], "full")
        list_url = next(url for url in calls if "/messages?" in url)
        self.assertNotIn("labelIds", parse_qs(urlparse(list_url).query))
        with self.request("/ready", authenticated=False) as response:
            self.assertEqual(json.loads(response.read()), {"ready": True})
        completed_cursor = self.runtime.store.provider_cursor(
            "gmail", self.runtime.gmail.account_id
        )
        with self.assertRaises(urllib.error.HTTPError) as unsafe_reset:
            self.request(
                "/v1/recovery",
                method="POST",
                body=recovery_body,
                content_type="application/json",
            )
        self.assertEqual(unsafe_reset.exception.code, 400)
        self.assertEqual(
            self.runtime.store.provider_cursor("gmail", self.runtime.gmail.account_id),
            completed_cursor,
        )

    def test_gmail_ready_requires_pending_and_continuations_to_drain(self) -> None:
        raw_messages = {
            "m1": sample_mail(subject="Ready first"),
            "m2": sample_mail(subject="Ready pending"),
        }

        def transport(method: str, url: str, headers: dict[str, str], body: object):
            del method, headers, body
            if "/history?" in url:
                return 200, {
                    "historyId": "205",
                    "history": [
                        {
                            "messagesAdded": [
                                {"message": {"id": "m1", "labelIds": ["INBOX"]}},
                                {"message": {"id": "m2", "labelIds": ["ALL"]}},
                            ]
                        }
                    ],
                }
            if "/messages/" in url:
                message_id = url.split("/messages/", 1)[1].split("?", 1)[0]
                return 200, {
                    "raw": base64.urlsafe_b64encode(raw_messages[message_id])
                    .decode()
                    .rstrip("="),
                    "historyId": "205",
                    "internalDate": "1783818245000",
                }
            raise AssertionError(url)

        self.runtime.gmail = GmailAdapter(
            GmailConfig(
                "factory@example.test", access_token="token", max_results=1
            ),
            transport=transport,
        )
        self.runtime.store.set_provider_cursor(
            "gmail",
            self.runtime.gmail.account_id,
            cursor=versioned_gmail_cursor("200"),
            error=None,
        )
        with self.request("/ready", authenticated=False) as response:
            self.assertEqual(json.loads(response.read()), {"ready": True})

        first = self.runtime.sync()["providers"][0]
        pending_cursor = json.loads(
            str(
                self.runtime.store.provider_cursor(
                    "gmail", self.runtime.gmail.account_id
                )
            )
        )
        self.assertEqual(first["messagesSynced"], 1)
        self.assertEqual(pending_cursor["pending"], ["m2"])
        self.assertEqual(pending_cursor["historyId"], "200")
        self.assertEqual(pending_cursor["completeHistoryId"], "205")
        with self.assertRaises(urllib.error.HTTPError) as pending:
            self.request("/ready", authenticated=False)
        self.assert_unready_response(pending.exception, "evidence_not_ready")

        second = self.runtime.sync()["providers"][0]
        drained_cursor = json.loads(
            str(
                self.runtime.store.provider_cursor(
                    "gmail", self.runtime.gmail.account_id
                )
            )
        )
        self.assertEqual(second["messagesSynced"], 1)
        self.assertEqual(drained_cursor["historyId"], "205")
        self.assertNotIn("pending", drained_cursor)
        with self.request("/ready", authenticated=False) as response:
            self.assertEqual(json.loads(response.read()), {"ready": True})

        full_token = "full-page-2"
        full_continuation = GmailAdapter._cursor_state(
            "a" * 32,
            "full",
            "300",
            bootstrap_complete=False,
            page_token=full_token,
            restart_count=1,
            page_count=1,
            evidence_count=1,
            page_token_fingerprints=[
                GmailAdapter._token_fingerprint(full_token)
            ],
            restart_fingerprints=["b" * 64],
        )
        history_token = "history-page-2"
        history_continuation = GmailAdapter._cursor_state(
            "c" * 32,
            "history",
            "205",
            bootstrap_complete=True,
            page_token=history_token,
            complete_history_id="210",
            page_count=1,
            evidence_count=1,
            page_token_fingerprints=[
                GmailAdapter._token_fingerprint(history_token)
            ],
        )
        old_policy_state = json.loads(versioned_gmail_cursor("210"))
        old_policy_state["mailPolicy"] = "all-mail-bootstrap+inbox-history-v1"
        old_policy = json.dumps(old_policy_state, sort_keys=True, separators=(",", ":"))
        for name, cursor in (
            ("full-continuation", full_continuation),
            ("history-continuation", history_continuation),
            ("old-policy", old_policy),
        ):
            with self.subTest(cursor=name):
                self.runtime.store.set_provider_cursor(
                    "gmail",
                    self.runtime.gmail.account_id,
                    cursor=cursor,
                    error=None,
                )
                with self.assertRaises(urllib.error.HTTPError) as continuation:
                    self.request("/ready", authenticated=False)
                self.assert_unready_response(
                    continuation.exception, "evidence_not_ready"
                )

        self.runtime.store.set_provider_cursor(
            "gmail",
            self.runtime.gmail.account_id,
            cursor=versioned_gmail_cursor("210"),
            error=None,
        )
        with self.request("/ready", authenticated=False) as response:
            self.assertEqual(json.loads(response.read()), {"ready": True})

    def test_imap_recovery_route_requeues_without_reporting_ready(self) -> None:
        self.runtime.imap = ImapConfig(
            "imap.example.test", 993, "factory@example.test", "secret"
        )
        mailbox_id = self.runtime.imap.mailbox_id
        self.runtime.store.set_mailbox_state(
            mailbox_id,
            uid_validity=55,
            last_uid=2,
            cursor_generation=1,
            bootstrap_complete=True,
            reconcile_required=False,
            error="1 quarantined UID(s)",
        )
        self.runtime.store.record_imap_failure(
            mailbox_id,
            uid_validity=55,
            uid=1,
            reason="persistent provider failure",
            size=None,
            permanent=True,
        )
        with self.assertRaises(urllib.error.HTTPError) as unresolved:
            self.request("/ready", authenticated=False)
        self.assert_unready_response(unresolved.exception, "evidence_not_ready")
        with self.request("/health", authenticated=False) as response:
            self.assertEqual(response.status, 200)

        with self.request(
            "/v1/recovery",
            method="POST",
            body=json.dumps(
                {"provider": "imap", "uidValidity": 55, "uids": [1]}
            ).encode(),
            content_type="application/json",
        ) as response:
            self.assertEqual(
                json.loads(response.read()),
                {
                    "recovery": {
                        "provider": "imap",
                        "accepted": True,
                        "requeued": 1,
                    }
                },
            )
        gap = self.runtime.store._db.execute(
            "SELECT * FROM imap_unresolved_uids WHERE mailbox_id = ? AND uid = 1",
            (mailbox_id,),
        ).fetchone()
        assert gap is not None
        self.assertEqual(gap["status"], "pending")
        with self.assertRaises(urllib.error.HTTPError) as still_unresolved:
            self.request("/ready", authenticated=False)
        self.assert_unready_response(
            still_unresolved.exception, "evidence_not_ready"
        )

        messages = {
            1: sample_mail(subject="Recovered one"),
            2: sample_mail(subject="Recovered two"),
        }
        recovered = sync_imap_once(
            self.runtime.store,
            self.runtime.imap,
            client_factory=lambda *args, **kwargs: FakeImap(messages, validity=55),
        )
        self.assertTrue(recovered["healthy"])
        self.assertEqual(recovered["lastUid"], 2)
        with self.request("/ready", authenticated=False) as response:
            self.assertEqual(json.loads(response.read()), {"ready": True})

    def test_import_list_detail_and_raw_download(self) -> None:
        raw = sample_mail()
        with self.request(
            "/v1/import",
            method="POST",
            body=raw,
            content_type="message/rfc822",
        ) as response:
            payload = __import__("json").loads(response.read())
        message_id = payload["message"]["id"]
        with self.request("/v1/messages") as response:
            messages = __import__("json").loads(response.read())["messages"]
        self.assertEqual(len(messages), 1)
        with self.request(f"/v1/messages/{message_id}") as response:
            detail = __import__("json").loads(response.read())["message"]
        self.assertEqual(detail["attachments"][0]["name"], "../../部品図.pdf")
        with self.request(f"/v1/messages/{message_id}/raw") as response:
            self.assertEqual(response.read(), raw)
            self.assertEqual(response.headers.get_content_type(), "message/rfc822")

    def test_sync_is_honest_when_provider_is_not_configured(self) -> None:
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request("/v1/sync", method="POST", body=b"x")
        self.assertEqual(caught.exception.code, 400)

    def test_legacy_promote_route_is_gone_without_changing_evidence(self) -> None:
        with self.request(
            "/v1/import",
            method="POST",
            body=sample_mail(),
            content_type="message/rfc822",
        ) as response:
            message_id = json.loads(response.read())["message"]["id"]
        before = self.runtime.store.get_message(message_id)
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request(
                f"/v1/messages/{message_id}/promoted",
                method="POST",
                body=json.dumps({"projectId": "mail-12345678"}).encode(),
                content_type="application/json",
            )
        self.assertEqual(caught.exception.code, 410)
        self.assertEqual(self.runtime.store.get_message(message_id), before)
        self.assertEqual(
            self.runtime.store._db.execute("SELECT COUNT(*) FROM promotions").fetchone()[0],
            0,
        )

    def test_catalog_assignment_and_promotion_contract(self) -> None:
        with self.request(
            "/v1/import",
            method="POST",
            body=sample_mail(subject="RFQ J-204"),
            content_type="message/rfc822",
        ) as response:
            message_id = json.loads(response.read())["message"]["id"]
        with self.request(
            "/v1/catalog/clients",
            method="POST",
            body=json.dumps(
                {
                    "displayName": "Example Manufacturing",
                    "identities": [{"kind": "email", "value": "designer@example.jp"}],
                }
            ).encode(),
            content_type="application/json",
        ) as response:
            self.assertEqual(response.status, 201)
            client = json.loads(response.read())["client"]
        with self.request(
            f"/v1/catalog/clients/{client['id']}/projects",
            method="POST",
            body=json.dumps({"name": "J-204", "code": "J-204"}).encode(),
            content_type="application/json",
        ) as response:
            project = json.loads(response.read())["project"]
        with self.request(f"/v1/messages/{message_id}/routing") as response:
            route = json.loads(response.read())
        with self.request(
            f"/v1/messages/{message_id}/assignment",
            method="POST",
            body=json.dumps(
                {
                    "clientId": client["id"],
                    "projectId": project["id"],
                    "expectedVersion": route["case"]["version"],
                    "routeHash": route["routeHash"],
                    "candidateSnapshotSha256": route["candidateSnapshotSha256"],
                }
            ).encode(),
            content_type="application/json",
        ) as response:
            assigned = json.loads(response.read())["case"]
        with self.request(
            f"/v1/messages/{message_id}/promotion",
            method="POST",
            body=json.dumps(
                {
                    "expectedVersion": assigned["version"],
                    "routingConfirmationId": assigned["routingConfirmationId"],
                    "routingSnapshotSha256": assigned["routingSnapshotSha256"],
                }
            ).encode(),
            content_type="application/json",
        ) as response:
            promoted = json.loads(response.read())
        self.assertEqual(promoted["case"]["status"], "promoted")
        with self.request("/v1/catalog") as response:
            self.assertEqual(json.loads(response.read())["clients"][0]["projects"][0]["id"], project["id"])

    def test_indexer_token_claims_and_completes_only_committed_evidence(self) -> None:
        self.test_catalog_assignment_and_promotion_contract()
        with self.assertRaises(urllib.error.HTTPError) as denied:
            self.request("/v1/index/claim", method="POST")
        self.assertEqual(denied.exception.code, 401)
        denied.exception.close()

        with self.request("/v1/index/claim", method="POST", indexer=True) as response:
            job = json.loads(response.read())["job"]
        assert isinstance(job, dict)
        self.assertEqual(job["metadata"]["source_sha256"], job["sourceSha256"])
        self.assertIn("client_id", job["metadata"])
        self.assertIn("project_id", job["metadata"])
        self.assertIn("case_id", job["metadata"])

        with self.request(
            f"/v1/index/{job['id']}/complete", method="POST", indexer=True,
            body=json.dumps({"sourceSha256": job["sourceSha256"]}).encode(),
            content_type="application/json",
        ) as response:
            self.assertEqual(json.loads(response.read()), {"ok": True})
        row = self.runtime.store._db.execute(
            "SELECT status FROM evidence_index_queue WHERE id = ?", (job["id"],)
        ).fetchone()
        assert row is not None
        self.assertEqual(row["status"], "indexed")

    def test_mutating_routes_require_an_authenticated_actor_principal(self) -> None:
        for principal in (None, "operator literal", "system"):
            with self.subTest(principal=principal):
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    self.request(
                        "/v1/import",
                        method="POST",
                        body=sample_mail(),
                        content_type="message/rfc822",
                        actor_principal=principal,
                    )
                self.assertEqual(caught.exception.code, 403)
                caught.exception.close()
        self.assertEqual(self.runtime.store.status()["messageCount"], 0)

    def test_legacy_direct_promotion_is_gone_without_mutation(self) -> None:
        with self.request(
            "/v1/import",
            method="POST",
            body=sample_mail(),
            content_type="message/rfc822",
        ) as response:
            message_id = json.loads(response.read())["message"]["id"]
        client = self.runtime.store.create_client(
            "Bypass Client",
            identities=[{"kind": "email", "value": "designer@example.jp"}],
            actor=ACTOR,
        )
        self.runtime.store.create_project(
            client["id"], "Expected Project", code="J-204", actor=ACTOR
        )
        arbitrary_project = self.runtime.store.create_project(
            client["id"], "Arbitrary Project", code="ALT-404", actor=ACTOR
        )

        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request(
                f"/v1/messages/{message_id}/promoted",
                method="POST",
                body=json.dumps({"projectId": arbitrary_project["id"]}).encode(),
                content_type="application/json",
            )
        self.assertEqual(caught.exception.code, 410)
        self.assertEqual(
            json.loads(caught.exception.read()),
            {"error": "legacy direct promotion is gone; use confirmed routing promotion"},
        )
        caught.exception.close()

        message = self.runtime.store.get_message(message_id)
        self.assertIsNotNone(message)
        assert message is not None
        self.assertEqual(message["status"], "new")
        self.assertIsNone(message["projectId"])
        for table in ("routing_confirmations", "promotions", "evidence_index_queue"):
            count = self.runtime.store._db.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]
            self.assertEqual(count, 0, table)




class EvidenceIntegrityTests(unittest.TestCase):
    @staticmethod
    def _drop_update_trigger(store: MailStore, table: str) -> None:
        store._db.execute(f"DROP TRIGGER {table}_no_update")

    def test_confirmation_promotion_and_audit_tables_are_append_only(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store, _evidence = promoted_evidence_fixture(temporary)
            try:
                for table in (
                    "routing_confirmations",
                    "promotions",
                    "audit_events",
                ):
                    with self.subTest(table=table, operation="update"):
                        with self.assertRaisesRegex(sqlite3.IntegrityError, "immutable"):
                            store._db.execute(f"UPDATE {table} SET actor = actor")
                        store._db.rollback()
                    with self.subTest(table=table, operation="delete"):
                        with self.assertRaisesRegex(sqlite3.IntegrityError, "immutable"):
                            store._db.execute(f"DELETE FROM {table}")
                        store._db.rollback()
            finally:
                store.close()

    def test_index_queue_evidence_is_immutable_but_retry_state_is_mutable(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store, _evidence = promoted_evidence_fixture(temporary)
            try:
                with self.assertRaisesRegex(sqlite3.IntegrityError, "immutable"):
                    store._db.execute(
                        "UPDATE evidence_index_queue SET metadata_json = '{}'"
                    )
                store._db.rollback()
                with self.assertRaisesRegex(sqlite3.IntegrityError, "immutable"):
                    store._db.execute("DELETE FROM evidence_index_queue")
                store._db.rollback()
                store._db.execute(
                    "UPDATE evidence_index_queue "
                    "SET status = 'failed', attempts = attempts + 1, "
                    "updated_at = ?, last_error = ?",
                    ("2026-07-14T00:00:00Z", "retryable test failure"),
                )
                self.assertEqual(
                    tuple(
                        store._db.execute(
                            "SELECT status, attempts, last_error "
                            "FROM evidence_index_queue"
                        ).fetchone()
                    ),
                    ("failed", 1, "retryable test failure"),
                )
                store._db.rollback()
            finally:
                store.close()

    def test_replace_cannot_bypass_append_only_evidence_triggers(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store, _evidence = promoted_evidence_fixture(temporary)
            try:
                self.assertEqual(
                    store._db.execute("PRAGMA recursive_triggers").fetchone()[0], 1
                )
                for table in (
                    "routing_confirmations",
                    "promotions",
                    "audit_events",
                ):
                    with self.subTest(table=table):
                        before = tuple(
                            store._db.execute(
                                f"SELECT * FROM {table} ORDER BY rowid LIMIT 1"
                            ).fetchone()
                        )
                        with self.assertRaisesRegex(sqlite3.IntegrityError, "immutable"):
                            store._db.execute(
                                f"INSERT OR REPLACE INTO {table} "
                                f"SELECT * FROM {table} ORDER BY rowid LIMIT 1"
                            )
                        store._db.rollback()
                        after = tuple(
                            store._db.execute(
                                f"SELECT * FROM {table} ORDER BY rowid LIMIT 1"
                            ).fetchone()
                        )
                        self.assertEqual(after, before)
            finally:
                store.close()

    def test_publication_intent_journal_and_recovery_records_are_append_only(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store, _evidence = promoted_evidence_fixture(temporary)
            orphan_name = f"sha256-{'a' * 64}"
            orphan = Path(temporary) / ".promotion-staging" / orphan_name
            orphan.mkdir(parents=True, mode=0o700)
            record = store._ensure_promotion_recovery_record(
                "staging_orphan", f".promotion-staging/{orphan_name}"
            )
            store._apply_promotion_recovery_record(record)
            try:
                for table in (
                    "promotion_intents",
                    "promotion_journal",
                    "promotion_recovery_records",
                ):
                    with self.subTest(table=table, operation="update"):
                        with self.assertRaisesRegex(
                            sqlite3.IntegrityError, "immutable|append-only"
                        ):
                            store._db.execute(f"UPDATE {table} SET id = id")
                        store._db.rollback()
                    with self.subTest(table=table, operation="delete"):
                        with self.assertRaisesRegex(
                            sqlite3.IntegrityError, "immutable|append-only"
                        ):
                            store._db.execute(f"DELETE FROM {table}")
                        store._db.rollback()
                    with self.subTest(table=table, operation="replace"):
                        before = tuple(
                            store._db.execute(
                                f"SELECT * FROM {table} ORDER BY rowid LIMIT 1"
                            ).fetchone()
                        )
                        with self.assertRaisesRegex(
                            sqlite3.IntegrityError, "immutable|append-only"
                        ):
                            store._db.execute(
                                f"INSERT OR REPLACE INTO {table} "
                                f"SELECT * FROM {table} ORDER BY rowid LIMIT 1"
                            )
                        store._db.rollback()
                        after = tuple(
                            store._db.execute(
                                f"SELECT * FROM {table} ORDER BY rowid LIMIT 1"
                            ).fetchone()
                        )
                        self.assertEqual(after, before)
            finally:
                store.close()

    def test_uncommitted_queue_rows_are_hidden_and_fail_startup(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store, evidence = assigned_evidence_fixture(temporary)
            assigned = evidence["assigned"]
            message = evidence["message"]
            assert isinstance(assigned, dict)
            assert isinstance(message, dict)
            store._db.execute("DROP TRIGGER evidence_index_requires_committed_intent")
            store._db.execute(
                """
                INSERT INTO evidence_index_queue (
                    id, case_id, client_id, project_id, source_sha256,
                    metadata_json, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'queued', ?, ?)
                """,
                (
                    "idx_uncommitted",
                    assigned["id"],
                    assigned["clientId"],
                    assigned["projectId"],
                    message["rawSha256"],
                    "{}",
                    "2026-07-14T00:00:00Z",
                    "2026-07-14T00:00:00Z",
                ),
            )
            store._db.commit()
            self.assertEqual(
                store._db.execute("SELECT COUNT(*) FROM evidence_index_queue").fetchone()[0],
                1,
            )
            self.assertEqual(
                store._db.execute(
                    "SELECT COUNT(*) FROM committed_evidence_index_queue"
                ).fetchone()[0],
                0,
            )
            store.close()
            with self.assertRaisesRegex(
                IntakeError,
                "integrated mail database schema is unrecognized|"
                "lacks committed promotion evidence",
            ):
                MailStore(temporary)

    def test_recursive_triggers_are_required_on_every_connection(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            first = MailStore(temporary)
            try:
                first.status()
                self.assertEqual(
                    first._db.execute("PRAGMA recursive_triggers").fetchone()[0], 1
                )
            finally:
                first.close()

            restarted = MailStore(temporary)
            concurrent = MailStore(temporary)
            try:
                restarted.status()
                concurrent.status()
                for store in (restarted, concurrent):
                    self.assertEqual(
                        store._db.execute("PRAGMA recursive_triggers").fetchone()[0],
                        1,
                    )
            finally:
                restarted.close()
                concurrent.close()

        connection = MagicMock()
        enabled = MagicMock()
        verification = MagicMock()
        verification.fetchone.return_value = (0,)
        connection.execute.side_effect = (enabled, enabled, verification)
        with tempfile.TemporaryDirectory() as temporary:
            with patch("mail_intake.sqlite3.connect", return_value=connection):
                with self.assertRaisesRegex(
                    IntakeError, "recursive triggers are required"
                ):
                    MailStore(temporary)
        self.assertEqual(
            [call.args[0] for call in connection.execute.call_args_list],
            [
                "PRAGMA busy_timeout = 30000",
                "PRAGMA recursive_triggers = ON",
                "PRAGMA recursive_triggers",
            ],
        )
        connection.close.assert_called_once_with()

    def test_canonical_envelopes_bind_all_authoritative_fields(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store, evidence = promoted_evidence_fixture(temporary)
            try:
                message = evidence["message"]
                route = evidence["route"]
                assigned = evidence["assigned"]
                promoted = evidence["promoted"]
                audit = store.routing_audit(str(message["id"]))
                confirmation = audit["confirmations"][0]
                envelope = confirmation["envelope"]
                self.assertEqual(envelope["schemaVersion"], 2)
                self.assertEqual(
                    envelope["intendedAction"], "confirm_project_routing"
                )
                self.assertEqual(envelope["confirmationId"], confirmation["id"])
                self.assertEqual(envelope["case"]["messageId"], message["id"])
                self.assertEqual(
                    envelope["case"]["versionAfter"], assigned["version"]
                )
                self.assertEqual(
                    envelope["case"]["updatedAtAfter"], envelope["confirmedAt"]
                )
                self.assertEqual(envelope["routing"]["routeHash"], route["routeHash"])
                self.assertEqual(
                    envelope["routing"]["candidateSnapshotSha256"],
                    route["candidateSnapshotSha256"],
                )
                self.assertEqual(
                    envelope["routing"]["catalogVersion"],
                    route["routingEvidence"]["catalogVersion"],
                )
                self.assertEqual(
                    envelope["routing"]["candidates"], route["candidates"]
                )
                self.assertTrue(
                    all(
                        candidate["explanations"] == candidate["evidence"]
                        for candidate in envelope["routing"]["candidates"]
                    )
                )
                self.assertEqual(envelope["actorPrincipal"], ACTOR)

                promotion = promoted["promotion"]
                promotion_envelope = promotion["evidence"]
                self.assertEqual(promotion_envelope["schemaVersion"], 1)
                self.assertEqual(
                    promotion_envelope["intendedAction"],
                    "promote_confirmed_routing",
                )
                self.assertEqual(
                    promotion_envelope["promotionId"], promotion["id"]
                )
                self.assertEqual(
                    promotion_envelope["case"]["updatedAtAfter"],
                    promotion_envelope["promotedAt"],
                )
                self.assertEqual(promotion_envelope["actorPrincipal"], ACTOR)
                self.assertEqual(
                    promotion_envelope["confirmation"]["envelopeSha256"],
                    confirmation["envelopeSha256"],
                )
                self.assertEqual(
                    promotion_envelope["evidence"]["manifest"],
                    promotion["manifest"],
                )
                self.assertEqual(
                    promotion_envelope["evidence"]["sourceSha256"],
                    message["rawSha256"],
                )
                self.assertEqual(
                    promotion_envelope["evidence"]["attachmentSha256s"],
                    [item["sha256"] for item in promotion["attachments"]],
                )
                promoted_event = next(
                    event
                    for event in audit["auditEvents"]
                    if event["eventType"] == "case_promoted"
                )
                self.assertEqual(promoted_event["actorPrincipal"], ACTOR)
                self.assertEqual(
                    promoted_event["occurredAt"], promotion["promotedAt"]
                )
                self.assertEqual(
                    promoted_event["payload"]["promotionEvidenceSha256"],
                    promotion["evidenceSha256"],
                )
            finally:
                store.close()

    def test_all_bound_evidence_mutants_fail_closed_after_restart(self) -> None:
        def update(
            store: MailStore,
            evidence: dict[str, object],
            table: str,
            sql: str,
            parameters: tuple[object, ...],
        ) -> None:
            del evidence
            if table in {"routing_confirmations", "promotions", "audit_events"}:
                self._drop_update_trigger(store, table)
            store._db.execute(sql, parameters)

        def candidate_mutant(
            store: MailStore, evidence: dict[str, object]
        ) -> None:
            del evidence
            self._drop_update_trigger(store, "routing_confirmations")
            row = store._db.execute(
                "SELECT id, envelope_bytes FROM routing_confirmations"
            ).fetchone()
            assert row is not None
            envelope = json.loads(bytes(row["envelope_bytes"]).decode("utf-8"))
            envelope["routing"]["candidates"][0]["score"] += 1
            mutated = (
                json.dumps(
                    envelope,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                )
                + "\n"
            ).encode("utf-8")
            digest = hashlib.sha256(mutated).hexdigest()
            store._db.execute(
                """
                UPDATE routing_confirmations
                   SET envelope_bytes = ?, envelope_sha256 = ?,
                       snapshot_json = ?, snapshot_sha256 = ?
                 WHERE id = ?
                """,
                (mutated, digest, mutated.decode("utf-8"), digest, row["id"]),
            )

        scenarios = (
            (
                "confirmation actor mirror",
                lambda store, evidence: update(
                    store,
                    evidence,
                    "routing_confirmations",
                    "UPDATE routing_confirmations SET actor = ?",
                    ("basic:forged-operator",),
                ),
            ),
            (
                "confirmation timestamp mirror",
                lambda store, evidence: update(
                    store,
                    evidence,
                    "routing_confirmations",
                    "UPDATE routing_confirmations SET created_at = ?",
                    ("2026-01-01T00:00:00Z",),
                ),
            ),
            (
                "full candidate envelope",
                candidate_mutant,
            ),
            (
                "confirmation selection mirror",
                lambda store, evidence: update(
                    store,
                    evidence,
                    "routing_confirmations",
                    "UPDATE routing_confirmations SET selected_project_id = ?",
                    (evidence["otherProject"]["id"],),
                ),
            ),
            (
                "case selection pointer",
                lambda store, evidence: update(
                    store,
                    evidence,
                    "intake_cases",
                    "UPDATE intake_cases SET project_id = ?",
                    (evidence["otherProject"]["id"],),
                ),
            ),
            (
                "case confirmation id pointer",
                lambda store, evidence: update(
                    store,
                    evidence,
                    "intake_cases",
                    "UPDATE intake_cases SET routing_confirmation_id = ?",
                    ("routeconf_" + "0" * 64,),
                ),
            ),
            (
                "case confirmation hash pointer",
                lambda store, evidence: update(
                    store,
                    evidence,
                    "intake_cases",
                    "UPDATE intake_cases SET routing_snapshot_sha256 = ?",
                    ("0" * 64,),
                ),
            ),
            (
                "promotion actor mirror",
                lambda store, evidence: update(
                    store,
                    evidence,
                    "promotions",
                    "UPDATE promotions SET actor = ?",
                    ("basic:forged-operator",),
                ),
            ),
            (
                "promotion canonical path mirror",
                lambda store, evidence: update(
                    store,
                    evidence,
                    "promotions",
                    "UPDATE promotions SET canonical_path = canonical_path || ?",
                    ("-forged",),
                ),
            ),
            (
                "promotion manifest hash mirror",
                lambda store, evidence: update(
                    store,
                    evidence,
                    "promotions",
                    "UPDATE promotions SET manifest_sha256 = ?",
                    ("0" * 64,),
                ),
            ),
            (
                "promotion confirmation pointer",
                lambda store, evidence: update(
                    store,
                    evidence,
                    "promotions",
                    "UPDATE promotions SET routing_confirmation_id = ?",
                    ("routeconf_" + "0" * 64,),
                ),
            ),
            (
                "promotion timestamp mirror",
                lambda store, evidence: update(
                    store,
                    evidence,
                    "promotions",
                    "UPDATE promotions SET promoted_at = ?",
                    ("2026-01-01T00:00:00Z",),
                ),
            ),
            (
                "message source",
                lambda store, evidence: update(
                    store,
                    evidence,
                    "messages",
                    "UPDATE messages SET source = ?",
                    ("forged-provider",),
                ),
            ),
            (
                "message raw hash",
                lambda store, evidence: update(
                    store,
                    evidence,
                    "messages",
                    "UPDATE messages SET raw_sha256 = ?",
                    ("0" * 64,),
                ),
            ),
            (
                "message subject",
                lambda store, evidence: update(
                    store,
                    evidence,
                    "messages",
                    "UPDATE messages SET subject = ?",
                    ("forged subject",),
                ),
            ),
            (
                "message timestamp",
                lambda store, evidence: update(
                    store,
                    evidence,
                    "messages",
                    "UPDATE messages SET received_at = ?",
                    ("2026-01-01T00:00:00Z",),
                ),
            ),
            (
                "attachment hash",
                lambda store, evidence: update(
                    store,
                    evidence,
                    "attachments",
                    "UPDATE attachments SET sha256 = ?",
                    ("0" * 64,),
                ),
            ),
            (
                "audit actor mirror",
                lambda store, evidence: update(
                    store,
                    evidence,
                    "audit_events",
                    "UPDATE audit_events SET actor = ? WHERE event_type = ?",
                    ("basic:forged-operator", "case_promoted"),
                ),
            ),
            (
                "audit timestamp mirror",
                lambda store, evidence: update(
                    store,
                    evidence,
                    "audit_events",
                    "UPDATE audit_events SET created_at = ? WHERE event_type = ?",
                    ("2026-01-01T00:00:00Z", "case_promoted"),
                ),
            ),
        )
        for name, mutate in scenarios:
            with self.subTest(mutant=name), tempfile.TemporaryDirectory() as temporary:
                store, evidence = promoted_evidence_fixture(temporary)
                mutate(store, evidence)
                store._db.commit()
                store.close()

                def reopen() -> None:
                    reopened = MailStore(temporary)
                    reopened.close()

                with self.assertRaises(IntakeError):
                    reopen()

    def test_tampered_audit_blocks_reads_preflight_and_promotion_replay(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store, evidence = promoted_evidence_fixture(temporary)
            try:
                self._drop_update_trigger(store, "audit_events")
                store._db.execute(
                    "UPDATE audit_events SET actor = ? WHERE event_type = ?",
                    ("basic:forged-operator", "case_promoted"),
                )
                store._db.commit()
                message = evidence["message"]
                promoted = evidence["promoted"]
                assert isinstance(message, dict)
                assert isinstance(promoted, dict)
                operations = (
                    lambda: store.routing_audit(str(message["id"])),
                    lambda: store.routing_context(str(message["id"])),
                    store.list_messages,
                    store.status,
                    lambda: store.promote_case(
                        str(message["id"]),
                        expected_version=promoted["case"]["version"],
                        routing_confirmation_id=promoted["case"][
                            "routingConfirmationId"
                        ],
                        routing_snapshot_sha256=promoted["case"][
                            "routingSnapshotSha256"
                        ],
                        actor=ACTOR,
                    ),
                )
                for operation in operations:
                    with self.subTest(operation=operation):
                        with self.assertRaises(IntakeError):
                            operation()
            finally:
                store.close()

    def test_two_connection_concurrent_promotion_is_exactly_once(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            first, evidence = assigned_evidence_fixture(temporary)
            second = MailStore(temporary)
            results: list[dict[str, object]] = []
            errors: list[BaseException] = []
            barrier = threading.Barrier(2)
            message = evidence["message"]
            assigned = evidence["assigned"]
            assert isinstance(message, dict)
            assert isinstance(assigned, dict)

            def promote(store: MailStore) -> None:
                try:
                    barrier.wait(2)
                    results.append(
                        store.promote_case(
                            str(message["id"]),
                            expected_version=assigned["version"],
                            routing_confirmation_id=assigned[
                                "routingConfirmationId"
                            ],
                            routing_snapshot_sha256=assigned[
                                "routingSnapshotSha256"
                            ],
                            actor=ACTOR,
                        )
                    )
                except BaseException as error:  # pragma: no cover - asserted below
                    errors.append(error)

            threads = (
                threading.Thread(target=promote, args=(first,)),
                threading.Thread(target=promote, args=(second,)),
            )
            try:
                for thread in threads:
                    thread.start()
                for thread in threads:
                    thread.join(5)
                self.assertTrue(all(not thread.is_alive() for thread in threads))
                self.assertEqual(errors, [])
                self.assertEqual(len(results), 2)
                self.assertEqual(
                    {result["promotion"]["id"] for result in results},
                    {results[0]["promotion"]["id"]},
                )
                self.assertEqual(
                    first._db.execute("SELECT COUNT(*) FROM promotions").fetchone()[0],
                    1,
                )
                self.assertEqual(
                    first._db.execute(
                        "SELECT COUNT(*) FROM evidence_index_queue"
                    ).fetchone()[0],
                    1,
                )
                self.assertEqual(
                    first._db.execute(
                        "SELECT COUNT(*) FROM audit_events WHERE event_type = ?",
                        ("case_promoted",),
                    ).fetchone()[0],
                    1,
                )
                route = first.routing_context(str(message["id"]))
                with self.assertRaisesRegex(IntakeError, "cannot be reassigned"):
                    second.assign_case(
                        str(message["id"]),
                        client_id=evidence["client"]["id"],
                        project_id=evidence["otherProject"]["id"],
                        expected_version=route["case"]["version"],
                        route_hash=route["routeHash"],
                        candidate_snapshot_sha256=route[
                            "candidateSnapshotSha256"
                        ],
                        actor=ACTOR,
                    )
                with self.assertRaisesRegex(IntakeError, "another operator"):
                    second.promote_case(
                        str(message["id"]),
                        expected_version=route["case"]["version"],
                        routing_confirmation_id=route["case"][
                            "routingConfirmationId"
                        ],
                        routing_snapshot_sha256=route["case"][
                            "routingSnapshotSha256"
                        ],
                        actor="basic:second-operator",
                    )
            finally:
                first.close()
                second.close()

    def test_filesystem_first_sqlite_rollback_retries_exactly_once(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store, evidence = assigned_evidence_fixture(temporary)
            message = evidence["message"]
            assigned = evidence["assigned"]
            assert isinstance(message, dict)
            assert isinstance(assigned, dict)
            original_audit = store._audit

            def crash_before_commit(*args, **kwargs):
                if args and args[0] == "case_promoted":
                    raise RuntimeError("simulated SQLite commit window")
                return original_audit(*args, **kwargs)

            try:
                with patch.object(store, "_audit", side_effect=crash_before_commit):
                    with self.assertRaisesRegex(RuntimeError, "commit window"):
                        store.promote_case(
                            str(message["id"]),
                            expected_version=assigned["version"],
                            routing_confirmation_id=assigned[
                                "routingConfirmationId"
                            ],
                            routing_snapshot_sha256=assigned[
                                "routingSnapshotSha256"
                            ],
                            actor=ACTOR,
                        )
                self.assertEqual(
                    store._db.execute("SELECT COUNT(*) FROM promotions").fetchone()[0],
                    0,
                )
                self.assertEqual(
                    store._db.execute(
                        "SELECT COUNT(*) FROM evidence_index_queue"
                    ).fetchone()[0],
                    0,
                )
                orphan_manifests = list(
                    Path(temporary).glob(
                        f"workspace/clients/*/projects/*/00-mail/{message['id']}/message.json"
                    )
                )
                self.assertEqual(len(orphan_manifests), 1)
            finally:
                store.close()

            reopened = MailStore(temporary)
            try:
                promoted = reopened.promote_case(
                    str(message["id"]),
                    expected_version=assigned["version"],
                    routing_confirmation_id=assigned["routingConfirmationId"],
                    routing_snapshot_sha256=assigned["routingSnapshotSha256"],
                    actor=ACTOR,
                )
                self.assertEqual(promoted["case"]["status"], "promoted")
                self.assertEqual(
                    reopened._db.execute("SELECT COUNT(*) FROM promotions").fetchone()[0],
                    1,
                )
            finally:
                reopened.close()

    def test_startup_reconciles_filesystem_first_sqlite_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store, evidence = assigned_evidence_fixture(temporary)
            message = evidence["message"]
            assigned = evidence["assigned"]
            assert isinstance(message, dict)
            assert isinstance(assigned, dict)
            original_audit = store._audit

            def crash_before_commit(*args, **kwargs):
                if args and args[0] == "case_promoted":
                    raise RuntimeError("simulated publication commit interruption")
                return original_audit(*args, **kwargs)

            try:
                with patch.object(store, "_audit", side_effect=crash_before_commit):
                    with self.assertRaisesRegex(RuntimeError, "commit interruption"):
                        store.promote_case(
                            str(message["id"]),
                            expected_version=assigned["version"],
                            routing_confirmation_id=assigned[
                                "routingConfirmationId"
                            ],
                            routing_snapshot_sha256=assigned[
                                "routingSnapshotSha256"
                            ],
                            actor=ACTOR,
                        )
            finally:
                store.close()

            reopened = MailStore(temporary)
            try:
                case = reopened.routing_context(str(message["id"]))["case"]
                self.assertEqual(case["status"], "promoted")
                self.assertEqual(
                    reopened._db.execute(
                        "SELECT COUNT(*) FROM promotions"
                    ).fetchone()[0],
                    1,
                )
                self.assertEqual(
                    reopened._db.execute(
                        "SELECT COUNT(*) FROM evidence_index_queue"
                    ).fetchone()[0],
                    1,
                )
                self.assertEqual(
                    reopened._db.execute(
                        "SELECT COUNT(*) FROM audit_events WHERE event_type = ?",
                        ("case_promoted",),
                    ).fetchone()[0],
                    1,
                )
            finally:
                reopened.close()

    def test_sqlite_commit_with_missing_files_fails_closed_on_restart(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store, evidence = promoted_evidence_fixture(temporary)
            promoted = evidence["promoted"]
            assert isinstance(promoted, dict)
            manifest = (
                Path(temporary)
                / promoted["promotion"]["canonicalPath"]
                / "message.json"
            )
            store.close()
            manifest.parent.chmod(0o700)
            manifest.unlink()
            manifest.parent.chmod(0o500)
            with self.assertRaises(IntakeError):
                MailStore(temporary)

class PromotionAtomicityTests(unittest.TestCase):
    @staticmethod
    def _promotion_arguments(evidence: dict[str, object]) -> dict[str, object]:
        message = evidence["message"]
        assigned = evidence["assigned"]
        assert isinstance(message, dict)
        assert isinstance(assigned, dict)
        return {
            "message_id": str(message["id"]),
            "expected_version": assigned["version"],
            "routing_confirmation_id": assigned["routingConfirmationId"],
            "routing_snapshot_sha256": assigned["routingSnapshotSha256"],
            "actor": ACTOR,
        }

    def _promote(
        self, store: MailStore, evidence: dict[str, object]
    ) -> dict[str, object]:
        return store.promote_case(**self._promotion_arguments(evidence))

    def _assert_exactly_once_committed(
        self, store: MailStore, evidence: dict[str, object]
    ) -> None:
        assigned = evidence["assigned"]
        assert isinstance(assigned, dict)
        self.assertEqual(
            store._db.execute("SELECT COUNT(*) FROM promotion_intents").fetchone()[0],
            1,
        )
        self.assertEqual(
            store._db.execute("SELECT COUNT(*) FROM promotions").fetchone()[0], 1
        )
        self.assertEqual(
            store._db.execute(
                "SELECT COUNT(*) FROM evidence_index_queue"
            ).fetchone()[0],
            1,
        )
        self.assertEqual(
            store._db.execute(
                "SELECT COUNT(*) FROM committed_evidence_index_queue"
            ).fetchone()[0],
            1,
        )
        self.assertEqual(
            store._db.execute(
                "SELECT COUNT(*) FROM audit_events WHERE event_type = ?",
                ("case_promoted",),
            ).fetchone()[0],
            1,
        )
        journal = store._db.execute(
            "SELECT state, sequence FROM promotion_journal "
            "ORDER BY sequence DESC LIMIT 1"
        ).fetchone()
        self.assertEqual((journal["state"], journal["sequence"]), ("committed", 3))
        intent = json.loads(
            store._db.execute(
                "SELECT intent_bytes FROM promotion_intents"
            ).fetchone()[0]
        )
        self.assertEqual(
            intent["confirmation"]["id"], assigned["routingConfirmationId"]
        )
        self.assertEqual(
            intent["confirmation"]["snapshotSha256"],
            assigned["routingSnapshotSha256"],
        )
        self.assertEqual(
            intent["confirmation"]["routeHash"], assigned["routeHash"]
        )
        self.assertEqual(intent["actorPrincipal"], ACTOR)
        self.assertEqual(
            hashlib.sha256(
                mail_module._canonical_json(intent["index"]["payload"])
            ).hexdigest(),
            intent["index"]["payloadSha256"],
        )
        self.assertEqual(
            len({item["finalPath"] for item in intent["publication"]["files"]}),
            len(intent["publication"]["files"]),
        )
        replay = self._promote(store, evidence)
        self.assertEqual(replay["promotion"]["publicationState"], "committed")

    def _run_killed_promotion(
        self,
        temporary: str,
        evidence: dict[str, object],
        boundary: str,
    ) -> subprocess.CompletedProcess[str]:
        payload = json.dumps(self._promotion_arguments(evidence))
        program = """
import json
import os
import sys

sys.path.insert(0, sys.argv[1])
from mail_intake import MailStore

data_dir = sys.argv[2]
boundary = sys.argv[3]
arguments = json.loads(sys.argv[4])

def kill(name, intent_id):
    del intent_id
    if name == boundary:
        os._exit(91)

store = MailStore(data_dir, promotion_fault=kill)
store.promote_case(**arguments)
store.close()
"""
        return subprocess.run(
            [
                sys.executable,
                "-c",
                program,
                str(MAIL_DIR),
                temporary,
                boundary,
                payload,
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )

    def test_process_kill_at_every_publication_boundary_converges(self) -> None:
        pre_intent_boundaries = {
            "after_stage_file_persisted",
            "after_stage_materialization",
            "before_prepared_intent_commit",
        }
        boundaries = (
            "after_stage_file_persisted",
            "after_stage_materialization",
            "before_prepared_intent_commit",
            "after_prepared_intent_commit",
            "after_file_publish_rename",
            "after_directory_publish_rename",
            "after_files_publication",
            "after_files_published_commit",
            "after_committed_journal_insert",
            "after_promotion_insert",
            "after_index_enqueue",
            "after_case_cas",
            "after_message_cas",
            "after_promotion_audit_insert",
            "after_final_bytes_revalidated",
            "before_promotion_finalize_commit",
            "after_promotion_finalize_commit",
        )
        for boundary in boundaries:
            with self.subTest(boundary=boundary), tempfile.TemporaryDirectory() as temporary:
                store, evidence = assigned_evidence_fixture(temporary)
                store.close()
                killed = self._run_killed_promotion(temporary, evidence, boundary)
                self.assertEqual(
                    killed.returncode,
                    91,
                    msg=f"stdout={killed.stdout}\nstderr={killed.stderr}",
                )
                recovered = MailStore(temporary)
                try:
                    if boundary in pre_intent_boundaries:
                        message = evidence["message"]
                        assert isinstance(message, dict)
                        self.assertEqual(
                            recovered.routing_context(str(message["id"]))["case"][
                                "status"
                            ],
                            "assigned",
                        )
                        self.assertEqual(
                            recovered._db.execute(
                                "SELECT COUNT(*) FROM promotion_recovery_records"
                            ).fetchone()[0],
                            1,
                        )
                        self._promote(recovered, evidence)
                    self._assert_exactly_once_committed(recovered, evidence)
                finally:
                    recovered.close()

    def test_post_validation_inode_replacement_cannot_commit(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store, evidence = assigned_evidence_fixture(temporary)
            replaced = False
            retained = Path(temporary) / "reviewer-retained-original.eml"

            def replace_after_validation(
                name: str, intent_id: str | None
            ) -> None:
                nonlocal replaced
                if name != "after_final_bytes_revalidated" or replaced:
                    return
                self.assertIsNotNone(intent_id)
                intent = json.loads(
                    store._db.execute(
                        "SELECT intent_bytes FROM promotion_intents WHERE id = ?",
                        (intent_id,),
                    ).fetchone()[0]
                )
                raw_entry = next(
                    item
                    for item in intent["publication"]["files"]
                    if item["role"] == "raw_message"
                )
                final_path = Path(temporary) / raw_entry["finalPath"]
                original_bytes = final_path.read_bytes()
                final_path.parent.chmod(0o700)
                final_path.rename(retained)
                final_path.write_bytes(original_bytes)
                final_path.chmod(0o400)
                final_path.parent.chmod(0o500)
                replaced = True

            store._promotion_fault = replace_after_validation
            try:
                with self.assertRaisesRegex(IntakeError, "changed|namespace|inode"):
                    self._promote(store, evidence)
                self.assertTrue(replaced)
                self.assertEqual(
                    store._db.execute("SELECT COUNT(*) FROM promotions").fetchone()[0],
                    0,
                )
                self.assertEqual(
                    store._db.execute(
                        "SELECT COUNT(*) FROM evidence_index_queue"
                    ).fetchone()[0],
                    0,
                )
                self.assertEqual(
                    store._db.execute(
                        "SELECT state FROM promotion_journal "
                        "ORDER BY sequence DESC LIMIT 1"
                    ).fetchone()[0],
                    "quarantined",
                )
            finally:
                store.close()
            with self.assertRaisesRegex(IntakeError, "quarantined"):
                MailStore(temporary)

    def test_constructor_cannot_mutate_namespace_after_final_validation(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            publisher, evidence = assigned_evidence_fixture(temporary)
            root = Path(temporary)
            final_validated = threading.Event()
            release_commit = threading.Event()
            constructor_chmod = threading.Event()
            errors: list[BaseException] = []
            results: list[dict[str, object]] = []
            concurrent_stores: list[MailStore] = []
            validated_snapshot: list[tuple[object, ...]] = []

            def namespace_snapshot() -> tuple[object, ...]:
                entries: list[tuple[object, ...]] = []
                for path in [root, *sorted(root.rglob("*"))]:
                    current = path.lstat()
                    entries.append(
                        (
                            str(path.relative_to(root)) if path != root else "",
                            current.st_dev,
                            current.st_ino,
                            current.st_uid,
                            current.st_nlink,
                            stat.S_IFMT(current.st_mode),
                            stat.S_IMODE(current.st_mode),
                            current.st_size,
                            current.st_mtime_ns,
                            current.st_ctime_ns,
                            (
                                hashlib.sha256(path.read_bytes()).hexdigest()
                                if stat.S_ISREG(current.st_mode)
                                else None
                            ),
                        )
                    )
                return tuple(entries)

            original_revalidate = publisher._revalidate_promotion_commit_guard

            def pause_after_revalidation(
                intent: dict[str, object], guard: object
            ) -> None:
                original_revalidate(intent, guard)  # type: ignore[arg-type]
                validated_snapshot.append(namespace_snapshot())
                final_validated.set()
                if not release_commit.wait(5):
                    raise RuntimeError("publisher commit release timed out")

            original_chmod = mail_module.os.chmod

            def observed_chmod(path: object, mode: int, *args: object, **kwargs: object):
                result = original_chmod(path, mode, *args, **kwargs)
                try:
                    if Path(path).resolve() == root.resolve():
                        constructor_chmod.set()
                except (OSError, TypeError):
                    pass
                return result

            def publish() -> None:
                try:
                    publisher._revalidate_promotion_commit_guard = pause_after_revalidation  # type: ignore[method-assign]
                    results.append(self._promote(publisher, evidence))
                except BaseException as error:  # pragma: no cover - asserted below
                    errors.append(error)

            def construct() -> None:
                try:
                    concurrent_stores.append(MailStore(temporary))
                except BaseException as error:  # pragma: no cover - asserted below
                    errors.append(error)

            publisher_thread = threading.Thread(target=publish)
            constructor_thread = threading.Thread(target=construct)
            try:
                with patch.object(mail_module.os, "chmod", side_effect=observed_chmod):
                    publisher_thread.start()
                    self.assertTrue(final_validated.wait(5))
                    constructor_thread.start()
                    mutated_before_commit = constructor_chmod.wait(0.35)
                    before_commit_snapshot = namespace_snapshot()
                    release_commit.set()
                    publisher_thread.join(10)
                    constructor_thread.join(10)
                self.assertFalse(publisher_thread.is_alive())
                self.assertFalse(constructor_thread.is_alive())
                self.assertFalse(mutated_before_commit)
                self.assertEqual(before_commit_snapshot, validated_snapshot[0])
                self.assertEqual(errors, [])
                self.assertEqual(len(results), 1)
                self.assertEqual(len(concurrent_stores), 1)
                self._assert_exactly_once_committed(publisher, evidence)
            finally:
                release_commit.set()
                publisher_thread.join(10)
                constructor_thread.join(10)
                for store in concurrent_stores:
                    store.close()
                publisher.close()

    def test_constructor_post_validation_schedule_repeats_across_processes(self) -> None:
        publisher_program = """
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, sys.argv[1])
from mail_intake import MailStore

validated = Path(sys.argv[4])
release = Path(sys.argv[5])
store = MailStore(sys.argv[2])
original = store._revalidate_promotion_commit_guard

def pause_after_revalidation(intent, guard):
    original(intent, guard)
    validated.write_text("validated", encoding="utf-8")
    while not release.exists():
        time.sleep(0.01)

store._revalidate_promotion_commit_guard = pause_after_revalidation
store.promote_case(**json.loads(sys.argv[3]))
store.close()
"""
        constructor_program = """
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
import mail_intake
from mail_intake import MailStore

marker = Path(sys.argv[3])
original_chmod = mail_intake.os.chmod

def observed_chmod(path, mode, *args, **kwargs):
    result = original_chmod(path, mode, *args, **kwargs)
    marker.write_text("chmod", encoding="utf-8")
    return result

mail_intake.os.chmod = observed_chmod
store = MailStore(sys.argv[2])
store.close()
"""

        def wait_for(path: Path, timeout: float) -> bool:
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if path.exists():
                    return True
                time.sleep(0.01)
            return path.exists()

        def namespace_snapshot(root: Path) -> tuple[object, ...]:
            entries: list[tuple[object, ...]] = []
            for path in [root, *sorted(root.rglob("*"))]:
                current = path.lstat()
                entries.append(
                    (
                        str(path.relative_to(root)) if path != root else "",
                        current.st_dev,
                        current.st_ino,
                        current.st_uid,
                        current.st_nlink,
                        stat.S_IFMT(current.st_mode),
                        stat.S_IMODE(current.st_mode),
                        current.st_size,
                        current.st_mtime_ns,
                        current.st_ctime_ns,
                        (
                            hashlib.sha256(path.read_bytes()).hexdigest()
                            if stat.S_ISREG(current.st_mode)
                            else None
                        ),
                    )
                )
            return tuple(entries)

        for repetition in range(4):
            with (
                self.subTest(repetition=repetition),
                tempfile.TemporaryDirectory() as temporary,
                tempfile.TemporaryDirectory() as control,
            ):
                seed, evidence = assigned_evidence_fixture(temporary)
                seed.close()
                control_root = Path(control)
                validated = control_root / "validated"
                release = control_root / "release"
                constructor_mutation = control_root / "constructor-mutation"
                publisher = subprocess.Popen(
                    [
                        sys.executable,
                        "-c",
                        publisher_program,
                        str(MAIL_DIR),
                        temporary,
                        json.dumps(self._promotion_arguments(evidence)),
                        str(validated),
                        str(release),
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
                constructor: subprocess.Popen[str] | None = None
                try:
                    self.assertTrue(wait_for(validated, 5))
                    root = Path(temporary)
                    validated_namespace = namespace_snapshot(root)
                    constructor = subprocess.Popen(
                        [
                            sys.executable,
                            "-c",
                            constructor_program,
                            str(MAIL_DIR),
                            temporary,
                            str(constructor_mutation),
                        ],
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        text=True,
                    )
                    deadline = time.monotonic() + 0.35
                    changed_before_commit = False
                    while time.monotonic() < deadline:
                        if constructor_mutation.exists():
                            changed_before_commit = True
                            break
                        if namespace_snapshot(root) != validated_namespace:
                            changed_before_commit = True
                            break
                        time.sleep(0.01)
                    blocked_before_commit = constructor.poll() is None
                    before_commit_namespace = namespace_snapshot(root)
                    release.touch()
                    publisher_stdout, publisher_stderr = publisher.communicate(
                        timeout=15
                    )
                    constructor_stdout, constructor_stderr = constructor.communicate(
                        timeout=15
                    )
                    self.assertEqual(
                        publisher.returncode,
                        0,
                        msg=f"stdout={publisher_stdout}\nstderr={publisher_stderr}",
                    )
                    self.assertEqual(
                        constructor.returncode,
                        0,
                        msg=f"stdout={constructor_stdout}\nstderr={constructor_stderr}",
                    )
                    self.assertTrue(blocked_before_commit)
                    self.assertFalse(changed_before_commit)
                    self.assertEqual(before_commit_namespace, validated_namespace)
                finally:
                    release.touch()
                    for process in (publisher, constructor):
                        if process is None:
                            continue
                        if process.poll() is None:
                            process.terminate()
                        try:
                            process.communicate(timeout=5)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.communicate(timeout=5)

                recovered = MailStore(temporary)
                try:
                    self._assert_exactly_once_committed(recovered, evidence)
                finally:
                    recovered.close()

    def test_concurrent_first_constructors_bootstrap_missing_root_and_lock(self) -> None:
        constructor_program = """
import sys
import time
from pathlib import Path

sys.path.insert(0, sys.argv[1])
from mail_intake import MailStore

start = Path(sys.argv[3])
while not start.exists():
    time.sleep(0.01)
store = MailStore(sys.argv[2])
store.status()
store.close()
"""
        for scenario in ("missing_root", "missing_lock"):
            with (
                self.subTest(scenario=scenario),
                tempfile.TemporaryDirectory() as parent,
                tempfile.TemporaryDirectory() as control,
            ):
                root = Path(parent) / "nested" / "mail"
                if scenario == "missing_lock":
                    root.mkdir(parents=True, mode=0o700)
                    seed = MailStore(root)
                    seed.close()
                    (root / ".promotion.lock").unlink()
                start = Path(control) / "start"
                processes = [
                    subprocess.Popen(
                        [
                            sys.executable,
                            "-c",
                            constructor_program,
                            str(MAIL_DIR),
                            str(root),
                            str(start),
                        ],
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        text=True,
                    )
                    for _index in range(4)
                ]
                start.touch()
                try:
                    for process in processes:
                        stdout, stderr = process.communicate(timeout=20)
                        self.assertEqual(
                            process.returncode,
                            0,
                            msg=f"stdout={stdout}\nstderr={stderr}",
                        )
                finally:
                    for process in processes:
                        if process.poll() is None:
                            process.terminate()
                        try:
                            process.communicate(timeout=5)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.communicate(timeout=5)

                root_status = root.lstat()
                lease_status = (root / ".promotion.lock").lstat()
                self.assertTrue(stat.S_ISDIR(root_status.st_mode))
                self.assertEqual(stat.S_IMODE(root_status.st_mode), 0o700)
                self.assertTrue(stat.S_ISREG(lease_status.st_mode))
                self.assertEqual(stat.S_IMODE(lease_status.st_mode), 0o600)
                self.assertEqual(lease_status.st_nlink, 1)
                self.assertEqual(
                    list(Path(parent).rglob(".promotion-bootstrap-*.lock")), []
                )
                reopened = MailStore(root)
                try:
                    self.assertEqual(
                        reopened._db.execute("PRAGMA quick_check(1)").fetchone()[0],
                        "ok",
                    )
                finally:
                    reopened.close()

    def test_first_constructor_root_creation_handoff_is_serialized(self) -> None:
        with tempfile.TemporaryDirectory() as parent:
            root = Path(parent) / "nested" / "mail"
            root.parent.mkdir(mode=0o700)
            root_created = threading.Event()
            release_creator = threading.Event()
            errors: list[BaseException] = []
            stores: list[MailStore] = []
            original_mkdir = mail_module.os.mkdir

            def pause_after_root_mkdir(
                path: object, mode: int = 0o777, *, dir_fd: int | None = None
            ) -> None:
                original_mkdir(path, mode, dir_fd=dir_fd)
                if path == root.name and not root_created.is_set():
                    root_created.set()
                    if not release_creator.wait(5):
                        raise RuntimeError("root bootstrap release timed out")

            def construct() -> None:
                try:
                    stores.append(MailStore(root))
                except BaseException as error:  # pragma: no cover - asserted below
                    errors.append(error)

            creator = threading.Thread(target=construct)
            observer = threading.Thread(target=construct)
            try:
                with patch.object(
                    mail_module.os, "mkdir", side_effect=pause_after_root_mkdir
                ):
                    creator.start()
                    self.assertTrue(root_created.wait(5))
                    created_status = root.lstat()
                    created_identity = (
                        created_status.st_dev,
                        created_status.st_ino,
                        stat.S_IMODE(created_status.st_mode),
                        created_status.st_mtime_ns,
                        created_status.st_ctime_ns,
                    )
                    observer.start()
                    observer.join(0.35)
                    current_status = root.lstat()
                    self.assertTrue(observer.is_alive())
                    self.assertEqual(
                        (
                            current_status.st_dev,
                            current_status.st_ino,
                            stat.S_IMODE(current_status.st_mode),
                            current_status.st_mtime_ns,
                            current_status.st_ctime_ns,
                        ),
                        created_identity,
                    )
                    self.assertFalse((root / ".promotion.lock").exists())
                    self.assertFalse((root / "mail.sqlite3").exists())
                    release_creator.set()
                    creator.join(10)
                    observer.join(10)
                self.assertFalse(creator.is_alive())
                self.assertFalse(observer.is_alive())
                self.assertEqual(errors, [])
                self.assertEqual(len(stores), 2)
            finally:
                release_creator.set()
                creator.join(10)
                observer.join(10)
                for store in stores:
                    store.close()

    def test_internal_namespace_mutators_require_publication_lease(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = MailStore(temporary)
            root = Path(temporary)
            try:
                mutations = (
                    lambda: store._prepare_sqlite_store_file(
                        "lease-audit.sqlite3", create=True
                    ),
                    lambda: store._open_relative_directory(
                        "lease-audit-directory", create=True
                    ),
                    lambda: store._atomic_write_evidence(
                        root / "lease-audit.bin", b"must not be written"
                    ),
                    lambda: store._write_immutable_staged_file(
                        ".promotion-staging/lease-audit.bin",
                        b"must not be staged",
                        intent_id=None,
                    ),
                    store._migrate,
                )
                for mutation in mutations:
                    with self.subTest(mutation=repr(mutation)):
                        with self.assertRaisesRegex(
                            IntakeError, "requires the publication lease"
                        ):
                            mutation()
                self.assertFalse((root / "lease-audit.sqlite3").exists())
                self.assertFalse((root / "lease-audit-directory").exists())
                self.assertFalse((root / "lease-audit.bin").exists())
            finally:
                store.close()

    def test_startup_orphan_scan_cannot_use_stale_intent_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            publisher, evidence = assigned_evidence_fixture(temporary)
            snapshot_loaded = threading.Event()
            release_startup = threading.Event()
            prepared_ready = threading.Event()
            release_publisher = threading.Event()
            errors: list[BaseException] = []
            results: list[dict[str, object]] = []

            def startup_fault(name: str, intent_id: str | None) -> None:
                del intent_id
                if name == "after_orphan_intent_snapshot":
                    snapshot_loaded.set()
                    if not release_startup.wait(5):
                        raise RuntimeError("startup schedule timed out")

            def publisher_fault(name: str, intent_id: str | None) -> None:
                del intent_id
                if name == "before_prepared_intent_commit":
                    prepared_ready.set()
                    if not release_publisher.wait(5):
                        raise RuntimeError("publisher schedule timed out")

            def start_store() -> None:
                try:
                    startup = MailStore(temporary, promotion_fault=startup_fault)
                    startup.close()
                except BaseException as error:  # pragma: no cover - asserted below
                    errors.append(error)

            def publish() -> None:
                try:
                    publisher._promotion_fault = publisher_fault
                    results.append(self._promote(publisher, evidence))
                except BaseException as error:  # pragma: no cover - asserted below
                    errors.append(error)

            startup_thread = threading.Thread(target=start_store)
            publisher_thread = threading.Thread(target=publish)
            try:
                startup_thread.start()
                self.assertTrue(snapshot_loaded.wait(5))
                publisher_thread.start()
                publisher_reached_prepared_during_scan = prepared_ready.wait(0.35)
                release_startup.set()
                self.assertTrue(prepared_ready.wait(5))
                release_publisher.set()
                startup_thread.join(10)
                publisher_thread.join(10)
                self.assertFalse(startup_thread.is_alive())
                self.assertFalse(publisher_thread.is_alive())
                self.assertFalse(publisher_reached_prepared_during_scan)
                self.assertEqual(errors, [])
                self.assertEqual(len(results), 1)
            finally:
                release_startup.set()
                release_publisher.set()
                startup_thread.join(10)
                publisher_thread.join(10)
                publisher.close()

            recovered = MailStore(temporary)
            try:
                self._assert_exactly_once_committed(recovered, evidence)
                self.assertEqual(
                    recovered._db.execute(
                        "SELECT COUNT(*) FROM promotion_recovery_records"
                    ).fetchone()[0],
                    0,
                )
            finally:
                recovered.close()

    def test_startup_publisher_lease_schedule_repeats_across_processes(self) -> None:
        startup_program = """
import sys
import time
from pathlib import Path

sys.path.insert(0, sys.argv[1])
from mail_intake import MailStore

marker = Path(sys.argv[3])
release = Path(sys.argv[4])

def fault(name, intent_id):
    del intent_id
    if name == "after_orphan_intent_snapshot":
        marker.write_text("snapshot", encoding="utf-8")
        while not release.exists():
            time.sleep(0.01)

store = MailStore(sys.argv[2], promotion_fault=fault)
store.close()
"""
        publisher_program = """
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, sys.argv[1])
from mail_intake import MailStore

marker = Path(sys.argv[4])
release = Path(sys.argv[5])

def fault(name, intent_id):
    del intent_id
    if name == "before_prepared_intent_commit":
        marker.write_text("prepared", encoding="utf-8")
        while not release.exists():
            time.sleep(0.01)

store = MailStore(sys.argv[2], promotion_fault=fault)
store.promote_case(**json.loads(sys.argv[3]))
store.close()
"""

        def wait_for(path: Path, timeout: float) -> bool:
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if path.exists():
                    return True
                time.sleep(0.01)
            return path.exists()

        for repetition in range(4):
            with self.subTest(repetition=repetition), tempfile.TemporaryDirectory() as temporary:
                seed, evidence = assigned_evidence_fixture(temporary)
                seed.close()
                root = Path(temporary)
                snapshot_marker = root / f"startup-snapshot-{repetition}"
                release_startup = root / f"release-startup-{repetition}"
                prepared_marker = root / f"publisher-prepared-{repetition}"
                release_publisher = root / f"release-publisher-{repetition}"
                startup = subprocess.Popen(
                    [
                        sys.executable,
                        "-c",
                        startup_program,
                        str(MAIL_DIR),
                        temporary,
                        str(snapshot_marker),
                        str(release_startup),
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
                publisher: subprocess.Popen[str] | None = None
                try:
                    self.assertTrue(wait_for(snapshot_marker, 5))
                    publisher = subprocess.Popen(
                        [
                            sys.executable,
                            "-c",
                            publisher_program,
                            str(MAIL_DIR),
                            temporary,
                            json.dumps(self._promotion_arguments(evidence)),
                            str(prepared_marker),
                            str(release_publisher),
                        ],
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        text=True,
                    )
                    reached_prepared_during_scan = wait_for(prepared_marker, 0.35)
                    release_startup.touch()
                    release_publisher.touch()
                    startup_stdout, startup_stderr = startup.communicate(timeout=10)
                    self.assertEqual(
                        startup.returncode,
                        0,
                        msg=f"stdout={startup_stdout}\nstderr={startup_stderr}",
                    )
                    if not wait_for(prepared_marker, 15):
                        publisher_stdout, publisher_stderr = publisher.communicate(
                            timeout=10
                        )
                        self.fail(
                            "publisher did not reach prepared after startup released; "
                            f"returncode={publisher.returncode} "
                            f"stdout={publisher_stdout} stderr={publisher_stderr}"
                        )
                    publisher_stdout, publisher_stderr = publisher.communicate(timeout=10)
                    self.assertEqual(
                        publisher.returncode,
                        0,
                        msg=f"stdout={publisher_stdout}\nstderr={publisher_stderr}",
                    )
                    self.assertFalse(reached_prepared_during_scan)
                finally:
                    release_startup.touch()
                    release_publisher.touch()
                    for process in (startup, publisher):
                        if process is None:
                            continue
                        if process.poll() is None:
                            process.terminate()
                        try:
                            process.communicate(timeout=5)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.communicate(timeout=5)

                recovered = MailStore(temporary)
                try:
                    self._assert_exactly_once_committed(recovered, evidence)
                    self.assertEqual(
                        recovered._db.execute(
                            "SELECT COUNT(*) FROM promotion_recovery_records"
                        ).fetchone()[0],
                        0,
                    )
                finally:
                    recovered.close()

    def test_quick_check_detects_corruption_in_otherwise_unread_page(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = MailStore(temporary)
            store._db.execute(
                "CREATE TABLE reviewer_unread_pages "
                "(id INTEGER PRIMARY KEY, payload BLOB NOT NULL)"
            )
            store._db.execute(
                "INSERT INTO reviewer_unread_pages (payload) VALUES (?)",
                (b"reviewer-corruption-fixture" * 64,),
            )
            store._db.commit()
            root_page = store._db.execute(
                "SELECT rootpage FROM sqlite_master "
                "WHERE type = 'table' AND name = 'reviewer_unread_pages'"
            ).fetchone()[0]
            page_size = store._db.execute("PRAGMA page_size").fetchone()[0]
            store._db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
            store.close()

            database_path = Path(temporary) / "mail.sqlite3"
            descriptor = os.open(database_path, os.O_RDWR | os.O_CLOEXEC)
            try:
                os.lseek(descriptor, (root_page - 1) * page_size, os.SEEK_SET)
                os.write(descriptor, b"\x00")
                os.fsync(descriptor)
            finally:
                os.close(descriptor)

            logical_probe = sqlite3.connect(database_path)
            try:
                self.assertIsNotNone(
                    logical_probe.execute("SELECT COUNT(*) FROM messages").fetchone()
                )
            finally:
                logical_probe.close()
            with self.assertRaisesRegex(IntakeError, "quick check|integrity"):
                MailStore(temporary)

    def test_fsync_and_commit_failures_recover_exactly_once(self) -> None:
        pre_intent_boundaries = {"before_stage_file_content_fsync"}
        boundaries = (
            "before_stage_file_content_fsync",
            "before_file_publish_destination_fsync",
            "before_directory_publish_destination_fsync",
            "before_files_published_commit",
            "before_promotion_finalize_commit",
        )
        for boundary in boundaries:
            with self.subTest(boundary=boundary), tempfile.TemporaryDirectory() as temporary:
                fired = False

                def fail_once(name: str, intent_id: str | None) -> None:
                    nonlocal fired
                    del intent_id
                    if name == boundary and not fired:
                        fired = True
                        raise OSError(errno.EIO, f"injected {boundary}")

                store, evidence = assigned_evidence_fixture(temporary)
                store._promotion_fault = fail_once
                try:
                    with self.assertRaises(OSError):
                        self._promote(store, evidence)
                    self.assertTrue(fired)
                finally:
                    store.close()
                recovered = MailStore(temporary)
                try:
                    if boundary in pre_intent_boundaries:
                        self._promote(recovered, evidence)
                    self._assert_exactly_once_committed(recovered, evidence)
                finally:
                    recovered.close()

    def test_exact_preexisting_targets_are_fsynced_before_adoption(self) -> None:
        boundaries = (
            "before_file_publish_destination_fsync",
            "before_directory_publish_destination_fsync",
        )
        for boundary in boundaries:
            with self.subTest(boundary=boundary), tempfile.TemporaryDirectory() as temporary:
                stopped_after_publication = False

                def stop_after_publication(
                    name: str, intent_id: str | None
                ) -> None:
                    nonlocal stopped_after_publication
                    del intent_id
                    if name == "after_files_publication" and not stopped_after_publication:
                        stopped_after_publication = True
                        raise OSError(errno.EIO, "publication acknowledgement lost")

                store, evidence = assigned_evidence_fixture(temporary)
                store._promotion_fault = stop_after_publication
                with self.assertRaises(OSError):
                    self._promote(store, evidence)
                intent_id = store._db.execute(
                    "SELECT id FROM promotion_intents"
                ).fetchone()[0]
                self.assertEqual(
                    store._db.execute(
                        "SELECT state FROM promotion_journal "
                        "ORDER BY sequence DESC LIMIT 1"
                    ).fetchone()[0],
                    "prepared",
                )
                adoption_fsync_seen = False

                def stop_adoption_fsync(
                    name: str, current_intent_id: str | None
                ) -> None:
                    nonlocal adoption_fsync_seen
                    self.assertEqual(current_intent_id, intent_id)
                    if name == boundary and not adoption_fsync_seen:
                        adoption_fsync_seen = True
                        raise OSError(errno.EIO, "adoption fsync failed")

                store._promotion_fault = stop_adoption_fsync
                try:
                    with self.assertRaises(OSError):
                        store._resume_promotion_intent(intent_id)
                    self.assertTrue(adoption_fsync_seen)
                finally:
                    store.close()
                recovered = MailStore(temporary)
                try:
                    self._assert_exactly_once_committed(recovered, evidence)
                finally:
                    recovered.close()

    def test_startup_rejects_unsafe_sqlite_store_files(self) -> None:
        scenarios = (
            "symlink",
            "hardlink",
            "fifo",
            "wal_symlink",
            "lease_symlink",
            "lease_hardlink",
        )
        for scenario in scenarios:
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as temporary:
                store = MailStore(temporary)
                store.close()
                database = Path(temporary) / "mail.sqlite3"
                if scenario == "symlink":
                    external = Path(temporary) / "external.sqlite3"
                    database.rename(external)
                    database.symlink_to(external.name)
                elif scenario == "hardlink":
                    os.link(database, Path(temporary) / "mail.sqlite3.link")
                elif scenario == "fifo":
                    database.unlink()
                    os.mkfifo(database)
                elif scenario == "wal_symlink":
                    wal = Path(temporary) / "mail.sqlite3-wal"
                    wal.unlink(missing_ok=True)
                    wal.symlink_to("mail.sqlite3")
                elif scenario == "lease_symlink":
                    lease = Path(temporary) / ".promotion.lock"
                    lease.unlink()
                    lease.symlink_to("mail.sqlite3")
                else:
                    lease = Path(temporary) / ".promotion.lock"
                    os.link(lease, Path(temporary) / ".promotion.lock.link")
                expected_error = (
                    "publication lease"
                    if scenario.startswith("lease_")
                    else "SQLite store file|mail database"
                )
                with self.assertRaisesRegex(IntakeError, expected_error):
                    MailStore(temporary)

        with tempfile.TemporaryDirectory() as temporary:
            store = MailStore(temporary)
            store.close()
            real_fstat = os.fstat

            def wrong_device(descriptor: int) -> os.stat_result:
                current = real_fstat(descriptor)
                if not stat.S_ISREG(current.st_mode):
                    return current
                values = list(current)
                values[2] = current.st_dev + 1
                return os.stat_result(values)

            with patch.object(mail_module.os, "fstat", side_effect=wrong_device):
                with self.assertRaisesRegex(IntakeError, "wrong filesystem"):
                    MailStore(temporary)

    def test_disappearing_sqlite_sidecar_requires_an_unlinked_safe_descriptor(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            sidecar = root / "mail.sqlite3-wal"
            sidecar.write_bytes(b"transient wal")
            sidecar.chmod(0o600)
            directory_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
            descriptor = os.open(
                sidecar.name,
                os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC,
                dir_fd=directory_fd,
            )
            os.set_inheritable(descriptor, False)
            expected = os.fstat(descriptor)
            sidecar.unlink()
            try:
                identity = mail_module._normalize_legacy_sqlite_mode_at(
                    directory_fd,
                    sidecar.name,
                    descriptor,
                    label="mail database sidecar mail.sqlite3-wal",
                    expected_device=expected.st_dev,
                    allow_disappeared=True,
                )
                self.assertEqual(identity, (expected.st_dev, expected.st_ino))
                with self.assertRaisesRegex(IntakeError, "changed"):
                    mail_module._normalize_legacy_sqlite_mode_at(
                        directory_fd,
                        sidecar.name,
                        descriptor,
                        label="mail database",
                        expected_device=expected.st_dev,
                    )

                sidecar.write_bytes(b"replacement")
                sidecar.chmod(0o600)
                with self.assertRaisesRegex(IntakeError, "changed|unsafe"):
                    mail_module._normalize_legacy_sqlite_mode_at(
                        directory_fd,
                        sidecar.name,
                        descriptor,
                        label="mail database sidecar mail.sqlite3-wal",
                        expected_device=expected.st_dev,
                        allow_disappeared=True,
                    )
            finally:
                os.close(descriptor)
                os.close(directory_fd)

    def test_rename_failure_restarts_from_prepared(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store, evidence = assigned_evidence_fixture(temporary)
            try:
                with patch.object(
                    mail_module,
                    "_rename_no_replace_at",
                    side_effect=OSError(errno.EIO, "injected rename failure"),
                ):
                    with self.assertRaises(OSError):
                        self._promote(store, evidence)
                state = store._db.execute(
                    "SELECT state FROM promotion_journal ORDER BY sequence DESC LIMIT 1"
                ).fetchone()[0]
                self.assertEqual(state, "prepared")
            finally:
                store.close()
            recovered = MailStore(temporary)
            try:
                self._assert_exactly_once_committed(recovered, evidence)
            finally:
                recovered.close()

    def test_mismatched_preexisting_target_is_quarantined_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store, evidence = assigned_evidence_fixture(temporary)
            client = evidence["client"]
            project = evidence["project"]
            message = evidence["message"]
            assert isinstance(client, dict)
            assert isinstance(project, dict)
            assert isinstance(message, dict)
            client_segment = f"{client['slug']}--{client['id']}"
            project_segment = f"{project['slug']}--{project['id']}"
            target = (
                Path(temporary)
                / "workspace"
                / "clients"
                / client_segment
                / "projects"
                / project_segment
                / "00-mail"
                / str(message["id"])
            )
            target.mkdir(parents=True, mode=0o700)
            poison = target / "message.json"
            poison.write_bytes(b"not the confirmed manifest")
            poison.chmod(0o400)
            try:
                with self.assertRaises(IntakeError):
                    self._promote(store, evidence)
                state = store._db.execute(
                    "SELECT state FROM promotion_journal ORDER BY sequence DESC LIMIT 1"
                ).fetchone()[0]
                self.assertEqual(state, "quarantined")
                self.assertEqual(
                    store._db.execute("SELECT COUNT(*) FROM promotions").fetchone()[0],
                    0,
                )
            finally:
                store.close()
            with self.assertRaisesRegex(IntakeError, "quarantined"):
                MailStore(temporary)

    def test_staging_and_published_mutation_quarantine_incomplete_intent(self) -> None:
        scenarios = (
            ("after_prepared_intent_commit", "stagingPath"),
            ("after_files_published_commit", "finalPath"),
        )
        for boundary, path_key in scenarios:
            with self.subTest(boundary=boundary), tempfile.TemporaryDirectory() as temporary:
                def interrupt(name: str, intent_id: str | None) -> None:
                    del intent_id
                    if name == boundary:
                        raise RuntimeError(f"interrupt {boundary}")

                store, evidence = assigned_evidence_fixture(temporary)
                store._promotion_fault = interrupt
                try:
                    with self.assertRaises(RuntimeError):
                        self._promote(store, evidence)
                    intent = json.loads(
                        store._db.execute(
                            "SELECT intent_bytes FROM promotion_intents"
                        ).fetchone()[0]
                    )
                    file_entry = next(
                        item
                        for item in intent["publication"]["files"]
                        if item["role"] == "raw_message"
                    )
                    path = Path(temporary) / file_entry[path_key]
                    path.chmod(0o600)
                    path.write_bytes(b"mutated after durable boundary")
                    path.chmod(0o400)
                finally:
                    store.close()
                with self.assertRaises(IntakeError):
                    MailStore(temporary)
                database = sqlite3.connect(Path(temporary) / "mail.sqlite3")
                try:
                    state = database.execute(
                        "SELECT state FROM promotion_journal "
                        "ORDER BY sequence DESC LIMIT 1"
                    ).fetchone()[0]
                    self.assertEqual(state, "quarantined")
                    self.assertEqual(
                        database.execute("SELECT COUNT(*) FROM promotions").fetchone()[0],
                        0,
                    )
                finally:
                    database.close()

    def test_staging_rejects_symlink_special_and_hardlinked_files(self) -> None:
        scenarios = ("symlink", "fifo", "hardlink")
        for scenario in scenarios:
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as temporary:
                def interrupt(name: str, intent_id: str | None) -> None:
                    del intent_id
                    if name == "after_prepared_intent_commit":
                        raise RuntimeError("prepared for unsafe staging mutation")

                store, evidence = assigned_evidence_fixture(temporary)
                store._promotion_fault = interrupt
                try:
                    with self.assertRaises(RuntimeError):
                        self._promote(store, evidence)
                    intent = json.loads(
                        store._db.execute(
                            "SELECT intent_bytes FROM promotion_intents"
                        ).fetchone()[0]
                    )
                    raw_entry = next(
                        item
                        for item in intent["publication"]["files"]
                        if item["role"] == "raw_message"
                    )
                    stage_path = Path(temporary) / raw_entry["stagingPath"]
                    stage_path.unlink()
                    if scenario == "symlink":
                        stage_path.symlink_to(Path(temporary) / "raw" / "missing.eml")
                    elif scenario == "fifo":
                        os.mkfifo(stage_path, 0o400)
                    else:
                        source = Path(temporary) / intent["case"]["messageId"]
                        source.write_bytes(b"hardlinked staging poison")
                        source.chmod(0o400)
                        os.link(source, stage_path)
                finally:
                    store.close()
                with self.assertRaises(IntakeError):
                    MailStore(temporary)
                database = sqlite3.connect(Path(temporary) / "mail.sqlite3")
                try:
                    self.assertEqual(
                        database.execute(
                            "SELECT state FROM promotion_journal "
                            "ORDER BY sequence DESC LIMIT 1"
                        ).fetchone()[0],
                        "quarantined",
                    )
                finally:
                    database.close()

    def test_source_hardlink_path_escape_and_wrong_filesystem_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store, evidence = assigned_evidence_fixture(temporary)
            message = evidence["message"]
            assert isinstance(message, dict)
            raw_path = Path(temporary) / "raw" / f"{message['id']}.eml"
            hardlink = Path(temporary) / "raw-hardlink.eml"
            os.link(raw_path, hardlink)
            try:
                with self.assertRaisesRegex(IntakeError, "integrity|unsafe"):
                    self._promote(store, evidence)
                self.assertEqual(
                    store._db.execute(
                        "SELECT COUNT(*) FROM promotion_intents"
                    ).fetchone()[0],
                    0,
                )
                for escaped in ("../escape", "/absolute/escape", "a/../../escape"):
                    with self.subTest(escaped=escaped):
                        with self.assertRaises(IntakeError):
                            store._promotion_relative_path(escaped, "test path")
                hardlink.unlink()
                original_device = store._root_device
                store._root_device = original_device + 1
                try:
                    with self.assertRaisesRegex(IntakeError, "wrong filesystem"):
                        self._promote(store, evidence)
                finally:
                    store._root_device = original_device
            finally:
                store.close()

    def test_unjournaled_staging_and_final_orphans_are_recorded_and_quarantined(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            def secure_directory(*parts: str) -> Path:
                current = Path(temporary)
                for part in parts:
                    current /= part
                    current.mkdir(mode=0o700, exist_ok=True)
                    current.chmod(0o700)
                return current

            store = MailStore(temporary)
            store.close()
            staging = secure_directory(
                ".promotion-staging",
                f"sha256-{'b' * 64}",
            )
            staged_leaf = staging / "partial"
            staged_leaf.write_bytes(b"partial uncommitted bytes")
            final = secure_directory(
                "workspace",
                "clients",
                "orphan-client",
                "projects",
                "orphan-project",
                "00-mail",
                "orphan-message",
            )
            final_leaf = final / "message.json"
            final_leaf.write_bytes(b"uncommitted final bytes")

            recovered = MailStore(temporary)
            try:
                records = recovered._db.execute(
                    "SELECT kind, original_path, quarantine_path "
                    "FROM promotion_recovery_records ORDER BY kind"
                ).fetchall()
                self.assertEqual(
                    {row["kind"] for row in records},
                    {"staging_orphan", "final_orphan"},
                )
                self.assertFalse(staging.exists())
                self.assertFalse(final.exists())
                self.assertTrue(
                    all(
                        (Path(temporary) / row["quarantine_path"]).is_dir()
                        for row in records
                    )
                )
                self.assertEqual(recovered.status()["queuedIndexCount"], 0)
            finally:
                recovered.close()

    def test_aborted_intent_leftovers_are_recorded_and_quarantined(self) -> None:
        scenarios = (
            ("after_prepared_intent_commit", "staging_orphan"),
            ("after_files_publication", "final_orphan"),
        )
        for boundary, recovery_kind in scenarios:
            with self.subTest(boundary=boundary), tempfile.TemporaryDirectory() as temporary:
                def interrupt(name: str, intent_id: str | None) -> None:
                    del intent_id
                    if name == boundary:
                        raise RuntimeError(f"interrupt {boundary}")

                store, evidence = assigned_evidence_fixture(temporary)
                store._promotion_fault = interrupt
                try:
                    with self.assertRaises(RuntimeError):
                        self._promote(store, evidence)
                    store._promotion_fault = None
                    intent_row = store._db.execute(
                        "SELECT * FROM promotion_intents"
                    ).fetchone()
                    self.assertIsNotNone(intent_row)
                    intent = store._validated_promotion_intent(intent_row)
                    store._db.execute("BEGIN IMMEDIATE")
                    store._append_promotion_journal(
                        intent,
                        "aborted",
                        details={"reason": "operator cancelled before commit"},
                    )
                    store._db.commit()
                    publication = intent["publication"]
                    assert isinstance(publication, dict)
                    retained_path = (
                        publication["stagingRoot"]
                        if recovery_kind == "staging_orphan"
                        else publication["finalCanonicalPath"]
                    )
                    self.assertTrue((Path(temporary) / str(retained_path)).exists())
                finally:
                    store.close()

                recovered = MailStore(temporary)
                try:
                    message = evidence["message"]
                    assert isinstance(message, dict)
                    self.assertEqual(
                        recovered.routing_context(str(message["id"]))["case"]["status"],
                        "assigned",
                    )
                    self.assertEqual(
                        recovered._db.execute("SELECT COUNT(*) FROM promotions").fetchone()[0],
                        0,
                    )
                    self.assertEqual(
                        recovered._db.execute(
                            "SELECT COUNT(*) FROM evidence_index_queue"
                        ).fetchone()[0],
                        0,
                    )
                    record = recovered._db.execute(
                        "SELECT kind, original_path, quarantine_path "
                        "FROM promotion_recovery_records"
                    ).fetchone()
                    self.assertIsNotNone(record)
                    self.assertEqual(record["kind"], recovery_kind)
                    self.assertEqual(record["original_path"], retained_path)
                    self.assertFalse((Path(temporary) / str(retained_path)).exists())
                    self.assertTrue(
                        (Path(temporary) / record["quarantine_path"]).is_dir()
                    )
                finally:
                    recovered.close()

    def test_concurrent_promotions_for_different_projects_keep_exact_routes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            first, first_evidence = assigned_evidence_fixture(temporary)
            second_message = first.ingest(
                sample_mail(subject="RFQ Z-900 separate project"),
                source="gmail",
                mailbox_id="second-account",
                provider_message_key="second-message",
            )
            second_client = first.create_client(
                "Second Evidence Client",
                identities=[{"kind": "domain", "value": "second.example.jp"}],
                actor=ACTOR,
            )
            second_project = first.create_project(
                second_client["id"],
                "Z-900 Project",
                code="Z-900",
                actor=ACTOR,
            )
            second_route = first.routing_context(str(second_message["id"]))
            second_assigned = first.assign_case(
                str(second_message["id"]),
                client_id=second_client["id"],
                project_id=second_project["id"],
                expected_version=second_route["case"]["version"],
                route_hash=second_route["routeHash"],
                candidate_snapshot_sha256=second_route[
                    "candidateSnapshotSha256"
                ],
                actor=ACTOR,
            )
            first_route = first.routing_context(str(first_evidence["message"]["id"]))
            first_evidence["route"] = first_route
            first_evidence["assigned"] = first.assign_case(
                str(first_evidence["message"]["id"]),
                client_id=first_evidence["client"]["id"],
                project_id=first_evidence["project"]["id"],
                expected_version=first_route["case"]["version"],
                route_hash=first_route["routeHash"],
                candidate_snapshot_sha256=first_route[
                    "candidateSnapshotSha256"
                ],
                actor=ACTOR,
            )
            second_evidence = {
                "message": second_message,
                "assigned": second_assigned,
            }
            concurrent = MailStore(temporary)
            barrier = threading.Barrier(2)
            results: list[dict[str, object]] = []
            errors: list[BaseException] = []

            def promote(store: MailStore, evidence: dict[str, object]) -> None:
                try:
                    barrier.wait(2)
                    results.append(self._promote(store, evidence))
                except BaseException as error:  # pragma: no cover - asserted below
                    errors.append(error)

            threads = (
                threading.Thread(target=promote, args=(first, first_evidence)),
                threading.Thread(target=promote, args=(concurrent, second_evidence)),
            )
            try:
                for thread in threads:
                    thread.start()
                for thread in threads:
                    thread.join(10)
                self.assertTrue(all(not thread.is_alive() for thread in threads))
                self.assertEqual(errors, [])
                self.assertEqual(len(results), 2)
                self.assertEqual(
                    len({result["promotion"]["canonicalPath"] for result in results}),
                    2,
                )
                self.assertEqual(
                    first._db.execute(
                        "SELECT COUNT(*) FROM promotion_intents"
                    ).fetchone()[0],
                    2,
                )
                self.assertEqual(
                    first._db.execute("SELECT COUNT(*) FROM promotions").fetchone()[0],
                    2,
                )
                intents = [
                    json.loads(row[0])
                    for row in first._db.execute(
                        "SELECT intent_bytes FROM promotion_intents"
                    ).fetchall()
                ]
                expected_confirmations = {
                    first_evidence["assigned"]["routingConfirmationId"],
                    second_assigned["routingConfirmationId"],
                }
                self.assertEqual(
                    {intent["confirmation"]["id"] for intent in intents},
                    expected_confirmations,
                )
            finally:
                first.close()
                concurrent.close()

    def test_corrupted_and_impossible_journal_states_fail_startup(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store, _evidence = promoted_evidence_fixture(temporary)
            store.close()
            database = sqlite3.connect(Path(temporary) / "mail.sqlite3")
            database.execute("DROP TRIGGER promotion_journal_no_update")
            database.execute(
                "UPDATE promotion_journal SET event_bytes = ? WHERE sequence = 2",
                (b"{}",),
            )
            database.commit()
            database.close()
            with self.assertRaisesRegex(
                IntakeError, "journal|integrated mail database schema is unrecognized"
            ):
                MailStore(temporary)

        with tempfile.TemporaryDirectory() as temporary:
            store, _evidence = promoted_evidence_fixture(temporary)
            previous = json.loads(
                store._db.execute(
                    "SELECT event_bytes FROM promotion_journal "
                    "ORDER BY sequence DESC LIMIT 1"
                ).fetchone()[0]
            )
            previous_sha256 = hashlib.sha256(
                mail_module._canonical_json(previous)
            ).hexdigest()
            seed = {
                "schemaVersion": 1,
                "intentId": previous["intentId"],
                "sequence": previous["sequence"] + 1,
                "fromState": "committed",
                "state": "prepared",
                "occurredAt": "2026-07-14T00:00:00Z",
                "previousEventSha256": previous_sha256,
                "details": {},
            }
            event_id = mail_module._content_id("promotion_journal_", seed)
            envelope = {**seed, "eventId": event_id}
            event_bytes = mail_module._canonical_json(envelope)
            store._db.execute(
                """
                INSERT INTO promotion_journal (
                    id, intent_id, sequence, from_state, state, occurred_at,
                    event_version, previous_event_sha256, event_sha256, event_bytes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_id,
                    previous["intentId"],
                    seed["sequence"],
                    seed["fromState"],
                    seed["state"],
                    seed["occurredAt"],
                    1,
                    previous_sha256,
                    hashlib.sha256(event_bytes).hexdigest(),
                    event_bytes,
                ),
            )
            store._db.commit()
            store.close()
            with self.assertRaisesRegex(IntakeError, "impossible transition"):
                MailStore(temporary)

    def test_future_intent_and_journal_versions_fail_startup(self) -> None:
        mutations = (
            ("promotion_intents", "promotion_intents_no_update", "intent_version"),
            ("promotion_journal", "promotion_journal_no_update", "event_version"),
        )
        for table, trigger, column in mutations:
            with self.subTest(table=table), tempfile.TemporaryDirectory() as temporary:
                store, _evidence = promoted_evidence_fixture(temporary)
                store._db.execute(f"DROP TRIGGER {trigger}")
                store._db.execute(f"UPDATE {table} SET {column} = 999")
                store._db.commit()
                store.close()
                with self.assertRaisesRegex(
                    IntakeError,
                    "future|integrated mail database schema is unrecognized",
                ):
                    MailStore(temporary)

if __name__ == "__main__":
    unittest.main()
