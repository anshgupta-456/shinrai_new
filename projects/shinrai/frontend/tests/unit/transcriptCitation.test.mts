// Hermetic unit tests for src/lib/transcriptCitation.ts — what a citation to a meeting or an audio file shows.
//
// Run:
//   cd projects/shinrai/frontend
//   node --experimental-strip-types --test tests/unit/transcriptCitation.test.mts

import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const { MEETING_TRANSCRIPT_DOC_PREFIX, audioExtOf, transcriptCitationKind, transcriptQuoteStart }: typeof import(
    "../../src/lib/transcriptCitation.ts"
) = await import("../../src/lib/transcriptCitation.ts");

test("a meeting transcript is known by its id, an audio file by its name", () => {
    assert.equal(transcriptCitationKind("transcript_0123456789abcdef01", "Meeting transcript: kestrel-review"), "meeting");
    assert.equal(transcriptCitationKind("file_0123456789abcdef0123", "long-call.m4a"), "audio");
    assert.equal(transcriptCitationKind("file_0123456789abcdef0123", "Voice memo.QTA"), "audio");
    assert.equal(transcriptCitationKind("att_e2694c544ef910f40c5f", "invoice.pdf"), null);
    assert.equal(transcriptCitationKind("email-thread-abc", "Re: transcript_"), null);
});

test("the player is told the audio's extension", () => {
    assert.equal(audioExtOf("long-call.M4A"), ".m4a");
    assert.equal(audioExtOf("contract.pdf"), null);
});

test("who spoke and when come from the excerpt's first line", () => {
    assert.deepEqual(transcriptQuoteStart("[Aiko Sato 0:04] the renewal is approved.\n[S2 0:09] Thanks."), {
        speaker: "Aiko Sato",
        seconds: 4,
        clock: "0:04",
    });
    assert.deepEqual(transcriptQuoteStart("[S1 75:03] long meeting"), { speaker: "S1", seconds: 4503, clock: "75:03" });
    assert.deepEqual(transcriptQuoteStart("[S1 1:02:03] very long"), { speaker: "S1", seconds: 3723, clock: "1:02:03" });
    assert.equal(transcriptQuoteStart("A plain document excerpt [1]."), null);
});

test("the meeting transcript prefix is the one the Core BE writes", () => {
    const be = readFileSync(new URL("../../../BE/src/routes/meetings.ts", import.meta.url), "utf8");
    assert.ok(
        be.includes("const transcriptId = `" + MEETING_TRANSCRIPT_DOC_PREFIX + "${"),
        "BE routes/meetings.ts no longer names transcripts transcript_<id>",
    );
});

test("the excerpt line format is the one the Core BE indexes", () => {
    const be = readFileSync(new URL("../../../BE/src/lib/transcriptBrainIndex.ts", import.meta.url), "utf8");
    assert.ok(be.includes("const line = `[${speaker} ${clock(seg.start)}] ${text}`;"), "BE transcript line format changed");
});

test("a citation of synced mail says Email, not a page number", async () => {
    const { citationWhereLabel } = await import("../../src/lib/transcriptCitation.ts");
    const words = { page: "Page", transcript: "Transcript", email: "Email" };
    assert.equal(
        citationWhereLabel({ document_id: "email-thread-imap-subj:kestrel", title: "Kestrel", quote: "x", page_start: 1, page_end: 1 }, words),
        "Email",
    );
});

test("a citation says where it sits: pages for a document, time and speaker for a transcript", async () => {
    const { citationWhereLabel } = await import("../../src/lib/transcriptCitation.ts");
    const words = { page: "Page", transcript: "Transcript", email: "Email" };
    assert.equal(citationWhereLabel({ document_id: "att_x", title: "a.pdf", quote: "", page_start: 2, page_end: 3 }, words), "Page 2–3");
    assert.equal(citationWhereLabel({ document_id: "att_x", title: "a.pdf", quote: "", page_start: 4, page_end: 4 }, words), "Page 4");
    assert.equal(
        citationWhereLabel(
            { document_id: "transcript_abc", title: "Meeting transcript: x", quote: "[Aiko Sato 0:04] yes", page_start: 1, page_end: 1 },
            words,
        ),
        "Transcript · 0:04 · Aiko Sato",
    );
    assert.equal(
        citationWhereLabel({ document_id: "file_x", title: "call.m4a", quote: "no stamp", page_start: 1, page_end: 1 }, words),
        "Transcript",
    );
});
