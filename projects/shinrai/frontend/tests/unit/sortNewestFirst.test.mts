import assert from "node:assert/strict";
import test from "node:test";

import { sortNewestFirst } from "../../src/lib/email-view.ts";

const t = (id: string, date: string, extra: Record<string, unknown> = {}) => ({ thread_id: id, date, ...extra });
const ids = (xs: Array<{ thread_id: string }>) => xs.map((x) => x.thread_id);

test("newest first by the time of the latest message", () => {
    const out = sortNewestFirst([t("old", "2026-10-01T09:00:00.000Z"), t("new", "2026-10-20T13:23:30.000Z"), t("mid", "2026-10-10T00:00:00.000Z")]);
    assert.deepEqual(ids(out), ["new", "mid", "old"]);
});

test("urgency does not reorder: an urgent old thread stays below a normal newer one", () => {
    const out = sortNewestFirst([
        t("urgent-but-old", "2026-10-01T09:00:00.000Z", { triage: { urgency: "urgent" } }),
        t("normal-new", "2026-10-20T09:00:00.000Z", { triage: { urgency: "normal" } }),
        t("low-newest", "2026-10-21T09:00:00.000Z", { triage: { urgency: "low" } }),
    ]);
    assert.deepEqual(ids(out), ["low-newest", "normal-new", "urgent-but-old"]);
});

test("dates are compared as TIME, not text: other offsets and other formats sort correctly", () => {
    // 2026-10-20 09:00 at +09:00 is 00:00Z — OLDER than 2026-10-20 05:00Z, although "…T09:00…" > "…T05:00…" as text
    const out = sortNewestFirst([
        t("tokyo-9am", "2026-10-20T09:00:00+09:00"),
        t("utc-5am", "2026-10-20T05:00:00.000Z"),
        t("rfc2822-newest", "Tue, 20 Oct 2026 12:00:00 +0000"),
    ]);
    assert.deepEqual(ids(out), ["rfc2822-newest", "utc-5am", "tokyo-9am"]);
});

test("a thread with no usable date goes last; the others stay in order", () => {
    const out = sortNewestFirst([t("none", ""), t("a", "2026-10-02T00:00:00Z"), t("bad", "not a date"), t("b", "2026-10-03T00:00:00Z")]);
    assert.deepEqual(ids(out), ["b", "a", "none", "bad"], "undated ones last, in the order they came");
});

test("equal times keep the order they arrived in (a stable sort)", () => {
    const same = "2026-10-20T10:00:00.000Z";
    assert.deepEqual(ids(sortNewestFirst([t("x", same), t("y", same), t("z", same)])), ["x", "y", "z"]);
});

test("the input is not modified; empty and single lists are fine", () => {
    const input = [t("a", "2026-10-01T00:00:00Z"), t("b", "2026-10-02T00:00:00Z")];
    const before = ids(input);
    sortNewestFirst(input);
    assert.deepEqual(ids(input), before);
    assert.deepEqual(sortNewestFirst([]), []);
    assert.deepEqual(ids(sortNewestFirst([t("only", "2026-10-01T00:00:00Z")])), ["only"]);
});

test("a long list in scrambled order comes out strictly descending", () => {
    const base = Date.parse("2026-10-20T00:00:00Z");
    const scrambled = Array.from({ length: 200 }, (_, i) => t(`t${i}`, new Date(base - ((i * 7919) % 200) * 60_000).toISOString()));
    const out = sortNewestFirst(scrambled);
    for (let i = 1; i < out.length; i++) assert.ok(Date.parse(out[i - 1]!.date) >= Date.parse(out[i]!.date), `position ${i}`);
});
