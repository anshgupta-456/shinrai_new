from __future__ import annotations

import os
import base64
import errno
import hashlib
import json
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from email.message import EmailMessage
from email.policy import SMTP
from pathlib import Path
from unittest.mock import MagicMock, patch

MAIL_DIR = Path(__file__).resolve().parents[1] / "mail-intake"
sys.path.insert(0, str(MAIL_DIR))
ACTOR = "basic:test-operator"

from mail_intake import (  # noqa: E402
    MAX_RAW_BYTES,
    GmailAdapter,
    GmailConfig,
    ImapConfig,
    IntakeError,
    MailStore,
    ProviderBatch,
    ProviderError,
    ProviderMessage,
    gmail_config_from_env,
    html_to_text,
    imap_config_from_env,
    sync_provider_once,
    sync_imap_once,
)
import mail_intake as mail_module  # noqa: E402
import server as mail_server  # noqa: E402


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


class GmailAdapterTests(unittest.TestCase):
    def test_full_partial_and_stale_history_recovery(self) -> None:
        raw_one = sample_mail(subject="Gmail one")
        raw_two = sample_mail(subject="Gmail two")
        calls: list[str] = []
        stale = False

        def transport(method: str, url: str, headers: dict[str, str], body: object):
            del method, headers, body
            calls.append(url)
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
            if url.endswith("/messages?maxResults=40&labelIds=INBOX"):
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
        self.assertEqual(full.mode, "full")
        self.assertEqual(full.cursor, "101")
        self.assertEqual(full.messages[0].raw, raw_one)

        partial = adapter.fetch("101")
        self.assertEqual(partial.mode, "partial")
        self.assertEqual(partial.cursor, "103")
        self.assertEqual(partial.messages[0].key, "m2")

        stale = True
        recovered = adapter.fetch("9")
        self.assertEqual(recovered.mode, "full")
        self.assertEqual(recovered.cursor, "101")
        self.assertTrue(any("startHistoryId=9" in url for url in calls))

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
        first = adapter.fetch("200")
        self.assertEqual(first.messages[0].key, "m1")
        self.assertTrue(first.cursor.startswith("{"))
        second = adapter.fetch(first.cursor)
        self.assertEqual(second.mode, "pending")
        self.assertEqual(second.messages[0].key, "m2")
        self.assertEqual(second.cursor, "205")


class ProviderContractTests(unittest.TestCase):
    def test_provider_cursor_advances_only_after_immutable_ingest(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = MailStore(temporary)
            provider = FakeProvider(
                [
                    ProviderBatch(
                        "full",
                        "delta-1",
                        [ProviderMessage("graph-message-1", sample_mail(), "2026-07-13T00:00:00Z")],
                    ),
                    ProviderBatch(
                        "delta",
                        "delta-2",
                        [ProviderMessage("graph-message-1", sample_mail(), "2026-07-13T00:00:00Z")],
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


class MailStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.store = MailStore(self.temporary.name)

    def tearDown(self) -> None:
        self.store.close()
        self.temporary.cleanup()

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

    def test_replay_is_idempotent(self) -> None:
        raw = sample_mail()
        first = self.store.ingest(raw, source="import", mailbox_id="manual-import")
        second = self.store.ingest(raw, source="import", mailbox_id="manual-import")
        self.assertEqual(first["id"], second["id"])
        self.assertTrue(second["duplicate"])
        self.assertEqual(self.store.status()["messageCount"], 1)
        self.assertEqual(self.store.status()["needsRoutingCount"], 1)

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

    def test_storage_has_no_direct_promotion_bypass(self) -> None:
        self.assertFalse(hasattr(self.store, "mark_promoted"))

    @unittest.skipUnless(hasattr(os, "symlink"), "symbolic links are unavailable")
    def test_refuses_symlinked_evidence(self) -> None:
        result = self.store.ingest(
            sample_mail(), source="import", mailbox_id="manual-import"
        )
        message_id = str(result["id"])
        raw_path = Path(self.temporary.name) / "raw" / f"{message_id}.eml"
        outside = Path(self.temporary.name) / "outside.eml"
        outside.write_bytes(b"outside")
        raw_path.unlink()
        raw_path.symlink_to(outside)
        with self.assertRaises(IntakeError):
            self.store.read_raw(message_id)

    def test_detects_modified_evidence_on_read(self) -> None:
        result = self.store.ingest(
            sample_mail(), source="import", mailbox_id="manual-import"
        )
        message_id = str(result["id"])
        raw_path = Path(self.temporary.name) / "raw" / f"{message_id}.eml"
        raw_path.chmod(0o600)
        raw_path.write_bytes(b"modified")
        with self.assertRaisesRegex(IntakeError, "integrity"):
            self.store.read_raw(message_id)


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
                IntakeError, "lacks committed promotion evidence"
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
        connection.execute.side_effect = (enabled, verification)
        with tempfile.TemporaryDirectory() as temporary:
            with patch("mail_intake.sqlite3.connect", return_value=connection):
                with self.assertRaisesRegex(
                    IntakeError, "recursive triggers are required"
                ):
                    MailStore(temporary)
        self.assertEqual(
            [call.args[0] for call in connection.execute.call_args_list],
            ["PRAGMA recursive_triggers = ON", "PRAGMA recursive_triggers"],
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
                    else "SQLite store file"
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
            store = MailStore(temporary)
            store.close()
            staging = (
                Path(temporary)
                / ".promotion-staging"
                / f"sha256-{'b' * 64}"
            )
            staging.mkdir(parents=True, mode=0o700)
            staged_leaf = staging / "partial"
            staged_leaf.write_bytes(b"partial uncommitted bytes")
            final = (
                Path(temporary)
                / "workspace"
                / "clients"
                / "orphan-client"
                / "projects"
                / "orphan-project"
                / "00-mail"
                / "orphan-message"
            )
            final.mkdir(parents=True, mode=0o700)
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
            with self.assertRaisesRegex(IntakeError, "journal"):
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
                with self.assertRaisesRegex(IntakeError, "future"):
                    MailStore(temporary)


class MailStoreMigrationTests(unittest.TestCase):
    def test_existing_slice_a_database_is_migrated_in_place(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            database = sqlite3.connect(Path(temporary) / "mail.sqlite3")
            database.execute(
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
                    status TEXT NOT NULL DEFAULT 'new',
                    project_id TEXT,
                    created_at TEXT NOT NULL,
                    promoted_at TEXT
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
            self.assertEqual(store.list_catalog(), [])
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
            self.assertIn("evidence_sha256", promotion_columns)
            self.assertIsNotNone(
                store._db.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table' "
                    "AND name = 'routing_confirmations'"
                ).fetchone()
            )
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
            with self.assertRaisesRegex(IntakeError, "legacy routing confirmation"):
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

    def test_environment_requires_complete_tls_configuration(self) -> None:
        self.assertIsNone(imap_config_from_env({}))
        with self.assertRaises(IntakeError):
            imap_config_from_env({"FACTORY_MAIL_IMAP_HOST": "imap.example.test"})
        config = imap_config_from_env(
            {
                "FACTORY_MAIL_IMAP_HOST": "imap.example.test",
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
        content_type: str | None = None,
        actor_principal: str | None = ACTOR,
    ):
        headers = {}
        if authenticated:
            headers["Authorization"] = "Bearer test-token"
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

    def test_health_is_open_but_mailbox_data_requires_auth(self) -> None:
        with self.request("/health", authenticated=False) as response:
            self.assertEqual(response.status, 200)
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request("/v1/status", authenticated=False)
        self.assertEqual(caught.exception.code, 401)
        caught.exception.close()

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
        caught.exception.close()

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
        with self.request(f"/v1/messages/{message_id}/routing-audit") as response:
            routing_audit = json.loads(response.read())
        self.assertEqual(routing_audit["currentConfirmationId"], assigned["routingConfirmationId"])
        self.assertEqual(
            routing_audit["confirmations"][0]["selectedProjectId"], project["id"]
        )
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


if __name__ == "__main__":
    unittest.main()
