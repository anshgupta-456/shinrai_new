/**
 * pageAgentMoat.test.mts — PageAgent moat prompt helper.
 */
import { test } from "node:test";
import assert from "node:assert/strict";

// Inline mirror of buildMoatPrompt (avoid DOM imports in node test runner).
function buildMoatPrompt(moatKind: string, instruction: string, locale: string): string {
    if (locale === "ja") {
        return `【PageAgent→Moat】${instruction}\nこの操作は承認が必要です（${moatKind}）。Assistant で下書きを作成し、信頼のハンコで承認してください。`;
    }
    return `[PageAgent→Moat] ${instruction}\nThis action requires approval (${moatKind}). Draft via Assistant and seal with the trust hanko.`;
}

test("buildMoatPrompt JA mentions hanko", () => {
    const p = buildMoatPrompt("approve", "send email", "ja");
    assert.match(p, /ハンコ/);
    assert.match(p, /approve/);
});

test("buildMoatPrompt EN mentions moat handoff", () => {
    const p = buildMoatPrompt("email_send", "reply", "en");
    assert.match(p, /PageAgent→Moat/);
    assert.match(p, /email_send/);
});
