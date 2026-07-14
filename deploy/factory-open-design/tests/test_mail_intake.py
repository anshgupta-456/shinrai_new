from __future__ import annotations

import os
import base64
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
from unittest.mock import patch

MAIL_DIR = Path(__file__).resolve().parents[1] / "mail-intake"
sys.path.insert(0, str(MAIL_DIR))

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

    def test_promotion_is_idempotent_but_not_retargetable(self) -> None:
        result = self.store.ingest(
            sample_mail(), source="import", mailbox_id="manual-import"
        )
        first = self.store.mark_promoted(str(result["id"]), "mail-12345678")
        second = self.store.mark_promoted(str(result["id"]), "mail-12345678")
        self.assertEqual(first["promotedAt"], second["promotedAt"])
        with self.assertRaises(IntakeError):
            self.store.mark_promoted(str(result["id"]), "mail-87654321")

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
        )
        project = self.store.create_project(
            client["id"],
            "J-204 Plate",
            code="J-204",
            aliases=[{"kind": "rfq", "value": "RFQ J-204"}],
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
        )
        self.assertEqual(assigned["status"], "assigned")
        promoted = self.store.promote_case(
            str(self.message["id"]), expected_version=assigned["version"]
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
            str(self.message["id"]), expected_version=promoted["case"]["version"]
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
            )
            promoted = self.store.promote_case(
                str(message["id"]), expected_version=assigned["version"]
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
        )
        other_project = self.store.create_project(other["id"], "Other Project", code="O-1")
        context = self.store.routing_context(str(self.message["id"]))
        with self.assertRaisesRegex(IntakeError, "does not belong"):
            self.store.assign_case(
                str(self.message["id"]),
                client_id=client["id"],
                project_id=other_project["id"],
                expected_version=context["case"]["version"],
                route_hash=context["routeHash"],
            )
        assigned = self.store.assign_case(
            str(self.message["id"]),
            client_id=client["id"],
            project_id=project["id"],
            expected_version=context["case"]["version"],
            route_hash=context["routeHash"],
        )
        with self.assertRaisesRegex(IntakeError, "changed"):
            self.store.promote_case(
                str(self.message["id"]), expected_version=context["case"]["version"]
            )
        self.assertEqual(assigned["version"], context["case"]["version"] + 1)
        with self.assertRaisesRegex(IntakeError, "belongs to another client"):
            self.store.create_client(
                "Collision",
                identities=[{"kind": "email", "value": "designer@example.jp"}],
            )

    def test_public_mail_domain_cannot_be_business_identity(self) -> None:
        with self.assertRaisesRegex(IntakeError, "public mailbox"):
            self.store.create_client(
                "Unsafe",
                identities=[{"kind": "domain", "value": "gmail.com"}],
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
        )
        wrong = self.store.create_project(client["id"], "Short code", code="J-20")
        correct = self.store.create_project(client["id"], "Exact code", code="J-204")
        context = self.store.routing_context(str(self.message["id"]))
        project_ids = {candidate["projectId"] for candidate in context["candidates"]}
        self.assertIn(correct["id"], project_ids)
        self.assertNotIn(wrong["id"], project_ids)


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
            store.close()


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
    ):
        headers = {}
        if authenticated:
            headers["Authorization"] = "Bearer test-token"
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
                }
            ).encode(),
            content_type="application/json",
        ) as response:
            assigned = json.loads(response.read())["case"]
        with self.request(
            f"/v1/messages/{message_id}/promotion",
            method="POST",
            body=json.dumps({"expectedVersion": assigned["version"]}).encode(),
            content_type="application/json",
        ) as response:
            promoted = json.loads(response.read())
        self.assertEqual(promoted["case"]["status"], "promoted")
        with self.request("/v1/catalog") as response:
            self.assertEqual(json.loads(response.read())["clients"][0]["projects"][0]["id"], project["id"])


if __name__ == "__main__":
    unittest.main()
