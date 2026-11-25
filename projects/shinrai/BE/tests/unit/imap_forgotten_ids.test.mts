/**
 * imap_forgotten_ids.test.mts — an archive leaves a record of an IMAP thread's Message-IDs, in both stores, bounded.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * IMAP mail is keyed by its Message-ID, which the sender chooses and every co-recipient knows. An archive (or a trash) in SHINRAI
 * deletes a thread's rows, and triage, opinions and drafts exist only for a thread's newest message: nothing was left of its root,
 * so a new mail under the root's id took the archived thread's own id, and later real replies joined it. The sync loop itself is
 * exercised by tests/email-imap-collision.smoke.mjs (Core) and tests/email-imap-local-first.smoke.mjs (the workspace catalog).
 * Here: what forgetInboxThread records (an IMAP thread's ids, not Gmail's own, not the keys the sync makes), the bound, and the
 * namespace wall — against both stores.
 */
import assert from "node:assert/strict";
import test from "node:test";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

process.env.SHINRAI_DB_PATH = join(mkdtempSync(join(tmpdir(), "shinrai-forgotten-ids-")), "f.db");
process.env.SHINRAI_LOCAL_FIRST = "0";
delete process.env.SHINRAI_BRAIN_URL; // no Brain: forgetting a thread deletes nothing remote
const { getDb } = await import("../../src/db/shinraiDb.ts");
const { openLocalChatStore, resetLocalChatStoreCacheForTests } = await import("../../src/lib/localFirst/index.ts");
const { forgetInboxThread } = await import("../../src/lib/google/sync.ts");

const LOCAL_FIRST_ENV = { ...process.env, SHINRAI_LOCAL_FIRST: "1", SHINRAI_DATA_ROOT: mkdtempSync(join(tmpdir(), "shinrai-forgotten-ids-lf-")) };
const STORES = {
    core: (tenant: string) => getDb().open(tenant, "corporate"),
    "local-first": (tenant: string) => openLocalChatStore(tenant, "corporate", LOCAL_FIRST_ENV),
};
type Open = (typeof STORES)[keyof typeof STORES];
const AT = "2026-10-30T09:00:00.000Z";

function seedThread(open: Open, tenant: string, threadId: string, account: string, messageIds: string[]) {
    const h = open(tenant);
    h.upsertInboxThread({ thread_id: threadId, account_id: account, subject: "Budget Q4", last_message_at: AT });
    messageIds.forEach((id, i) =>
        h.upsertInboxMessage({ message_id: id, thread_id: threadId, from_addr: "cfo@acme.co.jp", sent_at: `2026-10-30T09:0${i}:00.000Z`, body_text: `message ${i}` }),
    );
}

test.after(() => {
    resetLocalChatStoreCacheForTests();
    getDb().close();
});

for (const [mode, open] of Object.entries(STORES)) {
    test(`[${mode}] an archived IMAP thread leaves a record of every Message-ID in it, its root included`, () => {
        const T = `t-imap-${mode}`;
        const tid = "imap-msg:<r1@acme.co.jp>";
        seedThread(open, T, tid, "you@acme.co.jp", ["<r1@acme.co.jp>", "<r2@acme.co.jp>", "imap-dup:0123456789abcdef0123456789abcdef", "imap-uid:1:7"]);
        assert.equal(open(T).isForgottenMessage("<r1@acme.co.jp>"), false, "precondition: nothing recorded while it is stored");
        forgetInboxThread(open(T), tid, { tenantId: T, product: "corporate" });
        assert.equal(open(T).getInboxThread(tid), null, "out of the inbox");
        assert.equal(open(T).isForgottenMessage("<r1@acme.co.jp>"), true, "the root, which no triage, opinion or draft covers");
        assert.equal(open(T).isForgottenMessage("<r2@acme.co.jp>"), true);
        // Keys the sync made itself are never a sender's Message-ID (mailparser hands those back in <>): nothing to hold.
        assert.equal(open(T).isForgottenMessage("imap-dup:0123456789abcdef0123456789abcdef"), false);
        assert.equal(open(T).isForgottenMessage("imap-uid:1:7"), false);
        assert.equal(open(T).isForgottenMessage("<never@acme.co.jp>"), false);
    });

    test(`[${mode}] IMAP threads stored without the imap- prefix (an older sync) are told by their account and recorded too`, () => {
        const T = `t-legacy-${mode}`;
        seedThread(open, T, "<y@acme.co.jp>", "you@acme.co.jp", ["<y@acme.co.jp>"]);
        forgetInboxThread(open(T), "<y@acme.co.jp>", { tenantId: T, product: "corporate" });
        assert.equal(open(T).isForgottenMessage("<y@acme.co.jp>"), true);
    });

    test(`[${mode}] a Gmail thread leaves no record: its message ids are Gmail's own, not the sender's`, () => {
        const T = `t-gmail-${mode}`;
        seedThread(open, T, "18c2f0a1b2c3d4e5", "google-primary", ["18c2f0a1b2c3d4e5", "18c2f0a1b2c3d4e6"]);
        forgetInboxThread(open(T), "18c2f0a1b2c3d4e5", { tenantId: T, product: "corporate" });
        assert.equal(open(T).getInboxThread("18c2f0a1b2c3d4e5"), null);
        assert.equal(open(T).isForgottenMessage("18c2f0a1b2c3d4e5"), false);
        assert.equal(open(T).isForgottenMessage("18c2f0a1b2c3d4e6"), false);
    });

    test(`[${mode}] the record is bounded: the newest are kept, the oldest go first, and an id forgotten again is the newest`, () => {
        const T = `t-bound-${mode}`;
        const h = open(T);
        h.rememberForgottenMessages(["<o1@x>", "<o2@x>"], 3);
        h.rememberForgottenMessages(["<o3@x>", "<o4@x>"], 3);
        assert.deepEqual(["<o1@x>", "<o2@x>", "<o3@x>", "<o4@x>"].map((id) => h.isForgottenMessage(id)), [false, true, true, true]);
        h.rememberForgottenMessages(["<o2@x>"], 3);
        h.rememberForgottenMessages(["<o5@x>"], 3);
        assert.deepEqual(["<o2@x>", "<o3@x>", "<o4@x>", "<o5@x>"].map((id) => h.isForgottenMessage(id)), [true, false, true, true]);
        h.rememberForgottenMessages([], 0);
        assert.equal(h.isForgottenMessage("<o5@x>"), true, "recording nothing prunes nothing");
    });

    test(`[${mode}] by default a namespace keeps the newest 50,000`, () => {
        const T = `t-default-${mode}`;
        const ids = Array.from({ length: 50_001 }, (_, i) => `<d${i}@x>`);
        open(T).rememberForgottenMessages(ids);
        assert.equal(open(T).isForgottenMessage("<d0@x>"), false, "the oldest went");
        assert.equal(open(T).isForgottenMessage("<d1@x>"), true);
        assert.equal(open(T).isForgottenMessage("<d50000@x>"), true);
    });

    test(`[${mode}] the record is per namespace`, () => {
        open(`t-ns-a-${mode}`).rememberForgottenMessages(["<ns@acme.co.jp>"]);
        assert.equal(open(`t-ns-a-${mode}`).isForgottenMessage("<ns@acme.co.jp>"), true);
        assert.equal(open(`t-ns-b-${mode}`).isForgottenMessage("<ns@acme.co.jp>"), false, "another tenant does not see it");
    });
}

test("[core] the record is per product too (Corporate and Education never share a row)", () => {
    getDb().open("t-ns-product", "corporate").rememberForgottenMessages(["<p@acme.co.jp>"]);
    assert.equal(getDb().open("t-ns-product", "education").isForgottenMessage("<p@acme.co.jp>"), false);
    // A bound in one namespace never prunes another's record.
    getDb().open("t-ns-product", "education").rememberForgottenMessages(["<e1@x>", "<e2@x>"], 1);
    assert.equal(getDb().open("t-ns-product", "corporate").isForgottenMessage("<p@acme.co.jp>"), true);
});
