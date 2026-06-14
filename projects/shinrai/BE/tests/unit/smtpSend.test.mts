/**
 * smtpSend.test.mts — CRLF/header-injection hardening for the SMTP send path.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The SMTP executor sends AFTER the human approves a draft. A CR/LF in any
 * header-bound field (To/Cc/Subject/In-Reply-To/References) would let a draft
 * smuggle a hidden Bcc or split the message PAST what was approved — defeating
 * the approve-then-send moat. smtpSendNew/Reply must reject these fail-closed
 * BEFORE opening any SMTP connection. These tests pass an account whose host is
 * unroutable; a CRLF must throw the injection error, never a network error.
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import { smtpSendNew, smtpSendReply } from "../../src/lib/imap/smtpSend.ts";
import type { ImapAccountRow } from "../../src/types/shinraiDb.d.ts";

const account: ImapAccountRow = {
    tenant_id: "tenant-corp-u-test",
    product: "corporate",
    address: "me@acme.co.jp",
    imap_host: "imap.acme.co.jp",
    imap_port: 993,
    imap_secure: 1,
    smtp_host: "smtp.invalid.invalid", // unroutable — must never be dialed in these tests
    smtp_port: 587,
    smtp_secure: 0,
    username: "me@acme.co.jp",
    encrypted_password: "unused",
    sync_state: "",
    connected_at: "2026-06-14T00:00:00.000Z",
};

test("smtpSendNew rejects a CRLF-injected To (header injection blocked, no network)", async () => {
    await assert.rejects(
        () =>
            smtpSendNew(account, "pw", {
                to: "victim@x.com\r\nBcc: attacker@evil.com",
                subject: "hi",
                body_text: "body",
            }),
        /CRLF injection blocked/,
    );
});

test("smtpSendNew rejects a CRLF-injected Subject", async () => {
    await assert.rejects(
        () =>
            smtpSendNew(account, "pw", {
                to: "ok@x.com",
                subject: "hi\r\nBcc: attacker@evil.com",
                body_text: "body",
            }),
        /CRLF injection blocked/,
    );
});

test("smtpSendNew rejects a bare LF in Cc", async () => {
    await assert.rejects(
        () =>
            smtpSendNew(account, "pw", {
                to: "ok@x.com",
                cc: "ok2@x.com\nBcc: x@evil.com",
                subject: "hi",
                body_text: "body",
            }),
        /CRLF injection blocked/,
    );
});

test("smtpSendReply rejects a CRLF-injected In-Reply-To / References", async () => {
    await assert.rejects(
        () =>
            smtpSendReply(account, "pw", {
                to: "ok@x.com",
                subject: "re: hi",
                body_text: "body",
                in_reply_to: "<id@x>\r\nBcc: evil@x.com",
            }),
        /CRLF injection blocked/,
    );
    await assert.rejects(
        () =>
            smtpSendReply(account, "pw", {
                to: "ok@x.com",
                subject: "re: hi",
                body_text: "body",
                references: "<a@x>\n<b@x>\r\nX-Evil: 1",
            }),
        /CRLF injection blocked/,
    );
});

test("the body itself may contain newlines (only header fields are CRLF-guarded)", async () => {
    // A multi-line body must NOT trip the header guard — it is exempt (after the
    // header block). The send still fails on the unroutable host, so we only
    // assert it does NOT fail with the injection error.
    await assert.rejects(
        () =>
            smtpSendNew(account, "pw", {
                to: "ok@x.com",
                subject: "hi",
                body_text: "line one\r\nline two\r\nregards",
            }),
        (err: Error) => {
            assert.ok(!/CRLF injection blocked/.test(err.message), "body newlines must not trip the header guard");
            return true;
        },
    );
});
