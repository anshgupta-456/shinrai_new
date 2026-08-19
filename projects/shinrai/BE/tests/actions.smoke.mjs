/**
 * actions.smoke.mjs — INTEGRATION: the Action layer end to end (A3).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Unit tests pin the pure logic; this proves the layer works as a SYSTEM against
 * a real SQLite store: connectors → deterministic extraction → persistence →
 * human lifecycle → audit → re-extraction.
 *
 * The load-bearing assertion is the MERGE one: after a user accepts or dismisses
 * an Action, re-running extraction must NOT resurrect it as a fresh suggestion.
 * A task list that forgets your decisions is worse than no task list, and it is
 * the failure mode a naive "delete and re-insert" pipeline would have.
 *
 * Hermetic: a temp SHINRAI_DB_PATH, cleaned up at the end. No network: GitHub is
 * absent (no account row) so its extractor returns zero candidates by design.
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-actions-"));
process.env.SHINRAI_DB_PATH = join(dir, "actions.db");
// Guarantee the reasoning layer is never reachable in this run: extraction is
// called without allowLlm, but this makes the "no network, no model" claim total.
delete process.env.SHINRAI_FASTLANE_URL;
delete process.env.SHINRAI_GENIUS_URL;

const { openNs } = await import("../src/lib/nsDb.ts");
const { extractActions, getAction, getActionHistory, listActions, transitionAction, InvalidTransitionError } =
    await import("../src/lib/actions/service.ts");

const TENANT = "tenant-actions-1";
const OTHER_TENANT = "tenant-actions-2";
const PRODUCT = "corporate";
const NOW = "2026-08-06T09:00:00.000Z"; // Thursday
const ACTOR = "user-1";

let failures = 0;
async function check(name, fn) {
    try {
        await fn();
        console.log(`  ✓ ${name}`);
    } catch (err) {
        failures += 1;
        console.error(`  ✗ ${name}\n    ${err?.stack ?? err?.message ?? err}`);
    }
}

/* ── seed a namespace with realistic synced data ─────────────────────────── */

function seed(tenant) {
    const h = openNs(tenant, PRODUCT);
    h.upsertGoogleAccount({
        email: "me@corp.com",
        encrypted_refresh: "not-a-real-token",
        scopes: "gmail.modify calendar.events",
    });

    // 1. An explicit approval request with a stated deadline → deterministic.
    h.upsertInboxThread({
        thread_id: "th-approve",
        account_id: "acc",
        subject: "Q3 purchase order",
        snippet: "Can you approve the PO before Friday?",
        participants: JSON.stringify(["rahul@vendor.com"]),
        labels: JSON.stringify(["INBOX", "UNREAD"]),
        unread: 1,
        message_count: 1,
        last_message_at: "2026-08-06T08:00:00.000Z",
    });
    h.upsertInboxMessage({
        message_id: "msg-approve",
        thread_id: "th-approve",
        from_addr: "rahul@vendor.com",
        to_addrs: JSON.stringify(["me@corp.com"]),
        sent_at: "2026-08-06T08:00:00.000Z",
        snippet: "Can you approve the PO before Friday?",
        body_text: "Hi, can you approve the Q3 purchase order before Friday? Thanks.",
    });

    // 2. A newsletter that SHOUTS approval language — must produce NO Action.
    h.upsertInboxThread({
        thread_id: "th-promo",
        account_id: "acc",
        subject: "URGENT: approve your upgrade now!",
        snippet: "Act immediately. Approval required.",
        participants: JSON.stringify(["deals@vendor.com"]),
        labels: JSON.stringify(["INBOX", "UNREAD", "CATEGORY_PROMOTIONS"]),
        unread: 1,
        message_count: 1,
        last_message_at: "2026-08-06T07:00:00.000Z",
    });
    h.upsertInboxMessage({
        message_id: "msg-promo",
        thread_id: "th-promo",
        from_addr: "deals@vendor.com",
        to_addrs: JSON.stringify(["me@corp.com"]),
        sent_at: "2026-08-06T07:00:00.000Z",
        snippet: "Act immediately. Approval required.",
        body_text: "Act immediately! Approval required to keep your discount. Unsubscribe here.",
    });

    // 3. A calendar event inside the horizon → structural attend Action.
    h.upsertCalendarEvent({
        event_id: "ev-standup",
        cal_id: "primary",
        title: "Design review",
        starts_at: "2026-08-07T10:00:00.000Z",
        ends_at: "2026-08-07T11:00:00.000Z",
        location: "Room 3",
        origin: "google",
        meta: JSON.stringify({ description: "Please read the spec beforehand." }),
    });
    return h;
}

seed(TENANT);

/* ── 1. extraction ───────────────────────────────────────────────────────── */

const first = await extractActions(TENANT, PRODUCT, { nowIso: NOW });

await check("extraction produces Actions from synced data with no network or model", () => {
    assert.ok(first.actions.length > 0, "expected at least one Action");
    assert.equal(first.stats.llm, 0, "no Action may come from the model in this run");
    assert.equal(first.stats.reasoning_calls, 0, "no model call may be made");
});

await check("an explicit approval request becomes an approve Action with a stated deadline", () => {
    const a = first.actions.find((x) => x.id === "gmail:email_thread:th-approve:approve");
    assert.ok(a, "expected the approval Action");
    assert.equal(a.action_type, "approve");
    assert.equal(a.deadline?.slice(0, 10), "2026-08-07", "deadline should be the stated Friday");
    assert.equal(a.suggested_by, "deterministic");
    assert.equal(a.status, "suggested");
});

await check("a promotional blast produces NO Action however loudly it says 'approve'", () => {
    const leaked = first.actions.filter((a) => a.source_reference.id === "th-promo");
    assert.deepEqual(leaked, [], "newsletter leaked into the task list");
});

await check("a calendar event becomes a structural attend Action dated by the event itself", () => {
    const a = first.actions.find((x) => x.id === "google_calendar:calendar_event:ev-standup:attend");
    assert.ok(a, "expected the calendar Action");
    assert.equal(a.deadline, "2026-08-07T10:00:00.000Z");
    assert.equal(a.confidence, 0.99);
});

await check("every persisted Action carries evidence and a reason (explainability contract)", () => {
    for (const a of first.actions) {
        assert.ok(a.evidence.length > 0, `no evidence: ${a.id}`);
        assert.ok(a.reasoning.trim().length > 0, `no reasoning: ${a.id}`);
        assert.ok(a.evidence.every((e) => typeof e.ref === "string" && e.ref.length > 0), `bad ref: ${a.id}`);
    }
});

await check("a disconnected connector contributes zero Actions and is not an error", () => {
    // GitHub has no account row in this namespace.
    assert.equal(first.actions.filter((a) => a.source_connector === "github").length, 0);
    assert.equal(first.failures.length, 0, "an absent connector is not a failure");
});

/* ── 2. idempotent re-extraction ─────────────────────────────────────────── */

const second = await extractActions(TENANT, PRODUCT, { nowIso: "2026-08-06T10:00:00.000Z" });

await check("re-extraction is idempotent — no duplicates appear", () => {
    assert.equal(second.actions.length, first.actions.length);
    const ids = second.actions.map((a) => a.id);
    assert.equal(new Set(ids).size, ids.length, "duplicate ids after re-extraction");
});

await check("created_at is preserved across re-extraction ('waiting since' stays true)", () => {
    const a1 = first.actions.find((a) => a.id === "gmail:email_thread:th-approve:approve");
    const a2 = second.actions.find((a) => a.id === "gmail:email_thread:th-approve:approve");
    assert.equal(a2.created_at, a1.created_at);
});

/* ── 3. lifecycle + audit ────────────────────────────────────────────────── */

const TARGET = "gmail:email_thread:th-approve:approve";

await check("accepting records intent, attributes the actor, and writes an audit row", () => {
    const a = transitionAction(TENANT, PRODUCT, TARGET, "accepted", ACTOR, { nowIso: NOW });
    assert.equal(a.status, "accepted");
    assert.equal(a.accepted_by, ACTOR);
    const history = getActionHistory(TENANT, PRODUCT, TARGET);
    assert.equal(history.length, 1);
    assert.equal(history[0].from_status, "suggested");
    assert.equal(history[0].to_status, "accepted");
    assert.equal(history[0].actor, ACTOR);
});

await check("an illegal transition is refused", () => {
    transitionAction(TENANT, PRODUCT, TARGET, "completed", ACTOR, { nowIso: NOW });
    assert.throws(
        () => transitionAction(TENANT, PRODUCT, TARGET, "accepted", ACTOR, { nowIso: NOW }),
        (err) => err instanceof InvalidTransitionError,
        "completed must be terminal",
    );
});

await check("completing stamps completed_at", () => {
    const a = getAction(TENANT, PRODUCT, TARGET);
    assert.equal(a.status, "completed");
    assert.ok(a.completed_at, "completed_at not stamped");
});

await check("a repeated transition to the SAME status is idempotent, with no extra audit row", () => {
    const before = getActionHistory(TENANT, PRODUCT, TARGET).length;
    transitionAction(TENANT, PRODUCT, TARGET, "completed", ACTOR, { nowIso: NOW });
    assert.equal(getActionHistory(TENANT, PRODUCT, TARGET).length, before);
});

await check("an unknown action id is a clean error, not a crash", () => {
    assert.throws(() => transitionAction(TENANT, PRODUCT, "does-not-exist", "accepted", ACTOR));
});

/* ── 4. THE MERGE GUARANTEE ──────────────────────────────────────────────── */

const third = await extractActions(TENANT, PRODUCT, { nowIso: "2026-08-06T11:00:00.000Z" });

await check("a human decision SURVIVES re-extraction — completed work is not resurrected", () => {
    const a = third.actions.find((x) => x.id === TARGET);
    assert.ok(a, "the Action disappeared entirely");
    assert.equal(a.status, "completed", "re-extraction reset a human decision");
    assert.equal(a.accepted_by, ACTOR, "attribution was lost");
    assert.ok(a.completed_at, "completed_at was lost");
});

await check("re-extraction still refreshes the factual fields of a decided Action", () => {
    const a = third.actions.find((x) => x.id === TARGET);
    assert.ok(a.evidence.length > 0);
    assert.equal(a.deadline?.slice(0, 10), "2026-08-07");
});

/* ── 5. namespace separation ─────────────────────────────────────────────── */

seed(OTHER_TENANT);
await extractActions(OTHER_TENANT, PRODUCT, { nowIso: NOW });

await check("Actions never leak across tenants", () => {
    const mine = listActions(TENANT, PRODUCT, { limit: 500 });
    const theirs = listActions(OTHER_TENANT, PRODUCT, { limit: 500 });
    assert.ok(mine.length > 0 && theirs.length > 0);
    // Same ids exist in both namespaces, but the LIFECYCLE is per-namespace:
    // tenant 1 completed this Action; tenant 2 has never touched it.
    assert.equal(mine.find((a) => a.id === TARGET).status, "completed");
    assert.equal(theirs.find((a) => a.id === TARGET).status, "suggested");
});

await check("a foreign tenant's lifecycle history is invisible", () => {
    assert.equal(getActionHistory(OTHER_TENANT, PRODUCT, TARGET).length, 0);
});

await check("Actions never leak across PRODUCTS within a tenant", () => {
    assert.equal(listActions(TENANT, "education", { limit: 500 }).length, 0);
});

/* ── done ────────────────────────────────────────────────────────────────── */

// Best-effort teardown: on Windows the open better-sqlite3 handle keeps the file
// locked (EBUSY), and failing the suite over a temp file would be a lie about
// the product. The OS reclaims the temp dir regardless.
try {
    rmSync(dir, { recursive: true, force: true });
} catch {
    /* temp dir still held by the open DB handle — harmless */
}
if (failures > 0) {
    console.error(`\nactions.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\nactions.smoke: all checks passed");
