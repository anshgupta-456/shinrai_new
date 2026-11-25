/**
 * mail_host_recheck.test.mts — a mail server name is checked on every use, not only when the account was connected, and a
 * Google sign-in state is good for one sign-in only.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The account below is stored directly with `localhost` as its server (as if the name had pointed somewhere legitimate when
 * it was connected and re-pointed afterwards). Without the re-check the sync dials this machine's own IMAP port and the
 * send dials its own SMTP port; with it, both are refused before any connection is made.
 */
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";

const dir = mkdtempSync(join(tmpdir(), "shinrai-mail-recheck-"));
process.env.SHINRAI_DB_PATH = join(dir, "m.db");
process.env.SHINRAI_LOCAL_FIRST = "0";
process.env.SHINRAI_MOAT_SECRET = "mail-recheck-moat-secret-0123456789abcdef";
delete process.env.SHINRAI_MAIL_ALLOW_LOOPBACK;

const { openCredentialStore } = await import("../../src/lib/localFirst/index.ts");
const { encryptSecret } = await import("../../src/lib/google/tokenStore.ts");
const { syncImapInboxOnce } = await import("../../src/lib/imap/imapClient.ts");
const { MailHostRefused } = await import("../../src/lib/imap/mailHostGuard.ts");
const { executeEmailSendNew } = await import("../../src/lib/emailExecutors.ts");
const { ExecutorPrecondition } = await import("../../src/lib/actionExecutors.ts");
const { claimOAuthNonce, signOAuthState, verifyOAuthState } = await import("../../src/lib/google/oauth.ts");

const TENANT = "tenant-mail-recheck";

openCredentialStore(TENANT, "corporate").upsertImapAccount({
    address: "owner@corp.example",
    imap_host: "localhost",
    imap_port: 993,
    imap_secure: 1,
    smtp_host: "localhost",
    smtp_port: 587,
    smtp_secure: 0,
    username: "owner@corp.example",
    encrypted_password: encryptSecret("pw"),
});

test("the sync refuses a server name that now resolves to loopback, before connecting", async () => {
    await assert.rejects(syncImapInboxOnce(TENANT, "corporate"), (e: unknown) => e instanceof MailHostRefused);
});

test("an approved send refuses it too, as a precondition (nothing sent; the draft can go back to pending)", async () => {
    const payload = {
        tenant_id: TENANT,
        product: "corporate",
        nonce: "nonce-recheck-1",
        body: JSON.stringify({ to: "someone@example.test", subject: "hi", body_text: "hello" }),
    } as unknown as Parameters<typeof executeEmailSendNew>[0];
    await assert.rejects(
        executeEmailSendNew(payload),
        (e: unknown) => e instanceof ExecutorPrecondition && e.reason === "mail_host_refused",
    );
});

test("a Google sign-in state is accepted once; a replay of the same state is refused", () => {
    const state = verifyOAuthState(signOAuthState({ tenant_id: TENANT, product: "corporate", nonce: "n-replay-1" }));
    assert.ok(state);
    assert.equal(claimOAuthNonce(state), true);
    assert.equal(claimOAuthNonce(state), false);
    // a different state is unaffected
    const other = verifyOAuthState(signOAuthState({ tenant_id: TENANT, product: "corporate", nonce: "n-replay-2" }));
    assert.ok(other);
    assert.equal(claimOAuthNonce(other), true);
});
