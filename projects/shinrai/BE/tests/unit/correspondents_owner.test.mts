/**
 * correspondents_owner.test.mts — "people the owner writes to" is built only from mail the owner really sent.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The set is strong evidence (a known correspondent's mail waits for an answer, and gets a reply drafted), so a stranger must
 * not be able to put themselves in it. It was read with a substring match on the From line: `owner@acme.co.jp.evil.example`,
 * or a display name holding the owner's address, counted as mail the owner sent — and its To/Cc became "people I write to".
 * Now the bare sender must BE the owner; on Gmail the message must carry SENT (a From line is the sender's to write); an IMAP
 * INBOX holds no sent mail, so it never feeds the set. Rows stored before message labels were kept count on the sender check.
 * Every case runs against both stores: the local-first catalog (SHINRAI_LOCAL_FIRST=1, the desktop plane's default) counted any
 * From line holding the owner's address, so there a display name made strangers "people the owner writes to".
 */
import assert from "node:assert/strict";
import test from "node:test";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import type { ShinraiHandle } from "../../src/types/shinraiDb.d.ts";
import type { LocalChatStore } from "../../src/lib/localFirst/chats.ts";
import type { InboxClassifyStore } from "../../src/lib/google/smartCache.ts";

process.env.SHINRAI_DB_PATH = join(mkdtempSync(join(tmpdir(), "shinrai-correspondents-")), "c.db");
process.env.SHINRAI_LOCAL_FIRST = "0";
const { getDb } = await import("../../src/db/shinraiDb.ts");
const { knownCorrespondents, forgetCorrespondents } = await import("../../src/lib/google/correspondents.ts");
const { openLocalChatStore } = await import("../../src/lib/localFirst/index.ts");

const LOCAL_FIRST_ENV = { ...process.env, SHINRAI_LOCAL_FIRST: "1", SHINRAI_DATA_ROOT: mkdtempSync(join(tmpdir(), "shinrai-correspondents-lf-")) };
const STORES = {
    core: (tenant: string) => getDb().open(tenant, "corporate"),
    "local-first": (tenant: string) => openLocalChatStore(tenant, "corporate", LOCAL_FIRST_ENV),
};
type Open = (typeof STORES)[keyof typeof STORES];

const OWNER = "Kunio Goto <owner@acme.co.jp>";
const AT = "2026-10-30T09:00:00.000Z";
/** The account the Gmail sync writes its threads under; the IMAP sync writes the mailbox's address. */
const GMAIL = "google-primary";
const IMAP = "owner@acme.co.jp";
let n = 0;
function store(open: Open, tenant: string, row: { thread: string; from: string; to: string; labels: string[] | null; account?: string }) {
    const h = open(tenant);
    n += 1;
    h.upsertInboxThread({ thread_id: row.thread, account_id: row.account ?? GMAIL, subject: "s", last_message_at: AT });
    h.upsertInboxMessage({
        message_id: `msg-${n}`,
        thread_id: row.thread,
        from_addr: row.from,
        to_addrs: JSON.stringify([row.to]),
        sent_at: AT,
        // null: a row stored before the sync kept message labels (the column default)
        ...(row.labels === null ? {} : { labels: JSON.stringify(row.labels) }),
    });
}
const known = (open: Open, tenant: string) => {
    forgetCorrespondents();
    return [...knownCorrespondents(open(tenant), `${tenant}:corporate`, OWNER).addresses].sort();
};

for (const [mode, open] of Object.entries(STORES)) {
    test(`[${mode}] a look-alike sender is not the owner`, () => {
        const T = `t-lookalike-${mode}`;
        store(open, T, { thread: "g-1", from: "owner@acme.co.jp.evil.example", to: "mule1@evil.example", labels: null });
        store(open, T, { thread: "g-2", from: `"owner@acme.co.jp" <attacker@evil.example>`, to: "mule2@evil.example", labels: null });
        store(open, T, { thread: "g-3", from: "notowner@acme.co.jp", to: "mule3@evil.example", labels: null });
        store(open, T, { thread: "g-4", from: "Kunio Goto <owner@acme.co.jp>", to: "Client <client@partner.co.jp>", labels: null });
        assert.deepEqual(known(open, T), ["client@partner.co.jp"]);
    });

    test(`[${mode}] on Gmail only SENT mail counts: a From line copying the owner's exact address is not enough`, () => {
        const T = `t-gmail-${mode}`;
        store(open, T, { thread: "g-10", from: "owner@acme.co.jp", to: "boss@acme.co.jp", labels: ["SENT"] });
        store(open, T, { thread: "g-11", from: "Kunio Goto <owner@acme.co.jp>", to: "mule@evil.example", labels: ["INBOX", "UNREAD"] });
        store(open, T, { thread: "g-12", from: "owner@acme.co.jp", to: "mule-spam@evil.example", labels: ["CATEGORY_PERSONAL"] });
        // An inbound message whose display name is the owner's address (the background-draft leak): never the owner's mail.
        store(open, T, { thread: "g-13", from: `"owner@acme.co.jp" <mallory@evil.example>`, to: "mallory2@evil.example", labels: ["INBOX", "UNREAD"] });
        assert.deepEqual(known(open, T), ["boss@acme.co.jp"]);
    });

    test(`[${mode}] in a thread stored with labels, a row with no label at all is inbound mail (archived), never the owner's`, () => {
        const T = `t-archived-${mode}`;
        // A From line copying the owner's address, archived in Gmail (no label left), in a thread the sync stored with labels.
        store(open, T, { thread: "g-20", from: "owner@acme.co.jp", to: "mule@evil.example", labels: [] });
        store(open, T, { thread: "g-20", from: "attacker@evil.example", to: "owner@acme.co.jp", labels: ["INBOX"] });
        // A thread stored before message labels were kept still counts on the sender check (positive control).
        store(open, T, { thread: "g-21", from: "owner@acme.co.jp", to: "partner@client.co.jp", labels: null });
        assert.deepEqual(known(open, T), ["partner@client.co.jp"]);
    });

    test(`[${mode}] an IMAP inbox holds no sent mail: inbound mail, even 'from' the owner, never feeds the set`, () => {
        const T = `t-imap-${mode}`;
        store(open, T, { thread: "imap-subj:quote", from: "owner@acme.co.jp", to: "mule@evil.example", labels: [], account: IMAP });
        store(open, T, { thread: "imap-msg:<x@evil.example>", from: "owner@acme.co.jp", to: "mule2@evil.example", labels: [], account: IMAP });
        // Threads whose subject stripped to nothing ("Re:") were once stored under the bare Message-ID, with no `imap-` prefix:
        // the account says they are IMAP mail, not the id.
        store(open, T, { thread: "<y@evil.example>", from: "owner@acme.co.jp", to: "mule3@evil.example", labels: null, account: IMAP });
        assert.deepEqual(known(open, T), []);
    });

    test(`[${mode}] without the owner check the store counts no row (fail-closed)`, () => {
        const T = `t-no-predicate-${mode}`;
        store(open, T, { thread: "g-30", from: "owner@acme.co.jp", to: "boss@acme.co.jp", labels: ["SENT"] });
        // @ts-expect-error -- the owner check is required (see ownerCheckIsRequired); an untyped caller that leaves it out gets nothing
        assert.deepEqual(open(T).listRecipientsOfMessagesFrom("owner@acme.co.jp"), []);
        assert.deepEqual(open(T).listRecipientsOfMessagesFrom("owner@acme.co.jp", (from) => from === "owner@acme.co.jp"), [JSON.stringify(["boss@acme.co.jp"]), "[]"]);
    });
}

/**
 * Compile-time, checked by `npm run typecheck` (tsconfig.tests.json): the owner check cannot be left out of a call — in either
 * store, in what classification reads, or in what knownCorrespondents reads. A store or a handle type that let it be left out once
 * took the coarse substring match for the owner's mail. Each line stops compiling ("unused @ts-expect-error directive") the day
 * the parameter becomes optional again. Never called.
 */
function ownerCheckIsRequired(
    core: ShinraiHandle,
    local: LocalChatStore,
    classify: InboxClassifyStore,
    read: Parameters<typeof knownCorrespondents>[0],
): void {
    // @ts-expect-error -- isOwner is required
    core.listRecipientsOfMessagesFrom("owner@acme.co.jp");
    // @ts-expect-error -- isOwner is required
    local.listRecipientsOfMessagesFrom("owner@acme.co.jp");
    // @ts-expect-error -- isOwner is required
    classify.listRecipientsOfMessagesFrom("owner@acme.co.jp");
    // @ts-expect-error -- isOwner is required
    read.listRecipientsOfMessagesFrom("owner@acme.co.jp");
}
void ownerCheckIsRequired;
