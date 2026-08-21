/**
 * W1.5 (b)+(c) — last-token turn gates.
 *
 * localeGate must stay a short language directive (no table/chart priming).
 * When the turn is grounded, GROUNDED TASK is the last instruction the model
 * reads so recency points at the numbered excerpts, not viz affordances.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import {
    GROUNDED_TASK_DIRECTIVE,
    groundedTaskDirective,
    localeGate,
    webGate,
} from "../../src/lib/turnGates.ts";

test("localeGate is language-only — no table/chart/viz priming", () => {
    const en = localeGate("en");
    const ja = localeGate("ja");
    assert.match(en, /UI LOCALE: EN \(English\)/);
    assert.match(ja, /UI LOCALE: JA \(日本語\)/);
    assert.match(en, /ANSWER LANGUAGE \(non-negotiable\)/);
    assert.match(en, /CITATION MARKERS \(TRUST\)/);
    for (const g of [en, ja]) {
        assert.doesNotMatch(g, /shinrai-viz/i);
        assert.doesNotMatch(g, /chart titles/i);
        assert.doesNotMatch(g, /column labels/i);
        assert.doesNotMatch(g, /headings, tables/);
    }
});

test("webGate still names the hard on-prem refuse when disabled", () => {
    assert.match(webGate(true), /WEB ACCESS: ENABLED/);
    assert.match(webGate(false), /WEB ACCESS: DISABLED/);
    assert.match(webGate(false), /MUST NOT call web_research/);
});

test("groundedTaskDirective is omitted when the turn is ungrounded", () => {
    assert.equal(groundedTaskDirective(false), null);
});

test("groundedTaskDirective re-points at numbered excerpts and forbids opening viz", () => {
    const d = groundedTaskDirective(true);
    assert.equal(d, GROUNDED_TASK_DIRECTIVE);
    assert.match(d!, /GROUNDED TASK/);
    assert.match(d!, /SHINRAI_RETRIEVED_SOURCES/);
    assert.match(d!, /\[1\]/);
    assert.match(d!, /Copy distinctive modifiers/);
    assert.match(d!, /even when it is not \[1\]/);
    assert.match(d!, /Do not open with a table or a shinrai-viz block/i);
    assert.match(d!, /Do not invent/);
});
