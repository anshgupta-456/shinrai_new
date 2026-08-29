/**
 * educationHitlReport.test.mts — §5.3 teacher-minutes per sheet.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Pins: measured medians come only from timestamp pairs that exist (a missing
 * resolved_at is excluded, never counted as zero seconds), parked-overnight
 * reviews are excluded from the capped mean but kept in p90, and the modeled
 * layer embeds its cost constants in the report (the Factory §3 rule).
 * Plus the instrumentation itself: resolveDraft now stamps resolved_at.
 */
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";

import { openDbAt } from "../../src/db/shinraiDb.ts";
import {
    computeEducationHitlReport,
    HITL_COSTS,
} from "../../src/lib/educationHitlReport.ts";

const T0 = "2026-08-29T09:00:00.000Z";
const plus = (s: number) => new Date(Date.parse(T0) + s * 1000).toISOString();

function draft(status: string, resolvedAfterS: number | null): {
    action_kind: string;
    status: string;
    created_at: string;
    resolved_at: string;
} {
    return {
        action_kind: "grading_commit",
        status,
        created_at: T0,
        resolved_at: resolvedAfterS === null ? "" : plus(resolvedAfterS),
    };
}

test("measured: median/p90, overnight parked drafts capped out of the mean", () => {
    const r = computeEducationHitlReport({
        drafts: [
            draft("approved", 60),
            draft("approved", 90),
            draft("approved", 120),
            draft("approved", 8 * 3600), // sealed next morning — parked, not review time
            draft("pending", null), // unresolved: excluded, never zero
            { ...draft("approved", 30), action_kind: "exam_publish" }, // other kind ignored
        ],
        grades: [],
        adjustments: [],
        adjustmentsWindow: 100,
    });
    assert.equal(r.drafts.minted, 5);
    assert.equal(r.drafts.sealed, 4);
    assert.equal(r.drafts.pending, 1);
    assert.equal(r.measured.timed, 4);
    assert.equal(r.measured.median_review_s, 120); // upper median of [60,90,120,28800]
    assert.equal(r.measured.p90_review_s, 8 * 3600);
    assert.equal(r.measured.mean_review_s_capped, 90); // (60+90+120)/3
    assert.equal(r.measured.capped_outliers, 1);
    assert.equal(r.measured.teacher_minutes_per_sheet, 2);
});

test("zero-edit rate + item auto-accept from grades × corrections", () => {
    const r = computeEducationHitlReport({
        drafts: [],
        grades: [
            { grade_id: "g1", submission_id: "s1", items: 10 }, // untouched
            { grade_id: "g2", submission_id: "s2", items: 10 }, // 2 corrections
        ],
        adjustments: [{ submission_id: "s2" }, { submission_id: "s2" }],
        adjustmentsWindow: 100,
    });
    assert.equal(r.measured.zero_edit_grades, 1);
    assert.equal(r.measured.zero_edit_rate, 0.5);
    assert.equal(r.measured.graded_items, 20);
    assert.equal(r.measured.corrected_items, 2);
    assert.equal(r.measured.item_auto_accept_rate, 0.9);

    // Modeled layer embeds its constants and computes the pooled ratio.
    assert.deepEqual(r.modeled.costs, HITL_COSTS);
    const tManual = 2 * (60 + 10 * 45); // 1020 s/sheet
    const tHitl = 25 + (25 + 2 * 15); // 25 + 55
    assert.equal(r.modeled.manual_minutes_per_sheet, Math.round((tManual / 2 / 60) * 10) / 10);
    assert.equal(r.modeled.time_saved_ratio, Math.round((1 - tHitl / tManual) * 1000) / 1000);
});

test("empty namespace: every rate is null, never a flattering zero", () => {
    const r = computeEducationHitlReport({
        drafts: [],
        grades: [],
        adjustments: [],
        adjustmentsWindow: 100,
    });
    assert.equal(r.measured.median_review_s, null);
    assert.equal(r.measured.zero_edit_rate, null);
    assert.equal(r.measured.item_auto_accept_rate, null);
    assert.equal(r.modeled.time_saved_ratio, null);
});

test("instrumentation: resolveDraft stamps resolved_at; pending stays empty", () => {
    const db = openDbAt(join(mkdtempSync(join(tmpdir(), "shinrai-hitl-")), "t.db"));
    const h = db.open("school-a", "education");
    h.insertDraft({
        draft_id: "draft_x",
        action_kind: "grading_commit",
        token: "tok",
        title: "t",
        summary: "",
        expires_at: plus(900),
    });
    assert.equal(h.getDraft("draft_x")?.resolved_at, "");
    const before = Date.now();
    h.resolveDraft("draft_x", "approved");
    const row = h.getDraft("draft_x");
    assert.ok(row);
    const ts = Date.parse(row.resolved_at);
    assert.ok(Number.isFinite(ts) && ts >= before - 1000, row.resolved_at);
    db.close();
});
