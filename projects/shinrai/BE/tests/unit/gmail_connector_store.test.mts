/**
 * gmail_connector_store.test.mts — the briefing card's Gmail signals come from the synced, classified inbox.
 * They used to be 25 live Gmail fetches (~10 s) bucketed by "unread = needs reply", so the Home briefing card was the slowest thing on
 * the dashboard and disagreed with the Email page.
 */
import assert from "node:assert/strict";
import test from "node:test";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-gconn-"));
process.env.SHINRAI_DB_PATH = join(dir, "g.db");
// any call to Google would fail loudly: the store path must not make one
process.env.SHINRAI_GMAIL_API_BASE = "http://127.0.0.1:9";
let fetched = 0;
const realFetch = globalThis.fetch;
globalThis.fetch = (async (...a: Parameters<typeof fetch>) => {
    fetched += 1;
    return realFetch(...a);
}) as typeof fetch;

const { getDb } = await import("../../src/db/shinraiDb.ts");
const { gmailConnector } = await import("../../src/lib/connectors/gmail.ts");
const { classifyInbox, forgetClassifications } = await import("../../src/lib/google/smartCache.ts");
const { forgetCorrespondents } = await import("../../src/lib/google/correspondents.ts");

const ME = "ansh@shristyverse.com";
const iso = (hoursAgo: number) => new Date(Date.now() - hoursAgo * 3_600_000).toISOString();

function seed(tenant: string) {
    forgetClassifications();
    forgetCorrespondents();
    const h = getDb().open(tenant, "corporate");
    h.upsertGoogleAccount({ email: ME, encrypted_refresh: "x", scopes: "gmail.modify calendar.events" });
    const add = (id: string, from: string, subject: string, body: string, opts: { labels?: string[]; unread?: number; to?: string[]; hoursAgo?: number } = {}) => {
        const at = iso(opts.hoursAgo ?? 3);
        h.upsertInboxThread({ thread_id: `th-${id}`, account_id: "google-primary", subject, snippet: body.slice(0, 80), participants: JSON.stringify([from]), labels: JSON.stringify(opts.labels ?? ["INBOX"]), unread: opts.unread ?? 1, message_count: 1, last_message_at: at });
        h.upsertInboxMessage({ message_id: `m-${id}`, thread_id: `th-${id}`, from_addr: from, to_addrs: JSON.stringify(opts.to ?? [ME]), sent_at: at, snippet: body.slice(0, 80), body_text: body, body_html: "" });
    };
    add("ask", "Tanaka <tanaka@partner.example>", "Venue", "Could you confirm the venue for next month?");
    add("ask2", "Mehta <mehta@acme.example>", "Q3", "Submit the Q3 report by Friday.", { hoursAgo: 5 });
    add("promo", "Digest <hello@mailer.example>", "Weekly picks", `${"Roundup. ".repeat(60)}\nUnsubscribe`);
    add("promo-updates", "Careers <careers@jobs.example>", "New jobs for you", "Apply now. Manage your preferences.", { labels: ["INBOX", "CATEGORY_UPDATES"] });
    add("bank", "Axis Bank Alerts <alerts@axis.bank.example>", "INR 57.00 was credited to your A/c.", "Credited.");
    add("noreply", "noreply@portal.example", "Reminder: please confirm", "Please confirm today?");
    // a thread whose last message is mine: waiting on them
    const at = iso(2);
    h.upsertInboxThread({ thread_id: "th-mine", account_id: "google-primary", subject: "Pump order", snippet: "", participants: JSON.stringify(["Priya <priya@vendor.example>"]), labels: '["INBOX"]', unread: 0, message_count: 2, last_message_at: at });
    h.upsertInboxMessage({ message_id: "m-mine-1", thread_id: "th-mine", from_addr: "Priya <priya@vendor.example>", to_addrs: JSON.stringify([ME]), sent_at: iso(4), snippet: "", body_text: "Quote attached.", body_html: "" });
    h.upsertInboxMessage({ message_id: "m-mine-2", thread_id: "th-mine", from_addr: ME, to_addrs: JSON.stringify(["priya@vendor.example"]), sent_at: at, snippet: "", body_text: "Thanks, can you hold 250 units?", body_html: "" });
    return h;
}

test("the card's Gmail signals are the inbox's own needs-reply and waiting-on threads — and make no call to Google", async () => {
    const h = seed("gc-a");
    const before = fetched;
    const signals = await gmailConnector.signals({ tenant: "gc-a", product: "corporate" });
    assert.equal(fetched, before, "no live Gmail call");
    const byId = Object.fromEntries(signals.map((s) => [s.id, s.kind]));
    assert.equal(byId["th-ask"], "email_needs_reply");
    assert.equal(byId["th-ask2"], "email_needs_reply");
    assert.equal(byId["th-mine"], "email_waiting_on");
    for (const excluded of ["th-promo", "th-promo-updates", "th-bank", "th-noreply"]) {
        assert.ok(!(excluded in byId), `${excluded} is bulk, money or automated: not a briefing item`);
    }
    // the old crude rule ("unread = needs reply") would have listed every one of the unread mails above
    assert.equal(signals.length, 3);

    // the SAME classification the Email page and its header counts use
    const view = classifyInbox(h, { ns: "gc-a:corporate", threads: h.listInboxThreads(100), myAddress: ME, nowIso: new Date().toISOString() });
    const expected = [...view.byThread].filter(([, c]) => c.buckets.includes("needs_reply") || c.buckets.includes("waiting_on")).map(([id]) => id).sort();
    assert.deepEqual(signals.map((s) => s.id).sort(), expected);
});

test("signals carry what the card shows: the title, the sender, and the time of the newest message, newest first", async () => {
    seed("gc-b");
    const signals = await gmailConnector.signals({ tenant: "gc-b", product: "corporate" });
    const ask = signals.find((s) => s.id === "th-ask")!;
    assert.equal(ask.source, "gmail");
    assert.equal(ask.title, "Venue");
    assert.match(ask.detail ?? "", /Tanaka/);
    assert.ok(ask.at && !Number.isNaN(Date.parse(ask.at)));
    const times = signals.map((s) => Date.parse(s.at ?? ""));
    assert.deepEqual(times, [...times].sort((a, b) => b - a), "newest first");
});

test("a caller's small limit does not cap the count: it bounds external reads, and this reads the local store", async () => {
    const h = seed("gc-c");
    const all = await gmailConnector.signals({ tenant: "gc-c", product: "corporate" });
    const limited = await gmailConnector.signals({ tenant: "gc-c", product: "corporate", limit: 1 });
    assert.deepEqual(limited.map((s) => s.id), all.map((s) => s.id), "the briefing card counts what the inbox counts");
    assert.equal(limited.length, 3);
    void h;
});

test("a mailbox that is not connected has no signals", async () => {
    forgetClassifications();
    assert.deepEqual(await gmailConnector.signals({ tenant: "gc-nobody", product: "corporate" }), []);
});

test("it answers again from the cache: the same signals, quickly", async () => {
    seed("gc-d");
    const first = await gmailConnector.signals({ tenant: "gc-d", product: "corporate" });
    const t0 = Date.now();
    const second = await gmailConnector.signals({ tenant: "gc-d", product: "corporate" });
    assert.deepEqual(second, first, "the same answer from the cache");
    assert.ok(Date.now() - t0 < 250, "and fast");
});

test.after(() => {
    globalThis.fetch = realFetch;
    getDb().close();
    rmSync(dir, { recursive: true, force: true });
});
