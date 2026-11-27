/**
 * suggestionProductHint — the product line the follow-up chips are written from names the chat's own product.
 * Found live 2026-11-27: a Factory chat was described to the chip writer as Corporate, and its chips offered
 * "Check calendar for next week" in a product that has no calendar.
 */
import assert from "node:assert/strict";
import { test } from "node:test";
import { suggestionProductHint } from "../../src/lib/productContext.ts";

test("a Factory chat's chips are written for Factory, which has no calendar or meetings", () => {
    const hint = suggestionProductHint("factory");
    assert.match(hint, /FACTORY/);
    assert.match(hint, /no calendar or meetings/);
    assert.doesNotMatch(hint, /Corporate/);
});

test("Corporate and Education keep their own lines", () => {
    assert.match(suggestionProductHint("corporate"), /^Product: Corporate \(email, calendar, meetings/);
    assert.match(suggestionProductHint("education"), /^Product: Education \(grading, exams/);
});
