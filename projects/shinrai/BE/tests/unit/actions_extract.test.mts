/**
 * actions_extract.test.mts — the DETERMINISTIC extraction engine (A3).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * These tests are the milestone's core guarantee. If deterministic extraction is
 * correct, the model is not needed for the overwhelming majority of work — and
 * the two rules that matter most are pinned here:
 *   1. a deadline is produced ONLY when one was literally stated;
 *   2. `needsReasoning` stays false for everything a rule already handles, so
 *      inference cannot creep in through the side door.
 */
import assert from "node:assert/strict";
import test from "node:test";

import {
    computePriority,
    detectDeadline,
    detectIntent,
    needsReasoning,
} from "../../src/lib/actions/extract.ts";

// A Thursday, so weekday maths is checkable by hand.
const NOW = "2026-08-06T09:00:00.000Z";

function day(iso: string | undefined): string {
    return (iso ?? "").slice(0, 10);
}

/* ── deadlines: stated only, never invented ─────────────────────────────── */

test("NO deadline is produced when the text states none", () => {
    // The single most damaging thing this layer could do is invent one.
    assert.equal(detectDeadline("Can you take a look at the proposal?", NOW), null);
    assert.equal(detectDeadline("", NOW), null);
    assert.equal(detectDeadline("We should move fast on this.", NOW), null);
});

test("'before Friday' resolves to the next Friday", () => {
    const d = detectDeadline("Please review before Friday.", NOW);
    assert.equal(day(d?.iso), "2026-08-07"); // Thursday + 1
    assert.match(d!.quote, /before Friday/);
});

test("a named weekday that IS today resolves to today", () => {
    const d = detectDeadline("Please send it by Thursday.", NOW);
    assert.equal(day(d?.iso), "2026-08-06");
});

test("'today' / EOD / 本日中 resolve to the end of today", () => {
    for (const text of ["Need it today.", "Please confirm by EOD.", "本日中にご対応ください。"]) {
        assert.equal(day(detectDeadline(text, NOW)?.iso), "2026-08-06", text);
    }
});

test("'tomorrow' / 明日 resolve to the next day", () => {
    assert.equal(day(detectDeadline("Ship it tomorrow.", NOW)?.iso), "2026-08-07");
    assert.equal(day(detectDeadline("明日までにお願いします。", NOW)?.iso), "2026-08-07");
});

test("an explicit ISO date wins over everything else in the text", () => {
    const d = detectDeadline("Tomorrow is busy; the hard date is 2026-09-01.", NOW);
    assert.equal(day(d?.iso), "2026-09-01");
});

test("English month/day parses in both orders", () => {
    assert.equal(day(detectDeadline("Due by Aug 15.", NOW)?.iso), "2026-08-15");
    assert.equal(day(detectDeadline("Due by 15 August.", NOW)?.iso), "2026-08-15");
});

test("Japanese 8月15日 parses", () => {
    assert.equal(day(detectDeadline("8月15日までに提出してください。", NOW)?.iso), "2026-08-15");
});

test("a month/day already past rolls to next year, not backwards", () => {
    assert.equal(day(detectDeadline("Due by Jan 10.", NOW)?.iso), "2027-01-10");
});

test("'within 5 days' resolves relative to now", () => {
    assert.equal(day(detectDeadline("Please respond within 5 days.", NOW)?.iso), "2026-08-11");
});

test("an impossible date is rejected rather than coerced", () => {
    assert.equal(detectDeadline("Due by Feb 30.", NOW), null);
});

test("deadlines land at end-of-day, not midnight (a stated day means its close)", () => {
    assert.match(detectDeadline("by Friday", NOW)!.iso, /T23:59:59/);
});

test("a garbage clock yields null instead of throwing", () => {
    assert.equal(detectDeadline("by Friday", "not-a-date"), null);
});

/* ── intent: what work is being asked for ───────────────────────────────── */

test("an approval request outranks the generic question it contains", () => {
    const i = detectIntent("Can you approve the purchase order?");
    assert.equal(i?.action_type, "approve");
    assert.match(i!.quote, /approve the purchase order/);
});

test("a review request is detected", () => {
    assert.equal(detectIntent("Please review the attached proposal.")?.action_type, "review");
});

test("a scheduling request is detected", () => {
    assert.equal(detectIntent("Are you free Tuesday to set up a call?")?.action_type, "schedule");
});

test("a bare question falls through to reply", () => {
    assert.equal(detectIntent("What is the current headcount?")?.action_type, "reply");
});

test("text that asks for nothing yields NO intent — the common case", () => {
    assert.equal(detectIntent("Thanks, received."), null);
    assert.equal(detectIntent("FYI, the office is closed Monday."), null);
    assert.equal(detectIntent(""), null);
    assert.equal(detectIntent("   "), null);
});

test("Japanese approval and review requests are detected", () => {
    assert.equal(detectIntent("見積書のご承認をお願いします。")?.action_type, "approve");
    assert.equal(detectIntent("資料をご確認ください。")?.action_type, "review");
});

test("every detected intent carries a verbatim quote for evidence", () => {
    for (const text of [
        "Can you approve this?",
        "Please review the doc.",
        "Can we meet Friday?",
        "Where are we on the migration?",
    ]) {
        const i = detectIntent(text);
        assert.ok(i, text);
        assert.ok(i!.quote.length > 0, `empty quote for: ${text}`);
    }
});

/* ── the LLM gate: inference must not creep in ──────────────────────────── */

test("needsReasoning is FALSE for everything a deterministic rule handles", () => {
    // Each of these is fully solved above; spending inference on them would be
    // slower AND less reliable.
    for (const text of [
        "Please review before Friday.",
        "Can you approve the purchase order?",
        "Are you free Tuesday?",
        "承認をお願いします。",
    ]) {
        assert.equal(needsReasoning(text), false, text);
    }
});

test("needsReasoning is FALSE for short text even when it looks conditional", () => {
    assert.equal(needsReasoning("review after lunch"), false);
});

test("needsReasoning is TRUE for a substantial compositional passage", () => {
    const text =
        "The deployment should happen after legal signs off on the updated terms and " +
        "once QA confirms the regression tests have passed on the release branch.";
    assert.equal(needsReasoning(text), true);
});

test("needsReasoning tolerates empty input", () => {
    assert.equal(needsReasoning(""), false);
});

/* ── priority: deterministic, from wording and deadline distance ────────── */

test("urgent wording sets urgent priority", () => {
    assert.equal(computePriority("ASAP please", null, NOW).priority, "urgent");
    assert.equal(computePriority("至急ご対応ください", null, NOW).priority, "urgent");
});

test("a passed deadline is urgent", () => {
    assert.equal(computePriority("x", "2026-08-01T00:00:00Z", NOW).priority, "urgent");
});

test("deadline distance maps to high / normal / low", () => {
    assert.equal(computePriority("x", "2026-08-07T23:59:59Z", NOW).priority, "high");
    assert.equal(computePriority("x", "2026-08-11T23:59:59Z", NOW).priority, "normal");
    assert.equal(computePriority("x", "2026-09-30T23:59:59Z", NOW).priority, "low");
});

test("no wording and no deadline is normal, and says so", () => {
    const p = computePriority("just a note", null, NOW);
    assert.equal(p.priority, "normal");
    assert.match(p.reason, /no urgency wording and no stated deadline/);
});

test("every priority verdict carries a human reason (explainability contract)", () => {
    for (const [text, dl] of [["ASAP", null], ["x", "2026-08-07T00:00:00Z"], ["x", null]] as const) {
        assert.ok(computePriority(text, dl, NOW).reason.length > 0);
    }
});
