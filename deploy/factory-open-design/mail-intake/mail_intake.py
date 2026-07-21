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
import time
import unicodedata
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email import policy
from email.message import Message
from email.parser import BytesParser
from email.utils import getaddresses, parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable, Iterable, Protocol, cast
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

MAX_RAW_BYTES = 20 * 1024 * 1024
MAX_BODY_CHARS = 200_000
MAX_ATTACHMENTS = 32
MAX_FETCH_PER_SYNC = 40
MAIL_SCHEMA_VERSION = 3
SUPPORTED_MAIL_SCHEMA_VERSIONS = frozenset(range(MAIL_SCHEMA_VERSION + 1))
INTEGRATED_MAIL_SCHEMA_VERSION = 4
INTEGRATED_MAIL_SCHEMA_SHA256 = (
    "db4dbf209e072f022e672e5960328b0933c1962c8ca01110313a0a1db62e8fd9"
)
INTEGRATED_MAIL_SCHEMA_SHA256S = frozenset(
    {
        INTEGRATED_MAIL_SCHEMA_SHA256,
        "8072c48c8c63a48aba307c6a0a55a89a5336d7ee857955dfb493bd8131efa41b",
        "7ac369bdda639946c42ed5279a716f8e9294f40bc580d1f1223db6458e66735f",
        "da0ea94ac5c1bdcf5991c02bce59da751c53184b73485464184aaf8beb87c894",
        "3eec87158a3e543b957fc529509dbb82b1d758c636edc949e91e7981e2bfbcb1",
    }
)
EMPTY_LEGACY_PROMOTION_SCHEMA_SHA256 = (
    "619b6aa281721afe0e87896e73462835d9a69ecfda3184800f7bdd60476627d8"
)
CURRENT_MAIN_PROMOTION_SCHEMA_SHA256 = (
    "f6620f35262429edb81ef88fff5e2cadd6f5c9221c9411b32c212b7395a7898e"
)
GMAIL_CURSOR_VERSION = 3
GMAIL_MAX_PENDING_MESSAGES = 10_000
GMAIL_MAX_TOKEN_FINGERPRINTS = 64
GMAIL_MAX_RECOVERY_RESTARTS = 3
GMAIL_MAX_PAGES_PER_GENERATION = 10_000
GMAIL_MAIL_POLICY = "all-mail-bootstrap+all-message-history-v2"
IMAP_INITIAL_CURSOR_GENERATION = 1
IMAP_MAX_UID = (1 << 32) - 1
IMAP_MAX_UID_ATTEMPTS = 3
IMAP_MAX_UNRESOLVED_PER_SYNC = 20
IMAP_MAX_RECOVERY_UIDS = 100
IMAP_OPERATOR_REQUEUE_REASON = "operator recovery requested"
INITIAL_EVIDENCE_ORPHAN_MAX_COUNT = 1024
INITIAL_EVIDENCE_ORPHAN_MAX_BYTES = 1024 * 1024 * 1024
INITIAL_EVIDENCE_ORPHAN_WARNING_COUNT = 768
INITIAL_EVIDENCE_ORPHAN_WARNING_BYTES = 768 * 1024 * 1024
INITIAL_EVIDENCE_ORPHAN_SCAN_MAX_ENTRIES = 100_000
INITIAL_EVIDENCE_MIN_FREE_BYTES = 512 * 1024 * 1024
_MAIL_TABLE_DDL = {
    "mailbox_state": """
        CREATE TABLE mailbox_state (
            mailbox_id TEXT PRIMARY KEY,
            uid_validity INTEGER,
            last_uid INTEGER NOT NULL DEFAULT 0,
            cursor_generation INTEGER NOT NULL DEFAULT 0,
            bootstrap_complete INTEGER NOT NULL DEFAULT 0
                CHECK(bootstrap_complete IN (0, 1)),
            reconcile_required INTEGER NOT NULL DEFAULT 0
                CHECK(reconcile_required IN (0, 1)),
            last_sync_at TEXT,
            last_error TEXT
        )
    """,
    "messages": """
        CREATE TABLE messages (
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
            status TEXT NOT NULL DEFAULT 'new'
                CHECK(status IN ('new', 'promoted')),
            project_id TEXT,
            created_at TEXT NOT NULL,
            promoted_at TEXT
        )
    """,
    "attachments": """
        CREATE TABLE attachments (
            id TEXT PRIMARY KEY,
            message_id TEXT NOT NULL
                REFERENCES messages(id) ON DELETE CASCADE,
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
    """,
    "rejections": """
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
    """,
    "imap_unresolved_uids": """
        CREATE TABLE imap_unresolved_uids (
            mailbox_id TEXT NOT NULL,
            uid_validity INTEGER NOT NULL,
            uid INTEGER NOT NULL CHECK(uid BETWEEN 1 AND 4294967295),
            status TEXT NOT NULL
                CHECK(status IN ('pending', 'quarantined', 'resolved', 'vanished')),
            failure_kind TEXT NOT NULL
                CHECK(failure_kind IN ('transient', 'permanent')),
            attempts INTEGER NOT NULL CHECK(attempts >= 1),
            size INTEGER,
            first_seen_at TEXT NOT NULL,
            last_attempt_at TEXT NOT NULL,
            resolved_at TEXT,
            last_error TEXT NOT NULL,
            PRIMARY KEY(mailbox_id, uid_validity, uid)
        )
    """,
    "provider_cursors": """
        CREATE TABLE provider_cursors (
            provider TEXT NOT NULL,
            account_id TEXT NOT NULL,
            cursor TEXT,
            health_status TEXT NOT NULL DEFAULT 'healthy'
                CHECK(health_status IN ('healthy', 'recovering', 'unhealthy', 'error')),
            error_count INTEGER NOT NULL DEFAULT 0 CHECK(error_count >= 0),
            last_sync_at TEXT,
            last_error TEXT,
            PRIMARY KEY(provider, account_id)
        )
    """,
    "clients": """
        CREATE TABLE clients (
            id TEXT PRIMARY KEY,
            slug TEXT NOT NULL UNIQUE,
            display_name TEXT NOT NULL,
            legal_name TEXT,
            status TEXT NOT NULL DEFAULT 'active'
                CHECK(status IN ('active', 'inactive')),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """,
    "client_identities": """
        CREATE TABLE client_identities (
            id TEXT PRIMARY KEY,
            client_id TEXT NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
            kind TEXT NOT NULL CHECK(kind IN ('email', 'domain')),
            value TEXT NOT NULL,
            verified INTEGER NOT NULL DEFAULT 1 CHECK(verified IN (0, 1)),
            source TEXT NOT NULL DEFAULT 'operator',
            created_at TEXT NOT NULL,
            UNIQUE(kind, value)
        )
    """,
    "projects": """
        CREATE TABLE projects (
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
        )
    """,
    "project_aliases": """
        CREATE TABLE project_aliases (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            kind TEXT NOT NULL CHECK(kind IN ('code', 'name', 'po', 'rfq', 'alias')),
            value TEXT NOT NULL,
            normalized_value TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(project_id, kind, normalized_value)
        )
    """,
    "intake_cases": """
        CREATE TABLE intake_cases (
            id TEXT PRIMARY KEY,
            message_id TEXT NOT NULL UNIQUE
                REFERENCES messages(id) ON DELETE RESTRICT,
            status TEXT NOT NULL DEFAULT 'needs_routing_review'
                CHECK(status IN ('needs_routing_review', 'assigned', 'promoted')),
            client_id TEXT REFERENCES clients(id) ON DELETE RESTRICT,
            project_id TEXT REFERENCES projects(id) ON DELETE RESTRICT,
            route_hash TEXT,
            version INTEGER NOT NULL DEFAULT 1,
            assigned_by TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            promoted_at TEXT,
            catalog_hash TEXT
        )
    """,
    "routing_candidates": """
        CREATE TABLE routing_candidates (
            case_id TEXT NOT NULL REFERENCES intake_cases(id) ON DELETE CASCADE,
            candidate_key TEXT NOT NULL,
            client_id TEXT REFERENCES clients(id) ON DELETE CASCADE,
            project_id TEXT REFERENCES projects(id) ON DELETE CASCADE,
            score INTEGER NOT NULL,
            evidence_json TEXT NOT NULL,
            route_hash TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY(case_id, candidate_key)
        )
    """,
    "promotions": """
        CREATE TABLE promotions (
            id TEXT PRIMARY KEY,
            case_id TEXT NOT NULL UNIQUE
                REFERENCES intake_cases(id) ON DELETE RESTRICT,
            message_id TEXT NOT NULL UNIQUE
                REFERENCES messages(id) ON DELETE RESTRICT,
            client_id TEXT NOT NULL REFERENCES clients(id) ON DELETE RESTRICT,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
            canonical_path TEXT NOT NULL UNIQUE,
            manifest_sha256 TEXT NOT NULL,
            route_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """,
    "evidence_index_queue": """
        CREATE TABLE evidence_index_queue (
            id TEXT PRIMARY KEY,
            case_id TEXT NOT NULL UNIQUE
                REFERENCES intake_cases(id) ON DELETE RESTRICT,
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
        )
    """,
    "audit_events": """
        CREATE TABLE audit_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_type TEXT NOT NULL,
            entity_type TEXT NOT NULL,
            entity_id TEXT NOT NULL,
            actor TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """,
}

_MAIL_INDEX_DDL = {
    "messages_received_idx": """
        CREATE INDEX messages_received_idx
            ON messages(received_at DESC, id DESC)
    """,
    "imap_unresolved_status_idx": """
        CREATE INDEX imap_unresolved_status_idx
            ON imap_unresolved_uids(mailbox_id, uid_validity, status, uid)
    """,
    "project_alias_value_idx": """
        CREATE INDEX project_alias_value_idx
            ON project_aliases(normalized_value, project_id)
    """,
    "audit_entity_idx": """
        CREATE INDEX audit_entity_idx
            ON audit_events(entity_type, entity_id, id)
    """,
}
_MAIL_INDEX_TABLES = {
    "messages_received_idx": "messages",
    "imap_unresolved_status_idx": "imap_unresolved_uids",
    "project_alias_value_idx": "project_aliases",
    "audit_entity_idx": "audit_events",
}

_MAIL_LEGACY_TABLE_DDL = {
    "mailbox_state_v0": """
        CREATE TABLE mailbox_state (
            mailbox_id TEXT PRIMARY KEY,
            uid_validity INTEGER,
            last_uid INTEGER NOT NULL DEFAULT 0,
            last_sync_at TEXT,
            last_error TEXT
        )
    """,
    "mailbox_state_v2": """
        CREATE TABLE mailbox_state (
            mailbox_id TEXT PRIMARY KEY,
            uid_validity INTEGER,
            last_uid INTEGER NOT NULL DEFAULT 0,
            cursor_generation INTEGER NOT NULL DEFAULT 0,
            bootstrap_complete INTEGER NOT NULL DEFAULT 0
                CHECK(bootstrap_complete IN (0, 1)),
            last_sync_at TEXT,
            last_error TEXT
        )
    """,
    "messages_v0": _MAIL_TABLE_DDL["messages"].replace(
        "            provider_message_key TEXT,\n", ""
    ),
    "provider_cursors_v1": """
        CREATE TABLE provider_cursors (
            provider TEXT NOT NULL,
            account_id TEXT NOT NULL,
            cursor TEXT,
            last_sync_at TEXT,
            last_error TEXT,
            PRIMARY KEY(provider, account_id)
        )
    """,
    "intake_cases_v1": _MAIL_TABLE_DDL["intake_cases"].replace(
        ",\n            catalog_hash TEXT", ""
    ),
}


def _released_schema(
    *,
    tables: Iterable[str],
    overrides: dict[str, str] | None = None,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    table_names = tuple(tables)
    replacements = overrides or {}
    table_sql = tuple(replacements.get(name, _MAIL_TABLE_DDL[name]) for name in table_names)
    index_sql = tuple(
        sql
        for name, sql in _MAIL_INDEX_DDL.items()
        if _MAIL_INDEX_TABLES[name] in table_names
    )
    return table_sql, index_sql


_MAIL_SCHEMA_V0_BASE = _released_schema(
    tables=("mailbox_state", "messages", "attachments", "rejections"),
    overrides={
        "mailbox_state": _MAIL_LEGACY_TABLE_DDL["mailbox_state_v0"],
        "messages": _MAIL_LEGACY_TABLE_DDL["messages_v0"],
    },
)
_MAIL_SCHEMA_V1 = _released_schema(
    tables=tuple(name for name in _MAIL_TABLE_DDL if name != "imap_unresolved_uids"),
    overrides={
        "mailbox_state": _MAIL_LEGACY_TABLE_DDL["mailbox_state_v0"],
        "provider_cursors": _MAIL_LEGACY_TABLE_DDL["provider_cursors_v1"],
        "intake_cases": _MAIL_LEGACY_TABLE_DDL["intake_cases_v1"],
    },
)
_MAIL_SCHEMA_V2 = _released_schema(
    tables=_MAIL_TABLE_DDL,
    overrides={
        "mailbox_state": _MAIL_LEGACY_TABLE_DDL["mailbox_state_v2"],
        "provider_cursors": _MAIL_LEGACY_TABLE_DDL["provider_cursors_v1"],
    },
)
_MAIL_SCHEMA_V3 = _released_schema(tables=_MAIL_TABLE_DDL)
_MAIL_RELEASED_SCHEMAS = {
    0: (_MAIL_SCHEMA_V0_BASE, _MAIL_SCHEMA_V1),
    1: (_MAIL_SCHEMA_V1,),
    2: (_MAIL_SCHEMA_V2,),
    3: (_MAIL_SCHEMA_V3,),
}


def _sqlite_sql_tokens(sql: str | None) -> tuple[str, ...]:
    """Tokenize stored SQLite DDL while discarding only whitespace and comments."""
    if not sql:
        return ()
    tokens: list[str] = []
    index = 0
    while index < len(sql):
        char = sql[index]
        if char.isspace():
            index += 1
            continue
        if sql.startswith("--", index):
            newline = sql.find("\n", index + 2)
            index = len(sql) if newline < 0 else newline + 1
            continue
        if sql.startswith("/*", index):
            end = sql.find("*/", index + 2)
            if end < 0:
                tokens.append("<unterminated-comment>")
                break
            index = end + 2
            continue
        if char in {"'", '"', "`"}:
            quote_char = char
            end = index + 1
            while end < len(sql):
                if sql[end] == quote_char:
                    if end + 1 < len(sql) and sql[end + 1] == quote_char:
                        end += 2
                        continue
                    end += 1
                    break
                end += 1
            tokens.append(sql[index:end] if quote_char == "'" else sql[index:end].lower())
            index = end
            continue
        if char == "[":
            end = sql.find("]", index + 1)
            end = len(sql) if end < 0 else end + 1
            tokens.append(sql[index:end].lower())
            index = end
            continue
        if char.isalnum() or char in {"_", "$"}:
            end = index + 1
            while end < len(sql) and (sql[end].isalnum() or sql[end] in {"_", "$"}):
                end += 1
            tokens.append(sql[index:end].lower())
            index = end
            continue
        matched = next(
            (
                operator
                for operator in ("->>", "<=", ">=", "<>", "!=", "==", "||", "->")
                if sql.startswith(operator, index)
            ),
            None,
        )
        if matched is not None:
            tokens.append(matched)
            index += len(matched)
            continue
        tokens.append(char)
        index += 1
    return tuple(tokens)


def _quoted_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def _sqlite_schema_signature(connection: sqlite3.Connection) -> tuple[object, ...]:
    objects = connection.execute(
        "SELECT type, name, tbl_name, sql FROM sqlite_master "
        "WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name"
    ).fetchall()
    table_names = sorted(str(row[1]) for row in objects if str(row[0]) == "table")
    tables: list[tuple[object, ...]] = []
    for table in table_names:
        quoted_table = _quoted_identifier(table)
        table_row = next(row for row in objects if row[0] == "table" and row[1] == table)
        columns = tuple(
            (
                int(row[0]),
                str(row[1]),
                str(row[2]).upper(),
                int(row[3]),
                None if row[4] is None else str(row[4]),
                int(row[5]),
                int(row[6]),
            )
            for row in connection.execute(f"PRAGMA table_xinfo({quoted_table})").fetchall()
        )
        foreign_keys = tuple(
            sorted(
                (
                    int(row[0]),
                    int(row[1]),
                    str(row[2]),
                    str(row[3]),
                    str(row[4]),
                    str(row[5]).upper(),
                    str(row[6]).upper(),
                    str(row[7]).upper(),
                )
                for row in connection.execute(
                    f"PRAGMA foreign_key_list({quoted_table})"
                ).fetchall()
            )
        )
        indexes: list[tuple[object, ...]] = []
        for row in connection.execute(f"PRAGMA index_list({quoted_table})").fetchall():
            index_name = str(row[1])
            origin = str(row[3])
            quoted_index = _quoted_identifier(index_name)
            index_sql_row = connection.execute(
                "SELECT sql FROM sqlite_master WHERE type = 'index' AND name = ?",
                (index_name,),
            ).fetchone()
            index_columns = tuple(
                (
                    int(item[0]),
                    int(item[1]),
                    None if item[2] is None else str(item[2]),
                    int(item[3]),
                    None if item[4] is None else str(item[4]).upper(),
                    int(item[5]),
                )
                for item in connection.execute(
                    f"PRAGMA index_xinfo({quoted_index})"
                ).fetchall()
            )
            indexes.append(
                (
                    index_name if origin == "c" else None,
                    int(row[2]),
                    origin,
                    int(row[4]),
                    index_columns,
                    _sqlite_sql_tokens(index_sql_row[0] if index_sql_row else None),
                )
            )
        tables.append(
            (
                table,
                _sqlite_sql_tokens(table_row[3]),
                columns,
                foreign_keys,
                tuple(sorted(indexes, key=repr)),
            )
        )
    other_objects = tuple(
        (
            str(row[0]),
            str(row[1]),
            str(row[2]),
            _sqlite_sql_tokens(row[3]),
        )
        for row in objects
        if str(row[0]) not in {"table", "index"}
    )
    return tuple(tables), other_objects


def _sqlite_schema_sha256(connection: sqlite3.Connection) -> str:
    signature = _sqlite_schema_signature(connection)
    return hashlib.sha256(repr(signature).encode("utf-8")).hexdigest()


def _execute_schema(
    connection: sqlite3.Connection,
    schema: tuple[tuple[str, ...], tuple[str, ...]],
    *,
    if_not_exists: bool = False,
    boundary: Callable[[str], None] | None = None,
) -> None:
    for ordinal, statement in enumerate((*schema[0], *schema[1])):
        sql = statement.strip()
        if if_not_exists:
            sql = sql.replace("CREATE TABLE ", "CREATE TABLE IF NOT EXISTS ", 1)
            sql = sql.replace("CREATE INDEX ", "CREATE INDEX IF NOT EXISTS ", 1)
        connection.execute(sql)
        if boundary is not None:
            boundary(f"schema-statement-{ordinal:02d}")


def _execute_transactional_script(connection: object, script: str) -> None:
    database = cast(sqlite3.Connection, connection)
    pending = ""
    for line in script.splitlines(keepends=True):
        pending += line
        if not sqlite3.complete_statement(pending):
            continue
        statement = pending.strip()
        pending = ""
        if statement:
            database.execute(statement)
    if pending.strip():
        raise IntakeError("promotion schema script is incomplete")


def _upgrade_schema_material(
    connection: sqlite3.Connection,
    current_version: int,
    *,
    boundary: Callable[[str], None] | None = None,
) -> None:
    def execute(sql: str, phase: str) -> None:
        connection.execute(sql)
        if boundary is not None:
            boundary(phase)

    _execute_schema(
        connection,
        _MAIL_SCHEMA_V3,
        if_not_exists=True,
        boundary=boundary,
    )
    message_columns = {
        str(row[1]) for row in connection.execute("PRAGMA table_info(messages)").fetchall()
    }
    if "provider_message_key" not in message_columns:
        execute(
            "ALTER TABLE messages ADD COLUMN provider_message_key TEXT",
            "alter-messages-provider-key",
        )
    mailbox_columns = {
        str(row[1])
        for row in connection.execute("PRAGMA table_info(mailbox_state)").fetchall()
    }
    if "cursor_generation" not in mailbox_columns:
        execute(
            "ALTER TABLE mailbox_state "
            "ADD COLUMN cursor_generation INTEGER NOT NULL DEFAULT 0",
            "alter-mailbox-cursor-generation",
        )
    if "bootstrap_complete" not in mailbox_columns:
        execute(
            "ALTER TABLE mailbox_state "
            "ADD COLUMN bootstrap_complete INTEGER NOT NULL DEFAULT 0 "
            "CHECK(bootstrap_complete IN (0, 1))",
            "alter-mailbox-bootstrap-complete",
        )
    if "reconcile_required" not in mailbox_columns:
        execute(
            "ALTER TABLE mailbox_state "
            "ADD COLUMN reconcile_required INTEGER NOT NULL DEFAULT 0 "
            "CHECK(reconcile_required IN (0, 1))",
            "alter-mailbox-reconcile-required",
        )
    provider_columns = {
        str(row[1])
        for row in connection.execute("PRAGMA table_info(provider_cursors)").fetchall()
    }
    if "health_status" not in provider_columns:
        execute(
            "ALTER TABLE provider_cursors "
            "ADD COLUMN health_status TEXT NOT NULL DEFAULT 'healthy' "
            "CHECK(health_status IN ('healthy', 'recovering', 'unhealthy', 'error'))",
            "alter-provider-health-status",
        )
    if "error_count" not in provider_columns:
        execute(
            "ALTER TABLE provider_cursors "
            "ADD COLUMN error_count INTEGER NOT NULL DEFAULT 0 CHECK(error_count >= 0)",
            "alter-provider-error-count",
        )
    case_columns = {
        str(row[1])
        for row in connection.execute("PRAGMA table_info(intake_cases)").fetchall()
    }
    if "catalog_hash" not in case_columns:
        execute(
            "ALTER TABLE intake_cases ADD COLUMN catalog_hash TEXT",
            "alter-intake-catalog-hash",
        )
    execute(
        """
        INSERT OR IGNORE INTO intake_cases (
            id, message_id, status, version, created_at, updated_at
        )
        SELECT 'case_' || replace(id, '-', ''), id, 'needs_routing_review', 1,
               created_at, created_at
          FROM messages
        """,
        "backfill-intake-cases",
    )
    execute(
        """
        UPDATE promotions
           SET canonical_path = canonical_path || '/00-mail/' || message_id
         WHERE canonical_path NOT LIKE '%/00-mail/' || message_id
        """,
        "backfill-promotion-paths",
    )
    if current_version < MAIL_SCHEMA_VERSION:
        execute(
            """
            UPDATE provider_cursors
               SET health_status = 'error', error_count = 1
             WHERE last_error IS NOT NULL
               AND health_status = 'healthy' AND error_count = 0
            """,
            "backfill-provider-health",
        )


def _released_schema_signatures() -> dict[int, tuple[tuple[object, ...], ...]]:
    signatures: dict[int, list[tuple[object, ...]]] = {
        version: [] for version in SUPPORTED_MAIL_SCHEMA_VERSIONS
    }
    upgraded: list[tuple[object, ...]] = []
    for version, schemas in _MAIL_RELEASED_SCHEMAS.items():
        for schema in schemas:
            database = sqlite3.connect(":memory:")
            try:
                _execute_schema(database, schema)
                signature = _sqlite_schema_signature(database)
                signatures[version].append(signature)
                if version < MAIL_SCHEMA_VERSION:
                    _upgrade_schema_material(database, version)
                    upgraded.append(_sqlite_schema_signature(database))
            finally:
                database.close()
    signatures[MAIL_SCHEMA_VERSION].extend(upgraded)
    return {
        version: tuple(dict.fromkeys(items))
        for version, items in signatures.items()
    }


_MAIL_RELEASED_SCHEMA_SIGNATURES = _released_schema_signatures()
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
_MIGRATION_LOCK = threading.Lock()
_SQLITE_INIT_RETRIES = 5
_SQLITE_REPAIR_ATTEMPTS = 8
_SQLITE_REPAIR_BUSY_TIMEOUT_MS = 50
_SQLITE_REPAIR_BACKOFF_SECONDS = 0.01
_SYNC_GATE_RUNTIME_PREFIX = ".factory-mail-sync-"
_SYNC_GATE_DATA_IDENTITY_FILE = "data-directory.identity"
_SYNC_GATE_RUNTIME_BINDING_FILE = ".mail-sync-runtime.anchor"
_SYNC_GATE_ANCHOR_FILE = "coordination.anchor"
_SYNC_GATE_INTENT_FILE = "operation-intent.lock"
_SYNC_GATE_READINESS_FILE = "readiness-lease.lock"
_MAIL_OFFLINE_LOCK_FILE = ".mail-intake-offline.lock"
_INITIAL_EVIDENCE_ORPHAN_PREFIX = ".mail-intake-orphan-"
_MAIL_DATABASE_FINGERPRINT_ALGORITHM = "sha256-sqlite-logical-state-v2"
_INITIAL_EVIDENCE_ORPHAN_POLICY = (
    "Initial-intake failures are append-only: hidden prepublication files and "
    "unreferenced canonical leaves are never removed online. Exact retries may adopt "
    "only record-scoped byte-identical hidden leaves or exact canonical leaves; "
    "mismatches require offline, quiesced database/filesystem reconciliation after "
    "backup. API reads remain database-keyed."
)
if sys.platform.startswith("linux"):
    _INITIAL_EVIDENCE_PUBLISH_PLATFORM = "linux-renameat2-production"
elif sys.platform == "darwin":
    _INITIAL_EVIDENCE_PUBLISH_PLATFORM = "darwin-renameatx_np-test"
else:
    _INITIAL_EVIDENCE_PUBLISH_PLATFORM = "unsupported"


class IntakeError(Exception):
    pass


@dataclass(frozen=True)
class EvidenceOrphanLimits:
    max_count: int = INITIAL_EVIDENCE_ORPHAN_MAX_COUNT
    max_bytes: int = INITIAL_EVIDENCE_ORPHAN_MAX_BYTES
    warning_count: int = INITIAL_EVIDENCE_ORPHAN_WARNING_COUNT
    warning_bytes: int = INITIAL_EVIDENCE_ORPHAN_WARNING_BYTES
    scan_max_entries: int = INITIAL_EVIDENCE_ORPHAN_SCAN_MAX_ENTRIES
    min_free_bytes: int = INITIAL_EVIDENCE_MIN_FREE_BYTES

    def __post_init__(self) -> None:
        if not 1 <= self.max_count <= 1_000_000:
            raise IntakeError("orphan max count is outside the supported range")
        if not 1 <= self.max_bytes <= 1 << 50:
            raise IntakeError("orphan max bytes is outside the supported range")
        if not 1 <= self.warning_count < self.max_count:
            raise IntakeError("orphan warning count must be below max count")
        if not 1 <= self.warning_bytes < self.max_bytes:
            raise IntakeError("orphan warning bytes must be below max bytes")
        if not self.max_count < self.scan_max_entries <= 10_000_000:
            raise IntakeError("orphan scan limit must exceed max count")
        if not 0 <= self.min_free_bytes <= 1 << 50:
            raise IntakeError("minimum free bytes is outside the supported range")

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> EvidenceOrphanLimits:
        source = os.environ if env is None else env

        def value(name: str, default: int) -> int:
            raw = source.get(name)
            if raw is None or raw == "":
                return default
            try:
                parsed = int(raw)
            except ValueError as error:
                raise IntakeError(f"{name} must be an integer") from error
            return parsed

        return cls(
            max_count=value(
                "FACTORY_MAIL_ORPHAN_MAX_COUNT",
                INITIAL_EVIDENCE_ORPHAN_MAX_COUNT,
            ),
            max_bytes=value(
                "FACTORY_MAIL_ORPHAN_MAX_BYTES",
                INITIAL_EVIDENCE_ORPHAN_MAX_BYTES,
            ),
            warning_count=value(
                "FACTORY_MAIL_ORPHAN_WARNING_COUNT",
                INITIAL_EVIDENCE_ORPHAN_WARNING_COUNT,
            ),
            warning_bytes=value(
                "FACTORY_MAIL_ORPHAN_WARNING_BYTES",
                INITIAL_EVIDENCE_ORPHAN_WARNING_BYTES,
            ),
            scan_max_entries=value(
                "FACTORY_MAIL_ORPHAN_SCAN_MAX_ENTRIES",
                INITIAL_EVIDENCE_ORPHAN_SCAN_MAX_ENTRIES,
            ),
            min_free_bytes=value(
                "FACTORY_MAIL_MIN_FREE_BYTES",
                INITIAL_EVIDENCE_MIN_FREE_BYTES,
            ),
        )


@dataclass(frozen=True)
class EvidenceOrphanEntry:
    relative: str
    kind: str
    size: int
    sha256: str | None = None


@dataclass(frozen=True)
class EvidenceOrphanInventory:
    entries: tuple[EvidenceOrphanEntry, ...]
    scanned_entries: int
    unsafe_entries: int
    missing_references: int
    scan_truncated: bool
    free_bytes: int


class EvidenceReplayRequired(IntakeError):
    pass


class ProviderError(IntakeError):
    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


_FORKED_MAIL_RUNTIME_ERROR = "mail runtime cannot be used after fork; start a new interpreter"
_SYNC_GATE_FILESYSTEM_CONTRACT = (
    "mail sync gate contract: single-host POSIX local filesystem with coherent flock; "
    "NFS/CIFS unsupported unless proven"
)
_MAIL_RUNTIME_LOCK = threading.Lock()
_MAIL_RUNTIME_ACTIVE_STORES = 0
_MAIL_RUNTIME_GENERATION = 0
_MAIL_RUNTIME_INHERITED_AFTER_FORK = False
_MAIL_RUNTIME_OWNER_PID = os.getpid()


def _mark_mail_runtime_inherited_after_fork() -> None:
    """Replace inherited registry locks and fence inherited SQLite runtimes."""
    global _MAIL_RUNTIME_GENERATION, _MAIL_RUNTIME_INHERITED_AFTER_FORK
    global _MAIL_RUNTIME_LOCK, _MAIL_RUNTIME_OWNER_PID, _MIGRATION_LOCK
    global _SYNC_GATE_REGISTRY, _SYNC_GATE_REGISTRY_LOCK

    # Do not acquire a lock here: another parent thread may own it at fork.
    inherited_states = tuple(_SYNC_GATE_REGISTRY.values())
    for state in inherited_states:
        for descriptor in (
            state.readiness_fd,
            state.intent_fd,
            state.anchor_fd,
            state.runtime_fd,
            state.runtime_binding_fd,
        ):
            try:
                os.close(descriptor)
            except OSError:
                pass
    _MAIL_RUNTIME_INHERITED_AFTER_FORK = _MAIL_RUNTIME_ACTIVE_STORES > 0
    _MAIL_RUNTIME_GENERATION += 1
    _MAIL_RUNTIME_OWNER_PID = os.getpid()
    _MAIL_RUNTIME_LOCK = threading.Lock()
    _MIGRATION_LOCK = threading.Lock()
    _SYNC_GATE_REGISTRY_LOCK = threading.Lock()
    _SYNC_GATE_REGISTRY = {}


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_mark_mail_runtime_inherited_after_fork)


def _mail_runtime_is_inherited() -> bool:
    return _MAIL_RUNTIME_INHERITED_AFTER_FORK or (
        _MAIL_RUNTIME_ACTIVE_STORES > 0 and _MAIL_RUNTIME_OWNER_PID != os.getpid()
    )


def _register_mail_store_runtime() -> tuple[int, int]:
    global _MAIL_RUNTIME_ACTIVE_STORES
    if _mail_runtime_is_inherited():
        raise IntakeError(_FORKED_MAIL_RUNTIME_ERROR)
    with _MAIL_RUNTIME_LOCK:
        if _mail_runtime_is_inherited():
            raise IntakeError(_FORKED_MAIL_RUNTIME_ERROR)
        _MAIL_RUNTIME_ACTIVE_STORES += 1
        return os.getpid(), _MAIL_RUNTIME_GENERATION


def _release_mail_store_runtime() -> None:
    global _MAIL_RUNTIME_ACTIVE_STORES
    if _mail_runtime_is_inherited():
        raise IntakeError(_FORKED_MAIL_RUNTIME_ERROR)
    with _MAIL_RUNTIME_LOCK:
        if _MAIL_RUNTIME_ACTIVE_STORES <= 0:
            raise IntakeError("mail runtime registry is inconsistent")
        _MAIL_RUNTIME_ACTIVE_STORES -= 1


def _sync_gate_open_flags() -> int:
    if os.name != "posix" or not hasattr(fcntl, "flock"):
        raise IntakeError(_SYNC_GATE_FILESYSTEM_CONTRACT)
    directory = getattr(os, "O_DIRECTORY", None)
    no_follow = getattr(os, "O_NOFOLLOW", None)
    close_on_exec = getattr(os, "O_CLOEXEC", None)
    if directory is None or no_follow is None or close_on_exec is None:
        raise IntakeError(_SYNC_GATE_FILESYSTEM_CONTRACT)
    return os.O_RDONLY | directory | no_follow | close_on_exec


def _rename_initial_evidence_no_replace_at(
    source_directory_fd: int,
    source_name: str,
    target_directory_fd: int,
    target_name: str,
) -> None:
    """Atomically publish without replacement and without any cleanup unlink.

    Linux is the production contract. Darwin exists solely to exercise matching
    semantics in the macOS test environment. Other platforms fail closed.
    """
    libc = ctypes.CDLL(None, use_errno=True)
    if _INITIAL_EVIDENCE_PUBLISH_PLATFORM == "linux-renameat2-production":
        function_name = "renameat2"
        flags = 0x00000001  # RENAME_NOREPLACE
    elif _INITIAL_EVIDENCE_PUBLISH_PLATFORM == "darwin-renameatx_np-test":
        function_name = "renameatx_np"
        flags = 0x00000004  # RENAME_EXCL
    else:
        raise IntakeError(
            "initial evidence publication requires Linux renameat2 in production "
            "or Darwin renameatx_np for parity tests"
        )
    try:
        rename_no_replace = getattr(libc, function_name)
    except AttributeError as error:
        raise IntakeError(
            f"initial evidence publication primitive {function_name} is unavailable"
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


def _validate_directory_fd(root: Path, fd: int, *, label: str) -> tuple[int, int]:
    try:
        descriptor = os.fstat(fd)
        current = os.lstat(root)
        inheritable = os.get_inheritable(fd)
    except OSError as error:
        raise IntakeError(f"{label} directory validation failed") from error
    if (
        not stat.S_ISDIR(descriptor.st_mode)
        or stat.S_ISLNK(current.st_mode)
        or descriptor.st_dev != current.st_dev
        or descriptor.st_ino != current.st_ino
        or descriptor.st_uid != os.geteuid()
        or stat.S_IMODE(descriptor.st_mode) != 0o700
        or inheritable
    ):
        raise IntakeError(f"{label} directory is unsafe")
    return descriptor.st_dev, descriptor.st_ino


def _open_secure_directory(
    root: Path, *, label: str, normalize_permissions: bool = True
) -> int:
    flags = _sync_gate_open_flags()
    try:
        fd = os.open(root, flags)
    except OSError as error:
        raise IntakeError(f"{label} directory could not be opened safely") from error
    try:
        try:
            os.set_inheritable(fd, False)
            descriptor = os.fstat(fd)
            if not stat.S_ISDIR(descriptor.st_mode) or descriptor.st_uid != os.geteuid():
                raise IntakeError(f"{label} directory is unsafe")
            if normalize_permissions:
                os.fchmod(fd, 0o700)
        except OSError as error:
            raise IntakeError(f"{label} directory descriptor setup failed") from error
        _validate_directory_fd(root, fd, label=label)
        return fd
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        raise


def _validate_gate_file(
    path: Path, fd: int, *, label: str, require_single_link: bool = True
) -> None:
    try:
        descriptor = os.fstat(fd)
        current = os.lstat(path)
        inheritable = os.get_inheritable(fd)
    except OSError as error:
        raise IntakeError(f"{label} validation failed") from error
    if (
        not stat.S_ISREG(descriptor.st_mode)
        or stat.S_ISLNK(current.st_mode)
        or descriptor.st_dev != current.st_dev
        or descriptor.st_ino != current.st_ino
        or (require_single_link and descriptor.st_nlink != 1)
        or descriptor.st_uid != os.geteuid()
        or stat.S_IMODE(descriptor.st_mode) != 0o600
        or inheritable
    ):
        raise IntakeError(f"{label} is unsafe")


def _open_gate_file(runtime_root: Path, name: str, *, create: bool) -> int:
    no_follow = getattr(os, "O_NOFOLLOW", None)
    close_on_exec = getattr(os, "O_CLOEXEC", None)
    if no_follow is None or close_on_exec is None:
        raise IntakeError(_SYNC_GATE_FILESYSTEM_CONTRACT)
    path = runtime_root / name
    flags = os.O_RDWR | no_follow | close_on_exec
    if create:
        flags |= os.O_CREAT
    try:
        fd = os.open(path, flags, 0o600)
    except OSError as error:
        raise IntakeError("mail sync gate file could not be opened safely") from error
    try:
        os.set_inheritable(fd, False)
        os.fchmod(fd, 0o600)
        _validate_gate_file(path, fd, label="mail sync gate file")
        return fd
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        raise


def _runtime_root_for(data_root: Path) -> tuple[Path, int]:
    digest = hashlib.sha256(os.fsencode(str(data_root))).hexdigest()[:32]
    # The data root can be a Docker mountpoint whose parent is read-only.
    # Keep the shared gate within the secured root so its device and lifetime
    # remain bound to the mail store.
    runtime_root = data_root / f"{_SYNC_GATE_RUNTIME_PREFIX}{digest}"
    try:
        runtime_root.mkdir(mode=0o700)
    except FileExistsError:
        pass
    runtime_fd = _open_secure_directory(runtime_root, label="mail sync runtime")
    _validate_directory_fd(runtime_root, runtime_fd, label="mail sync runtime")
    return runtime_root, runtime_fd


def _bind_runtime_data_identity(
    runtime_root: Path, data_identity: tuple[int, int]
) -> None:
    path = runtime_root / _SYNC_GATE_DATA_IDENTITY_FILE
    expected = f"{data_identity[0]}:{data_identity[1]}\n".encode("ascii")
    no_follow = getattr(os, "O_NOFOLLOW", None)
    close_on_exec = getattr(os, "O_CLOEXEC", None)
    if no_follow is None or close_on_exec is None:
        raise IntakeError(_SYNC_GATE_FILESYSTEM_CONTRACT)
    temporary: Path | None = None
    try:
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{_SYNC_GATE_DATA_IDENTITY_FILE}.",
            dir=runtime_root,
        )
        temporary = Path(temporary_name)
        os.set_inheritable(descriptor, False)
        os.fchmod(descriptor, 0o600)
        if os.write(descriptor, expected) != len(expected):
            raise IntakeError("mail sync gate identity write was incomplete")
        os.fsync(descriptor)
        os.close(descriptor)
        descriptor = -1
        try:
            os.link(temporary, path)
        except FileExistsError:
            pass
        else:
            return

        try:
            descriptor = os.open(path, os.O_RDONLY | no_follow | close_on_exec)
        except OSError as error:
            raise IntakeError("mail sync gate identity could not be opened safely") from error
        try:
            _validate_gate_file(
                path,
                descriptor,
                label="mail sync gate identity",
                require_single_link=False,
            )
            actual = os.read(descriptor, 128)
        finally:
            os.close(descriptor)
            descriptor = -1
        if not hmac.compare_digest(actual, expected):
            raise IntakeError("mail data directory identity drift")
    except OSError as error:
        raise IntakeError("mail sync gate identity could not be created safely") from error
    finally:
        if "descriptor" in locals() and descriptor >= 0:
            try:
                os.close(descriptor)
            except OSError:
                pass
        if temporary is not None:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass


def _descriptor_identity(fd: int) -> tuple[int, int]:
    descriptor = os.fstat(fd)
    return descriptor.st_dev, descriptor.st_ino


def _coordination_anchor_bytes(
    data_identity: tuple[int, int],
    intent_identity: tuple[int, int],
    readiness_identity: tuple[int, int],
) -> bytes:
    return (
        "factory-mail-coordination-v1\n"
        f"data={data_identity[0]}:{data_identity[1]}\n"
        f"intent={intent_identity[0]}:{intent_identity[1]}\n"
        f"readiness={readiness_identity[0]}:{readiness_identity[1]}\n"
    ).encode("ascii")


def _open_coordination_anchor(
    runtime_root: Path,
    *,
    create_payload: bytes | None = None,
) -> tuple[int, bytes]:
    no_follow = getattr(os, "O_NOFOLLOW", None)
    close_on_exec = getattr(os, "O_CLOEXEC", None)
    if no_follow is None or close_on_exec is None:
        raise IntakeError(_SYNC_GATE_FILESYSTEM_CONTRACT)
    path = runtime_root / _SYNC_GATE_ANCHOR_FILE
    flags = os.O_RDONLY | no_follow | close_on_exec
    if create_payload is not None:
        flags = os.O_RDWR | os.O_CREAT | os.O_EXCL | no_follow | close_on_exec
    try:
        fd = os.open(path, flags, 0o600)
    except OSError as error:
        raise IntakeError("mail sync coordination anchor could not be opened safely") from error
    try:
        os.set_inheritable(fd, False)
        if create_payload is not None:
            os.fchmod(fd, 0o600)
            if os.write(fd, create_payload) != len(create_payload):
                raise IntakeError("mail sync coordination anchor write was incomplete")
            os.fsync(fd)
            os.lseek(fd, 0, os.SEEK_SET)
        _validate_gate_file(path, fd, label="mail sync coordination anchor")
        content = os.read(fd, 512)
        if len(content) >= 512 or os.read(fd, 1):
            raise IntakeError("mail sync coordination anchor is invalid")
        return fd, content
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        raise


def _open_coordination_files(
    runtime_root: Path,
    data_identity: tuple[int, int],
) -> tuple[int, int, int, tuple[int, int], tuple[int, int]]:
    try:
        anchor_fd, anchor = _open_coordination_anchor(runtime_root)
    except IntakeError as error:
        try:
            anchor_missing = not (runtime_root / _SYNC_GATE_ANCHOR_FILE).exists()
        except OSError:
            anchor_missing = False
        if not anchor_missing:
            raise
        intent_fd = _open_gate_file(runtime_root, _SYNC_GATE_INTENT_FILE, create=True)
        try:
            readiness_fd = _open_gate_file(
                runtime_root, _SYNC_GATE_READINESS_FILE, create=True
            )
        except Exception:
            os.close(intent_fd)
            raise
        intent_identity = _descriptor_identity(intent_fd)
        readiness_identity = _descriptor_identity(readiness_fd)
        expected = _coordination_anchor_bytes(
            data_identity, intent_identity, readiness_identity
        )
        try:
            anchor_fd, anchor = _open_coordination_anchor(
                runtime_root, create_payload=expected
            )
        except IntakeError:
            os.close(readiness_fd)
            os.close(intent_fd)
            try:
                anchor_fd, anchor = _open_coordination_anchor(runtime_root)
            except IntakeError:
                raise error
            intent_fd = _open_gate_file(
                runtime_root, _SYNC_GATE_INTENT_FILE, create=False
            )
            try:
                readiness_fd = _open_gate_file(
                    runtime_root, _SYNC_GATE_READINESS_FILE, create=False
                )
            except Exception:
                os.close(intent_fd)
                os.close(anchor_fd)
                raise
    else:
        intent_fd = _open_gate_file(runtime_root, _SYNC_GATE_INTENT_FILE, create=False)
        try:
            readiness_fd = _open_gate_file(
                runtime_root, _SYNC_GATE_READINESS_FILE, create=False
            )
        except Exception:
            os.close(intent_fd)
            os.close(anchor_fd)
            raise

    intent_identity = _descriptor_identity(intent_fd)
    readiness_identity = _descriptor_identity(readiness_fd)
    expected = _coordination_anchor_bytes(
        data_identity, intent_identity, readiness_identity
    )
    if not hmac.compare_digest(anchor, expected):
        os.close(readiness_fd)
        os.close(intent_fd)
        os.close(anchor_fd)
        raise IntakeError("mail sync coordination anchor identity drift")
    return anchor_fd, intent_fd, readiness_fd, intent_identity, readiness_identity


def _validate_data_directory_identity(
    root: Path, expected: tuple[int, int]
) -> None:
    fd = _open_secure_directory(
        root, label="mail data", normalize_permissions=False
    )
    try:
        actual = _validate_directory_fd(root, fd, label="mail data")
    finally:
        os.close(fd)
    if actual != expected:
        raise IntakeError("mail data directory identity drift")


_MAIL_DATABASE_FILE = "mail.sqlite3"
_MAIL_DATABASE_SIDECARS = (
    "mail.sqlite3-wal",
    "mail.sqlite3-shm",
    "mail.sqlite3-journal",
)
_MAIL_DATABASE_OPEN_BOUNDARIES = (
    "descriptor-opened",
    "before-connect",
    "after-connect",
)
_LEGACY_SQLITE_READ_ONLY_MODES = frozenset({0o600, 0o640, 0o644})
_LEGACY_EVIDENCE_DIRECTORY_MODES = frozenset({0o700, 0o750, 0o755})


def _validate_owned_regular_descriptor(
    fd: int,
    current: os.stat_result,
    *,
    label: str,
) -> tuple[int, int]:
    try:
        descriptor = os.fstat(fd)
        inheritable = os.get_inheritable(fd)
    except OSError as error:
        raise IntakeError(f"{label} validation failed") from error
    if (
        not stat.S_ISREG(descriptor.st_mode)
        or not stat.S_ISREG(current.st_mode)
        or descriptor.st_dev != current.st_dev
        or descriptor.st_ino != current.st_ino
        or descriptor.st_uid != os.geteuid()
        or current.st_uid != os.geteuid()
        or stat.S_IMODE(descriptor.st_mode) != 0o600
        or descriptor.st_nlink != 1
        or current.st_nlink != 1
        or inheritable
    ):
        raise IntakeError(f"{label} is unsafe")
    return descriptor.st_dev, descriptor.st_ino


def _normalize_legacy_sqlite_mode_at(
    directory_fd: int,
    name: str,
    descriptor: int,
    *,
    label: str,
    expected_device: int | None = None,
    allow_disappeared: bool = False,
) -> tuple[int, int]:
    try:
        opened = os.fstat(descriptor)
        inheritable = os.get_inheritable(descriptor)
    except OSError as error:
        raise IntakeError(f"{label} validation failed") from error

    def disappeared_identity() -> tuple[int, int]:
        try:
            current = os.fstat(descriptor)
            current_inheritable = os.get_inheritable(descriptor)
        except OSError as error:
            raise IntakeError(f"{label} validation failed") from error
        if (
            not allow_disappeared
            or not stat.S_ISREG(current.st_mode)
            or (expected_device is not None and current.st_dev != expected_device)
            or current.st_uid != os.geteuid()
            or current.st_nlink != 0
            or stat.S_IMODE(current.st_mode) not in _LEGACY_SQLITE_READ_ONLY_MODES
            or current_inheritable
        ):
            raise IntakeError(f"{label} changed during permission normalization")
        try:
            os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
        except FileNotFoundError:
            return current.st_dev, current.st_ino
        except OSError as error:
            raise IntakeError(f"{label} validation failed") from error
        raise IntakeError(f"{label} changed during permission normalization")

    try:
        linked = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
    except FileNotFoundError:
        return disappeared_identity()
    except OSError as error:
        raise IntakeError(f"{label} validation failed") from error
    opened_mode = stat.S_IMODE(opened.st_mode)
    linked_mode = stat.S_IMODE(linked.st_mode)
    if (
        not stat.S_ISREG(opened.st_mode)
        or not stat.S_ISREG(linked.st_mode)
        or (opened.st_dev, opened.st_ino) != (linked.st_dev, linked.st_ino)
        or (expected_device is not None and opened.st_dev != expected_device)
        or opened.st_uid != os.geteuid()
        or linked.st_uid != os.geteuid()
        or opened.st_nlink != 1
        or linked.st_nlink != 1
        or opened_mode != linked_mode
        or opened_mode not in _LEGACY_SQLITE_READ_ONLY_MODES
        or inheritable
    ):
        raise IntakeError(f"{label} is unsafe")
    if opened_mode != 0o600:
        try:
            os.fchmod(descriptor, 0o600)
            os.fsync(descriptor)
        except OSError as error:
            raise IntakeError(f"{label} permissions could not be normalized") from error
    try:
        current = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
    except FileNotFoundError:
        return disappeared_identity()
    except OSError as error:
        raise IntakeError(f"{label} changed during permission normalization") from error
    identity = _validate_owned_regular_descriptor(
        descriptor,
        current,
        label=label,
    )
    if expected_device is not None and identity[0] != expected_device:
        raise IntakeError(f"{label} is unsafe")
    return identity


def _normalize_legacy_evidence_directory_at(
    directory_fd: int,
    name: str,
    *,
    label: str,
    expected_device: int,
) -> bool:
    try:
        descriptor = os.open(name, _sync_gate_open_flags(), dir_fd=directory_fd)
    except FileNotFoundError:
        return False
    except OSError as error:
        raise IntakeError(f"{label} could not be opened safely") from error
    try:
        os.set_inheritable(descriptor, False)
        opened = os.fstat(descriptor)
        linked = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
        opened_mode = stat.S_IMODE(opened.st_mode)
        linked_mode = stat.S_IMODE(linked.st_mode)
        if (
            not stat.S_ISDIR(opened.st_mode)
            or not stat.S_ISDIR(linked.st_mode)
            or (opened.st_dev, opened.st_ino) != (linked.st_dev, linked.st_ino)
            or opened.st_dev != expected_device
            or linked.st_dev != expected_device
            or opened.st_uid != os.geteuid()
            or linked.st_uid != os.geteuid()
            or opened_mode != linked_mode
            or opened_mode not in _LEGACY_EVIDENCE_DIRECTORY_MODES
            or os.get_inheritable(descriptor)
        ):
            raise IntakeError(f"{label} is unsafe")
        changed = opened_mode != 0o700
        if changed:
            try:
                os.fchmod(descriptor, 0o700)
                os.fsync(descriptor)
                os.fsync(directory_fd)
            except OSError as error:
                raise IntakeError(
                    f"{label} permissions could not be normalized"
                ) from error
        current = os.fstat(descriptor)
        linked_after = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
        if (
            not stat.S_ISDIR(current.st_mode)
            or not stat.S_ISDIR(linked_after.st_mode)
            or (current.st_dev, current.st_ino)
            != (opened.st_dev, opened.st_ino)
            or (linked_after.st_dev, linked_after.st_ino)
            != (opened.st_dev, opened.st_ino)
            or current.st_dev != expected_device
            or linked_after.st_dev != expected_device
            or current.st_uid != os.geteuid()
            or linked_after.st_uid != os.geteuid()
            or stat.S_IMODE(current.st_mode) != 0o700
            or stat.S_IMODE(linked_after.st_mode) != 0o700
            or os.get_inheritable(descriptor)
        ):
            raise IntakeError(f"{label} changed during permission normalization")
        return changed
    except OSError as error:
        raise IntakeError(f"{label} validation failed") from error
    finally:
        os.close(descriptor)


def _open_owned_regular_at(
    directory_fd: int,
    name: str,
    *,
    label: str,
    create: bool,
    normalize_legacy_sqlite_mode: bool = False,
    expected_device: int | None = None,
) -> tuple[int, tuple[int, int], bool]:
    no_follow = getattr(os, "O_NOFOLLOW", None)
    close_on_exec = getattr(os, "O_CLOEXEC", None)
    if no_follow is None or close_on_exec is None:
        raise IntakeError(_SYNC_GATE_FILESYSTEM_CONTRACT)
    flags = os.O_RDWR | no_follow | close_on_exec
    created = False
    try:
        fd = os.open(name, flags, dir_fd=directory_fd)
    except FileNotFoundError:
        if not create:
            raise
        try:
            fd = os.open(
                name,
                flags | os.O_CREAT | os.O_EXCL,
                0o600,
                dir_fd=directory_fd,
            )
            created = True
        except FileExistsError:
            try:
                fd = os.open(name, flags, dir_fd=directory_fd)
            except OSError as error:
                raise IntakeError(f"{label} could not be opened safely") from error
        except OSError as error:
            raise IntakeError(f"{label} could not be created safely") from error
    except OSError as error:
        raise IntakeError(f"{label} could not be opened safely") from error
    try:
        os.set_inheritable(fd, False)
        if created:
            os.fchmod(fd, 0o600)
            os.fsync(fd)
        if normalize_legacy_sqlite_mode:
            identity = _normalize_legacy_sqlite_mode_at(
                directory_fd,
                name,
                fd,
                label=label,
                expected_device=expected_device,
            )
        else:
            current = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
            identity = _validate_owned_regular_descriptor(fd, current, label=label)
            if expected_device is not None and identity[0] != expected_device:
                raise IntakeError(f"{label} is unsafe")
        return fd, identity, created
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        raise


def _canonical_evidence_reference(relative: str) -> str:
    path = Path(relative)
    parts = path.parts
    valid = (
        not path.is_absolute()
        and not any(part in {"", ".", ".."} for part in parts)
        and (
            (len(parts) == 2 and parts[0] == "raw")
            or (len(parts) == 3 and parts[0] == "attachments")
        )
    )
    if not valid:
        raise IntakeError("mail database contains an unsafe evidence path")
    return "/".join(parts)


def _initial_evidence_orphan_record_prefix(relative: str) -> str:
    canonical = _canonical_evidence_reference(relative)
    record_scope = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return f"{_INITIAL_EVIDENCE_ORPHAN_PREFIX}{record_scope}-"


def _evidence_reference_paths(connection: object) -> set[str]:
    database = cast(sqlite3.Connection, connection)
    try:
        rows = database.execute(
            "SELECT raw_path FROM messages UNION SELECT path FROM attachments"
        ).fetchall()
    except sqlite3.Error as error:
        raise IntakeError("evidence orphan inventory database lookup failed") from error
    return {_canonical_evidence_reference(str(row[0])) for row in rows}


def _hash_evidence_inventory_leaf(
    parent_fd: int,
    name: str,
    current: os.stat_result,
) -> str:
    no_follow = getattr(os, "O_NOFOLLOW", None)
    close_on_exec = getattr(os, "O_CLOEXEC", None)
    if no_follow is None or close_on_exec is None:
        raise IntakeError(_SYNC_GATE_FILESYSTEM_CONTRACT)
    try:
        leaf_fd = os.open(
            name,
            os.O_RDONLY | no_follow | close_on_exec,
            dir_fd=parent_fd,
        )
    except OSError as error:
        raise IntakeError("evidence orphan inventory leaf could not be opened") from error
    try:
        os.set_inheritable(leaf_fd, False)
        descriptor = os.fstat(leaf_fd)
        identity = descriptor.st_dev, descriptor.st_ino
        if (
            not stat.S_ISREG(descriptor.st_mode)
            or identity != (current.st_dev, current.st_ino)
            or descriptor.st_uid != os.geteuid()
            or stat.S_IMODE(descriptor.st_mode) != 0o400
            or descriptor.st_nlink != 1
            or descriptor.st_size != current.st_size
            or os.get_inheritable(leaf_fd)
        ):
            raise IntakeError("evidence orphan inventory leaf is unsafe")
        digest = hashlib.sha256()
        while True:
            chunk = os.read(leaf_fd, 1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
        descriptor_after = os.fstat(leaf_fd)
        current_after = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
        if (
            (descriptor_after.st_dev, descriptor_after.st_ino) != identity
            or (current_after.st_dev, current_after.st_ino) != identity
            or not stat.S_ISREG(current_after.st_mode)
            or descriptor_after.st_uid != os.geteuid()
            or current_after.st_uid != os.geteuid()
            or stat.S_IMODE(descriptor_after.st_mode) != 0o400
            or stat.S_IMODE(current_after.st_mode) != 0o400
            or descriptor_after.st_nlink != 1
            or current_after.st_nlink != 1
            or descriptor_after.st_size != current.st_size
            or current_after.st_size != current.st_size
        ):
            raise IntakeError("evidence orphan inventory leaf changed during read")
        return digest.hexdigest()
    except OSError as error:
        raise IntakeError("evidence orphan inventory leaf read failed") from error
    finally:
        os.close(leaf_fd)


def _scan_evidence_orphans(
    data_fd: int,
    connection: object,
    limits: EvidenceOrphanLimits,
    *,
    include_hashes: bool,
) -> EvidenceOrphanInventory:
    references = _evidence_reference_paths(connection)
    seen_references: set[str] = set()
    entries: list[EvidenceOrphanEntry] = []
    scanned_entries = 0
    unsafe_entries = 0
    scan_truncated = False
    directory_flags = _sync_gate_open_flags()

    def walk(directory_fd: int, components: tuple[str, ...]) -> None:
        nonlocal scanned_entries, unsafe_entries, scan_truncated
        if scan_truncated:
            return
        names: list[str] = []
        try:
            with os.scandir(directory_fd) as iterator:
                for directory_entry in iterator:
                    if len(names) >= limits.scan_max_entries - scanned_entries:
                        scan_truncated = True
                        return
                    names.append(directory_entry.name)
        except OSError as error:
            raise IntakeError("evidence orphan inventory directory scan failed") from error

        for name in sorted(names):
            scanned_entries += 1
            try:
                current = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
            except OSError as error:
                raise IntakeError("evidence orphan inventory entry changed") from error
            relative = "/".join((*components, name))
            if stat.S_ISDIR(current.st_mode):
                directory_allowed = components == ("attachments",)
                if (
                    not directory_allowed
                    or current.st_uid != os.geteuid()
                    or stat.S_IMODE(current.st_mode) != 0o700
                ):
                    unsafe_entries += 1
                    continue
                try:
                    child_fd = os.open(name, directory_flags, dir_fd=directory_fd)
                except OSError as error:
                    raise IntakeError(
                        "evidence orphan inventory directory could not be opened"
                    ) from error
                try:
                    descriptor = os.fstat(child_fd)
                    if (
                        (descriptor.st_dev, descriptor.st_ino)
                        != (current.st_dev, current.st_ino)
                        or descriptor.st_uid != os.geteuid()
                        or stat.S_IMODE(descriptor.st_mode) != 0o700
                    ):
                        raise IntakeError(
                            "evidence orphan inventory directory changed"
                        )
                    walk(child_fd, (*components, name))
                finally:
                    os.close(child_fd)
                continue

            safe_regular = (
                stat.S_ISREG(current.st_mode)
                and current.st_uid == os.geteuid()
                and stat.S_IMODE(current.st_mode) == 0o400
                and current.st_nlink == 1
            )
            if not safe_regular:
                unsafe_entries += 1
            if relative in references and safe_regular:
                seen_references.add(relative)
                continue
            kind = (
                "hidden"
                if name.startswith(_INITIAL_EVIDENCE_ORPHAN_PREFIX)
                else "canonical" if safe_regular else "unsafe"
            )
            digest = (
                _hash_evidence_inventory_leaf(directory_fd, name, current)
                if include_hashes and safe_regular
                else None
            )
            entries.append(
                EvidenceOrphanEntry(
                    relative=relative,
                    kind=kind,
                    size=max(0, int(current.st_size)) if stat.S_ISREG(current.st_mode) else 0,
                    sha256=digest,
                )
            )

    for root_name in ("raw", "attachments"):
        try:
            root_fd = os.open(root_name, directory_flags, dir_fd=data_fd)
        except FileNotFoundError:
            continue
        except OSError:
            unsafe_entries += 1
            continue
        try:
            descriptor = os.fstat(root_fd)
            if (
                not stat.S_ISDIR(descriptor.st_mode)
                or descriptor.st_uid != os.geteuid()
                or stat.S_IMODE(descriptor.st_mode) != 0o700
            ):
                unsafe_entries += 1
                continue
            walk(root_fd, (root_name,))
        finally:
            os.close(root_fd)

    try:
        filesystem = os.fstatvfs(data_fd)
    except OSError as error:
        raise IntakeError("mail evidence filesystem capacity is unavailable") from error
    return EvidenceOrphanInventory(
        entries=tuple(sorted(entries, key=lambda item: item.relative)),
        scanned_entries=scanned_entries,
        unsafe_entries=unsafe_entries,
        missing_references=len(references - seen_references),
        scan_truncated=scan_truncated,
        free_bytes=max(0, int(filesystem.f_bavail) * int(filesystem.f_frsize)),
    )


def _evidence_orphan_status(
    inventory: EvidenceOrphanInventory,
    limits: EvidenceOrphanLimits,
) -> dict[str, object]:
    count = len(inventory.entries)
    byte_count = sum(entry.size for entry in inventory.entries)
    hidden = tuple(entry for entry in inventory.entries if entry.kind == "hidden")
    canonical = tuple(
        entry for entry in inventory.entries if entry.kind == "canonical"
    )
    alerts: list[str] = []
    blocked = False
    warning = False

    def flag(condition: bool, code: str, *, is_blocked: bool) -> None:
        nonlocal blocked, warning
        if not condition:
            return
        alerts.append(code)
        blocked = blocked or is_blocked
        warning = warning or not is_blocked

    flag(inventory.scan_truncated, "orphan_scan_incomplete", is_blocked=True)
    flag(inventory.unsafe_entries > 0, "evidence_tree_unsafe", is_blocked=True)
    flag(
        inventory.missing_references > 0,
        "referenced_evidence_missing",
        is_blocked=True,
    )
    flag(count >= limits.max_count, "orphan_count_blocked", is_blocked=True)
    flag(byte_count >= limits.max_bytes, "orphan_bytes_blocked", is_blocked=True)
    flag(
        limits.min_free_bytes > 0 and inventory.free_bytes < limits.min_free_bytes,
        "filesystem_free_space_low",
        is_blocked=True,
    )
    flag(
        limits.warning_count <= count < limits.max_count,
        "orphan_count_warning",
        is_blocked=False,
    )
    flag(
        limits.warning_bytes <= byte_count < limits.max_bytes,
        "orphan_bytes_warning",
        is_blocked=False,
    )
    state = "blocked" if blocked else "warning" if warning else "clean"
    return {
        "policy": "append_only_online_offline_backup_gated_reconcile",
        "state": state,
        "ready": state == "clean",
        "count": count,
        "bytes": byte_count,
        "hiddenCount": len(hidden),
        "hiddenBytes": sum(entry.size for entry in hidden),
        "canonicalCount": len(canonical),
        "canonicalBytes": sum(entry.size for entry in canonical),
        "unsafeCount": inventory.unsafe_entries,
        "missingReferenceCount": inventory.missing_references,
        "scannedEntries": inventory.scanned_entries,
        "scanTruncated": inventory.scan_truncated,
        "freeBytes": inventory.free_bytes,
        "alerts": alerts,
        "limits": {
            "warningCount": limits.warning_count,
            "maxCount": limits.max_count,
            "warningBytes": limits.warning_bytes,
            "maxBytes": limits.max_bytes,
            "scanMaxEntries": limits.scan_max_entries,
            "minFreeBytes": limits.min_free_bytes,
        },
    }


def _sqlite_fingerprint_value(value: object) -> bytes:
    if value is None:
        return b"null"
    if isinstance(value, int):
        return b"integer:" + str(value).encode("ascii")
    if isinstance(value, float):
        return b"real:" + value.hex().encode("ascii")
    if isinstance(value, str):
        return b"text:" + value.encode("utf-8")
    if isinstance(value, (bytes, bytearray, memoryview)):
        return b"blob:" + bytes(value)
    raise IntakeError("mail database contains an unsupported SQLite value")


def _database_evidence_fingerprint(connection: object) -> str:
    database = cast(sqlite3.Connection, connection)
    digest = hashlib.sha256()

    def add(value: object) -> None:
        encoded = _sqlite_fingerprint_value(value)
        digest.update(len(encoded).to_bytes(8, "big"))
        digest.update(encoded)

    try:
        add(_MAIL_DATABASE_FINGERPRINT_ALGORITHM)
        for pragma in ("application_id", "user_version"):
            row = database.execute(f"PRAGMA {pragma}").fetchone()
            if row is None:
                raise IntakeError("mail database fingerprint pragma is unavailable")
            add("pragma")
            add(pragma)
            add(row[0])

        schema_rows = database.execute(
            "SELECT type, name, tbl_name, sql FROM sqlite_schema "
            "ORDER BY type, name, tbl_name, sql"
        ).fetchall()
        add("schema")
        add(len(schema_rows))
        for row in schema_rows:
            add("schema-entry")
            for value in row:
                add(value)

        table_names = sorted(
            str(row[1]) for row in schema_rows if str(row[0]) == "table"
        )
        add("tables")
        add(len(table_names))
        for table_name in table_names:
            quoted = '"' + table_name.replace('"', '""') + '"'
            probe = database.execute(f"SELECT * FROM {quoted} LIMIT 0")
            if probe.description is None:
                raise IntakeError("mail database table shape is unavailable")
            column_count = len(probe.description)
            if column_count < 1:
                raise IntakeError("mail database contains a zero-column table")
            order_by = ", ".join(str(index) for index in range(1, column_count + 1))
            add("table")
            add(table_name)
            add(column_count)
            row_count = 0
            for row in database.execute(
                f"SELECT * FROM {quoted} ORDER BY {order_by}"
            ):
                add("row")
                for value in row:
                    add(value)
                row_count += 1
            add("row-count")
            add(row_count)
    except sqlite3.Error as error:
        raise IntakeError("mail evidence database fingerprint failed") from error
    return digest.hexdigest()


def _validate_optional_sqlite_sidecars(
    directory_fd: int,
) -> dict[str, tuple[int, int]]:
    identities: dict[str, tuple[int, int]] = {}
    for name in _MAIL_DATABASE_SIDECARS:
        try:
            fd, identity, _created = _open_owned_regular_at(
                directory_fd,
                name,
                label=f"mail database sidecar {name}",
                create=False,
            )
        except FileNotFoundError:
            continue
        else:
            os.close(fd)
            identities[name] = identity
    return identities


def _bind_data_to_runtime_directory(
    data_root: Path,
    runtime_identity: tuple[int, int],
) -> tuple[int, int]:
    data_fd = _open_secure_directory(
        data_root, label="mail data", normalize_permissions=False
    )
    binding_fd = -1
    try:
        binding_fd, binding_identity, created = _open_owned_regular_at(
            data_fd,
            _SYNC_GATE_RUNTIME_BINDING_FILE,
            label="mail sync runtime binding",
            create=True,
        )
        payload = (
            f"factory-mail-runtime-v1\n{runtime_identity[0]}:{runtime_identity[1]}\n"
        ).encode("ascii")
        fcntl.flock(binding_fd, fcntl.LOCK_EX)
        try:
            os.lseek(binding_fd, 0, os.SEEK_SET)
            actual = os.read(binding_fd, len(payload) + 1)
            if created or not actual:
                os.ftruncate(binding_fd, 0)
                os.lseek(binding_fd, 0, os.SEEK_SET)
                if os.write(binding_fd, payload) != len(payload):
                    raise IntakeError("mail sync runtime binding write was incomplete")
                os.fsync(binding_fd)
                os.lseek(binding_fd, 0, os.SEEK_SET)
                actual = os.read(binding_fd, len(payload) + 1)
        finally:
            fcntl.flock(binding_fd, fcntl.LOCK_UN)
        if not hmac.compare_digest(actual, payload):
            raise IntakeError("mail sync runtime directory identity drift")
        return binding_fd, binding_identity
    except Exception:
        if binding_fd >= 0:
            os.close(binding_fd)
        raise
    finally:
        os.close(data_fd)


class _VolumeSyncGateState:
    def __init__(
        self,
        root: Path,
        data_identity: tuple[int, int],
        runtime_root: Path,
        runtime_fd: int,
        runtime_binding_fd: int,
        runtime_binding_identity: tuple[int, int],
        anchor_fd: int,
        intent_fd: int,
        readiness_fd: int,
        intent_identity: tuple[int, int],
        readiness_identity: tuple[int, int],
    ) -> None:
        self.root = root
        self.data_identity = data_identity
        self.runtime_root = runtime_root
        self.runtime_fd = runtime_fd
        self.runtime_binding_fd = runtime_binding_fd
        self.runtime_binding_identity = runtime_binding_identity
        self.anchor_fd = anchor_fd
        self.intent_fd = intent_fd
        self.readiness_fd = readiness_fd
        self.intent_identity = intent_identity
        self.readiness_identity = readiness_identity
        # Retained for descriptor lifecycle diagnostics.
        self.fd = readiness_fd
        self.pid = os.getpid()
        self.operation_lock = threading.Lock()
        self.metadata_lock = threading.Lock()
        self.mode = "idle"
        self.failed = False
        self.references = 1
        self.lease_owner_thread: int | None = None
        self.lease_owner_gate: int | None = None
        self.lease_mode: str | None = None
        self.lease_depth = 0


_SYNC_GATE_REGISTRY_LOCK = threading.Lock()
_SYNC_GATE_REGISTRY: dict[str, _VolumeSyncGateState] = {}


class VolumeSyncGate:
    """Stable parent-anchored coordination for sync/recovery and readiness.

    An exclusive operation first claims a non-blocking operation intent. Once
    claimed, it can block only in the kernel on a readiness lease that began
    before that intent. Both locks are released by the kernel on process death.
    """

    def __init__(self, root: Path, data_identity: tuple[int, int]) -> None:
        if _mail_runtime_is_inherited():
            raise IntakeError(_FORKED_MAIL_RUNTIME_ERROR)
        self.path = root
        self._data_identity = data_identity
        _validate_data_directory_identity(self.path, self._data_identity)
        runtime_root, runtime_fd = _runtime_root_for(self.path)
        try:
            runtime_binding_fd, runtime_binding_identity = (
                _bind_data_to_runtime_directory(
                    self.path, _descriptor_identity(runtime_fd)
                )
            )
        except Exception:
            os.close(runtime_fd)
            raise
        try:
            _bind_runtime_data_identity(runtime_root, self._data_identity)
        except Exception:
            os.close(runtime_binding_fd)
            os.close(runtime_fd)
            raise
        self._key = str(runtime_root)
        self._closed = False
        with _SYNC_GATE_REGISTRY_LOCK:
            state = _SYNC_GATE_REGISTRY.get(self._key)
            if state is not None and state.pid != os.getpid():
                for descriptor in (
                    state.readiness_fd,
                    state.intent_fd,
                    state.anchor_fd,
                    state.runtime_fd,
                    state.runtime_binding_fd,
                ):
                    try:
                        os.close(descriptor)
                    except OSError:
                        pass
                state.fd = -1
                state.readiness_fd = -1
                state.intent_fd = -1
                state.anchor_fd = -1
                state.runtime_fd = -1
                state.runtime_binding_fd = -1
                state.failed = True
                state.mode = "error"
                _SYNC_GATE_REGISTRY.pop(self._key, None)
                state = None
            if state is None:
                try:
                    (
                        anchor_fd,
                        intent_fd,
                        readiness_fd,
                        intent_identity,
                        readiness_identity,
                    ) = _open_coordination_files(runtime_root, self._data_identity)
                except Exception:
                    os.close(runtime_binding_fd)
                    os.close(runtime_fd)
                    raise
                state = _VolumeSyncGateState(
                    self.path,
                    self._data_identity,
                    runtime_root,
                    runtime_fd,
                    runtime_binding_fd,
                    runtime_binding_identity,
                    anchor_fd,
                    intent_fd,
                    readiness_fd,
                    intent_identity,
                    readiness_identity,
                )
                _SYNC_GATE_REGISTRY[self._key] = state
            else:
                os.close(runtime_binding_fd)
                os.close(runtime_fd)
                if state.data_identity != self._data_identity:
                    raise IntakeError("mail data directory identity drift")
                state.references += 1
            self._state = state

    @staticmethod
    def _set_state(
        state: _VolumeSyncGateState,
        *,
        mode: str | None = None,
        failed: bool | None = None,
    ) -> None:
        with state.metadata_lock:
            if mode is not None:
                state.mode = mode
            if failed is not None:
                state.failed = failed

    @staticmethod
    def _is_contended(error: OSError) -> bool:
        return error.errno in {errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK}

    def _usable_state(self) -> _VolumeSyncGateState:
        if _mail_runtime_is_inherited():
            raise IntakeError(_FORKED_MAIL_RUNTIME_ERROR)
        if self._closed:
            raise IntakeError("mail sync gate is closed")
        state = self._state
        if state.pid != os.getpid():
            raise IntakeError("mail sync gate cannot be reused after fork")
        with state.metadata_lock:
            if state.failed:
                raise IntakeError("mail sync gate is unavailable")
        try:
            _validate_data_directory_identity(state.root, state.data_identity)
            _validate_directory_fd(
                state.runtime_root, state.runtime_fd, label="mail sync runtime"
            )
            binding_current = os.lstat(
                state.root / _SYNC_GATE_RUNTIME_BINDING_FILE
            )
            if (
                _validate_owned_regular_descriptor(
                    state.runtime_binding_fd,
                    binding_current,
                    label="mail sync runtime binding",
                )
                != state.runtime_binding_identity
            ):
                raise IntakeError("mail sync runtime binding identity drift")
            runtime_identity = _descriptor_identity(state.runtime_fd)
            expected_binding = (
                f"factory-mail-runtime-v1\n{runtime_identity[0]}:{runtime_identity[1]}\n"
            ).encode("ascii")
            os.lseek(state.runtime_binding_fd, 0, os.SEEK_SET)
            if not hmac.compare_digest(
                os.read(state.runtime_binding_fd, len(expected_binding) + 1),
                expected_binding,
            ):
                raise IntakeError("mail sync runtime directory identity drift")
            _validate_gate_file(
                state.runtime_root / _SYNC_GATE_ANCHOR_FILE,
                state.anchor_fd,
                label="mail sync coordination anchor",
            )
            _validate_gate_file(
                state.runtime_root / _SYNC_GATE_INTENT_FILE,
                state.intent_fd,
                label="mail sync gate intent",
            )
            _validate_gate_file(
                state.runtime_root / _SYNC_GATE_READINESS_FILE,
                state.readiness_fd,
                label="mail sync gate readiness lease",
            )
            expected_anchor = _coordination_anchor_bytes(
                state.data_identity,
                state.intent_identity,
                state.readiness_identity,
            )
            os.lseek(state.anchor_fd, 0, os.SEEK_SET)
            actual_anchor = os.read(state.anchor_fd, len(expected_anchor) + 1)
            if (
                _descriptor_identity(state.intent_fd) != state.intent_identity
                or _descriptor_identity(state.readiness_fd) != state.readiness_identity
                or not hmac.compare_digest(actual_anchor, expected_anchor)
            ):
                raise IntakeError("mail sync coordination anchor identity drift")
        except (IntakeError, OSError) as error:
            self._set_state(state, mode="error", failed=True)
            if isinstance(error, IntakeError):
                raise
            raise IntakeError("mail sync coordination anchor validation failed") from error
        return state

    def _unlock(self, descriptor: int, state: _VolumeSyncGateState) -> None:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
        except OSError as error:
            self._set_state(state, mode="error", failed=True)
            raise IntakeError("mail sync gate release failed") from error

    @contextmanager
    def _lease(self, mode: str, *, blocking: bool = False) -> Iterator[bool]:
        if mode not in {"exclusive", "shared"}:
            raise IntakeError("mail sync gate mode is invalid")
        if _mail_runtime_is_inherited():
            raise IntakeError(_FORKED_MAIL_RUNTIME_ERROR)
        if self._closed:
            raise IntakeError("mail sync gate is closed")
        state = self._state
        thread_id = threading.get_ident()
        nested = False
        with state.metadata_lock:
            if (
                state.lease_owner_thread == thread_id
                and state.lease_owner_gate == id(self)
            ):
                if state.lease_mode == "shared" and mode == "exclusive":
                    raise IntakeError("mail sync gate cannot upgrade a shared lease")
                state.lease_depth += 1
                nested = True
            elif state.lease_owner_thread == thread_id and blocking:
                raise IntakeError(
                    "mail sync gate cannot block through a different store in one thread"
                )
        if nested:
            nested_error: IntakeError | None = None
            try:
                self._usable_state()
                yield True
            finally:
                try:
                    self._usable_state()
                except IntakeError as error:
                    nested_error = error
                with state.metadata_lock:
                    state.lease_depth -= 1
                    if state.lease_depth < 1:
                        state.failed = True
                        state.mode = "error"
                        nested_error = nested_error or IntakeError(
                            "mail sync gate lease state is inconsistent"
                        )
                if nested_error is not None:
                    raise nested_error
            return

        if not state.operation_lock.acquire(blocking=blocking):
            yield False
            return

        intent_acquired = False
        readiness_acquired = False
        acquired = False
        try:
            self._set_state(state, mode=f"acquiring-{mode}")
            state = self._usable_state()
            if mode == "exclusive":
                operation = fcntl.LOCK_EX
                if not blocking:
                    operation |= fcntl.LOCK_NB
                try:
                    fcntl.flock(state.intent_fd, operation)
                except OSError as error:
                    if not self._is_contended(error):
                        self._set_state(state, mode="error", failed=True)
                        raise IntakeError("mail sync gate intent acquisition failed") from error
                else:
                    intent_acquired = True
                if not intent_acquired:
                    yield False
                    return
                # With intent held, no second exclusive operation can reach this
                # blocking call; only a response-held shared snapshot can block it.
                try:
                    fcntl.flock(state.readiness_fd, fcntl.LOCK_EX)
                except OSError as error:
                    self._set_state(state, mode="error", failed=True)
                    raise IntakeError("mail readiness lease acquisition failed") from error
                readiness_acquired = True
            elif blocking:
                try:
                    fcntl.flock(state.intent_fd, fcntl.LOCK_SH)
                except OSError as error:
                    self._set_state(state, mode="error", failed=True)
                    raise IntakeError("mail sync gate intent acquisition failed") from error
                intent_acquired = True
                try:
                    fcntl.flock(state.readiness_fd, fcntl.LOCK_SH)
                except OSError as error:
                    self._set_state(state, mode="error", failed=True)
                    raise IntakeError("mail readiness lease acquisition failed") from error
                readiness_acquired = True
                self._unlock(state.intent_fd, state)
                intent_acquired = False
            else:
                try:
                    fcntl.flock(state.readiness_fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
                except OSError as error:
                    if not self._is_contended(error):
                        self._set_state(state, mode="error", failed=True)
                        raise IntakeError("mail readiness lease acquisition failed") from error
                    yield False
                    return
                readiness_acquired = True
                try:
                    # A snapshot which loses this race started after operation
                    # intent; release its lease so it cannot extend the handoff.
                    fcntl.flock(state.intent_fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
                except OSError as error:
                    if not self._is_contended(error):
                        self._set_state(state, mode="error", failed=True)
                        raise IntakeError("mail sync gate intent probe failed") from error
                    yield False
                    return
                else:
                    self._unlock(state.intent_fd, state)
            self._usable_state()
            with state.metadata_lock:
                state.mode = mode
                state.lease_owner_thread = thread_id
                state.lease_owner_gate = id(self)
                state.lease_mode = mode
                state.lease_depth = 1
            acquired = True
            yield True
        finally:
            release_error: IntakeError | None = None
            if acquired:
                try:
                    self._usable_state()
                except IntakeError as error:
                    release_error = error
            if readiness_acquired:
                try:
                    self._unlock(state.readiness_fd, state)
                except IntakeError as error:
                    release_error = error
            if intent_acquired:
                try:
                    self._unlock(state.intent_fd, state)
                except IntakeError as error:
                    release_error = error
            if acquired:
                with state.metadata_lock:
                    if (
                        state.lease_owner_thread != thread_id
                        or state.lease_owner_gate != id(self)
                        or state.lease_depth != 1
                    ):
                        state.failed = True
                        state.mode = "error"
                        release_error = release_error or IntakeError(
                            "mail sync gate lease state is inconsistent"
                        )
                    state.lease_owner_thread = None
                    state.lease_owner_gate = None
                    state.lease_mode = None
                    state.lease_depth = 0
            if not state.failed:
                self._set_state(state, mode="idle")
            state.operation_lock.release()
            if release_error is not None and acquired:
                raise release_error

    @contextmanager
    def exclusive(self) -> Iterator[bool]:
        with self._lease("exclusive", blocking=False) as acquired:
            yield acquired

    @contextmanager
    def shutdown(self) -> Iterator[bool]:
        """Exclude local users while the publication lease serializes teardown."""
        if _mail_runtime_is_inherited():
            raise IntakeError(_FORKED_MAIL_RUNTIME_ERROR)
        state = self._state
        thread_id = threading.get_ident()
        with state.metadata_lock:
            if state.lease_owner_thread == thread_id:
                raise IntakeError("cannot close an active mail sync gate")
        if not state.operation_lock.acquire(blocking=False):
            yield False
            return
        try:
            yield True
        finally:
            state.operation_lock.release()

    @contextmanager
    def snapshot(self) -> Iterator[bool]:
        with self._lease("shared", blocking=False) as acquired:
            yield acquired

    @contextmanager
    def guarded(self, mode: str) -> Iterator[bool]:
        with self._lease(mode, blocking=True) as acquired:
            yield acquired

    def sync_in_progress(self) -> bool:
        if _mail_runtime_is_inherited():
            raise IntakeError(_FORKED_MAIL_RUNTIME_ERROR)
        if self._closed:
            return True
        state = self._state
        if not state.operation_lock.acquire(blocking=False):
            with state.metadata_lock:
                return state.mode != "shared"
        intent_acquired = False
        try:
            state = self._usable_state()
            self._set_state(state, mode="probing")
            try:
                fcntl.flock(state.intent_fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except OSError as error:
                if self._is_contended(error):
                    return True
                self._set_state(state, mode="error", failed=True)
                return True
            intent_acquired = True
            self._usable_state()
            return False
        except IntakeError:
            self._set_state(state, mode="error", failed=True)
            return True
        finally:
            if intent_acquired:
                try:
                    self._unlock(state.intent_fd, state)
                except IntakeError:
                    pass
            if not state.failed:
                self._set_state(state, mode="idle")
            state.operation_lock.release()

    def close(self) -> None:
        if _mail_runtime_is_inherited():
            raise IntakeError(_FORKED_MAIL_RUNTIME_ERROR)
        if self._closed:
            return
        state = self._state
        if state.pid != os.getpid():
            for descriptor in (
                state.readiness_fd,
                state.intent_fd,
                state.anchor_fd,
                state.runtime_fd,
                state.runtime_binding_fd,
            ):
                if descriptor >= 0:
                    try:
                        os.close(descriptor)
                    except OSError:
                        pass
            state.fd = -1
            state.readiness_fd = -1
            state.intent_fd = -1
            state.anchor_fd = -1
            state.runtime_fd = -1
            state.runtime_binding_fd = -1
            self._closed = True
            return
        with _SYNC_GATE_REGISTRY_LOCK:
            if state.references > 1:
                state.references -= 1
                self._closed = True
                return
            if not state.operation_lock.acquire(blocking=False):
                raise IntakeError("cannot close an active mail sync gate")
            try:
                for descriptor in (
                    state.readiness_fd,
                    state.intent_fd,
                    state.anchor_fd,
                    state.runtime_fd,
                    state.runtime_binding_fd,
                ):
                    os.close(descriptor)
                state.references = 0
                state.fd = -1
                state.readiness_fd = -1
                state.intent_fd = -1
                state.anchor_fd = -1
                state.runtime_fd = -1
                state.runtime_binding_fd = -1
                _SYNC_GATE_REGISTRY.pop(self._key, None)
                self._closed = True
            except OSError as error:
                self._set_state(state, mode="error", failed=True)
                raise IntakeError("mail sync gate close failed") from error
            finally:
                state.operation_lock.release()


class _ForkAwareRuntimeLock:
    """Pair a local reentrant lock with the stable interprocess lease."""

    def __init__(self, store: MailStore, mode: str) -> None:
        self._store = store
        self._mode = mode
        self._lock = threading.RLock()
        self._local = threading.local()

    def acquire(self, *args: object, **kwargs: object) -> bool:
        self._store._assert_runtime_usable()
        lease = self._store.sync_gate.guarded(self._mode)
        acquired = bool(lease.__enter__())
        if not acquired:
            lease.__exit__(None, None, None)
            return False
        try:
            local_acquired = self._lock.acquire(*args, **kwargs)
        except BaseException as error:
            lease.__exit__(type(error), error, error.__traceback__)
            raise
        if not local_acquired:
            lease.__exit__(None, None, None)
            return False
        stack = getattr(self._local, "leases", None)
        if stack is None:
            stack = []
            self._local.leases = stack
        stack.append(lease)
        return True

    def release(self) -> None:
        self._store._assert_runtime_usable(validate_data_directory=False)
        stack = getattr(self._local, "leases", None)
        if not stack:
            raise RuntimeError("cannot release an un-acquired mail runtime lock")
        lease = stack.pop()
        self._lock.release()
        lease.__exit__(None, None, None)

    def __enter__(self) -> _ForkAwareRuntimeLock:
        self.acquire()
        return self

    def __exit__(self, *args: object) -> None:
        self.release()


class _GuardedSQLiteConnection:
    """Reject any inherited SQLite handle before it can be touched after fork."""

    def __init__(self, store: MailStore, connection: sqlite3.Connection) -> None:
        object.__setattr__(self, "_store", store)
        object.__setattr__(self, "_connection", connection)

    def __getattr__(self, name: str) -> object:
        self._store._assert_runtime_usable()
        return getattr(self._connection, name)

    def close(self) -> None:
        self._store._assert_runtime_usable(validate_data_directory=False)
        self._connection.close()

    def __setattr__(self, name: str, value: object) -> None:
        self._store._assert_runtime_usable()
        setattr(self._connection, name, value)

    def __enter__(self) -> _GuardedSQLiteConnection:
        self._store._assert_runtime_usable()
        self._connection.__enter__()
        return self

    def __exit__(self, *args: object) -> bool | None:
        self._store._assert_runtime_usable()
        return self._connection.__exit__(*args)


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
    error: str | None = None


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

    @staticmethod
    def _token_fingerprint(value: str) -> str:
        return hashlib.sha256(value.encode("utf-8")).hexdigest()

    @staticmethod
    def _valid_history_id(value: object) -> bool:
        return (
            isinstance(value, str)
            and re.fullmatch(r"[1-9][0-9]*", value) is not None
        )

    @staticmethod
    def _collection(
        payload: dict[str, object], key: str, context: str
    ) -> list[object]:
        if key not in payload:
            return []
        value = payload[key]
        if not isinstance(value, list):
            raise ProviderError(f"{context} {key} collection is malformed")
        return value

    @staticmethod
    def _label_ids(value: object, context: str, *, required: bool) -> set[str]:
        if value is None and not required:
            return set()
        if not isinstance(value, list) or not all(
            isinstance(item, str) and 1 <= len(item) <= 128 for item in value
        ):
            raise ProviderError(f"{context} labelIds collection is malformed")
        return set(value)

    @classmethod
    def _message_ref(
        cls,
        value: object,
        context: str,
        *,
        require_labels: bool = False,
    ) -> tuple[str, set[str]]:
        if not isinstance(value, dict):
            raise ProviderError(f"{context} message is malformed")
        message_id = value.get("id")
        if not isinstance(message_id, str) or not 1 <= len(message_id) <= 512:
            raise ProviderError(f"{context} message id is malformed")
        labels = cls._label_ids(
            value.get("labelIds"), context, required=require_labels
        )
        return message_id, labels

    @classmethod
    def _full_message_ids(cls, payload: dict[str, object]) -> list[str]:
        message_ids: list[str] = []
        seen: set[str] = set()
        for index, item in enumerate(cls._collection(payload, "messages", "Gmail full")):
            message_id, _ = cls._message_ref(item, f"Gmail full messages[{index}]")
            if message_id not in seen:
                seen.add(message_id)
                message_ids.append(message_id)
        return message_ids

    @classmethod
    def _history_message_ids(cls, payload: dict[str, object]) -> list[str]:
        message_ids: list[str] = []
        seen: set[str] = set()
        collection_kinds = (
            "messages",
            "messagesAdded",
            "messagesDeleted",
            "labelsAdded",
            "labelsRemoved",
        )
        for event_index, event in enumerate(
            cls._collection(payload, "history", "Gmail history")
        ):
            if not isinstance(event, dict):
                raise ProviderError(f"Gmail history[{event_index}] is malformed")
            event_id = event.get("id")
            if event_id is not None and (
                not isinstance(event_id, str) or not event_id.isdigit()
            ):
                raise ProviderError(f"Gmail history[{event_index}] id is malformed")
            for kind in collection_kinds:
                for item_index, item in enumerate(
                    cls._collection(event, kind, f"Gmail history[{event_index}]")
                ):
                    context = f"Gmail history[{event_index}].{kind}[{item_index}]"
                    if kind == "messages":
                        message_id, _ = cls._message_ref(item, context)
                        labels: set[str] = set()
                    else:
                        if not isinstance(item, dict):
                            raise ProviderError(f"{context} is malformed")
                        message_id, message_labels = cls._message_ref(
                            item.get("message"),
                            context,
                            require_labels=kind == "messagesAdded",
                        )
                        labels = (
                            cls._label_ids(
                                item.get("labelIds"), context, required=True
                            )
                            if kind in {"labelsAdded", "labelsRemoved"}
                            else message_labels
                        )
                    active_evidence = kind == "messagesAdded" or (
                        kind == "labelsAdded" and "INBOX" in labels
                    )
                    if active_evidence and message_id not in seen:
                        seen.add(message_id)
                        message_ids.append(message_id)
        return message_ids

    @staticmethod
    def _page_token(payload: dict[str, object]) -> str | None:
        value = payload.get("nextPageToken")
        if value is None:
            return None
        if not isinstance(value, str) or not 1 <= len(value) <= 4_096:
            raise ProviderError("Gmail returned an invalid page token")
        return value

    @classmethod
    def _append_fingerprint(
        cls, values: list[str], material: str
    ) -> tuple[list[str], bool]:
        fingerprint = cls._token_fingerprint(material)
        if fingerprint in values:
            return values, True
        return ([*values, fingerprint][-GMAIL_MAX_TOKEN_FINGERPRINTS:], False)

    @staticmethod
    def _cursor_state(
        generation: str,
        mode: str,
        history_id: str,
        *,
        bootstrap_complete: bool,
        pending: list[str] | None = None,
        page_token: str | None = None,
        complete_history_id: str | None = None,
        restart_count: int = 0,
        page_count: int = 0,
        evidence_count: int = 0,
        page_token_fingerprints: list[str] | None = None,
        restart_fingerprints: list[str] | None = None,
        first_page_fingerprints: list[str] | None = None,
        no_progress_replay: bool = False,
        last_error: str | None = None,
    ) -> str:
        state: dict[str, object] = {
            "version": GMAIL_CURSOR_VERSION,
            "mailPolicy": GMAIL_MAIL_POLICY,
            "generation": generation,
            "mode": mode,
            "bootstrapComplete": bootstrap_complete,
            "historyId": history_id,
            "restartCount": restart_count,
            "pageCount": page_count,
            "evidenceCount": evidence_count,
        }
        if pending:
            state["pending"] = pending
        if page_token:
            state["pageToken"] = page_token
        if complete_history_id:
            state["completeHistoryId"] = complete_history_id
        if page_token_fingerprints:
            state["pageTokenFingerprints"] = page_token_fingerprints
        if restart_fingerprints:
            state["restartFingerprints"] = restart_fingerprints
        if first_page_fingerprints:
            state["firstPageFingerprints"] = first_page_fingerprints
        if no_progress_replay:
            state["noProgressReplay"] = True
        if last_error:
            state["lastError"] = last_error[:300]
        return _canonical_json(state).decode("utf-8").strip()

    @classmethod
    def _completed_state(cls, generation: str, history_id: str) -> str:
        return cls._cursor_state(
            generation,
            "history",
            history_id,
            bootstrap_complete=True,
        )

    @staticmethod
    def _progress(state: dict[str, object]) -> dict[str, object]:
        return {
            "restart_count": int(state.get("restartCount") or 0),
            "page_count": int(state.get("pageCount") or 0),
            "evidence_count": int(state.get("evidenceCount") or 0),
            "page_token_fingerprints": list(
                state.get("pageTokenFingerprints", [])
            ),
            "restart_fingerprints": list(state.get("restartFingerprints", [])),
            "first_page_fingerprints": list(
                state.get("firstPageFingerprints", [])
            ),
        }

    def _profile_history_id(self) -> str:
        profile = self._get("profile")
        history_id = profile.get("historyId")
        if not self._valid_history_id(history_id):
            raise ProviderError("Gmail profile omitted historyId")
        assert isinstance(history_id, str)
        return history_id

    def _restart_batch(
        self,
        state: dict[str, object],
        reason: str,
        *,
        failed_token: str | None = None,
    ) -> ProviderBatch:
        restart_count = int(state.get("restartCount") or 0) + 1
        restart_fingerprints = list(state.get("restartFingerprints", []))
        fingerprint_material = failed_token or reason
        restart_fingerprints, _ = self._append_fingerprint(
            restart_fingerprints, fingerprint_material
        )
        history_id = self._profile_history_id()
        generation = uuid.uuid4().hex
        first_page_fingerprints = list(state.get("firstPageFingerprints", []))
        if restart_count >= GMAIL_MAX_RECOVERY_RESTARTS:
            error = (
                f"Gmail sync unhealthy after {restart_count} reconciliation restarts: "
                f"{reason}; operator reset required"
            )
            cursor = self._cursor_state(
                generation,
                "unhealthy",
                history_id,
                bootstrap_complete=False,
                restart_count=restart_count,
                restart_fingerprints=restart_fingerprints,
                first_page_fingerprints=first_page_fingerprints,
                last_error=error,
            )
            return ProviderBatch("unhealthy", cursor, [], error)
        error = (
            f"Gmail reconciliation restart {restart_count}/"
            f"{GMAIL_MAX_RECOVERY_RESTARTS}: {reason}"
        )
        cursor = self._cursor_state(
            generation,
            "full",
            history_id,
            bootstrap_complete=False,
            restart_count=restart_count,
            restart_fingerprints=restart_fingerprints,
            first_page_fingerprints=first_page_fingerprints,
        )
        return ProviderBatch("recovery", cursor, [], error)

    def _start_full(self) -> ProviderBatch:
        state = {
            "generation": uuid.uuid4().hex,
            "mode": "full",
            "historyId": self._profile_history_id(),
            "bootstrapComplete": False,
            "restartCount": 0,
            "pageCount": 0,
            "evidenceCount": 0,
            "pageTokenFingerprints": [],
            "restartFingerprints": [],
            "firstPageFingerprints": [],
        }
        return self._full(state)

    def _drain_pending(self, state: dict[str, object]) -> ProviderBatch:
        pending_ids = list(state.get("pending", []))
        selected = pending_ids[: self.config.max_results]
        remaining = pending_ids[self.config.max_results :]
        messages = [self._raw_message(message_id)[0] for message_id in selected]
        generation = str(state["generation"])
        history_id = str(state["historyId"])
        mode = str(state["mode"])
        page_token = state.get("pageToken")
        complete_history_id = state.get("completeHistoryId")
        progress = self._progress(state)
        no_progress_replay = bool(state.get("noProgressReplay"))
        progress["evidence_count"] = int(progress["evidence_count"]) + len(selected)
        if remaining or page_token:
            cursor = self._cursor_state(
                generation,
                mode,
                history_id,
                bootstrap_complete=mode == "history",
                pending=remaining,
                page_token=str(page_token) if page_token is not None else None,
                complete_history_id=(
                    str(complete_history_id)
                    if complete_history_id is not None
                    else None
                ),
                no_progress_replay=no_progress_replay,
                **progress,
            )
        else:
            cursor = self._completed_state(
                generation,
                str(complete_history_id or history_id),
            )
        error = None
        if no_progress_replay and (remaining or page_token):
            error = (
                "Gmail reconciliation is draining a replayed first page; "
                "continuation retained"
            )
        return ProviderBatch("pending", cursor, messages, error)

    def _full(self, state: dict[str, object]) -> ProviderBatch:
        history_id = str(state["historyId"])
        generation = str(state["generation"])
        page_token_value = state.get("pageToken")
        page_token = str(page_token_value) if page_token_value is not None else None
        # Historical reconciliation scans All Mail; incremental history activates INBOX evidence.
        query = {"maxResults": str(self.config.max_results)}
        if page_token:
            query["pageToken"] = page_token
        try:
            payload = self._get("messages", query)
        except ProviderError as error:
            if page_token and error.status in {400, 404, 410}:
                return self._restart_batch(
                    state,
                    f"full continuation returned HTTP {error.status}",
                    failed_token=page_token,
                )
            raise
        message_ids = self._full_message_ids(payload)
        if len(message_ids) > GMAIL_MAX_PENDING_MESSAGES:
            return self._restart_batch(
                state,
                "full page exceeded the bounded evidence queue",
                failed_token=page_token,
            )
        progress = self._progress(state)
        repeated_first_page = False
        if int(progress["page_count"]) == 0:
            first_page_fingerprints = list(progress["first_page_fingerprints"])
            page_material = "full-first-page\0" + "\0".join(sorted(message_ids))
            first_page_fingerprints, repeated_first_page = self._append_fingerprint(
                first_page_fingerprints, page_material
            )
            progress["first_page_fingerprints"] = first_page_fingerprints
        page_count = int(progress["page_count"]) + 1
        if page_count > GMAIL_MAX_PAGES_PER_GENERATION:
            return self._restart_batch(
                state,
                "full pagination exceeded the bounded page limit",
                failed_token=page_token,
            )
        next_page = self._page_token(payload)
        page_fingerprints = list(progress["page_token_fingerprints"])
        if next_page:
            page_fingerprints, cyclic = self._append_fingerprint(
                page_fingerprints, next_page
            )
            if cyclic:
                return self._restart_batch(
                    state,
                    "full pagination returned a cyclic continuation token",
                    failed_token=next_page,
                )
        selected = message_ids[: self.config.max_results]
        remaining = message_ids[self.config.max_results :]
        messages = [self._raw_message(message_id)[0] for message_id in selected]
        progress["page_count"] = page_count
        progress["evidence_count"] = int(progress["evidence_count"]) + len(selected)
        progress["page_token_fingerprints"] = page_fingerprints
        if remaining or next_page:
            cursor = self._cursor_state(
                generation,
                "full",
                history_id,
                bootstrap_complete=False,
                pending=remaining,
                page_token=next_page,
                complete_history_id=history_id if remaining and not next_page else None,
                no_progress_replay=repeated_first_page,
                **progress,
            )
        else:
            cursor = self._completed_state(generation, history_id)
        no_progress_error = None
        if repeated_first_page and (remaining or next_page):
            no_progress_error = (
                "Gmail reconciliation replayed a previously completed first page; "
                "continuation retained"
            )
        return ProviderBatch("full", cursor, messages, no_progress_error)

    @classmethod
    def _parse_cursor(cls, cursor: str) -> dict[str, object] | None:
        try:
            state = json.loads(cursor)
        except json.JSONDecodeError:
            return None
        if not isinstance(state, dict) or state.get("version") != GMAIL_CURSOR_VERSION:
            return None
        if state.get("mailPolicy") != GMAIL_MAIL_POLICY:
            return None
        required_fields = {
            "version",
            "mailPolicy",
            "generation",
            "mode",
            "bootstrapComplete",
            "historyId",
            "restartCount",
            "pageCount",
            "evidenceCount",
        }
        optional_fields = {
            "pending",
            "pageToken",
            "completeHistoryId",
            "pageTokenFingerprints",
            "restartFingerprints",
            "firstPageFingerprints",
            "noProgressReplay",
            "lastError",
        }
        fields = set(state)
        if not required_fields.issubset(fields) or not fields.issubset(
            required_fields | optional_fields
        ):
            raise ProviderError("stored Gmail cursor fields are invalid")
        canonical = _canonical_json(state).decode("utf-8").strip()
        if cursor != canonical:
            raise ProviderError("stored Gmail cursor serialization is not canonical")
        if (
            type(state["version"]) is not int
            or state["version"] != GMAIL_CURSOR_VERSION
        ):
            raise ProviderError("stored Gmail cursor version is invalid")
        if (
            not isinstance(state["mailPolicy"], str)
            or state["mailPolicy"] != GMAIL_MAIL_POLICY
        ):
            raise ProviderError("stored Gmail mail policy is invalid")
        generation = state.get("generation")
        history_id = state.get("historyId")
        mode = state.get("mode")
        bootstrap_complete = state.get("bootstrapComplete")
        if not isinstance(generation, str) or re.fullmatch(r"[0-9a-f]{32}", generation) is None:
            raise ProviderError("stored Gmail generation is invalid")
        if not cls._valid_history_id(history_id):
            raise ProviderError("stored Gmail historyId is invalid")
        if (
            mode not in {"full", "history", "unhealthy"}
            or type(bootstrap_complete) is not bool
        ):
            raise ProviderError("stored Gmail cursor state is invalid")
        if bootstrap_complete != (mode == "history"):
            raise ProviderError("stored Gmail bootstrap state is inconsistent")
        page_token = state.get("pageToken")
        if page_token is not None and (
            not isinstance(page_token, str) or not 1 <= len(page_token) <= 4_096
        ):
            raise ProviderError("stored Gmail history page token is invalid")
        pending = state.get("pending", [])
        if (
            not isinstance(pending, list)
            or len(pending) > GMAIL_MAX_PENDING_MESSAGES
            or not all(isinstance(item, str) and 1 <= len(item) <= 512 for item in pending)
            or len(set(pending)) != len(pending)
        ):
            raise ProviderError("stored Gmail pending queue is invalid")
        complete_history_id = state.get("completeHistoryId")
        if complete_history_id is not None and not cls._valid_history_id(
            complete_history_id
        ):
            raise ProviderError("stored Gmail completion historyId is invalid")
        counters = {
            "restartCount": GMAIL_MAX_RECOVERY_RESTARTS,
            "pageCount": GMAIL_MAX_PAGES_PER_GENERATION,
            "evidenceCount": 1_000_000_000,
        }
        for key, maximum in counters.items():
            value = state[key]
            if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= maximum:
                raise ProviderError(f"stored Gmail {key} is invalid")
        for key in (
            "pageTokenFingerprints",
            "restartFingerprints",
            "firstPageFingerprints",
        ):
            values = state.get(key, [])
            if (
                not isinstance(values, list)
                or len(values) > GMAIL_MAX_TOKEN_FINGERPRINTS
                or not all(
                    isinstance(value, str)
                    and re.fullmatch(r"[0-9a-f]{64}", value) is not None
                    for value in values
                )
                or len(set(values)) != len(values)
            ):
                raise ProviderError(f"stored Gmail {key} is invalid")
        if page_token and cls._token_fingerprint(page_token) not in state.get(
            "pageTokenFingerprints", []
        ):
            raise ProviderError("stored Gmail page token fingerprint is missing")
        if mode == "full" and page_token is None and not pending and state["pageCount"] != 0:
            raise ProviderError("stored Gmail full cursor has no resumable work")
        if mode == "unhealthy":
            last_error = state.get("lastError")
            if (
                pending
                or page_token
                or state["restartCount"] < GMAIL_MAX_RECOVERY_RESTARTS
                or not isinstance(last_error, str)
                or not 1 <= len(last_error) <= 300
            ):
                raise ProviderError("stored Gmail unhealthy state is invalid")
        no_progress_replay = state.get("noProgressReplay", False)
        if not isinstance(no_progress_replay, bool) or (
            no_progress_replay and (mode != "full" or state["restartCount"] < 1)
        ):
            raise ProviderError("stored Gmail no-progress state is invalid")
        return state

    @classmethod
    def cursor_is_drained(cls, cursor: str) -> bool:
        try:
            state = cls._parse_cursor(cursor)
        except ProviderError:
            return False
        if state is None:
            return False
        canonical_fields = {
            "version",
            "mailPolicy",
            "generation",
            "mode",
            "bootstrapComplete",
            "historyId",
            "restartCount",
            "pageCount",
            "evidenceCount",
        }
        return (
            set(state) == canonical_fields
            and state["mode"] == "history"
            and state["bootstrapComplete"] is True
            and state["restartCount"] == 0
            and state["pageCount"] == 0
            and state["evidenceCount"] == 0
        )

    def fetch(self, cursor: str | None) -> ProviderBatch:
        state = self._parse_cursor(cursor) if cursor else None
        if state is None:
            return self._start_full()
        if state["mode"] == "unhealthy":
            raise ProviderError(str(state["lastError"]))
        if state.get("pending"):
            return self._drain_pending(state)
        if state["mode"] == "full":
            return self._full(state)
        generation = str(state["generation"])
        history_cursor = str(state["historyId"])
        page_token_value = state.get("pageToken")
        page_token = str(page_token_value) if page_token_value is not None else None
        try:
            query = {
                "startHistoryId": history_cursor,
                "maxResults": str(self.config.max_results),
            }
            if page_token:
                query["pageToken"] = page_token
            payload = self._get("history", query)
        except ProviderError as error:
            if error.status in {400, 404, 410}:
                return self._restart_batch(
                    state,
                    f"history continuation returned HTTP {error.status}",
                    failed_token=page_token,
                )
            raise
        response_cursor = payload.get("historyId")
        if (
            not self._valid_history_id(response_cursor)
            or int(response_cursor) < int(history_cursor)
        ):
            raise ProviderError("Gmail history response has an invalid historyId")
        message_ids = self._history_message_ids(payload)
        if len(message_ids) > GMAIL_MAX_PENDING_MESSAGES:
            return self._restart_batch(
                state,
                "history page exceeded the bounded evidence queue",
                failed_token=page_token,
            )
        progress = self._progress(state)
        page_count = int(progress["page_count"]) + 1
        if page_count > GMAIL_MAX_PAGES_PER_GENERATION:
            return self._restart_batch(
                state,
                "history pagination exceeded the bounded page limit",
                failed_token=page_token,
            )
        next_page = self._page_token(payload)
        page_fingerprints = list(progress["page_token_fingerprints"])
        if next_page:
            page_fingerprints, cyclic = self._append_fingerprint(
                page_fingerprints, next_page
            )
            if cyclic:
                return self._restart_batch(
                    state,
                    "history pagination returned a cyclic continuation token",
                    failed_token=next_page,
                )
        selected = message_ids[: self.config.max_results]
        remaining = message_ids[self.config.max_results :]
        messages = [self._raw_message(message_id)[0] for message_id in selected]
        progress["page_count"] = page_count
        progress["evidence_count"] = int(progress["evidence_count"]) + len(selected)
        progress["page_token_fingerprints"] = page_fingerprints
        if remaining or next_page:
            cursor = self._cursor_state(
                generation,
                "history",
                history_cursor,
                bootstrap_complete=True,
                pending=remaining,
                page_token=next_page,
                complete_history_id=response_cursor if remaining and not next_page else None,
                **progress,
            )
        else:
            cursor = self._completed_state(generation, response_cursor)
        return ProviderBatch("partial", cursor, messages)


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


def _existing_mail_data_root(data_dir: str | Path) -> Path:
    configured_root = Path(os.path.abspath(os.fspath(Path(data_dir).expanduser())))
    if configured_root.parent.is_symlink():
        raise IntakeError("mail data parent directory is unsafe")
    resolved_parent = configured_root.parent.resolve(strict=True)
    root = resolved_parent / configured_root.name
    try:
        root_stat = os.lstat(root)
    except OSError as error:
        raise IntakeError("mail data directory is unavailable") from error
    if (
        stat.S_ISLNK(root_stat.st_mode)
        or not stat.S_ISDIR(root_stat.st_mode)
        or root_stat.st_uid != os.geteuid()
        or stat.S_IMODE(root_stat.st_mode) != 0o700
    ):
        raise IntakeError("mail data directory is unsafe")
    return root


class OfflineEvidenceMaintenance:
    """Quiesced evidence-orphan inspection and backup-matched reconciliation."""

    def __init__(
        self,
        data_dir: str | Path,
        *,
        snapshot_copy: bool = False,
        orphan_limits: EvidenceOrphanLimits | None = None,
    ) -> None:
        self.root = _existing_mail_data_root(data_dir)
        self.snapshot_copy = snapshot_copy
        self.limits = orphan_limits or EvidenceOrphanLimits.from_env()
        self._closed = False
        self._data_fd = _open_secure_directory(
            self.root,
            label="offline mail data",
            normalize_permissions=False,
        )
        self._offline_lock_fd = -1
        self._database_fd = -1
        self._db: sqlite3.Connection | None = None
        try:
            data_device = int(os.fstat(self._data_fd).st_dev)
            if snapshot_copy:
                for evidence_root in ("raw", "attachments"):
                    _normalize_legacy_evidence_directory_at(
                        self._data_fd,
                        evidence_root,
                        label=f"legacy {evidence_root} evidence directory",
                        expected_device=data_device,
                    )
            if not snapshot_copy:
                try:
                    (
                        self._offline_lock_fd,
                        _offline_identity,
                        _offline_created,
                    ) = _open_owned_regular_at(
                        self._data_fd,
                        _MAIL_OFFLINE_LOCK_FILE,
                        label="mail offline maintenance lock",
                        create=False,
                    )
                except FileNotFoundError as error:
                    raise IntakeError(
                        "mail offline maintenance lease is absent; "
                        "start the corrected service once before maintenance"
                    ) from error
                try:
                    fcntl.flock(
                        self._offline_lock_fd,
                        fcntl.LOCK_EX | fcntl.LOCK_NB,
                    )
                except OSError as error:
                    if error.errno in {
                        errno.EACCES,
                        errno.EAGAIN,
                        errno.EWOULDBLOCK,
                    }:
                        raise IntakeError(
                            "mail service is active; offline maintenance requires quiescence"
                        ) from error
                    raise IntakeError("mail offline maintenance lease failed") from error

            (
                self._database_fd,
                self._database_identity,
                _database_created,
            ) = _open_owned_regular_at(
                self._data_fd,
                _MAIL_DATABASE_FILE,
                label="offline mail database",
                create=False,
                normalize_legacy_sqlite_mode=snapshot_copy,
                expected_device=data_device,
            )
            database_uri = (
                "file:"
                + quote(str(self.root / _MAIL_DATABASE_FILE), safe="/")
                + "?mode=rw"
            )
            self._db = sqlite3.connect(database_uri, uri=True, timeout=0.1)
            self._db.row_factory = sqlite3.Row
            self._db.execute("PRAGMA busy_timeout = 100")
            self._db.execute("PRAGMA foreign_keys = ON")
            self._db.execute("PRAGMA trusted_schema = OFF")
            try:
                self._db.execute("BEGIN EXCLUSIVE")
            except sqlite3.Error as error:
                raise IntakeError(
                    "mail database is active; offline maintenance requires quiescence"
                ) from error
            integrity = self._db.execute("PRAGMA quick_check").fetchone()
            if integrity is None or integrity[0] != "ok":
                raise IntakeError("mail database quick_check failed")
            self._assert_database_identity()
        except Exception:
            self.close()
            raise

    def _assert_database_identity(self) -> None:
        try:
            current = os.stat(
                _MAIL_DATABASE_FILE,
                dir_fd=self._data_fd,
                follow_symlinks=False,
            )
            actual = _validate_owned_regular_descriptor(
                self._database_fd,
                current,
                label="offline mail database",
            )
        except (IntakeError, OSError) as error:
            if isinstance(error, IntakeError):
                raise
            raise IntakeError("offline mail database validation failed") from error
        if actual != self._database_identity:
            raise IntakeError("offline mail database identity drift")

    @staticmethod
    def _entry_payload(entry: EvidenceOrphanEntry) -> dict[str, object]:
        return {
            "path": entry.relative,
            "kind": entry.kind,
            "size": entry.size,
            "sha256": entry.sha256,
        }

    def inspect(self) -> dict[str, object]:
        if self._closed or self._db is None:
            raise IntakeError("offline evidence maintenance session is closed")
        self._assert_database_identity()
        inventory = _scan_evidence_orphans(
            self._data_fd,
            self._db,
            self.limits,
            include_hashes=True,
        )
        entries = [self._entry_payload(entry) for entry in inventory.entries]
        inventory_digest = hashlib.sha256(_canonical_json(entries)).hexdigest()
        return {
            "format": "factory-mail-orphan-inventory-v1",
            "generatedAt": utc_now(),
            "databaseFingerprintAlgorithm": _MAIL_DATABASE_FINGERPRINT_ALGORITHM,
            "databaseFingerprint": _database_evidence_fingerprint(self._db),
            "inventoryDigest": inventory_digest,
            "evidenceOrphans": _evidence_orphan_status(inventory, self.limits),
            "entries": entries,
        }

    def _open_offline_parent(self, relative: str) -> tuple[int, str]:
        canonical = _canonical_evidence_reference(relative)
        path = Path(canonical)
        parent_fd = os.dup(self._data_fd)
        os.set_inheritable(parent_fd, False)
        directory_flags = _sync_gate_open_flags()
        try:
            for component in path.parts[:-1]:
                child_fd = os.open(component, directory_flags, dir_fd=parent_fd)
                descriptor = os.fstat(child_fd)
                if (
                    not stat.S_ISDIR(descriptor.st_mode)
                    or descriptor.st_uid != os.geteuid()
                    or stat.S_IMODE(descriptor.st_mode) != 0o700
                ):
                    os.close(child_fd)
                    raise IntakeError("offline orphan parent is unsafe")
                os.close(parent_fd)
                parent_fd = child_fd
            return parent_fd, path.parts[-1]
        except OSError as error:
            os.close(parent_fd)
            raise IntakeError("offline orphan parent is unavailable") from error
        except Exception:
            os.close(parent_fd)
            raise

    def _remove_entry(self, entry: dict[str, object]) -> int:
        relative = entry.get("path")
        kind = entry.get("kind")
        size = entry.get("size")
        expected_sha256 = entry.get("sha256")
        if (
            not isinstance(relative, str)
            or kind not in {"hidden", "canonical"}
            or not isinstance(size, int)
            or isinstance(size, bool)
            or size < 0
            or not isinstance(expected_sha256, str)
            or not re.fullmatch(r"[0-9a-f]{64}", expected_sha256)
        ):
            raise IntakeError("backup orphan inventory contains an unsafe entry")
        parent_fd, name = self._open_offline_parent(relative)
        try:
            current = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
            actual_kind = (
                "hidden"
                if name.startswith(_INITIAL_EVIDENCE_ORPHAN_PREFIX)
                else "canonical"
            )
            if (
                actual_kind != kind
                or not stat.S_ISREG(current.st_mode)
                or current.st_uid != os.geteuid()
                or stat.S_IMODE(current.st_mode) != 0o400
                or current.st_nlink != 1
                or current.st_size != size
            ):
                raise IntakeError("offline orphan changed after backup")
            actual_sha256 = _hash_evidence_inventory_leaf(parent_fd, name, current)
            if not hmac.compare_digest(actual_sha256, expected_sha256):
                raise IntakeError("offline orphan bytes changed after backup")
            current_after = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
            if (
                (current_after.st_dev, current_after.st_ino)
                != (current.st_dev, current.st_ino)
                or current_after.st_uid != os.geteuid()
                or stat.S_IMODE(current_after.st_mode) != 0o400
                or current_after.st_nlink != 1
                or current_after.st_size != size
            ):
                raise IntakeError("offline orphan changed before reconcile")
            os.unlink(name, dir_fd=parent_fd)
            os.fsync(parent_fd)
            return size
        except OSError as error:
            raise IntakeError("offline orphan reconciliation failed") from error
        finally:
            os.close(parent_fd)

    def reconcile(self, backup_report: dict[str, object]) -> dict[str, object]:
        if backup_report.get("format") != "factory-mail-orphan-inventory-v1":
            raise IntakeError("backup orphan inventory format is unsupported")
        current = self.inspect()
        for key in (
            "databaseFingerprintAlgorithm",
            "databaseFingerprint",
            "inventoryDigest",
            "entries",
        ):
            if backup_report.get(key) != current.get(key):
                raise IntakeError(
                    "backup orphan inventory does not match the quiesced data volume"
                )
        status_payload = current["evidenceOrphans"]
        if not isinstance(status_payload, dict) or (
            int(status_payload.get("unsafeCount", 0)) > 0
            or int(status_payload.get("missingReferenceCount", 0)) > 0
            or bool(status_payload.get("scanTruncated"))
        ):
            raise IntakeError("unsafe or incomplete orphan inventory cannot be reconciled")
        entries = current["entries"]
        if not isinstance(entries, list):
            raise IntakeError("backup orphan inventory is invalid")
        removed_bytes = 0
        for entry in entries:
            if not isinstance(entry, dict):
                raise IntakeError("backup orphan inventory is invalid")
            removed_bytes += self._remove_entry(entry)
        after = self.inspect()
        return {
            "backupMatched": True,
            "removedCount": len(entries),
            "removedBytes": removed_bytes,
            "before": current,
            "after": after,
        }

    def close(self) -> None:
        if self._closed:
            return
        if self._db is not None:
            try:
                self._db.rollback()
            except sqlite3.Error:
                pass
            self._db.close()
            self._db = None
        if self._database_fd >= 0:
            os.close(self._database_fd)
            self._database_fd = -1
        if self._offline_lock_fd >= 0:
            os.close(self._offline_lock_fd)
            self._offline_lock_fd = -1
        os.close(self._data_fd)
        self._closed = True

    def __enter__(self) -> OfflineEvidenceMaintenance:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()


def inspect_evidence_orphans_offline(
    data_dir: str | Path,
    *,
    snapshot_copy: bool = False,
    orphan_limits: EvidenceOrphanLimits | None = None,
) -> dict[str, object]:
    with OfflineEvidenceMaintenance(
        data_dir,
        snapshot_copy=snapshot_copy,
        orphan_limits=orphan_limits,
    ) as maintenance:
        return maintenance.inspect()


def reconcile_evidence_orphans_offline(
    data_dir: str | Path,
    backup_report: dict[str, object],
    *,
    orphan_limits: EvidenceOrphanLimits | None = None,
) -> dict[str, object]:
    with OfflineEvidenceMaintenance(
        data_dir,
        orphan_limits=orphan_limits,
    ) as maintenance:
        return maintenance.reconcile(backup_report)


@dataclass
class _InitialEvidenceParent:
    components: tuple[str, ...]
    identities: tuple[tuple[int, int], ...]
    fd: int
    closed: bool = False


@dataclass
class _InitialEvidenceMaterialization:
    relative: str
    parent: _InitialEvidenceParent
    leaf_name: str
    identity: tuple[int, int]
    expected_content: bytes
    created: bool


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
    directory = getattr(os, "O_DIRECTORY", None)
    no_follow = getattr(os, "O_NOFOLLOW", None)
    close_on_exec = getattr(os, "O_CLOEXEC", None)
    if not all(isinstance(flag, int) for flag in (directory, no_follow, close_on_exec)):
        raise IntakeError("secure single-host POSIX mail storage is unavailable")
    return os.O_RDONLY | directory | no_follow | close_on_exec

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
        raise IntakeError("mail data parent directory is unsafe")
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
                raise IntakeError("mail data directory is unsafe") from error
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
                    # The configured storage root can be a Docker named-volume
                    # mountpoint, so it need not share its parent's device.
                    or current.st_uid != os.geteuid()
                    or linked.st_uid != os.geteuid()
                    or stat.S_IMODE(current.st_mode) & 0o022
                    or stat.S_IMODE(linked.st_mode) & 0o022
                    or stat.S_IMODE(current.st_mode) & 0o500 != 0o500
                    or stat.S_IMODE(linked.st_mode) & 0o500 != 0o500
                    or os.get_inheritable(target_fd)
                ):
                    raise IntakeError("mail data bootstrap path is unsafe")
                # Docker creates a fresh named-volume mountpoint as 0755 before
                # this process starts. Normalize that trusted, owned leaf before
                # the strict runtime gate requires its 0700 contract.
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


class MailStore:
    def __init__(
        self,
        data_dir: str | Path,
        *,
        orphan_limits: EvidenceOrphanLimits | None = None,
        promotion_fault: Callable[[str, str | None], None] | None = None,
    ) -> None:
        resolved_orphan_limits = orphan_limits or EvidenceOrphanLimits.from_env()
        self._runtime_pid, self._runtime_generation = _register_mail_store_runtime()
        self._closed = False
        self._orphan_limits = resolved_orphan_limits
        self._promotion_fault = promotion_fault
        self._root_fd = -1
        self._root_device = -1
        self._publication_lease_fd = -1
        self._publication_lease_created = False
        self._publication_lease_state: _PublicationLeaseState
        self._constructor_bootstrap_context: object | None = None
        self._constructor_publication_context: object | None = None
        self._close_lock = threading.Lock()
        try:
            # Keep the configured leaf path intact so O_NOFOLLOW can reject it.
            configured_root = Path(
                os.path.abspath(os.fspath(Path(data_dir).expanduser()))
            )
            _bootstrap_mail_root(configured_root)
            configured_parent = configured_root.parent
            if configured_parent.is_symlink():
                raise IntakeError("mail data parent directory is unsafe")
            resolved_parent = configured_parent.resolve(strict=True)
            gate_root = resolved_parent / configured_root.name
            root_stat = os.lstat(gate_root)
            if (
                stat.S_ISLNK(root_stat.st_mode)
                or not stat.S_ISDIR(root_stat.st_mode)
                or root_stat.st_uid != os.geteuid()
            ):
                raise IntakeError("mail data directory is unsafe")
            self.root = gate_root
            data_fd = _open_secure_directory(
                self.root,
                label="mail data",
                normalize_permissions=False,
            )
            self._data_fd = data_fd
            self._data_identity = _validate_directory_fd(
                self.root, self._data_fd, label="mail data"
            )
            self._root_fd = os.dup(self._data_fd)
            os.set_inheritable(self._root_fd, False)
            self._root_device = int(os.fstat(self._root_fd).st_dev)
            self._publication_lease_state = _publication_lease_state(self.root)
            self._constructor_bootstrap_context = self._constructor_bootstrap_lease()
            self._constructor_bootstrap_context.__enter__()  # type: ignore[attr-defined]
            (
                self._publication_lease_fd,
                self._publication_lease_created,
            ) = self._open_publication_lease_file()
            self._constructor_publication_context = self._publication_lease(
                initialize=True
            )
            self._constructor_publication_context.__enter__()  # type: ignore[attr-defined]
            (
                self._offline_lock_fd,
                self._offline_lock_identity,
                _offline_lock_created,
            ) = _open_owned_regular_at(
                self._data_fd,
                _MAIL_OFFLINE_LOCK_FILE,
                label="mail offline maintenance lock",
                create=True,
            )
            try:
                fcntl.flock(
                    self._offline_lock_fd,
                    fcntl.LOCK_SH | fcntl.LOCK_NB,
                )
            except OSError as error:
                if error.errno in {errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK}:
                    raise IntakeError("offline mail evidence maintenance is active") from error
                raise IntakeError("mail offline maintenance lock failed") from error
            self.sync_gate = VolumeSyncGate(self.root, self._data_identity)
            self._lock = _ForkAwareRuntimeLock(self, "exclusive")
            self._read_lock = _ForkAwareRuntimeLock(self, "shared")
            with self.sync_gate.guarded("exclusive") as acquired:
                if not acquired:
                    raise IntakeError("mail database initialization gate failed")
                self._prepare_sqlite_store_file(_MAIL_DATABASE_FILE, create=True)
                for sidecar in _MAIL_DATABASE_SIDECARS:
                    self._prepare_sqlite_store_file(sidecar, create=False)
                (
                    self._database_fd,
                    self._database_identity,
                    _database_created,
                ) = _open_owned_regular_at(
                    self._data_fd,
                    _MAIL_DATABASE_FILE,
                    label="mail database",
                    create=True,
                )
                self._database_open_boundary("descriptor-opened")
                self._database_open_boundary("before-connect")
                database_uri = (
                    "file:"
                    + quote(str(self.root / _MAIL_DATABASE_FILE), safe="/")
                    + "?mode=rw"
                )
                database = sqlite3.connect(
                    database_uri,
                    uri=True,
                    check_same_thread=False,
                    timeout=30,
                )
                try:
                    self._database_open_boundary("after-connect")
                except Exception:
                    database.close()
                    raise
                self._db = _GuardedSQLiteConnection(self, database)
                self._db.row_factory = sqlite3.Row
                self._initialize_database()
            self._constructor_publication_context.__exit__(  # type: ignore[attr-defined]
                None, None, None
            )
            self._constructor_publication_context = None
            self._constructor_bootstrap_context.__exit__(  # type: ignore[attr-defined]
                None, None, None
            )
            self._constructor_bootstrap_context = None
        except BaseException:
            error_info = sys.exc_info()
            publication_context = self._constructor_publication_context
            self._constructor_publication_context = None
            if publication_context is not None:
                try:
                    publication_context.__exit__(*error_info)  # type: ignore[attr-defined]
                except BaseException:
                    pass
            bootstrap_context = self._constructor_bootstrap_context
            self._constructor_bootstrap_context = None
            if bootstrap_context is not None:
                try:
                    bootstrap_context.__exit__(*error_info)  # type: ignore[attr-defined]
                except BaseException:
                    pass
            try:
                if hasattr(self, "_db"):
                    self._db.close()
            finally:
                try:
                    if hasattr(self, "_database_fd"):
                        os.close(self._database_fd)
                finally:
                    try:
                        if hasattr(self, "sync_gate"):
                            self.sync_gate.close()
                    finally:
                        try:
                            if hasattr(self, "_offline_lock_fd"):
                                os.close(self._offline_lock_fd)
                        finally:
                            try:
                                if self._publication_lease_fd >= 0:
                                    os.close(self._publication_lease_fd)
                            finally:
                                try:
                                    if self._root_fd >= 0:
                                        os.close(self._root_fd)
                                finally:
                                    if hasattr(self, "_data_fd"):
                                        os.close(self._data_fd)
                        self._closed = True
                        _release_mail_store_runtime()
            raise

    def _assert_offline_lock_identity(self) -> None:
        try:
            current = os.stat(
                _MAIL_OFFLINE_LOCK_FILE,
                dir_fd=self._data_fd,
                follow_symlinks=False,
            )
            actual = _validate_owned_regular_descriptor(
                self._offline_lock_fd,
                current,
                label="mail offline maintenance lock",
            )
        except (IntakeError, OSError) as error:
            if isinstance(error, IntakeError):
                raise
            raise IntakeError("mail offline maintenance lock validation failed") from error
        if actual != self._offline_lock_identity:
            raise IntakeError("mail offline maintenance lock identity drift")

    def _assert_database_identity(self) -> None:
        try:
            current = os.stat(
                _MAIL_DATABASE_FILE,
                dir_fd=self._data_fd,
                follow_symlinks=False,
            )
            actual = _validate_owned_regular_descriptor(
                self._database_fd, current, label="mail database"
            )
            sidecars = _validate_optional_sqlite_sidecars(self._data_fd)
        except (IntakeError, OSError) as error:
            if isinstance(error, IntakeError):
                raise
            raise IntakeError("mail database identity validation failed") from error
        if actual != self._database_identity:
            raise IntakeError("mail database identity drift")
        expected_sidecars = getattr(self, "_database_sidecar_identities", None)
        if expected_sidecars is not None and sidecars != expected_sidecars:
            raise IntakeError("mail database sidecar identity drift")

    def _database_open_boundary(self, _phase: str) -> None:
        if _phase not in _MAIL_DATABASE_OPEN_BOUNDARIES:
            raise IntakeError("mail database open boundary is invalid")
        _validate_directory_fd(self.root, self._data_fd, label="mail data")
        self._assert_database_identity()

    def _assert_runtime_usable(self, *, validate_data_directory: bool = True) -> None:
        if (
            _mail_runtime_is_inherited()
            or self._runtime_pid != os.getpid()
            or self._runtime_generation != _MAIL_RUNTIME_GENERATION
        ):
            raise IntakeError(_FORKED_MAIL_RUNTIME_ERROR)
        if validate_data_directory and hasattr(self, "_data_identity"):
            actual = _validate_directory_fd(
                self.root, self._data_fd, label="mail data"
            )
            if actual != self._data_identity:
                raise IntakeError("mail data directory identity drift")
            if hasattr(self, "_database_fd"):
                self._assert_database_identity()
            if hasattr(self, "_offline_lock_fd"):
                self._assert_offline_lock_identity()

    def close(self) -> None:
        if self._closed:
            return
        self._assert_runtime_usable(validate_data_directory=False)
        with self._close_lock:
            if self._closed:
                return
            # Constructor normalization and promotion already establish the
            # publication-lease-before-runtime-lock order. Teardown follows that
            # same order so a new opener cannot enter sidecar validation while
            # the prior SQLite connection is unlinking or replacing WAL/SHM.
            with self._publication_shutdown_lease():
                with self._lock._lock:
                    # Keep the SQLite transition behind the runtime gate as
                    # well, while retaining immediate fail-closed behavior when
                    # another operation owns a lease.
                    with self.sync_gate.shutdown() as acquired:
                        if not acquired:
                            raise IntakeError("cannot close an active mail sync gate")
                        self._db.close()
                        os.close(self._database_fd)
                    self.sync_gate.close()
                    os.close(self._offline_lock_fd)
                    self._closed = True
                    _release_mail_store_runtime()
                    os.close(self._root_fd)
                    os.close(self._data_fd)
            os.close(self._publication_lease_fd)

    def _initialize_database(self) -> None:
        last_error: sqlite3.OperationalError | None = None
        with _MIGRATION_LOCK:
            with self._lock:
                for attempt in range(_SQLITE_INIT_RETRIES):
                    try:
                        self._db.execute("PRAGMA busy_timeout = 30000")
                        self._db.execute("PRAGMA recursive_triggers = ON")
                        recursive_triggers = self._db.execute(
                            "PRAGMA recursive_triggers"
                        ).fetchone()
                        if recursive_triggers is None or int(recursive_triggers[0]) != 1:
                            raise IntakeError(
                                "SQLite recursive triggers are required for immutable evidence"
                            )
                        self._db.execute("PRAGMA foreign_keys = ON")
                        self._db.execute("PRAGMA journal_mode = WAL")
                        self._db.execute("PRAGMA synchronous = FULL")
                        self._db.execute("PRAGMA trusted_schema = OFF")
                        self._verify_sqlite_quick_check()
                        self._reject_future_evidence_schema()
                        self._migrate()
                        self._migrate_promotion_schema()
                        self._finalize_integrated_schema()
                        self._reconcile_promotion_publications()
                        self._validate_integrity_state()
                        self._database_sidecar_identities = (
                            _validate_optional_sqlite_sidecars(self._data_fd)
                        )
                        self._assert_database_identity()
                        return
                    except sqlite3.OperationalError as error:
                        if (
                            "locked" not in str(error).lower()
                            or attempt + 1 == _SQLITE_INIT_RETRIES
                        ):
                            raise
                        last_error = error
                        try:
                            self._db.rollback()
                        except sqlite3.Error:
                            pass
                        time.sleep(0.05 * (attempt + 1))
        assert last_error is not None
        raise last_error

    def _migration_boundary(self, _phase: str) -> None:
        self._assert_runtime_usable()

    def _promotion_migration_boundary(self, _phase: str) -> None:
        self._assert_runtime_usable()

    @contextmanager
    def _promotion_schema_transaction(self) -> Iterable[None]:
        self._db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self._promotion_migration_boundary("commit-before")
        except BaseException:
            try:
                self._db.rollback()
            except sqlite3.Error:
                pass
            raise
        else:
            self._db.commit()

    def _require_recognized_schema(self, current_version: int) -> None:
        signature = _sqlite_schema_signature(self._db)
        if current_version == 0 and signature == ((), ()):
            return
        if signature not in _MAIL_RELEASED_SCHEMA_SIGNATURES.get(current_version, ()):
            raise IntakeError(
                f"mail database schema version {current_version} is unrecognized"
            )

    def _validate_integrated_schema(self) -> None:
        actual = _sqlite_schema_sha256(self._db)
        if not any(
            hmac.compare_digest(actual, expected)
            for expected in INTEGRATED_MAIL_SCHEMA_SHA256S
        ):
            raise IntakeError("integrated mail database schema is unrecognized")

    def _finalize_integrated_schema(self) -> None:
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                self._db.execute(
                    f"PRAGMA user_version = {INTEGRATED_MAIL_SCHEMA_VERSION}"
                )
                self._validate_integrated_schema()
            except BaseException:
                try:
                    self._db.rollback()
                except sqlite3.Error:
                    pass
                raise
            else:
                self._db.commit()

    def _reset_empty_legacy_promotion_schema(self, current_version: int) -> bool:
        if current_version != 0 or not hmac.compare_digest(
            _sqlite_schema_sha256(self._db),
            EMPTY_LEGACY_PROMOTION_SCHEMA_SHA256,
        ):
            return False
        self._db.execute("BEGIN IMMEDIATE")
        try:
            for table in ("intake_cases", "promotions"):
                count = int(
                    self._db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                )
                if count:
                    raise IntakeError(
                        "legacy promotion prototype contains data and cannot be reset"
                    )
            self._db.execute("DROP TABLE promotions")
            self._db.execute("DROP TABLE intake_cases")
        except BaseException:
            try:
                self._db.rollback()
            except sqlite3.Error:
                pass
            raise
        else:
            self._db.commit()
        return True

    def _migrate(self) -> None:
        self._assert_publication_lease_held()
        with self._lock:
            current_version = int(self._db.execute("PRAGMA user_version").fetchone()[0])
            if current_version == INTEGRATED_MAIL_SCHEMA_VERSION:
                metadata_exists = self._db.execute(
                    "SELECT 1 FROM sqlite_master "
                    "WHERE type = 'table' AND name = 'schema_metadata'"
                ).fetchone()
                if metadata_exists is not None:
                    evidence_row = self._db.execute(
                        "SELECT value FROM schema_metadata "
                        "WHERE key = 'evidence_schema_version'"
                    ).fetchone()
                    if evidence_row is not None:
                        try:
                            evidence_version = int(str(evidence_row[0]))
                        except ValueError as error:
                            raise IntakeError(
                                "evidence schema version is invalid"
                            ) from error
                        if 0 <= evidence_version < STORE_EVIDENCE_SCHEMA_VERSION:
                            return
                self._validate_integrated_schema()
                return
            if current_version > INTEGRATED_MAIL_SCHEMA_VERSION:
                raise IntakeError(
                    f"mail database schema {current_version} is newer than supported "
                    f"schema {INTEGRATED_MAIL_SCHEMA_VERSION}"
                )
            if current_version not in SUPPORTED_MAIL_SCHEMA_VERSIONS:
                raise IntakeError(
                    f"mail database schema version {current_version} is unsupported"
                )
            if current_version == MAIL_SCHEMA_VERSION:
                actual = _sqlite_schema_sha256(self._db)
                if any(
                    hmac.compare_digest(actual, expected)
                    for expected in INTEGRATED_MAIL_SCHEMA_SHA256S
                ):
                    return
            current_main_schema = current_version == 0 and hmac.compare_digest(
                _sqlite_schema_sha256(self._db),
                CURRENT_MAIN_PROMOTION_SCHEMA_SHA256,
            )
            self._reset_empty_legacy_promotion_schema(current_version)
            if current_main_schema:
                self._db.execute("BEGIN IMMEDIATE")
                try:
                    self._migration_boundary("transaction-begun")
                    _upgrade_schema_material(
                        self._db,
                        current_version,
                        boundary=self._migration_boundary,
                    )
                    self._db.execute(f"PRAGMA user_version = {MAIL_SCHEMA_VERSION}")
                    self._migration_boundary("user-version-set")
                    self._migration_boundary("commit-before")
                except BaseException:
                    try:
                        self._db.rollback()
                    except sqlite3.Error:
                        pass
                    raise
                else:
                    self._db.commit()
                return
            self._require_recognized_schema(current_version)
            self._db.execute("BEGIN IMMEDIATE")
            try:
                self._migration_boundary("transaction-begun")
                _upgrade_schema_material(
                    self._db,
                    current_version,
                    boundary=self._migration_boundary,
                )
                self._db.execute(f"PRAGMA user_version = {MAIL_SCHEMA_VERSION}")
                self._migration_boundary("user-version-set")
                self._require_recognized_schema(MAIL_SCHEMA_VERSION)
                self._migration_boundary("final-schema-validated")
                self._migration_boundary("commit-before")
            except BaseException:
                try:
                    self._db.rollback()
                except sqlite3.Error:
                    pass
                raise
            else:
                self._db.commit()

    def _migrate_promotion_schema(self) -> None:
        self._assert_publication_lease_held()
        with self._lock, self._promotion_schema_transaction():
            self._reject_future_evidence_schema()
            _execute_transactional_script(
                self._db,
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
            self._promotion_migration_boundary("base-schema-created")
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
            self._promotion_migration_boundary("columns-and-indexes-upgraded")
            _execute_transactional_script(
                self._db,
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
            self._promotion_migration_boundary("hardening-schema-created")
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
            self._promotion_migration_boundary("cases-backfilled")
            self._db.execute(
                """
                INSERT INTO schema_metadata (key, value)
                VALUES ('evidence_schema_version', ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """
                ,
                (str(STORE_EVIDENCE_SCHEMA_VERSION),),
            )
            self._promotion_migration_boundary("metadata-updated")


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

    @staticmethod
    def _attachment_spec(
        message_id: str, attachment: ParsedAttachment
    ) -> dict[str, object]:
        stored_name = (
            f"{attachment.ordinal:02d}-{attachment.sha256[:12]}-{attachment.safe_name}"
        )
        relative = f"attachments/{message_id}/{stored_name}"
        attachment_id = str(
            uuid.uuid5(
                uuid.NAMESPACE_URL,
                f"shinrai-factory-attachment:{message_id}:"
                f"{attachment.ordinal}:{attachment.sha256}",
            )
        )
        return {
            "id": attachment_id,
            "message_id": message_id,
            "ordinal": attachment.ordinal,
            "original_name": attachment.original_name,
            "stored_name": stored_name,
            "mime_type": attachment.mime_type,
            "disposition": attachment.disposition,
            "size": len(attachment.content),
            "sha256": attachment.sha256,
            "path": relative,
            "content": attachment.content,
        }

    @staticmethod
    def _attachment_values(spec: dict[str, object]) -> tuple[object, ...]:
        return tuple(
            spec[key]
            for key in (
                "id",
                "message_id",
                "ordinal",
                "original_name",
                "stored_name",
                "mime_type",
                "disposition",
                "size",
                "sha256",
                "path",
            )
        )

    def _stored_evidence_is_intact(
        self,
        existing: sqlite3.Row,
        *,
        database: sqlite3.Connection | None = None,
    ) -> bool:
        connection = database if database is not None else self._db
        try:
            message_id = str(existing["id"])
            if existing["raw_path"] != f"raw/{message_id}.eml":
                return False
            raw = self._read_regular(
                str(existing["raw_path"]), str(existing["raw_sha256"])
            )
            parsed = parse_mail(raw, str(existing["received_at"]))
            specs = [self._attachment_spec(message_id, item) for item in parsed.attachments]
            rows = connection.execute(
                "SELECT * FROM attachments WHERE message_id = ? ORDER BY ordinal",
                (message_id,),
            ).fetchall()
            if len(rows) != len(specs):
                return False
            metadata_keys = (
                "id",
                "message_id",
                "ordinal",
                "original_name",
                "stored_name",
                "mime_type",
                "disposition",
                "size",
                "sha256",
                "path",
            )
            for row, spec in zip(rows, specs):
                if any(row[key] != spec[key] for key in metadata_keys):
                    return False
                content = self._read_regular(str(row["path"]), str(row["sha256"]))
                if not hmac.compare_digest(content, bytes(spec["content"])):
                    return False
            return True
        except (IntakeError, KeyError, TypeError, ValueError):
            return False

    def _repair_boundary(self, _phase: str) -> None:
        self._assert_runtime_usable()

    def _initial_evidence_boundary(self, _phase: str, _relative: str) -> None:
        self._assert_runtime_usable()

    def _initial_evidence_orphan_boundary(
        self, _phase: str, _relative: str
    ) -> None:
        # Test-only race boundary. Append-only failure has no filesystem action
        # after this point, so replacements cannot become cleanup victims.
        return

    def _evidence_orphan_inventory(
        self,
        *,
        include_hashes: bool = False,
        database: object | None = None,
    ) -> EvidenceOrphanInventory:
        self._assert_runtime_usable()
        return _scan_evidence_orphans(
            self._data_fd,
            self._db if database is None else database,
            self._orphan_limits,
            include_hashes=include_hashes,
        )

    def evidence_orphan_status(self) -> dict[str, object]:
        with self._read_lock:
            inventory = self._evidence_orphan_inventory()
        return _evidence_orphan_status(inventory, self._orphan_limits)

    def _require_initial_evidence_capacity(self, content_size: int) -> None:
        inventory = self._evidence_orphan_inventory()
        status_payload = _evidence_orphan_status(inventory, self._orphan_limits)
        structural_alerts = {
            "orphan_scan_incomplete",
            "referenced_evidence_missing",
        }
        alerts = set(cast(list[str], status_payload["alerts"]))
        current_count = cast(int, status_payload["count"])
        current_bytes = cast(int, status_payload["bytes"])
        free_bytes = cast(int, status_payload["freeBytes"])
        if (
            alerts & structural_alerts
            or current_count + 1 > self._orphan_limits.max_count
            or current_bytes + content_size > self._orphan_limits.max_bytes
            or (
                self._orphan_limits.min_free_bytes > 0
                and free_bytes - content_size < self._orphan_limits.min_free_bytes
            )
        ):
            raise IntakeError(
                "initial evidence orphan capacity is unavailable; "
                "quiesced backup-gated reconciliation is required"
            )

    @staticmethod
    def _initial_directory_identity(directory_fd: int) -> tuple[int, int]:
        try:
            descriptor = os.fstat(directory_fd)
            inheritable = os.get_inheritable(directory_fd)
        except OSError as error:
            raise IntakeError("initial evidence directory validation failed") from error
        if (
            not stat.S_ISDIR(descriptor.st_mode)
            or descriptor.st_uid != os.geteuid()
            or stat.S_IMODE(descriptor.st_mode) != 0o700
            or inheritable
        ):
            raise IntakeError("initial evidence directory is unsafe")
        return descriptor.st_dev, descriptor.st_ino

    def _open_initial_evidence_parent(
        self, relative: str
    ) -> tuple[_InitialEvidenceParent, str]:
        relative_path = Path(relative)
        if (
            relative_path.is_absolute()
            or not relative_path.parts
            or any(part in {"", ".", ".."} for part in relative_path.parts)
        ):
            raise IntakeError("initial evidence path is unavailable or unsafe")
        self._assert_runtime_usable()
        directory_flags = _sync_gate_open_flags()
        parent_fd = os.dup(self._data_fd)
        os.set_inheritable(parent_fd, False)
        components = tuple(relative_path.parts[:-1])
        identities: list[tuple[int, int]] = []
        try:
            for component in components:
                created = False
                try:
                    child_fd = os.open(component, directory_flags, dir_fd=parent_fd)
                except FileNotFoundError:
                    try:
                        os.mkdir(component, mode=0o700, dir_fd=parent_fd)
                        created = True
                    except FileExistsError:
                        pass
                    child_fd = os.open(component, directory_flags, dir_fd=parent_fd)
                try:
                    os.set_inheritable(child_fd, False)
                    identity = self._initial_directory_identity(child_fd)
                    if created:
                        os.fsync(child_fd)
                        os.fsync(parent_fd)
                except Exception:
                    os.close(child_fd)
                    raise
                identities.append(identity)
                os.close(parent_fd)
                parent_fd = child_fd
            parent = _InitialEvidenceParent(
                components=components,
                identities=tuple(identities),
                fd=parent_fd,
            )
            return parent, relative_path.parts[-1]
        except OSError as error:
            os.close(parent_fd)
            raise IntakeError(
                "initial evidence directory is unavailable or unsafe"
            ) from error
        except Exception:
            os.close(parent_fd)
            raise

    def _validate_initial_evidence_parent(
        self, parent: _InitialEvidenceParent
    ) -> None:
        if parent.closed:
            raise IntakeError("initial evidence parent descriptor is closed")
        self._assert_runtime_usable()
        pinned_identity = self._initial_directory_identity(parent.fd)
        expected_pinned = (
            parent.identities[-1] if parent.identities else self._data_identity
        )
        if pinned_identity != expected_pinned:
            raise IntakeError("initial evidence parent identity drift")

        current_fd = os.dup(self._data_fd)
        os.set_inheritable(current_fd, False)
        directory_flags = _sync_gate_open_flags()
        try:
            for component, expected_identity in zip(
                parent.components, parent.identities
            ):
                child_fd = os.open(component, directory_flags, dir_fd=current_fd)
                try:
                    os.set_inheritable(child_fd, False)
                    actual_identity = self._initial_directory_identity(child_fd)
                except Exception:
                    os.close(child_fd)
                    raise
                os.close(current_fd)
                current_fd = child_fd
                if actual_identity != expected_identity:
                    raise IntakeError("initial evidence parent identity drift")
            if self._initial_directory_identity(current_fd) != pinned_identity:
                raise IntakeError("initial evidence parent identity drift")
        except OSError as error:
            raise IntakeError(
                "initial evidence parent is unavailable or unsafe"
            ) from error
        finally:
            os.close(current_fd)

    @staticmethod
    def _validate_initial_evidence_leaf(
        parent_fd: int,
        leaf_name: str,
        leaf_fd: int,
        *,
        expected_identity: tuple[int, int] | None = None,
        expected_links: int = 1,
    ) -> tuple[int, int]:
        try:
            descriptor = os.fstat(leaf_fd)
            current = os.stat(
                leaf_name, dir_fd=parent_fd, follow_symlinks=False
            )
            inheritable = os.get_inheritable(leaf_fd)
        except OSError as error:
            raise IntakeError("initial evidence leaf validation failed") from error
        identity = descriptor.st_dev, descriptor.st_ino
        if (
            not stat.S_ISREG(descriptor.st_mode)
            or not stat.S_ISREG(current.st_mode)
            or identity != (current.st_dev, current.st_ino)
            or descriptor.st_uid != os.geteuid()
            or current.st_uid != os.geteuid()
            or stat.S_IMODE(descriptor.st_mode) != 0o400
            or stat.S_IMODE(current.st_mode) != 0o400
            or descriptor.st_nlink != expected_links
            or current.st_nlink != expected_links
            or inheritable
            or (expected_identity is not None and identity != expected_identity)
        ):
            raise IntakeError("initial evidence leaf is unavailable or unsafe")
        return identity

    @staticmethod
    def _read_initial_evidence_descriptor(leaf_fd: int) -> bytes:
        content = bytearray()
        try:
            while True:
                chunk = os.read(leaf_fd, 1024 * 1024)
                if not chunk:
                    return bytes(content)
                content.extend(chunk)
        except OSError as error:
            raise IntakeError("initial evidence leaf could not be read safely") from error

    @staticmethod
    def _close_initial_evidence(
        materialization: _InitialEvidenceMaterialization,
    ) -> None:
        if materialization.parent.closed:
            return
        os.close(materialization.parent.fd)
        materialization.parent.closed = True

    def _compare_initial_evidence(
        self,
        parent: _InitialEvidenceParent,
        leaf_name: str,
        relative: str,
        content: bytes,
    ) -> _InitialEvidenceMaterialization | None:
        no_follow = getattr(os, "O_NOFOLLOW", None)
        close_on_exec = getattr(os, "O_CLOEXEC", None)
        if no_follow is None or close_on_exec is None:
            raise IntakeError(_SYNC_GATE_FILESYSTEM_CONTRACT)
        try:
            leaf_fd = os.open(
                leaf_name,
                os.O_RDONLY | no_follow | close_on_exec,
                dir_fd=parent.fd,
            )
        except FileNotFoundError:
            return None
        except OSError as error:
            raise IntakeError("initial evidence leaf is unavailable or unsafe") from error
        try:
            os.set_inheritable(leaf_fd, False)
            self._initial_evidence_boundary("existing-opened", relative)
            self._validate_initial_evidence_parent(parent)
            identity = self._validate_initial_evidence_leaf(
                parent.fd, leaf_name, leaf_fd
            )
            existing = self._read_initial_evidence_descriptor(leaf_fd)
            self._initial_evidence_boundary("existing-read", relative)
            self._validate_initial_evidence_parent(parent)
            self._validate_initial_evidence_leaf(
                parent.fd,
                leaf_name,
                leaf_fd,
                expected_identity=identity,
            )
            if not hmac.compare_digest(existing, content):
                raise IntakeError(
                    f"refusing to replace immutable evidence: {leaf_name}"
                )
            return _InitialEvidenceMaterialization(
                relative=relative,
                parent=parent,
                leaf_name=leaf_name,
                identity=identity,
                expected_content=content,
                created=False,
            )
        finally:
            os.close(leaf_fd)

    def _validate_initial_evidence_materialization(
        self, materialization: _InitialEvidenceMaterialization
    ) -> None:
        self._validate_initial_evidence_parent(materialization.parent)
        no_follow = getattr(os, "O_NOFOLLOW", None)
        close_on_exec = getattr(os, "O_CLOEXEC", None)
        if no_follow is None or close_on_exec is None:
            raise IntakeError(_SYNC_GATE_FILESYSTEM_CONTRACT)
        try:
            leaf_fd = os.open(
                materialization.leaf_name,
                os.O_RDONLY | no_follow | close_on_exec,
                dir_fd=materialization.parent.fd,
            )
        except OSError as error:
            raise IntakeError("initial evidence leaf is unavailable or unsafe") from error
        try:
            os.set_inheritable(leaf_fd, False)
            self._validate_initial_evidence_leaf(
                materialization.parent.fd,
                materialization.leaf_name,
                leaf_fd,
                expected_identity=materialization.identity,
            )
            stored = self._read_initial_evidence_descriptor(leaf_fd)
            # Reading the pinned descriptor is not sufficient: the canonical
            # directory entry may have been replaced while that read ran.
            self._validate_initial_evidence_parent(materialization.parent)
            self._validate_initial_evidence_leaf(
                materialization.parent.fd,
                materialization.leaf_name,
                leaf_fd,
                expected_identity=materialization.identity,
            )
            if not hmac.compare_digest(stored, materialization.expected_content):
                raise IntakeError("initial evidence leaf bytes changed before commit")
        finally:
            os.close(leaf_fd)

    def _adopt_initial_evidence_orphan(
        self,
        parent: _InitialEvidenceParent,
        leaf_name: str,
        relative: str,
        content: bytes,
    ) -> _InitialEvidenceMaterialization | None:
        no_follow = getattr(os, "O_NOFOLLOW", None)
        close_on_exec = getattr(os, "O_CLOEXEC", None)
        if no_follow is None or close_on_exec is None:
            raise IntakeError(_SYNC_GATE_FILESYSTEM_CONTRACT)
        record_prefix = _initial_evidence_orphan_record_prefix(relative)
        candidates: list[str] = []
        try:
            with os.scandir(parent.fd) as iterator:
                for directory_entry in iterator:
                    if not directory_entry.name.startswith(record_prefix):
                        continue
                    candidates.append(directory_entry.name)
                    if len(candidates) > self._orphan_limits.max_count:
                        raise IntakeError(
                            "initial evidence orphan adoption bound was exceeded"
                        )
        except OSError as error:
            raise IntakeError("initial evidence orphan inventory failed") from error

        for candidate_name in sorted(candidates):
            try:
                candidate_fd = os.open(
                    candidate_name,
                    os.O_RDONLY | no_follow | close_on_exec,
                    dir_fd=parent.fd,
                )
            except OSError as error:
                raise IntakeError(
                    "initial evidence orphan candidate is unavailable or unsafe"
                ) from error
            try:
                os.set_inheritable(candidate_fd, False)
                descriptor = os.fstat(candidate_fd)
                identity = self._validate_initial_evidence_leaf(
                    parent.fd,
                    candidate_name,
                    candidate_fd,
                )
                if descriptor.st_size != len(content):
                    continue
                retained = self._read_initial_evidence_descriptor(candidate_fd)
                self._initial_evidence_boundary("orphan-candidate-read", relative)
                self._validate_initial_evidence_parent(parent)
                self._validate_initial_evidence_leaf(
                    parent.fd,
                    candidate_name,
                    candidate_fd,
                    expected_identity=identity,
                )
                if not hmac.compare_digest(retained, content):
                    continue
            finally:
                os.close(candidate_fd)

            self._initial_evidence_boundary("orphan-adopt-before", relative)
            self._validate_initial_evidence_parent(parent)
            try:
                _rename_initial_evidence_no_replace_at(
                    parent.fd,
                    candidate_name,
                    parent.fd,
                    leaf_name,
                )
            except FileExistsError:
                existing = self._compare_initial_evidence(
                    parent,
                    leaf_name,
                    relative,
                    content,
                )
                if existing is None:
                    raise IntakeError(
                        "initial evidence orphan adoption lost its target"
                    )
                return existing
            except OSError as error:
                raise IntakeError("initial evidence orphan adoption failed") from error
            os.fsync(parent.fd)
            materialization = _InitialEvidenceMaterialization(
                relative=relative,
                parent=parent,
                leaf_name=leaf_name,
                identity=identity,
                expected_content=content,
                created=True,
            )
            self._validate_initial_evidence_materialization(materialization)
            self._initial_evidence_boundary("orphan-adopted", relative)
            return materialization
        return None

    def _store_initial_evidence(
        self, relative: str, content: bytes
    ) -> _InitialEvidenceMaterialization:
        """Materialize evidence without any online deletion path.

        A failed named temporary or unreferenced canonical leaf is an intentional
        orphan under ``_INITIAL_EVIDENCE_ORPHAN_POLICY``. Successful publication
        consumes the temporary name atomically; all other outcomes retain bytes.
        """
        self._initial_evidence_boundary("entry", relative)
        parent, leaf_name = self._open_initial_evidence_parent(relative)
        temporary_fd = -1
        temporary_name: str | None = None
        temporary_identity: tuple[int, int] | None = None
        completed = False
        try:
            self._initial_evidence_boundary("parent-opened", relative)
            self._validate_initial_evidence_parent(parent)
            existing = self._compare_initial_evidence(
                parent, leaf_name, relative, content
            )
            if existing is not None:
                completed = True
                return existing
            adopted = self._adopt_initial_evidence_orphan(
                parent, leaf_name, relative, content
            )
            if adopted is not None:
                completed = True
                return adopted
            self._require_initial_evidence_capacity(len(content))

            no_follow = getattr(os, "O_NOFOLLOW", None)
            close_on_exec = getattr(os, "O_CLOEXEC", None)
            if no_follow is None or close_on_exec is None:
                raise IntakeError(_SYNC_GATE_FILESYSTEM_CONTRACT)
            temporary_name = (
                f"{_initial_evidence_orphan_record_prefix(relative)}{uuid.uuid4().hex}"
            )
            self._initial_evidence_boundary("temp-create-before", relative)
            self._validate_initial_evidence_parent(parent)
            temporary_fd = os.open(
                temporary_name,
                os.O_WRONLY
                | os.O_CREAT
                | os.O_EXCL
                | no_follow
                | close_on_exec,
                0o600,
                dir_fd=parent.fd,
            )
            os.set_inheritable(temporary_fd, False)
            temporary_descriptor = os.fstat(temporary_fd)
            temporary_identity = (
                temporary_descriptor.st_dev,
                temporary_descriptor.st_ino,
            )
            if (
                not stat.S_ISREG(temporary_descriptor.st_mode)
                or temporary_descriptor.st_uid != os.geteuid()
                or temporary_descriptor.st_nlink != 1
                or os.get_inheritable(temporary_fd)
            ):
                raise IntakeError("initial evidence temporary leaf is unsafe")
            self._initial_evidence_boundary("temp-created", relative)
            self._validate_initial_evidence_parent(parent)

            offset = 0
            while offset < len(content):
                written = os.write(temporary_fd, content[offset:])
                if written <= 0:
                    raise IntakeError("initial evidence write made no progress")
                offset += written
            os.fsync(temporary_fd)
            os.fchmod(temporary_fd, 0o400)
            os.fsync(temporary_fd)
            # Make the retained temporary durable before attempting publication.
            os.fsync(parent.fd)
            self._initial_evidence_boundary("temp-synced", relative)
            self._validate_initial_evidence_parent(parent)
            self._validate_initial_evidence_leaf(
                parent.fd,
                temporary_name,
                temporary_fd,
                expected_identity=temporary_identity,
            )

            self._initial_evidence_boundary("publish-before", relative)
            self._validate_initial_evidence_parent(parent)
            self._validate_initial_evidence_leaf(
                parent.fd,
                temporary_name,
                temporary_fd,
                expected_identity=temporary_identity,
            )
            self._initial_evidence_boundary("publish-source-validated", relative)
            try:
                _rename_initial_evidence_no_replace_at(
                    parent.fd,
                    temporary_name,
                    parent.fd,
                    leaf_name,
                )
            except FileExistsError:
                self._initial_evidence_boundary("publish-lost-race", relative)
                self._validate_initial_evidence_parent(parent)
                existing = self._compare_initial_evidence(
                    parent, leaf_name, relative, content
                )
                if existing is None:
                    raise IntakeError("initial evidence publish race lost its target")
                completed = True
                return existing
            os.fsync(parent.fd)

            target_fd = os.open(
                leaf_name,
                os.O_RDONLY | no_follow | close_on_exec,
                dir_fd=parent.fd,
            )
            try:
                os.set_inheritable(target_fd, False)
                identity = self._validate_initial_evidence_leaf(
                    parent.fd,
                    leaf_name,
                    target_fd,
                    expected_identity=temporary_identity,
                )
                stored = self._read_initial_evidence_descriptor(target_fd)
                if not hmac.compare_digest(stored, content):
                    raise IntakeError("published initial evidence is not byte-exact")
            finally:
                os.close(target_fd)
            materialization = _InitialEvidenceMaterialization(
                relative=relative,
                parent=parent,
                leaf_name=leaf_name,
                identity=identity,
                expected_content=content,
                created=True,
            )
            self._initial_evidence_boundary("publish-parent-synced", relative)
            self._validate_initial_evidence_materialization(materialization)
            completed = True
            return materialization
        except OSError as error:
            raise IntakeError("initial evidence filesystem operation failed") from error
        finally:
            if temporary_fd >= 0:
                os.close(temporary_fd)
            if not completed and not parent.closed:
                os.close(parent.fd)
                parent.closed = True

    def _open_relative_parent(
        self, relative_path: Path, *, create: bool = True
    ) -> tuple[int, str]:
        if (
            relative_path.is_absolute()
            or not relative_path.parts
            or any(part in {"", ".", ".."} for part in relative_path.parts)
        ):
            raise IntakeError("stored evidence is unavailable or unsafe")
        parent_fd = os.dup(self._data_fd)
        os.set_inheritable(parent_fd, False)
        directory_flags = _sync_gate_open_flags()
        try:
            for component in relative_path.parts[:-1]:
                try:
                    child_fd = os.open(
                        component,
                        directory_flags,
                        dir_fd=parent_fd,
                    )
                except FileNotFoundError:
                    if not create:
                        raise IntakeError("stored evidence is unavailable or unsafe")
                    os.mkdir(component, mode=0o700, dir_fd=parent_fd)
                    child_fd = os.open(
                        component,
                        directory_flags,
                        dir_fd=parent_fd,
                    )
                descriptor = os.fstat(child_fd)
                if (
                    not stat.S_ISDIR(descriptor.st_mode)
                    or descriptor.st_uid != os.geteuid()
                    or stat.S_IMODE(descriptor.st_mode) & 0o022
                    or os.get_inheritable(child_fd)
                ):
                    os.close(child_fd)
                    raise IntakeError("stored evidence directory is unsafe")
                os.close(parent_fd)
                parent_fd = child_fd
            return parent_fd, relative_path.parts[-1]
        except OSError as error:
            os.close(parent_fd)
            raise IntakeError("stored evidence directory is unavailable or unsafe") from error
        except Exception:
            os.close(parent_fd)
            raise

    def _repair_regular(
        self, relative: str, content: bytes, expected_sha256: str
    ) -> bool:
        if not hmac.compare_digest(hashlib.sha256(content).hexdigest(), expected_sha256):
            raise IntakeError("replay bytes do not match the immutable evidence hash")
        self._repair_boundary("file-repair-entry")
        parent_fd, target_name = self._open_relative_parent(Path(relative))
        no_follow = getattr(os, "O_NOFOLLOW", None)
        close_on_exec = getattr(os, "O_CLOEXEC", None)
        if no_follow is None or close_on_exec is None:
            os.close(parent_fd)
            raise IntakeError(_SYNC_GATE_FILESYSTEM_CONTRACT)
        try:
            try:
                existing_fd = os.open(
                    target_name,
                    os.O_RDONLY | no_follow | close_on_exec,
                    dir_fd=parent_fd,
                )
            except FileNotFoundError:
                existing_fd = -1
            except OSError as error:
                raise IntakeError("stored evidence is unavailable or unsafe") from error
            if existing_fd >= 0:
                try:
                    descriptor = os.fstat(existing_fd)
                    current = os.stat(
                        target_name, dir_fd=parent_fd, follow_symlinks=False
                    )
                    if (
                        not stat.S_ISREG(descriptor.st_mode)
                        or not stat.S_ISREG(current.st_mode)
                        or descriptor.st_dev != current.st_dev
                        or descriptor.st_ino != current.st_ino
                        or descriptor.st_uid != os.geteuid()
                        or descriptor.st_nlink != 1
                        or os.get_inheritable(existing_fd)
                    ):
                        raise IntakeError("stored evidence is unavailable or unsafe")
                    existing = bytearray()
                    while True:
                        chunk = os.read(existing_fd, 1024 * 1024)
                        if not chunk:
                            break
                        existing.extend(chunk)
                    if hmac.compare_digest(bytes(existing), content):
                        return False
                finally:
                    os.close(existing_fd)

            temporary_name = f".{target_name}.repair-{uuid.uuid4().hex}"
            temporary_fd = -1
            try:
                self._repair_boundary("file-temp-before")
                temporary_fd = os.open(
                    temporary_name,
                    os.O_WRONLY
                    | os.O_CREAT
                    | os.O_EXCL
                    | no_follow
                    | close_on_exec,
                    0o600,
                    dir_fd=parent_fd,
                )
                os.set_inheritable(temporary_fd, False)
                offset = 0
                while offset < len(content):
                    offset += os.write(temporary_fd, content[offset:])
                os.fsync(temporary_fd)
                self._repair_boundary("file-temp-after")
                self._repair_boundary("file-mode-before")
                os.fchmod(temporary_fd, 0o400)
                self._repair_boundary("file-mode-after")
                self._repair_boundary("file-replace-before")
                os.replace(
                    temporary_name,
                    target_name,
                    src_dir_fd=parent_fd,
                    dst_dir_fd=parent_fd,
                )
                os.fsync(parent_fd)
                self._repair_boundary("file-replace-after")
            except OSError as error:
                raise IntakeError(
                    "evidence replay repair filesystem operation failed"
                ) from error
            finally:
                if temporary_fd >= 0:
                    os.close(temporary_fd)
                try:
                    os.unlink(temporary_name, dir_fd=parent_fd)
                except FileNotFoundError:
                    pass
            return True
        finally:
            os.close(parent_fd)
            self._repair_boundary("file-repair-exit")

    def _audit_replay_corruption(
        self, message_id: str, reason: str, payload: dict[str, object]
    ) -> None:
        with self._db:
            self._audit(
                "evidence_replay_corruption",
                "message",
                message_id,
                "basic:mail-intake",
                {"reason": reason, **payload},
            )

    def _commit_replay_repairs(
        self,
        existing: sqlite3.Row,
        missing_specs: list[dict[str, object]],
        repairs: list[dict[str, object]],
        expected_raw_sha256: str,
    ) -> None:
        database = self._db
        self._repair_boundary("database-repair-entry")
        database.execute(f"PRAGMA busy_timeout = {_SQLITE_REPAIR_BUSY_TIMEOUT_MS}")
        try:
            for attempt in range(_SQLITE_REPAIR_ATTEMPTS):
                try:
                    self._repair_boundary("database-begin-before")
                    database.execute("BEGIN IMMEDIATE")
                    self._repair_boundary("database-begin-after")
                    self._repair_boundary("database-insert-before")
                    database.executemany(
                        """
                        INSERT OR IGNORE INTO attachments (
                            id, message_id, ordinal, original_name, stored_name,
                            mime_type, disposition, size, sha256, path
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        [self._attachment_values(spec) for spec in missing_specs],
                    )
                    self._repair_boundary("database-insert-after")
                    winner = database.execute(
                        "SELECT * FROM messages WHERE id = ?", (existing["id"],)
                    ).fetchone()
                    winner_is_intact = (
                        winner is not None
                        and self._stored_evidence_is_intact(
                            winner, database=database
                        )
                    )
                    if winner_is_intact:
                        self._repair_boundary("database-audit-before")
                        self._audit(
                            "evidence_replay_repaired",
                            "message",
                            str(existing["id"]),
                            "basic:mail-intake",
                            {"rawSha256": expected_raw_sha256, "repairs": repairs},
                            database=database,
                        )
                    else:
                        self._repair_boundary("database-audit-before")
                        self._audit(
                            "evidence_replay_corruption",
                            "message",
                            str(existing["id"]),
                            "basic:mail-intake",
                            {
                                "reason": "stored evidence failed post-repair verification",
                                "rawSha256": expected_raw_sha256,
                            },
                            database=database,
                        )
                    self._repair_boundary("database-audit-after")
                    self._repair_boundary("database-commit-before")
                    database.commit()
                    self._repair_boundary("database-commit-after")
                except IntakeError:
                    try:
                        database.rollback()
                    except (IntakeError, sqlite3.Error):
                        pass
                    raise
                except sqlite3.OperationalError as error:
                    try:
                        database.rollback()
                    except sqlite3.Error:
                        pass
                    busy = "locked" in str(error).lower() or "busy" in str(error).lower()
                    if busy and attempt + 1 < _SQLITE_REPAIR_ATTEMPTS:
                        time.sleep(
                            min(
                                0.05,
                                _SQLITE_REPAIR_BACKOFF_SECONDS * (attempt + 1),
                            )
                        )
                        continue
                    message = (
                        "evidence replay repair is blocked by database contention"
                        if busy
                        else "evidence replay repair database operation failed"
                    )
                    raise IntakeError(message) from error
                except sqlite3.Error as error:
                    try:
                        database.rollback()
                    except sqlite3.Error:
                        pass
                    raise IntakeError(
                        "evidence replay repair database operation failed"
                    ) from error

                if not winner_is_intact:
                    raise IntakeError("stored evidence failed post-repair verification")
                return
            raise IntakeError("evidence replay repair retry limit was exhausted")
        finally:
            try:
                database.execute("PRAGMA busy_timeout = 30000")
            finally:
                self._repair_boundary("database-repair-exit")

    def _verify_or_repair_replay(
        self,
        existing: sqlite3.Row,
        raw: bytes,
        received_at: str,
    ) -> dict[str, object]:
        message_id = str(existing["id"])
        replay_sha256 = hashlib.sha256(raw).hexdigest()
        expected_raw_sha256 = str(existing["raw_sha256"])
        expected_raw_path = f"raw/{message_id}.eml"
        if existing["raw_path"] != expected_raw_path:
            self._audit_replay_corruption(
                message_id,
                "stored raw evidence path is not canonical",
                {"path": existing["raw_path"]},
            )
            raise IntakeError("stored raw evidence path failed replay verification")
        if not hmac.compare_digest(replay_sha256, expected_raw_sha256):
            self._audit_replay_corruption(
                message_id,
                "provider key replayed with different source bytes",
                {
                    "expectedRawSha256": expected_raw_sha256,
                    "replayRawSha256": replay_sha256,
                },
            )
            raise IntakeError("provider message key replayed with different source bytes")

        parsed = parse_mail(raw, received_at)
        specs = [self._attachment_spec(message_id, item) for item in parsed.attachments]
        expected_by_ordinal = {int(spec["ordinal"]): spec for spec in specs}
        rows = self._db.execute(
            "SELECT * FROM attachments WHERE message_id = ? ORDER BY ordinal",
            (message_id,),
        ).fetchall()
        rows_by_ordinal = {int(row["ordinal"]): row for row in rows}
        extra_ordinals = sorted(set(rows_by_ordinal) - set(expected_by_ordinal))
        if extra_ordinals:
            self._audit_replay_corruption(
                message_id,
                "stored attachment inventory contains unexpected rows",
                {"ordinals": extra_ordinals},
            )
            raise IntakeError("stored attachment inventory does not match replayed evidence")

        metadata_keys = (
            "id",
            "message_id",
            "ordinal",
            "original_name",
            "stored_name",
            "mime_type",
            "disposition",
            "size",
            "sha256",
            "path",
        )
        missing_specs: list[dict[str, object]] = []
        for ordinal, spec in expected_by_ordinal.items():
            row = rows_by_ordinal.get(ordinal)
            if row is None:
                missing_specs.append(spec)
                continue
            mismatched = [key for key in metadata_keys if row[key] != spec[key]]
            if mismatched:
                self._audit_replay_corruption(
                    message_id,
                    "stored attachment metadata differs from replayed evidence",
                    {"ordinal": ordinal, "fields": mismatched},
                )
                raise IntakeError("stored attachment metadata failed replay verification")

        repairs: list[dict[str, object]] = []
        try:
            stored_raw = self._read_regular(
                str(existing["raw_path"]), expected_raw_sha256
            )
            if not hmac.compare_digest(stored_raw, raw):
                raise IntakeError("stored source bytes differ from exact replay")
        except IntakeError:
            try:
                repaired = self._repair_regular(
                    str(existing["raw_path"]), raw, expected_raw_sha256
                )
            except IntakeError as error:
                self._audit_replay_corruption(
                    message_id,
                    "stored raw evidence could not be deterministically repaired",
                    {"error": str(error)[:300]},
                )
                raise
            if repaired:
                repairs.append({"kind": "raw_file", "path": existing["raw_path"]})

        for ordinal, spec in expected_by_ordinal.items():
            row = rows_by_ordinal.get(ordinal)
            relative = str(spec["path"] if row is None else row["path"])
            expected_sha256 = str(spec["sha256"])
            content = bytes(spec["content"])
            try:
                stored = self._read_regular(relative, expected_sha256)
                if not hmac.compare_digest(stored, content):
                    raise IntakeError("stored attachment bytes differ from exact replay")
            except IntakeError:
                try:
                    repaired = self._repair_regular(relative, content, expected_sha256)
                except IntakeError as error:
                    self._audit_replay_corruption(
                        message_id,
                        "stored attachment could not be deterministically repaired",
                        {"ordinal": ordinal, "error": str(error)[:300]},
                    )
                    raise
                if repaired:
                    repairs.append(
                        {"kind": "attachment_file", "ordinal": ordinal, "path": relative}
                    )
            if row is None:
                repairs.append({"kind": "attachment_row", "ordinal": ordinal})

        if missing_specs or repairs:
            self._commit_replay_repairs(
                existing, missing_specs, repairs, expected_raw_sha256
            )
            raise EvidenceReplayRequired(
                "stored evidence corruption was repaired; exact replay is required "
                "before cursor advance"
            )
        return {**self._row_to_summary(existing), "duplicate": True}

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
            try:
                existing = self._db.execute(
                    "SELECT * FROM messages WHERE dedupe_key = ?", (dedupe_key,)
                ).fetchone()
            except sqlite3.Error as error:
                raise IntakeError("mail intake database lookup failed") from error
            if existing is not None:
                try:
                    return self._verify_or_repair_replay(existing, raw, received)
                except sqlite3.Error as error:
                    raise IntakeError(
                        "evidence replay database operation failed"
                    ) from error

            parsed = parse_mail(raw, received)
            raw_rel = f"raw/{message_id}.eml"
            attachment_rows: list[tuple[object, ...]] = []
            materializations: list[_InitialEvidenceMaterialization] = []
            try:
                materializations.append(self._store_initial_evidence(raw_rel, raw))
                for attachment in parsed.attachments:
                    spec = self._attachment_spec(message_id, attachment)
                    materializations.append(
                        self._store_initial_evidence(
                            str(spec["path"]), attachment.content
                        )
                    )
                    attachment_rows.append(self._attachment_values(spec))
                created_at = utc_now()
                self._initial_evidence_boundary("database-write-before", raw_rel)
                for materialization in materializations:
                    self._validate_initial_evidence_materialization(materialization)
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
                    self._initial_evidence_boundary("database-commit-before", raw_rel)
                    for materialization in materializations:
                        self._validate_initial_evidence_materialization(
                            materialization
                        )
            except Exception as error:
                winner: sqlite3.Row | None = None
                winner_lookup_error: sqlite3.Error | None = None
                try:
                    winner = self._db.execute(
                        "SELECT * FROM messages WHERE dedupe_key = ?", (dedupe_key,)
                    ).fetchone()
                except sqlite3.Error as lookup_error:
                    winner_lookup_error = lookup_error
                if winner is not None:
                    for materialization in materializations:
                        self._close_initial_evidence(materialization)
                    try:
                        return self._verify_or_repair_replay(winner, raw, received)
                    except sqlite3.Error as replay_error:
                        raise IntakeError(
                            "evidence replay database operation failed"
                        ) from replay_error
                # Canonical leaves are append-only even when the database
                # transaction fails. A later exact retry may adopt them; online
                # rollback/GC is forbidden by _INITIAL_EVIDENCE_ORPHAN_POLICY.
                try:
                    for materialization in reversed(materializations):
                        if materialization.created:
                            self._initial_evidence_orphan_boundary(
                                "database-failure-retain-before-close",
                                materialization.relative,
                            )
                finally:
                    for materialization in materializations:
                        self._close_initial_evidence(materialization)
                if winner_lookup_error is not None:
                    raise IntakeError(
                        "mail intake winner lookup failed"
                    ) from winner_lookup_error
                if isinstance(error, sqlite3.Error):
                    raise IntakeError("mail intake database operation failed") from error
                raise
            for materialization in materializations:
                self._close_initial_evidence(materialization)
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

    @staticmethod
    def _validate_stored_evidence_leaf(
        parent_fd: int,
        target_name: str,
        descriptor_fd: int,
        *,
        expected_identity: tuple[int, int] | None = None,
        expected_size: int | None = None,
    ) -> tuple[tuple[int, int], int]:
        changed_during_read = expected_identity is not None
        message = (
            "stored evidence changed during read"
            if changed_during_read
            else "stored evidence is unavailable or unsafe"
        )
        try:
            descriptor = os.fstat(descriptor_fd)
            current = os.stat(
                target_name, dir_fd=parent_fd, follow_symlinks=False
            )
            inheritable = os.get_inheritable(descriptor_fd)
        except OSError as error:
            raise IntakeError(message) from error
        identity = descriptor.st_dev, descriptor.st_ino
        current_identity = current.st_dev, current.st_ino
        if (
            not stat.S_ISREG(descriptor.st_mode)
            or not stat.S_ISREG(current.st_mode)
            or identity != current_identity
            or descriptor.st_uid != os.geteuid()
            or current.st_uid != os.geteuid()
            or stat.S_IMODE(descriptor.st_mode) != 0o400
            or stat.S_IMODE(current.st_mode) != 0o400
            or descriptor.st_nlink != 1
            or current.st_nlink != 1
            or descriptor.st_size != current.st_size
            or inheritable
            or (expected_identity is not None and identity != expected_identity)
            or (expected_size is not None and descriptor.st_size != expected_size)
        ):
            raise IntakeError(message)
        return identity, int(descriptor.st_size)

    def _read_regular(self, relative: str, expected_sha256: str) -> bytes:
        self._assert_runtime_usable()
        parent_fd, target_name = self._open_relative_parent(
            Path(relative), create=False
        )
        no_follow = getattr(os, "O_NOFOLLOW", None)
        close_on_exec = getattr(os, "O_CLOEXEC", None)
        if no_follow is None or close_on_exec is None:
            os.close(parent_fd)
            raise IntakeError(_SYNC_GATE_FILESYSTEM_CONTRACT)
        try:
            try:
                fd = os.open(
                    target_name,
                    os.O_RDONLY | no_follow | close_on_exec,
                    dir_fd=parent_fd,
                )
            except OSError as error:
                raise IntakeError("stored evidence is unavailable or unsafe") from error
            try:
                identity, expected_size = self._validate_stored_evidence_leaf(
                    parent_fd,
                    target_name,
                    fd,
                )
                chunks: list[bytes] = []
                while True:
                    chunk = os.read(fd, 1024 * 1024)
                    if not chunk:
                        break
                    chunks.append(chunk)
                content = b"".join(chunks)
                self._validate_stored_evidence_leaf(
                    parent_fd,
                    target_name,
                    fd,
                    expected_identity=identity,
                    expected_size=expected_size,
                )
            finally:
                os.close(fd)
        finally:
            os.close(parent_fd)
        self._assert_runtime_usable()
        if not hmac.compare_digest(hashlib.sha256(content).hexdigest(), expected_sha256):
            raise IntakeError("stored evidence failed its integrity check")
        return content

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

    def _audit(
        self,
        event_type: str,
        entity_type: str,
        entity_id: str,
        actor: str,
        payload: object,
        *,
        created_at: str | None = None,
        database: sqlite3.Connection | _GuardedSQLiteConnection | None = None,
    ) -> dict[str, object]:
        connection = database if database is not None else self._db
        principal = _actor_principal(actor)
        if not isinstance(payload, dict):
            raise IntakeError("audit payload must be an object")
        occurred_at = _timestamp(created_at or utc_now(), "audit occurredAt")
        previous_row = connection.execute(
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
        connection.execute(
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

    def _catalog_hash(self) -> str:
        catalog = {
            table: [
                list(row)
                for row in self._db.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()
            ]
            for table in ("clients", "projects", "client_identities", "project_aliases")
        }
        return hashlib.sha256(_canonical_json(catalog)).hexdigest()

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

    def mailbox_state(self, mailbox_id: str) -> dict[str, object] | None:
        with self._read_lock:
            row = self._db.execute(
                "SELECT * FROM mailbox_state WHERE mailbox_id = ?", (mailbox_id,)
            ).fetchone()
        return dict(row) if row is not None else None

    def provider_cursor(self, provider: str, account_id: str) -> str | None:
        with self._read_lock:
            row = self._db.execute(
                "SELECT cursor FROM provider_cursors WHERE provider = ? AND account_id = ?",
                (provider, account_id),
            ).fetchone()
        return str(row["cursor"]) if row is not None and row["cursor"] is not None else None

    def configured_evidence_ready(
        self,
        *,
        gmail_account_id: str | None,
        imap_mailbox_id: str | None,
    ) -> bool:
        with self._read_lock:
            if gmail_account_id is not None:
                provider_row = self._db.execute(
                    """
                    SELECT cursor, health_status, error_count, last_error
                      FROM provider_cursors
                     WHERE provider = 'gmail' AND account_id = ?
                    """,
                    (gmail_account_id,),
                ).fetchone()
                if provider_row is None or (
                    provider_row["health_status"] != "healthy"
                    or int(provider_row["error_count"]) != 0
                    or provider_row["last_error"] is not None
                ):
                    return False
                cursor = provider_row["cursor"]
                if cursor is None or not GmailAdapter.cursor_is_drained(str(cursor)):
                    return False
            if imap_mailbox_id is not None:
                mailbox_row = self._db.execute(
                    "SELECT * FROM mailbox_state WHERE mailbox_id = ?",
                    (imap_mailbox_id,),
                ).fetchone()
                if mailbox_row is None or (
                    not bool(mailbox_row["bootstrap_complete"])
                    or bool(mailbox_row["reconcile_required"])
                    or mailbox_row["last_error"] is not None
                ):
                    return False
                unresolved = self._db.execute(
                    """
                    SELECT 1 FROM imap_unresolved_uids
                     WHERE mailbox_id = ? AND uid_validity = ?
                       AND status IN ('pending', 'quarantined')
                     LIMIT 1
                    """,
                    (imap_mailbox_id, mailbox_row["uid_validity"]),
                ).fetchone()
                if unresolved is not None:
                    return False
        return True

    def reset_terminal_gmail_frontier(self, account_id: str, *, actor: str) -> None:
        if not isinstance(account_id, str) or not 1 <= len(account_id) <= 256:
            raise IntakeError("invalid Gmail account identifier")
        with self._lock, self._db:
            row = self._db.execute(
                """
                SELECT cursor, health_status FROM provider_cursors
                 WHERE provider = 'gmail' AND account_id = ?
                """,
                (account_id,),
            ).fetchone()
            if row is None or row["health_status"] != "unhealthy":
                raise IntakeError("Gmail frontier is not terminal")
            prior_cursor = str(row["cursor"] or "")
            now = utc_now()
            self._db.execute(
                """
                UPDATE provider_cursors
                   SET cursor = NULL, health_status = 'recovering', error_count = 0,
                       last_sync_at = ?, last_error = ?
                 WHERE provider = 'gmail' AND account_id = ?
                """,
                (
                    now,
                    "operator requested full All Mail reconciliation",
                    account_id,
                ),
            )
            self._audit(
                "gmail_frontier_recovery_requested",
                "provider",
                f"gmail:{account_id}",
                actor,
                {
                    "action": "full_all_mail_reconciliation",
                    "priorCursorSha256": hashlib.sha256(
                        prior_cursor.encode("utf-8")
                    ).hexdigest(),
                },
            )

    def requeue_quarantined_imap_uids(
        self,
        mailbox_id: str,
        *,
        uid_validity: int,
        uids: object,
        actor: str,
    ) -> int:
        if not isinstance(uid_validity, int) or isinstance(uid_validity, bool):
            raise IntakeError("uidValidity must be an integer")
        if not 1 <= uid_validity <= IMAP_MAX_UID:
            raise IntakeError("uidValidity is outside the RFC UID range")
        if not isinstance(uids, list) or not 1 <= len(uids) <= IMAP_MAX_RECOVERY_UIDS:
            raise IntakeError(
                f"uids must contain between 1 and {IMAP_MAX_RECOVERY_UIDS} entries"
            )
        if any(
            not isinstance(uid, int)
            or isinstance(uid, bool)
            or not 1 <= uid <= IMAP_MAX_UID
            for uid in uids
        ):
            raise IntakeError("uids contains an invalid IMAP UID")
        normalized_uids = sorted(set(uids))
        if len(normalized_uids) != len(uids):
            raise IntakeError("uids must not contain duplicates")
        placeholders = ",".join("?" for _ in normalized_uids)
        with self._lock, self._db:
            state = self._db.execute(
                "SELECT * FROM mailbox_state WHERE mailbox_id = ?", (mailbox_id,)
            ).fetchone()
            if state is None or state["uid_validity"] != uid_validity:
                raise IntakeError("IMAP recovery does not match the active UIDVALIDITY")
            rows = self._db.execute(
                f"""
                SELECT * FROM imap_unresolved_uids
                 WHERE mailbox_id = ? AND uid_validity = ? AND uid IN ({placeholders})
                 ORDER BY uid
                """,
                (mailbox_id, uid_validity, *normalized_uids),
            ).fetchall()
            if len(rows) != len(normalized_uids) or any(
                row["status"] != "quarantined" for row in rows
            ):
                raise IntakeError("every requested IMAP UID must be quarantined")
            now = utc_now()
            for row in rows:
                self._db.execute(
                    """
                    UPDATE imap_unresolved_uids
                       SET status = 'pending', attempts = 1, resolved_at = NULL,
                           last_attempt_at = ?, last_error = ?
                     WHERE mailbox_id = ? AND uid_validity = ? AND uid = ?
                    """,
                    (
                        now,
                        IMAP_OPERATOR_REQUEUE_REASON,
                        mailbox_id,
                        uid_validity,
                        row["uid"],
                    ),
                )
                self._audit(
                    "imap_uid_requeued",
                    "imap_uid",
                    f"{mailbox_id}:{uid_validity}:{row['uid']}",
                    actor,
                    {
                        "action": "oldest_first_reconciliation",
                        "priorAttempts": row["attempts"],
                        "priorFailureKind": row["failure_kind"],
                    },
                )
            rewound_uid = max(
                0, min(int(state["last_uid"]), normalized_uids[0] - 1)
            )
            self._db.execute(
                """
                UPDATE mailbox_state
                   SET last_uid = ?, bootstrap_complete = 0, reconcile_required = 1,
                       last_sync_at = ?, last_error = ?
                 WHERE mailbox_id = ?
                """,
                (
                    rewound_uid,
                    now,
                    f"{len(normalized_uids)} operator-requeued UID(s)",
                    mailbox_id,
                ),
            )
        return len(normalized_uids)

    def set_provider_cursor(
        self,
        provider: str,
        account_id: str,
        *,
        cursor: str | None,
        error: str | None,
    ) -> None:
        with self._lock, self._db:
            existing = self._db.execute(
                """
                SELECT health_status, error_count, last_error FROM provider_cursors
                 WHERE provider = ? AND account_id = ?
                """,
                (provider, account_id),
            ).fetchone()
            health_status = "error" if error else "healthy"
            cursor_state: object = None
            if cursor:
                try:
                    cursor_state = json.loads(cursor)
                except json.JSONDecodeError:
                    cursor_state = None
            if isinstance(cursor_state, dict):
                if cursor_state.get("mode") == "unhealthy":
                    health_status = "unhealthy"
                elif (
                    provider == "gmail"
                    and cursor_state.get("bootstrapComplete") is False
                ):
                    health_status = "recovering"
            prior_error_count = int(existing["error_count"]) if existing is not None else 0
            if error:
                error_count = min(1_000_000_000, prior_error_count + 1)
            elif health_status == "recovering":
                error_count = prior_error_count
            else:
                error_count = 0
            stored_error = error
            if stored_error is None and health_status == "recovering" and existing is not None:
                stored_error = existing["last_error"]
            self._db.execute(
                """
                INSERT INTO provider_cursors (
                    provider, account_id, cursor, health_status, error_count,
                    last_sync_at, last_error
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(provider, account_id) DO UPDATE SET
                    cursor = excluded.cursor,
                    health_status = excluded.health_status,
                    error_count = excluded.error_count,
                    last_sync_at = excluded.last_sync_at,
                    last_error = excluded.last_error
                """,
                (
                    provider,
                    account_id,
                    cursor,
                    health_status,
                    error_count,
                    utc_now(),
                    stored_error,
                ),
            )

    def status(self) -> dict[str, object]:
        with self._read_lock:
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
            unresolved_rows = self._db.execute(
                """
                SELECT mailbox_id, uid_validity, status, failure_kind, COUNT(*) AS count
                  FROM imap_unresolved_uids
                 GROUP BY mailbox_id, uid_validity, status, failure_kind
                 ORDER BY mailbox_id, uid_validity, status, failure_kind
                """
            ).fetchall()
            orphan_status = _evidence_orphan_status(
                self._evidence_orphan_inventory(),
                self._orphan_limits,
            )
        return {
            "messageCount": message_count,
            "newCount": new_count,
            "rejectedCount": rejected_count,
            "needsRoutingCount": needs_routing_count,
            "queuedIndexCount": queued_index_count,
            "mailboxes": [dict(row) for row in state_rows],
            "providerCursors": [dict(row) for row in provider_rows],
            "imapEvidenceGaps": [dict(row) for row in unresolved_rows],
            "evidenceOrphans": orphan_status,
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

    def imap_tracked_uids(self, mailbox_id: str, uid_validity: int) -> set[int]:
        with self._read_lock:
            message_rows = self._db.execute(
                """
                SELECT * FROM messages
                 WHERE source = 'imap' AND mailbox_id = ? AND uid_validity = ?
                 ORDER BY uid, id
                """,
                (mailbox_id, uid_validity),
            ).fetchall()
            gap_rows = self._db.execute(
                """
                SELECT uid, status FROM imap_unresolved_uids
                 WHERE mailbox_id = ? AND uid_validity = ?
                   AND status IN ('pending', 'quarantined')
                 ORDER BY uid
                """,
                (mailbox_id, uid_validity),
            ).fetchall()
            verified_uids = {
                int(row["uid"])
                for row in message_rows
                if self._stored_evidence_is_intact(row)
            }
        return verified_uids | {int(row["uid"]) for row in gap_rows}

    def pending_imap_uids(
        self, mailbox_id: str, uid_validity: int, *, limit: int
    ) -> list[dict[str, object]]:
        bounded = min(IMAP_MAX_UNRESOLVED_PER_SYNC, max(1, limit))
        with self._read_lock:
            rows = self._db.execute(
                """
                SELECT * FROM imap_unresolved_uids
                 WHERE mailbox_id = ? AND uid_validity = ? AND status = 'pending'
                 ORDER BY attempts, uid
                 LIMIT ?
                """,
                (mailbox_id, uid_validity, bounded),
            ).fetchall()
        return [dict(row) for row in rows]

    def imap_gap_counts(self, mailbox_id: str, uid_validity: int) -> dict[str, int]:
        with self._read_lock:
            rows = self._db.execute(
                """
                SELECT status, COUNT(*) AS count
                  FROM imap_unresolved_uids
                 WHERE mailbox_id = ? AND uid_validity = ?
                 GROUP BY status
                """,
                (mailbox_id, uid_validity),
            ).fetchall()
        return {str(row["status"]): int(row["count"]) for row in rows}

    def record_imap_failure(
        self,
        mailbox_id: str,
        *,
        uid_validity: int,
        uid: int,
        reason: str,
        size: int | None,
        permanent: bool,
    ) -> dict[str, object]:
        if not 1 <= uid <= IMAP_MAX_UID:
            raise IntakeError("cannot queue an invalid IMAP UID")
        bounded_reason = reason[:300]
        now = utc_now()
        with self._lock, self._db:
            existing = self._db.execute(
                """
                SELECT * FROM imap_unresolved_uids
                 WHERE mailbox_id = ? AND uid_validity = ? AND uid = ?
                """,
                (mailbox_id, uid_validity, uid),
            ).fetchone()
            prior_attempts = (
                0
                if existing is not None
                and existing["status"] == "pending"
                and existing["last_error"] == IMAP_OPERATOR_REQUEUE_REASON
                else int(existing["attempts"])
                if existing is not None and existing["status"] == "pending"
                else 0
            )
            attempts = min(IMAP_MAX_UID_ATTEMPTS, prior_attempts + 1)
            status = (
                "quarantined"
                if permanent or attempts >= IMAP_MAX_UID_ATTEMPTS
                else "pending"
            )
            failure_kind = "permanent" if permanent else "transient"
            self._db.execute(
                """
                INSERT INTO imap_unresolved_uids (
                    mailbox_id, uid_validity, uid, status, failure_kind,
                    attempts, size, first_seen_at, last_attempt_at,
                    resolved_at, last_error
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)
                ON CONFLICT(mailbox_id, uid_validity, uid) DO UPDATE SET
                    status = excluded.status,
                    failure_kind = excluded.failure_kind,
                    attempts = excluded.attempts,
                    size = excluded.size,
                    last_attempt_at = excluded.last_attempt_at,
                    resolved_at = NULL,
                    last_error = excluded.last_error
                """,
                (
                    mailbox_id,
                    uid_validity,
                    uid,
                    status,
                    failure_kind,
                    attempts,
                    size,
                    now,
                    now,
                    bounded_reason,
                ),
            )
            self._audit(
                "imap_uid_quarantined" if status == "quarantined" else "imap_uid_unresolved",
                "imap_uid",
                f"{mailbox_id}:{uid_validity}:{uid}",
                "basic:mail-intake",
                {
                    "attempts": attempts,
                    "failureKind": failure_kind,
                    "reason": bounded_reason,
                    "size": size,
                    "status": status,
                },
            )
            row = self._db.execute(
                """
                SELECT * FROM imap_unresolved_uids
                 WHERE mailbox_id = ? AND uid_validity = ? AND uid = ?
                """,
                (mailbox_id, uid_validity, uid),
            ).fetchone()
        assert row is not None
        return dict(row)

    def mark_imap_uid_status(
        self,
        mailbox_id: str,
        *,
        uid_validity: int,
        uid: int,
        status: str,
        reason: str,
    ) -> bool:
        if status not in {"resolved", "vanished"}:
            raise IntakeError("invalid IMAP evidence gap resolution")
        now = utc_now()
        with self._lock, self._db:
            existing = self._db.execute(
                """
                SELECT * FROM imap_unresolved_uids
                 WHERE mailbox_id = ? AND uid_validity = ? AND uid = ?
                """,
                (mailbox_id, uid_validity, uid),
            ).fetchone()
            if existing is None or existing["status"] != "pending":
                return False
            self._db.execute(
                """
                UPDATE imap_unresolved_uids
                   SET status = ?, resolved_at = ?, last_attempt_at = ?, last_error = ?
                 WHERE mailbox_id = ? AND uid_validity = ? AND uid = ?
                """,
                (
                    status,
                    now,
                    now,
                    reason[:300],
                    mailbox_id,
                    uid_validity,
                    uid,
                ),
            )
            self._audit(
                f"imap_uid_{status}",
                "imap_uid",
                f"{mailbox_id}:{uid_validity}:{uid}",
                "basic:mail-intake",
                {"attempts": existing["attempts"], "reason": reason[:300]},
            )
        return True

    def retire_imap_uidvalidity(self, mailbox_id: str, active_uid_validity: int) -> int:
        now = utc_now()
        with self._lock, self._db:
            rows = self._db.execute(
                """
                SELECT * FROM imap_unresolved_uids
                 WHERE mailbox_id = ? AND uid_validity != ? AND status = 'pending'
                 ORDER BY uid_validity, uid
                """,
                (mailbox_id, active_uid_validity),
            ).fetchall()
            for row in rows:
                reason = f"UIDVALIDITY changed to {active_uid_validity}"
                self._db.execute(
                    """
                    UPDATE imap_unresolved_uids
                       SET status = 'vanished', resolved_at = ?, last_attempt_at = ?,
                           last_error = ?
                     WHERE mailbox_id = ? AND uid_validity = ? AND uid = ?
                    """,
                    (
                        now,
                        now,
                        reason,
                        mailbox_id,
                        row["uid_validity"],
                        row["uid"],
                    ),
                )
                self._audit(
                    "imap_uid_vanished",
                    "imap_uid",
                    f"{mailbox_id}:{row['uid_validity']}:{row['uid']}",
                    "basic:mail-intake",
                    {"attempts": row["attempts"], "reason": reason},
                )
        return len(rows)

    def record_imap_search_anomaly(
        self, mailbox_id: str, uid_validity: int, fingerprints: list[str]
    ) -> None:
        with self._lock, self._db:
            self._audit(
                "imap_search_tokens_rejected",
                "mailbox",
                mailbox_id,
                "basic:mail-intake",
                {
                    "uidValidity": uid_validity,
                    "count": len(fingerprints),
                    "fingerprints": fingerprints[:20],
                },
            )

    def set_mailbox_state(
        self,
        mailbox_id: str,
        *,
        uid_validity: int | None,
        last_uid: int,
        cursor_generation: int,
        bootstrap_complete: bool,
        error: str | None,
        reconcile_required: bool = False,
    ) -> None:
        with self._lock, self._db:
            self._db.execute(
                """
                INSERT INTO mailbox_state (
                    mailbox_id, uid_validity, last_uid, cursor_generation,
                    bootstrap_complete, reconcile_required, last_sync_at, last_error
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(mailbox_id) DO UPDATE SET
                    uid_validity = excluded.uid_validity,
                    last_uid = excluded.last_uid,
                    cursor_generation = excluded.cursor_generation,
                    bootstrap_complete = excluded.bootstrap_complete,
                    reconcile_required = excluded.reconcile_required,
                    last_sync_at = excluded.last_sync_at,
                    last_error = excluded.last_error
                """,
                (
                    mailbox_id,
                    uid_validity,
                    last_uid,
                    cursor_generation,
                    int(bootstrap_complete),
                    int(reconcile_required),
                    utc_now(),
                    error,
                ),
            )

    def _open_promotion_parent(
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
        for evidence_root in ("raw", "attachments"):
            _normalize_legacy_evidence_directory_at(
                self._root_fd,
                evidence_root,
                label=f"legacy {evidence_root} evidence directory",
                expected_device=self._root_device,
            )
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
    def _publication_shutdown_lease(self) -> Iterable[None]:
        """Serialize teardown even if the configured root name was replaced."""
        state = self._publication_lease_state
        with state.lock:
            if state.depth > 0:
                raise IntakeError("cannot close with an active publication lease")
            try:
                current = os.fstat(self._publication_lease_fd)
            except OSError as error:
                raise IntakeError("promotion publication lease validation failed") from error
            if (
                not stat.S_ISREG(current.st_mode)
                or current.st_dev != self._root_device
                or current.st_uid != os.geteuid()
                or current.st_nlink != 1
                or stat.S_IMODE(current.st_mode) != 0o600
                or os.get_inheritable(self._publication_lease_fd)
            ):
                raise IntakeError("promotion publication lease is unsafe for shutdown")
            try:
                fcntl.flock(self._publication_lease_fd, fcntl.LOCK_EX)
            except OSError as error:
                raise IntakeError(
                    "promotion publication lease could not be acquired"
                ) from error
            state.descriptor = self._publication_lease_fd
            state.owner_thread = threading.get_ident()
            state.depth = 1
            try:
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

    @contextmanager
    def _publication_lease(self, *, initialize: bool = False) -> Iterable[None]:
        if self._closed:
            raise IntakeError("mail store is closed")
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
        label = (
            "mail database"
            if name == _MAIL_DATABASE_FILE
            else f"mail database sidecar {name}"
        )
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
                raise IntakeError(f"{label} could not be opened safely") from error
        if descriptor is None:
            raise IntakeError(f"{label} changed during secure open")
        try:
            os.set_inheritable(descriptor, False)
            _normalize_legacy_sqlite_mode_at(
                self._root_fd,
                name,
                descriptor,
                label=label,
                expected_device=self._root_device,
                allow_disappeared=not create,
            )
            if created:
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
            parent_fd, name = self._open_promotion_parent(relative, create=False)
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
        parent_fd, name = self._open_promotion_parent(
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
            parent_fd, name = self._open_promotion_parent(relative, create=False)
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
        parent_fd, name = self._open_promotion_parent(staging_path, create=False)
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
            destination_fd, _destination_name = self._open_promotion_parent(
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
        source_fd, source_name = self._open_promotion_parent(
            staging_path, create=False
        )
        destination_fd, destination_name = self._open_promotion_parent(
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
                parent_fd, name = self._open_promotion_parent(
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
            source_fd, source_name = self._open_promotion_parent(
                staging_mail, create=False
            )
            destination_fd, destination_name = self._open_promotion_parent(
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
        final_parent_fd, _final_name = self._open_promotion_parent(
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
        source_fd, source_name = self._open_promotion_parent(
            original_path, create=False
        )
        destination_fd, destination_name = self._open_promotion_parent(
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

    # ── Factory-local evidence indexing lease ───────────────────────────────
    # The queue's immutable evidence fields are created by crash-atomic
    # promotion.  The worker may change only operational state, and every
    # transition is independently audited.  Keeping this API inside MailStore
    # preserves its SQLite/promotion locking and prevents a second process from
    # opening the evidence database directly.
    def claim_evidence_index_job(self, *, lease_seconds: int = 900) -> dict[str, object] | None:
        if not 60 <= lease_seconds <= 3600:
            raise IntakeError("index lease is outside the permitted range")
        cutoff = (datetime.now(timezone.utc) - timedelta(seconds=lease_seconds)).isoformat().replace("+00:00", "Z")
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                self._validate_integrity_state()
                row = self._db.execute(
                    """SELECT queue.*, message.id AS message_id, message.subject,
                              message.body_text, message.from_json, message.to_json,
                              message.cc_json
                         FROM evidence_index_queue AS queue
                         JOIN intake_cases AS intake_case ON intake_case.id = queue.case_id
                         JOIN messages AS message ON message.id = intake_case.message_id
                        WHERE queue.status = 'queued'
                           OR (queue.status = 'processing' AND queue.updated_at < ?)
                     ORDER BY queue.created_at, queue.id LIMIT 1""",
                    (cutoff,),
                ).fetchone()
                if row is None:
                    self._db.commit()
                    return None
                updated_at = utc_now()
                self._db.execute(
                    "UPDATE evidence_index_queue SET status = 'processing', attempts = attempts + 1, updated_at = ?, last_error = NULL WHERE id = ?",
                    (updated_at, row["id"]),
                )
                self._audit(
                    "factory_evidence_index_claimed", "evidence_index", str(row["id"]),
                    "basic:factory-evidence-indexer", {"attempt": int(row["attempts"]) + 1, "sourceSha256": row["source_sha256"]},
                )
                self._db.commit()
            except BaseException:
                if self._db.in_transaction:
                    self._db.rollback()
                raise
        try:
            metadata = json.loads(str(row["metadata_json"]))
            addresses = {
                "from": json.loads(str(row["from_json"])), "to": json.loads(str(row["to_json"])),
                "cc": json.loads(str(row["cc_json"])),
            }
        except (TypeError, json.JSONDecodeError) as error:
            raise IntakeError("index job evidence is unreadable") from error
        if not isinstance(metadata, dict) or not all(isinstance(value, str) for value in metadata.values()):
            raise IntakeError("index job metadata is invalid")
        return {
            "id": row["id"], "sourceSha256": row["source_sha256"], "metadata": metadata,
            "message": {"id": row["message_id"], "subject": row["subject"], "bodyText": row["body_text"], "addresses": addresses},
        }

    def complete_evidence_index_job(self, job_id: object, source_sha256: object) -> None:
        if not isinstance(job_id, str) or not re.fullmatch(r"[0-9a-f]{32}", job_id):
            raise IntakeError("index job id is invalid")
        if not isinstance(source_sha256, str) or not SHA256_RE.fullmatch(source_sha256):
            raise IntakeError("index job source hash is invalid")
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                row = self._db.execute("SELECT * FROM evidence_index_queue WHERE id = ?", (job_id,)).fetchone()
                if row is None:
                    raise KeyError(job_id)
                if row["status"] != "processing" or not hmac.compare_digest(row["source_sha256"], source_sha256):
                    raise IntakeError("index completion does not match its active evidence")
                self._db.execute("UPDATE evidence_index_queue SET status = 'indexed', updated_at = ?, last_error = NULL WHERE id = ?", (utc_now(), job_id))
                self._audit("factory_evidence_indexed", "evidence_index", job_id, "basic:factory-evidence-indexer", {"sourceSha256": source_sha256})
                self._db.commit()
            except BaseException:
                if self._db.in_transaction:
                    self._db.rollback()
                raise

    def fail_evidence_index_job(self, job_id: object, source_sha256: object, reason: object) -> None:
        if not isinstance(job_id, str) or not re.fullmatch(r"[0-9a-f]{32}", job_id):
            raise IntakeError("index job id is invalid")
        if not isinstance(source_sha256, str) or not SHA256_RE.fullmatch(source_sha256):
            raise IntakeError("index job source hash is invalid")
        error = _bounded_text(reason, "index error", maximum=300)
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                row = self._db.execute("SELECT * FROM evidence_index_queue WHERE id = ?", (job_id,)).fetchone()
                if row is None:
                    raise KeyError(job_id)
                if row["status"] != "processing" or not hmac.compare_digest(row["source_sha256"], source_sha256):
                    raise IntakeError("index failure does not match its active evidence")
                status = "failed" if int(row["attempts"]) >= 5 else "queued"
                self._db.execute("UPDATE evidence_index_queue SET status = ?, updated_at = ?, last_error = ? WHERE id = ?", (status, utc_now(), error, job_id))
                self._audit("factory_evidence_index_failed", "evidence_index", job_id, "basic:factory-evidence-indexer", {"sourceSha256": source_sha256, "retryState": status})
                self._db.commit()
            except BaseException:
                if self._db.in_transaction:
                    self._db.rollback()
                raise



def sync_provider_once(store: MailStore, provider: MailProvider) -> dict[str, object]:
    cursor = store.provider_cursor(provider.provider, provider.account_id)
    persisted_error_frontier = False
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
        if batch.error:
            store.set_provider_cursor(
                provider.provider,
                provider.account_id,
                cursor=batch.cursor,
                error=batch.error,
            )
            persisted_error_frontier = True
            raise ProviderError(batch.error)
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
        if not persisted_error_frontier:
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
    # Mail credentials must never turn the one intentional egress lane into an
    # SSRF primitive.  The package administrator explicitly allowlists FQDNs;
    # IP literals, localhost, ports hidden in host strings, and wildcard forms
    # are rejected before any socket connection is attempted.
    allowed_hosts = {
        value.strip().lower()
        for value in source.get("FACTORY_MAIL_ALLOWED_IMAP_HOSTS", "imap.gmail.com").split(",")
        if value.strip()
    }
    normalized_host = host.rstrip(".").lower()
    if (
        not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+", normalized_host)
        or not any("a" <= character <= "z" for character in normalized_host)
        or normalized_host not in allowed_hosts
    ):
        raise IntakeError("IMAP host is not in FACTORY_MAIL_ALLOWED_IMAP_HOSTS")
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
    return ImapConfig(normalized_host, port, username, password, mailbox, timeout)


def _imap_uint(value: object, context: str) -> int:
    if isinstance(value, bytes):
        try:
            text = value.decode("ascii")
        except UnicodeDecodeError as error:
            raise IntakeError(f"{context} is malformed") from error
    elif isinstance(value, str):
        text = value
    else:
        raise IntakeError(f"{context} is malformed")
    if re.fullmatch(r"[0-9]{1,10}", text) is None:
        raise IntakeError(f"{context} is malformed")
    number = int(text)
    if not 1 <= number <= IMAP_MAX_UID:
        raise IntakeError(f"{context} is outside the RFC UID range")
    return number


def _parse_imap_search(
    values: object,
) -> tuple[list[int], list[str], int]:
    valid: set[int] = set()
    invalid_fingerprints: list[str] = []
    invalid_count = 0
    if not isinstance(values, (list, tuple)):
        material = f"container:{type(values).__name__}".encode("utf-8")
        return [], [hashlib.sha256(material).hexdigest()], 1
    for value in values:
        if not isinstance(value, bytes):
            invalid_count += 1
            material = f"item:{type(value).__name__}".encode("utf-8")
            fingerprint = hashlib.sha256(material).hexdigest()
            if fingerprint not in invalid_fingerprints and len(invalid_fingerprints) < 20:
                invalid_fingerprints.append(fingerprint)
            continue
        for token in value.split():
            try:
                valid.add(_imap_uint(token, "IMAP SEARCH UID"))
            except IntakeError:
                invalid_count += 1
                fingerprint = hashlib.sha256(token).hexdigest()
                if fingerprint not in invalid_fingerprints and len(invalid_fingerprints) < 20:
                    invalid_fingerprints.append(fingerprint)
    return sorted(valid), invalid_fingerprints, invalid_count


def _uid_validity(client: imaplib.IMAP4_SSL) -> int:
    status, values = client.response("UIDVALIDITY")
    if status != "UIDVALIDITY" or not values:
        raise IntakeError("IMAP server did not provide UIDVALIDITY")
    return _imap_uint(values[0], "IMAP UIDVALIDITY")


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
    resolved_gaps = 0
    vanished_gaps = 0
    malformed_uid_tokens = 0
    malformed_fingerprints: list[str] = []
    integrity_barrier_uid: int | None = None
    mode = "bootstrap"
    try:
        client.login(config.username, config.password)
        status, _ = client.select(config.mailbox, readonly=True)
        if status != "OK":
            raise IntakeError("could not open configured IMAP mailbox")
        validity = _uid_validity(client)
        prior_validity = state.get("uid_validity")
        stored_uid = int(state.get("last_uid") or 0)
        prior_generation = int(state.get("cursor_generation") or 0)
        prior_complete = bool(state.get("bootstrap_complete"))
        prior_reconcile = bool(state.get("reconcile_required"))
        cursor_valid = prior_generation >= IMAP_INITIAL_CURSOR_GENERATION and (
            prior_validity == validity
        )
        if cursor_valid:
            generation = prior_generation
            prior_uid = stored_uid
        else:
            generation = max(IMAP_INITIAL_CURSOR_GENERATION, prior_generation + 1)
            prior_uid = 0
            prior_complete = False
            prior_reconcile = True
        if prior_validity is not None and prior_validity != validity:
            store.retire_imap_uidvalidity(config.mailbox_id, validity)
        mode = "delta" if cursor_valid and prior_complete else "bootstrap"

        def remember_malformed(fingerprints: list[str], count: int) -> None:
            nonlocal malformed_uid_tokens
            malformed_uid_tokens += count
            for fingerprint in fingerprints:
                if (
                    fingerprint not in malformed_fingerprints
                    and len(malformed_fingerprints) < 20
                ):
                    malformed_fingerprints.append(fingerprint)

        def queue_failure(
            uid: int,
            reason: str,
            *,
            size: int | None = None,
            permanent: bool = False,
        ) -> dict[str, object]:
            return store.record_imap_failure(
                config.mailbox_id,
                uid_validity=validity,
                uid=uid,
                reason=reason,
                size=size,
                permanent=permanent,
            )

        def process_uid(uid: int, *, retry: bool) -> str:
            nonlocal synced, skipped_large, skipped_invalid, resolved_gaps
            try:
                size = _fetch_size(client, uid)
            except (IntakeError, OSError, imaplib.IMAP4.error) as error:
                queue_failure(uid, f"size fetch failed: {error}")
                return "failed"
            if size < 1 or size > MAX_RAW_BYTES:
                reason = "message size is outside the intake limit"
                skipped_large += 1
                queue_failure(uid, reason, size=size, permanent=True)
                store.record_rejection(
                    config.mailbox_id,
                    uid_validity=validity,
                    uid=uid,
                    reason=reason,
                    size=size,
                )
                return "failed"
            try:
                raw = _fetch_raw(client, uid)
            except (IntakeError, OSError, imaplib.IMAP4.error) as error:
                queue_failure(uid, f"raw fetch failed: {error}", size=size)
                return "failed"
            try:
                result = store.ingest(
                    raw,
                    source="imap",
                    mailbox_id=config.mailbox_id,
                    uid_validity=validity,
                    uid=uid,
                )
            except EvidenceReplayRequired as error:
                queue_failure(uid, f"evidence replay required: {error}", size=size)
                return "integrity_pending"
            except IntakeError as error:
                reason = f"message rejected: {error}"
                skipped_invalid += 1
                queue_failure(uid, reason, size=size, permanent=True)
                store.record_rejection(
                    config.mailbox_id,
                    uid_validity=validity,
                    uid=uid,
                    reason=reason,
                    size=size,
                )
                return "failed"
            if not result["duplicate"]:
                synced += 1
            if retry and store.mark_imap_uid_status(
                config.mailbox_id,
                uid_validity=validity,
                uid=uid,
                status="resolved",
                reason="exact evidence replay completed",
            ):
                resolved_gaps += 1
            return "complete"

        pending_before_search = store.pending_imap_uids(
            config.mailbox_id,
            validity,
            limit=IMAP_MAX_UNRESOLVED_PER_SYNC,
        )
        for gap in pending_before_search:
            uid = int(gap["uid"])
            try:
                retry_status, retry_values = client.uid(
                    "SEARCH", None, "UID", str(uid)
                )
                if retry_status != "OK":
                    raise IntakeError(f"IMAP UID {uid} re-search failed")
                retry_uids, retry_invalid, retry_invalid_count = _parse_imap_search(
                    retry_values
                )
            except (IntakeError, OSError, imaplib.IMAP4.error) as error:
                queue_failure(uid, f"UID re-search failed: {error}")
                continue
            remember_malformed(retry_invalid, retry_invalid_count)
            if retry_invalid_count and uid not in retry_uids:
                queue_failure(uid, "UID re-search returned malformed evidence")
                continue
            if uid not in retry_uids:
                if store.mark_imap_uid_status(
                    config.mailbox_id,
                    uid_validity=validity,
                    uid=uid,
                    status="vanished",
                    reason="UID no longer exists in the selected mailbox",
                ):
                    vanished_gaps += 1
                continue
            outcome = process_uid(uid, retry=True)
            if outcome == "integrity_pending":
                integrity_barrier_uid = (
                    uid
                    if integrity_barrier_uid is None
                    else min(integrity_barrier_uid, uid)
                )

        all_mail_reconcile = not cursor_valid or prior_reconcile
        search_args = (
            ("ALL",)
            if all_mail_reconcile
            else ("UID", f"{prior_uid + 1}:*")
        )
        search_status, values = client.uid("SEARCH", None, *search_args)
        if search_status != "OK":
            raise IntakeError("IMAP UID search failed")
        searched_uids, invalid_fingerprints, invalid_count = _parse_imap_search(values)
        remember_malformed(invalid_fingerprints, invalid_count)
        if not all_mail_reconcile:
            searched_uids = [uid for uid in searched_uids if uid > prior_uid]
        tracked_uids = store.imap_tracked_uids(config.mailbox_id, validity)
        candidate_uids = [uid for uid in searched_uids if uid not in tracked_uids]
        uids = candidate_uids[:MAX_FETCH_PER_SYNC]
        max_uid = prior_uid if cursor_valid else 0
        for uid in uids:
            outcome = process_uid(uid, retry=False)
            if outcome == "integrity_pending":
                integrity_barrier_uid = (
                    uid
                    if integrity_barrier_uid is None
                    else min(integrity_barrier_uid, uid)
                )
            max_uid = max(max_uid, uid)
        reconcile_required = (
            malformed_uid_tokens > 0
            or integrity_barrier_uid is not None
            or (all_mail_reconcile and len(candidate_uids) > MAX_FETCH_PER_SYNC)
        )
        if not reconcile_required and len(candidate_uids) <= MAX_FETCH_PER_SYNC:
            max_uid = max(max_uid, max(searched_uids, default=max_uid))
        if integrity_barrier_uid is not None:
            max_uid = min(max_uid, integrity_barrier_uid - 1)
        bootstrap_complete = (
            not reconcile_required
            and (mode == "delta" or len(candidate_uids) <= MAX_FETCH_PER_SYNC)
        )
        if malformed_uid_tokens:
            store.record_imap_search_anomaly(
                config.mailbox_id, validity, malformed_fingerprints
            )
        gap_counts = store.imap_gap_counts(config.mailbox_id, validity)
        pending_count = gap_counts.get("pending", 0)
        quarantined_count = gap_counts.get("quarantined", 0)
        health_errors: list[str] = []
        if malformed_uid_tokens:
            health_errors.append(f"{malformed_uid_tokens} malformed UID token(s)")
        if pending_count:
            health_errors.append(f"{pending_count} unresolved UID(s)")
        if quarantined_count:
            health_errors.append(f"{quarantined_count} quarantined UID(s)")
        health_error = "; ".join(health_errors) or None
        store.set_mailbox_state(
            config.mailbox_id,
            uid_validity=validity,
            last_uid=max_uid,
            cursor_generation=generation,
            bootstrap_complete=bootstrap_complete,
            reconcile_required=reconcile_required,
            error=health_error,
        )
        return {
            "mode": mode,
            "messagesSynced": synced,
            "skippedLarge": skipped_large,
            "skippedInvalid": skipped_invalid,
            "lastUid": max_uid,
            "uidValidity": validity,
            "healthy": health_error is None,
            "unresolvedUids": pending_count,
            "quarantinedUids": quarantined_count,
            "resolvedUids": resolved_gaps,
            "vanishedUids": vanished_gaps,
            "malformedUidTokens": malformed_uid_tokens,
        }
    except Exception as error:
        store.set_mailbox_state(
            config.mailbox_id,
            uid_validity=int(state["uid_validity"]) if state.get("uid_validity") is not None else None,
            last_uid=int(state.get("last_uid") or 0),
            cursor_generation=int(state.get("cursor_generation") or 0),
            bootstrap_complete=bool(state.get("bootstrap_complete")),
            reconcile_required=bool(state.get("reconcile_required")),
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
