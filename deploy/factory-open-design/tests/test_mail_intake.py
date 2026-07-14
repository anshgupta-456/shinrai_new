from __future__ import annotations

import os
import base64
import hashlib
import json
import sqlite3
import sys
import tempfile
import threading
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
            manifest.unlink()
            with self.assertRaises(IntakeError):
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
                    "2",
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
