/**
 * A meeting's transcript is a document in Files once the BE has written it; other records stay out.
 *
 * 2026-11-27: Files hid every transcript (with recordings and minutes), so a meeting left nothing anyone could open there.
 *
 * Run: node --experimental-strip-types --test tests/unit/filesShown.test.mts
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import { shownInFiles, transcriptBadge, transcriptDocName } from "../../src/lib/filesShown.ts";

const row = (kind: string, meta: Record<string, unknown> = {}) => ({ kind, meta: JSON.stringify(meta) });

test("a meeting transcript with its Markdown document is listed; one set aside or not written yet is not", () => {
    assert.equal(shownInFiles(row("transcript", { blob_ext: ".md" })), true);
    assert.equal(shownInFiles(row("transcript", { blob_ext: ".md", superseded: true })), false);
    assert.equal(shownInFiles(row("transcript", {})), false);
    assert.equal(shownInFiles(row("transcript", { blob_ext: ".json" })), false);
    assert.equal(shownInFiles({ kind: "transcript", meta: "not json" }), false);
});

test("documents are listed; recordings, minutes and grading submissions are not", () => {
    assert.equal(shownInFiles(row("doc", { blob_ext: ".pdf" })), true);
    assert.equal(shownInFiles(row("image")), true);
    for (const kind of ["recording", "minutes", "submission"]) assert.equal(shownInFiles(row(kind, { blob_ext: ".md" })), false, kind);
});

test("a transcript document is named by its file name and badged by what the Brain holds", () => {
    const t = (meta: Record<string, unknown>, name = "Weekly sync — transcript (26 Nov 2026).md") => ({ kind: "transcript", name, meta: JSON.stringify(meta) });
    assert.equal(transcriptDocName(t({ blob_ext: ".md", title: "recording-1793339589309" })), "Weekly sync — transcript (26 Nov 2026).md");
    assert.equal(transcriptDocName(t({ title: "x" }, "transcript:ev-1")), null, "no document yet");
    assert.equal(transcriptDocName({ kind: "doc", name: "a.md", meta: JSON.stringify({ blob_ext: ".md" }) }), null);
    // Indexed before chunk counts were recorded: the row's brain field is what says so.
    assert.equal(transcriptBadge(t({ blob_ext: ".md", brain: "indexed" })), "indexed");
    assert.equal(transcriptBadge(t({ blob_ext: ".md", brain: "pending" })), "embedding");
    assert.equal(transcriptBadge(t({ blob_ext: ".md" })), "embedding");
    assert.equal(transcriptBadge(t({ blob_ext: ".md", brain: "nothing" })), "unindexed");
    assert.equal(transcriptBadge({ kind: "doc", meta: "{}" }), null);
});
