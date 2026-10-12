// Hermetic unit tests for src/lib/replyDraftView.ts — what the compose form must not let through, and where a
// draft's sources open.
//
// The placeholder pattern is a CONTRACT with the Core BE (BE/src/lib/google/replyDraft.ts): the BE reports the
// placeholders it left, the form refuses to send while any remain. If the two patterns drifted, the form would let
// a "[TBD: unit price]" go out, or block a finished draft. The filesystem read below pins them together.
//
// Run:
//   cd projects/shinrai/frontend
//   node --experimental-strip-types --test tests/unit/replyDraftView.test.mts

import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const { DRAFT_PLACEHOLDER_SOURCE, draftPlaceholders, draftSourceHref, promisesStillIn }: typeof import("../../src/lib/replyDraftView.ts") =
    await import("../../src/lib/replyDraftView.ts");

test("the placeholders the drafter writes are found, each once", () => {
    const body = "単価は【要確認：単価】です。納期は【要確認：納期】。\n【氏名】\n[TBD: delivery date] 【要確認：単価】";
    assert.deepEqual(draftPlaceholders(body), ["【要確認：単価】", "【要確認：納期】", "【氏名】", "[TBD: delivery date]"]);
});

test("ordinary Japanese emphasis and bracketed numbers are not placeholders", () => {
    assert.deepEqual(draftPlaceholders("【重要】【お見積り】のご案内です。合計 [1,000] 個。"), []);
    assert.deepEqual(draftPlaceholders("Best regards,\nAiko"), []);
});

test("English placeholders are case-insensitive", () => {
    assert.deepEqual(draftPlaceholders("Thanks,\n[your name]"), ["[your name]"]);
});

test("the pattern is the one the Core BE writes", () => {
    const be = readFileSync(new URL("../../../BE/src/lib/google/replyDraft.ts", import.meta.url), "utf8");
    const m = /const PLACEHOLDER_RE =\s*\/(.+)\/gi;/.exec(be);
    assert.ok(m, "BE PLACEHOLDER_RE not found — was it renamed?");
    assert.equal(m[1], DRAFT_PLACEHOLDER_SOURCE.replace(/\\\\/g, "\\"));
});

test("a flagged promise is shown only while it is still in the text", () => {
    const flagged = ["We will send the updated invoice shortly.", "別途、請求書をお送りいたします。", "We will ship a very long order …"];
    const body = "Dear Mr. Carter,\n\nWe will send the updated\ninvoice shortly.\n\n別途、請求書を お送りいたします。";
    assert.deepEqual(promisesStillIn(body, flagged), [flagged[0], flagged[1]], "edited spacing and line breaks still match");
    assert.deepEqual(promisesStillIn("I removed those promises.", flagged), []);
    assert.deepEqual(promisesStillIn("anything", undefined), [], "an older draft has no such field");
    assert.deepEqual(promisesStillIn("We will ship a very long order and more", [flagged[2]!]), [flagged[2]], "a truncated sentence (…) still matches its start");
});

test("each kind of source opens where it lives", () => {
    assert.equal(draftSourceHref("corporate", "email-thread-imap-subj:quasar-9 po 4471"), "/corporate/email?thread=imap-subj%3Aquasar-9%20po%204471");
    assert.equal(draftSourceHref("corporate", `email-thread-h-${"a".repeat(40)}`), "/corporate/email");
    assert.equal(draftSourceHref("corporate", "transcript_0123456789abcdef01"), "/corporate/meetings");
    assert.equal(draftSourceHref("corporate", "att_2359dd8ce11a090d82f6"), "/corporate/files?file=att_2359dd8ce11a090d82f6");
    assert.equal(draftSourceHref("education", "file_abc"), "/education/files?file=file_abc");
});
