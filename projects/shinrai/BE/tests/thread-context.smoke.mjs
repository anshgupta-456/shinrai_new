/**
 * thread-context.smoke.mjs — INTEGRATION: Related Context joins (A5).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The Context panel makes cross-source claims ("this email relates to that
 * meeting", "you have 4 emails with this person"), so the joins are tested
 * against a real store rather than asserted in prose.
 *
 * The two load-bearing cases are regressions found on a LIVE mailbox:
 *   1. a counterpart who never wrote (I sent, they owe me) must still produce a
 *      relationship — that is precisely when history is most useful;
 *   2. the counterpart of the OPEN thread can never show 0 emails, which is a
 *      visible self-contradiction.
 *
 * Hermetic: temp DB, no network. GitHub/Calendar are never called — matching
 * reads only synced stores.
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-ctx-"));
process.env.SHINRAI_DB_PATH = join(dir, "ctx.db");

const { openNs } = await import("../src/lib/nsDb.ts");
const { buildThreadContext } = await import("../src/lib/google/threadContext.ts");

const TENANT = "tenant-ctx-1";
const PRODUCT = "corporate";
const ME = "me@corp.com";
const NOW = "2026-08-06T09:00:00.000Z";

let failures = 0;
function check(name, fn) {
    try {
        fn();
        console.log(`  ✓ ${name}`);
    } catch (err) {
        failures += 1;
        console.error(`  ✗ ${name}\n    ${err?.message ?? err}`);
    }
}

const h = openNs(TENANT, PRODUCT);
h.upsertGoogleAccount({ email: ME, encrypted_refresh: "x", scopes: "gmail.modify" });

/* Thread A — inbound from Darlyze, twice, and I replied once. */
h.upsertInboxThread({
    thread_id: "th-a",
    account_id: "acc",
    subject: "SHINRAI extraction proposal feedback",
    snippet: "Please review before Friday",
    participants: JSON.stringify(["darlyze@devpost.com"]),
    labels: JSON.stringify(["INBOX"]),
    unread: 1,
    message_count: 3,
    last_message_at: "2026-08-05T10:00:00.000Z",
});
h.upsertInboxMessage({
    message_id: "a1", thread_id: "th-a", from_addr: "Darlyze <darlyze@devpost.com>",
    to_addrs: JSON.stringify([ME]), sent_at: "2026-08-05T06:00:00.000Z",
    body_text: "Could you review the SHINRAI extraction proposal before Friday?",
});
h.upsertInboxMessage({
    message_id: "a2", thread_id: "th-a", from_addr: ME,
    to_addrs: JSON.stringify(["darlyze@devpost.com"]), sent_at: "2026-08-05T08:00:00.000Z",
    body_text: "Looking now.",
});
h.upsertInboxMessage({
    message_id: "a3", thread_id: "th-a", from_addr: "Darlyze <darlyze@devpost.com>",
    to_addrs: JSON.stringify([ME]), sent_at: "2026-08-05T10:00:00.000Z",
    body_text: "Thanks!",
});

/* Thread B — OUTBOUND only. The counterpart never wrote. */
h.upsertInboxThread({
    thread_id: "th-b",
    account_id: "acc",
    subject: "Internship programme budget",
    snippet: "Sending the numbers",
    participants: JSON.stringify([ME]),
    labels: JSON.stringify(["INBOX"]),
    unread: 0,
    message_count: 1,
    last_message_at: "2026-08-01T09:00:00.000Z",
});
h.upsertInboxMessage({
    message_id: "b1", thread_id: "th-b", from_addr: ME,
    to_addrs: JSON.stringify(["anshita@partner.com"]), sent_at: "2026-08-01T09:00:00.000Z",
    body_text: "Here are the internship numbers.",
});

/* A calendar event sharing an ATTENDEE with thread A, and one sharing only a topic. */
h.upsertCalendarEvent({
    event_id: "ev-attendee", cal_id: "primary", title: "Weekly sync",
    starts_at: "2026-08-07T10:00:00.000Z", ends_at: "2026-08-07T11:00:00.000Z",
    location: "Room 3", origin: "google",
    meta: JSON.stringify({ attendees: ["darlyze@devpost.com", ME] }),
});
h.upsertCalendarEvent({
    event_id: "ev-topic", cal_id: "primary", title: "SHINRAI extraction review",
    starts_at: "2026-08-08T10:00:00.000Z", ends_at: "2026-08-08T11:00:00.000Z",
    location: "", origin: "google", meta: JSON.stringify({ attendees: [] }),
});
h.upsertCalendarEvent({
    event_id: "ev-unrelated", cal_id: "primary", title: "Dentist",
    starts_at: "2026-08-07T14:00:00.000Z", ends_at: "2026-08-07T15:00:00.000Z",
    location: "", origin: "google", meta: JSON.stringify({ attendees: ["dr@clinic.com"] }),
});

const ctxA = buildThreadContext(TENANT, PRODUCT, "th-a", { nowIso: NOW });
const ctxB = buildThreadContext(TENANT, PRODUCT, "th-b", { nowIso: NOW });

check("an unknown thread returns null, not a throw", () => {
    assert.equal(buildThreadContext(TENANT, PRODUCT, "nope", { nowIso: NOW }), null);
});

check("people include senders AND recipients, with me flagged", () => {
    const addrs = ctxA.people.map((p) => p.address).sort();
    assert.deepEqual(addrs, ["darlyze@devpost.com", "me@corp.com"]);
    assert.equal(ctxA.people.find((p) => p.address === ME).is_me, true);
});

check("an event sharing an ATTENDEE matches, and says so", () => {
    const e = ctxA.related_events.find((x) => x.event_id === "ev-attendee");
    assert.ok(e, "attendee-matched event missing");
    assert.equal(e.matched_by, "attendee");
    assert.deepEqual(e.matched_on, ["darlyze@devpost.com"]);
});

check("an event sharing a distinctive TOPIC matches, and says so", () => {
    const e = ctxA.related_events.find((x) => x.event_id === "ev-topic");
    assert.ok(e, "subject-matched event missing");
    assert.equal(e.matched_by, "subject");
    assert.ok(e.matched_on.includes("shinrai"));
});

check("an unrelated event is NOT matched — a wrong 'related' is worse than none", () => {
    assert.equal(ctxA.related_events.find((x) => x.event_id === "ev-unrelated"), undefined);
});

check("relationship counts emails and measures reply latency against THIS person", () => {
    assert.equal(ctxA.relationship.counterpart, "darlyze@devpost.com");
    assert.equal(ctxA.relationship.emails, 1);
    assert.equal(ctxA.relationship.meetings, 1);
    // a1 06:00 → a2 08:00 = 2h.
    assert.equal(ctxA.relationship.median_reply_hours, 2);
    assert.equal(ctxA.relationship.last_contact, "2026-08-05T10:00:00.000Z");
});

check("a counterpart who NEVER wrote still yields a relationship (the waiting-on case)", () => {
    // Regression: requiring messages>0 blanked history on exactly the threads
    // where knowing the relationship matters most.
    assert.ok(ctxB.relationship, "no relationship for an outbound-only thread");
    assert.equal(ctxB.relationship.counterpart, "anshita@partner.com");
});

check("the OPEN thread's counterpart can never show 0 emails", () => {
    // Regression: involvement checked senders only, so a recipient-only
    // counterpart scored 0 — a visible self-contradiction.
    assert.ok(ctxB.relationship.emails >= 1, "recipient-only counterpart scored 0 emails");
});

check("no measurable latency reports null, never a flattering 0", () => {
    assert.equal(ctxB.relationship.median_reply_hours, null);
});

check("context is namespace-scoped", () => {
    assert.equal(buildThreadContext("tenant-other", PRODUCT, "th-a", { nowIso: NOW }), null);
});

check("provenance is reported honestly", () => {
    assert.equal(ctxA.grounded_on.source, "synced_stores");
    assert.ok(ctxA.grounded_on.threads_scanned >= 2);
});

check("an older row whose one recipient entry holds a whole To line still names each recipient", () => {
    // Rows stored before recipients were split hold e.g. ["Alice <alice@x.jp>, Bob <bob@y.jp>"]: read whole, that
    // names no single mailbox, so both people were dropped from the context and from the involvement check.
    h.upsertInboxThread({
        thread_id: "th-legacy",
        account_id: "acc",
        subject: "Quarterly figures",
        snippet: "Figures attached",
        participants: JSON.stringify([ME]),
        labels: JSON.stringify(["INBOX"]),
        unread: 0,
        message_count: 1,
        last_message_at: "2026-08-02T09:00:00.000Z",
    });
    h.upsertInboxMessage({
        message_id: "l1", thread_id: "th-legacy", from_addr: ME,
        to_addrs: JSON.stringify(["Alice <alice@x.jp>, Bob <bob@y.jp>"]), sent_at: "2026-08-02T09:00:00.000Z",
        body_text: "Figures attached.",
    });
    const ctx = buildThreadContext(TENANT, PRODUCT, "th-legacy", { nowIso: NOW });
    assert.deepEqual(ctx.people.map((p) => p.address).sort(), ["alice@x.jp", "bob@y.jp", ME]);
    assert.ok(ctx.relationship && ctx.relationship.emails >= 1, "the recipient's thread counts as involving them");
});

try {
    rmSync(dir, { recursive: true, force: true });
} catch {
    /* Windows keeps the open SQLite handle; the OS reclaims temp */
}
if (failures > 0) {
    console.error(`\nthread-context.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\nthread-context.smoke: all checks passed");
