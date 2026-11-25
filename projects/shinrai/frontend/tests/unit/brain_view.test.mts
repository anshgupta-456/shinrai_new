/**
 * brain_view.test.mts — the Brain page labels and files every hit by what it is, and shows its words, not the model's
 * framing or leftover markup. Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Run:
 *   cd projects/shinrai/frontend
 *   node --experimental-strip-types --test tests/unit/brain_view.test.mts
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import { locationLabel, readableExcerpt, sourceKindOf, sourceLabel, tabOf } from "../../src/lib/brainView.ts";

test("every hit lands in the tab of what it is; an attachment came by mail", () => {
    assert.equal(tabOf(sourceKindOf({ document_id: "x", source_kind: "email" })), "mail");
    assert.equal(tabOf(sourceKindOf({ document_id: "x", source_kind: "email_attachment" })), "mail");
    assert.equal(tabOf(sourceKindOf({ document_id: "x", source_kind: "meeting_transcript" })), "meetings");
    assert.equal(tabOf(sourceKindOf({ document_id: "x", source_kind: "document" })), "documents");
    // a hit from a Core that does not label yet is still told apart by its id
    assert.equal(sourceKindOf({ document_id: "email-thread-19fd28a96e5c9b60" }), "email");
    assert.equal(sourceKindOf({ document_id: "att_0a1b" }), "email_attachment");
    assert.equal(sourceKindOf({ document_id: "file_123" }), "document");
});

test("labels say what the hit is, in the UI language; only paged sources show a page", () => {
    assert.equal(sourceLabel("email", "chunk", "en"), "Email");
    assert.equal(sourceLabel("meeting_transcript", "chunk", "ja"), "会議の文字起こし");
    assert.equal(sourceLabel("document", "table", "en"), "Table");
    assert.equal(sourceLabel("document", "chunk", "ja"), "文書");
    assert.equal(locationLabel({ page_start: 3, page_end: 3 }, "document"), "p.3");
    assert.equal(locationLabel({ page_start: 3, page_end: 5 }, "email_attachment"), "p.3–5");
    assert.equal(locationLabel({ page_start: 1, page_end: 1 }, "email"), "", "mail has no pages");
    assert.equal(locationLabel({ page_start: 1, page_end: 1 }, "meeting_transcript"), "");
});

test("the excerpt drops the stamp and headers written for the model, and any markup left in older mail", () => {
    const stored =
        '[Email thread_id: 19fd28a96e5c9b60 | Subject: "PLACEMENT STATS 2026"]\n' +
        "From: noreply@redditmail.com  Date: 2026-08-05T15:28:45.000Z\n" +
        '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN" "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">\r\n\r\n' +
        "<html><head><style>.x{color:red}</style></head><body><p>r/NITJalandhar: PLACEMENT STATS 2026</p>&nbsp;<p>Official stats.</p></body></html>";
    assert.equal(readableExcerpt(stored), "r/NITJalandhar: PLACEMENT STATS 2026 Official stats.");
    const twoMessages = "From: a@x.jp  Date: 2026-01-01T00:00:00Z\nFirst.\nFrom: b@y.jp (continued)  Date: 2026-01-02T00:00:00Z\nSecond.";
    assert.equal(readableExcerpt(twoMessages), "First. Second.");
    // a document's own text is left as it is (only whitespace is folded)
    assert.equal(readableExcerpt("Section 4.2  Warranty:\n36 months from delivery."), "Section 4.2 Warranty: 36 months from delivery.");
    assert.equal(readableExcerpt("A From: line in the middle stays."), "A From: line in the middle stays.");
});

test("an older stored excerpt: a display name in the header line, and invisible preheader filler", () => {
    const stored =
        "[Email thread_id: 1 | Subject: S]\nFrom: Reddit <noreply@redditmail.com>  Date: 2026-08-05T15:28:45.000Z\n" +
        "r/NITJalandhar: PLACEMENT STATS 2026 Dhanyawaad \u034f&zwnj; \u034f&zwnj; \u200b&shy; IllBit5339";
    assert.equal(readableExcerpt(stored), "r/NITJalandhar: PLACEMENT STATS 2026 Dhanyawaad IllBit5339");
});
