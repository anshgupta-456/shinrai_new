from __future__ import annotations

import os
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
    ImapConfig,
    IntakeError,
    MailStore,
    html_to_text,
    imap_config_from_env,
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


if __name__ == "__main__":
    unittest.main()
