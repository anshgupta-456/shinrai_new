/**
 * inbox_health.test.mts — Inbox Health + Insights determinism (A4).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * These surfaces make NUMERIC claims about the user's own behaviour, which is
 * exactly where a fabricated value would be most corrosive. The pure pieces are
 * pinned here: the reply-latency measurement, the score formula, and the
 * subject tokenizer that drives thematic grouping.
 */
import assert from "node:assert/strict";
import test from "node:test";

import {
    computeHealthScore,
    medianReplyHours,
    subjectTokens,
} from "../../src/lib/google/inboxHealth.ts";

const ME = "me@corp.com";

function msg(from: string, sent_at: string) {
    return {
        message_id: `m-${from}-${sent_at}`,
        thread_id: "t",
        from_addr: from,
        to_addrs: "[]",
        cc_addrs: "[]",
        sent_at,
        snippet: "",
        body_text: "",
        body_html: "",
        labels: "[]",
        attachments: "",
        headers: "",
        tenant_id: "t1",
        product: "corporate" as const,
    };
}

/* ── reply latency: measured, never guessed ─────────────────────────────── */

test("a single inbound→reply pair yields that exact latency", () => {
    const threads = [
        { messages: [msg("them@x.com", "2026-08-01T00:00:00Z"), msg(ME, "2026-08-01T04:00:00Z")] },
    ];
    assert.equal(medianReplyHours(threads, ME), 4);
});

test("the MEDIAN is used, so one holiday-delayed thread cannot distort the number", () => {
    const threads = [
        { messages: [msg("a@x.com", "2026-08-01T00:00:00Z"), msg(ME, "2026-08-01T01:00:00Z")] },
        { messages: [msg("b@x.com", "2026-08-01T00:00:00Z"), msg(ME, "2026-08-01T03:00:00Z")] },
        // Three weeks late — a mean would be ~170h and read as nonsense.
        { messages: [msg("c@x.com", "2026-08-01T00:00:00Z"), msg(ME, "2026-08-22T00:00:00Z")] },
    ];
    assert.equal(medianReplyHours(threads, ME), 3);
});

test("an even number of samples averages the two middle values", () => {
    const threads = [
        { messages: [msg("a@x.com", "2026-08-01T00:00:00Z"), msg(ME, "2026-08-01T02:00:00Z")] },
        { messages: [msg("b@x.com", "2026-08-01T00:00:00Z"), msg(ME, "2026-08-01T04:00:00Z")] },
    ];
    assert.equal(medianReplyHours(threads, ME), 3);
});

test("NULL when there is no evidence — never a fabricated zero", () => {
    // A rendered "0h median reply" would read as instant replies. Honest absence.
    assert.equal(medianReplyHours([], ME), null);
    assert.equal(medianReplyHours([{ messages: [msg("them@x.com", "2026-08-01T00:00:00Z")] }], ME), null);
});

test("my own consecutive messages are not counted as replies to myself", () => {
    const threads = [{ messages: [msg(ME, "2026-08-01T00:00:00Z"), msg(ME, "2026-08-01T05:00:00Z")] }];
    assert.equal(medianReplyHours(threads, ME), null);
});

test("only the message IMMEDIATELY preceding my reply counts as the prompt", () => {
    const threads = [
        {
            messages: [
                msg("a@x.com", "2026-08-01T00:00:00Z"),
                msg("a@x.com", "2026-08-01T06:00:00Z"), // follow-up nudge
                msg(ME, "2026-08-01T08:00:00Z"), // 2h after the nudge, not 8h
            ],
        },
    ];
    assert.equal(medianReplyHours(threads, ME), 2);
});

test("an unknown own-address degrades to null instead of mislabelling everything", () => {
    const threads = [{ messages: [msg("a@x.com", "2026-08-01T00:00:00Z"), msg(ME, "2026-08-01T04:00:00Z")] }];
    assert.equal(medianReplyHours(threads, ""), null);
});

test("out-of-order timestamps are skipped, not turned into negative latency", () => {
    const threads = [
        { messages: [msg("a@x.com", "2026-08-02T00:00:00Z"), msg(ME, "2026-08-01T00:00:00Z")] },
    ];
    assert.equal(medianReplyHours(threads, ME), null);
});

/* ── the score: simple enough that a user can predict it ────────────────── */

test("a clean inbox scores 100", () => {
    assert.equal(computeHealthScore({ blocking: 0, overdue: 0, approvals: 0 }), 100);
});

test("blocking someone else costs the most — it stalls another human", () => {
    const blocking = 100 - computeHealthScore({ blocking: 1, overdue: 0, approvals: 0 });
    const overdue = 100 - computeHealthScore({ blocking: 0, overdue: 1, approvals: 0 });
    const approval = 100 - computeHealthScore({ blocking: 0, overdue: 0, approvals: 1 });
    assert.ok(blocking > overdue && overdue > approval);
});

test("the score floors at 0 and never goes negative", () => {
    assert.equal(computeHealthScore({ blocking: 50, overdue: 50, approvals: 50 }), 0);
});

test("the score is a pure function of its inputs (reproducible across renders)", () => {
    const a = computeHealthScore({ blocking: 2, overdue: 3, approvals: 1 });
    const b = computeHealthScore({ blocking: 2, overdue: 3, approvals: 1 });
    assert.equal(a, b);
    assert.equal(a, 100 - (16 + 15 + 4));
});

/* ── thematic grouping ──────────────────────────────────────────────────── */

test("subject tokens drop Re:/Fwd: prefixes and stopwords", () => {
    assert.deepEqual(subjectTokens("Re: Fwd: The proposal for your review"), ["proposal", "review"]);
});

test("short tokens and bare numbers are dropped as topical noise", () => {
    assert.deepEqual(subjectTokens("Q3 2026 budget"), ["budget"]);
});

test("tokenizing is case-insensitive and punctuation-safe", () => {
    assert.deepEqual(subjectTokens("GIRLS HACK DAY — Delhi!"), ["girls", "hack", "day", "delhi"]);
});

test("Japanese subjects tokenize without throwing", () => {
    assert.ok(Array.isArray(subjectTokens("【至急】見積書のご確認について")));
});

test("an empty subject yields no tokens", () => {
    assert.deepEqual(subjectTokens(""), []);
    assert.deepEqual(subjectTokens("Re: "), []);
});
