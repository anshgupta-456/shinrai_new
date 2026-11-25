/**
 * email_executor_threading.test.mts — an approved IMAP reply threads, and threading is all the executor adds.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * A reply the agent mints (agents/shinrai/tools/email_send_reply_draft.py) carries the thread id and no In-Reply-To /
 * References, so it used to reach the recipient unthreaded. The SMTP executor now reads them at send time from the
 * thread this namespace's inbox holds (as Gmail threads by the thread id). These checks drive the real executor after
 * an approval with nodemailer's transport replaced by a recorder: what goes out is exactly the approved To / Cc /
 * Subject / body plus, at most, those two headers, each a strict Message-ID; an outsider's Message-ID can add nothing
 * else, a signed header is sent as signed, and a thread that cannot be read sends the reply unthreaded.
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, describe, it } from "node:test";

const dir = mkdtempSync(join(tmpdir(), "shinrai-email-exec-threading-"));
const saved: Record<string, string | undefined> = {};
for (const k of ["SHINRAI_DB_PATH", "SHINRAI_LOCAL_FIRST", "SHINRAI_MOAT_SECRET", "SHINRAI_MAIL_ALLOW_LOOPBACK"]) {
    saved[k] = process.env[k];
}
process.env.SHINRAI_DB_PATH = join(dir, "core.db");
process.env.SHINRAI_LOCAL_FIRST = "0";
process.env.SHINRAI_MOAT_SECRET = "email-exec-threading-moat-secret-0123456789";
delete process.env.SHINRAI_MAIL_ALLOW_LOOPBACK;

const nodemailer = (await import("nodemailer")).default as unknown as { createTransport: unknown };
const { executeEmailSendReply } = await import("../../src/lib/emailExecutors.ts");
const { openCredentialStore } = await import("../../src/lib/localFirst/index.ts");
const { openNs } = await import("../../src/lib/nsDb.ts");
const { encryptSecret } = await import("../../src/lib/google/tokenStore.ts");

const TENANT = "tenant-exec-threading";

/** Every message the executor hands to SMTP: nodemailer's transport is a recorder, so nothing is dialled. */
const sent: Array<Record<string, unknown>> = [];
const realCreateTransport = nodemailer.createTransport;
nodemailer.createTransport = () => ({
    async sendMail(mail: Record<string, unknown>) {
        sent.push(mail);
        return { messageId: mail.messageId };
    },
    close() {},
});

after(() => {
    nodemailer.createTransport = realCreateTransport;
    for (const [k, v] of Object.entries(saved)) {
        if (v === undefined) delete process.env[k];
        else process.env[k] = v;
    }
    try {
        rmSync(dir, { recursive: true, force: true });
    } catch {
        /* Windows may still hold the sqlite file */
    }
});

openCredentialStore(TENANT, "corporate").upsertImapAccount({
    address: "me@acme.example",
    imap_host: "192.0.2.25", // TEST-NET: never dialled, and an IP literal resolves without a lookup
    imap_port: 993,
    imap_secure: 1,
    smtp_host: "192.0.2.25",
    smtp_port: 465,
    smtp_secure: 1,
    username: "me@acme.example",
    encrypted_password: encryptSecret("pw"),
});

/** A thread as the IMAP sync stores it, oldest first, message ids exactly as given. */
function seedThread(tenant: string, threadId: string, messageIds: string[]): void {
    const h = openNs(tenant, "corporate");
    h.upsertInboxThread({
        thread_id: threadId,
        account_id: "me@acme.example",
        subject: "納期の件",
        last_message_at: new Date(Date.UTC(2026, 10, 1 + messageIds.length)).toISOString(),
    });
    messageIds.forEach((id, i) =>
        h.upsertInboxMessage({
            message_id: id,
            thread_id: threadId,
            from_addr: "tanaka@partner.example",
            sent_at: new Date(Date.UTC(2026, 10, 1, i)).toISOString(),
            body_text: `message ${i}`,
        }),
    );
}

/** The fields the agent's reply tool signs: no In-Reply-To, no References. */
const agentReply = (threadId: string | undefined, extra: Record<string, string> = {}) => ({
    ...(threadId !== undefined ? { thread_id: threadId } : {}),
    to: "tanaka@partner.example",
    cc: "suzuki@partner.example",
    subject: "Re: 納期の件",
    body_text: "承知いたしました。\n来週までに対応いたします。",
    ...extra,
});

/** Land an approved reply (the route reaches the executor only after the seal and the byte-intact verify). */
async function land(body: Record<string, string>, nonce: string): Promise<Record<string, unknown>> {
    const before = sent.length;
    const payload = { tenant_id: TENANT, product: "corporate", nonce, body: JSON.stringify(body) } as unknown as Parameters<
        typeof executeEmailSendReply
    >[0];
    await executeEmailSendReply(payload);
    assert.equal(sent.length, before + 1, "exactly one message is sent");
    return sent[sent.length - 1];
}

/** Everything but the threading headers is exactly what was approved. */
function assertApprovedFields(mail: Record<string, unknown>, nonce: string): void {
    assert.deepEqual(
        Object.keys(mail).sort(),
        ["cc", "from", "inReplyTo", "messageId", "references", "subject", "text", "to"],
        "no header beyond the approved ones and threading (no Bcc, no Reply-To)",
    );
    assert.equal(mail.from, "me@acme.example");
    assert.equal(mail.to, "tanaka@partner.example");
    assert.equal(mail.cc, "suzuki@partner.example");
    assert.equal(mail.subject, "Re: 納期の件");
    assert.equal(mail.text, "承知いたしました。\n来週までに対応いたします。");
    assert.equal(mail.messageId, `<shinrai-${nonce}@acme.example>`);
}

describe("an approved IMAP reply's threading (email_send_reply_draft over SMTP)", () => {
    it("a reply the agent minted threads on the thread the inbox holds; an outsider's Message-ID adds nothing else", async () => {
        seedThread(TENANT, "imap-subj:納期の件", [
            "<w1@partner.example>",
            "imap-uid:7:12", // stored without a Message-ID
            "<w3@partner.example>",
            // an outsider writes their own Message-ID: none of these can reach a header
            "<a@b>\r\nBcc: spy@evil.example",
            "<x\nBcc: spy@evil.example@evil.example>",
            "<a@b> <c@evil.example>",
            "<two words@evil.example>",
            "imap-dup:0123456789abcdef0123456789abcdef",
        ]);
        const mail = await land(agentReply("imap-subj:納期の件"), "nonce-agent-1");
        assertApprovedFields(mail, "nonce-agent-1");
        assert.equal(mail.inReplyTo, "<w3@partner.example>");
        assert.equal(mail.references, "<w1@partner.example> <w3@partner.example>");
    });

    it("a reply made in the compose form sends the headers it was signed with, not a fresh read", async () => {
        seedThread(TENANT, "imap-subj:signed", ["<old@partner.example>", "<newer@partner.example>"]);
        const mail = await land(
            agentReply("imap-subj:signed", {
                in_reply_to: "<old@partner.example>",
                references: "<old@partner.example>",
            }),
            "nonce-form-1",
        );
        assertApprovedFields(mail, "nonce-form-1");
        assert.equal(mail.inReplyTo, "<old@partner.example>");
        assert.equal(mail.references, "<old@partner.example>");
    });

    it("no thread, a Gmail-style thread, or one only another namespace holds: the reply goes out unthreaded", async () => {
        seedThread(TENANT, "18c2f0a1b2c3d4e5", ["18c2f0a1b2c3d4e5", "18c2f0a1b2c3d4f9"]); // Gmail's own ids
        seedThread("tenant-someone-else", "imap-subj:other", ["<private@elsewhere.example>"]);
        for (const [threadId, nonce] of [
            [undefined, "nonce-none-1"],
            ["imap-subj:not held", "nonce-none-2"],
            ["18c2f0a1b2c3d4e5", "nonce-none-3"],
            ["imap-subj:other", "nonce-none-4"],
        ] as const) {
            const mail = await land(agentReply(threadId), nonce);
            assertApprovedFields(mail, nonce);
            assert.equal(mail.inReplyTo, undefined, `${threadId}: no In-Reply-To`);
            assert.equal(mail.references, undefined, `${threadId}: no References`);
        }
    });

    it("a thread that cannot be read costs the reply its threading, never the send", async () => {
        const handle = openNs(TENANT, "corporate") as unknown as object;
        const proto = Object.getPrototypeOf(handle) as { listThreadMessagesLite: (threadId: string) => unknown };
        const real = proto.listThreadMessagesLite;
        proto.listThreadMessagesLite = () => {
            throw new Error("database is locked");
        };
        try {
            const mail = await land(agentReply("imap-subj:納期の件"), "nonce-locked-1");
            assertApprovedFields(mail, "nonce-locked-1");
            assert.equal(mail.inReplyTo, undefined);
            assert.equal(mail.references, undefined);
        } finally {
            proto.listThreadMessagesLite = real;
        }
    });
});
