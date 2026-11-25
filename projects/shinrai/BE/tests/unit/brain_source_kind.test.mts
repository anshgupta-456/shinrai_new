/**
 * brain_source_kind.test.mts — every Brain search hit says what it is, so the Brain page can label and filter it.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Run:
 *   cd projects/shinrai/BE
 *   node --experimental-strip-types --test tests/unit/brain_source_kind.test.mts
 */
import { test } from "node:test";
import assert from "node:assert/strict";

const { brainSourceKind, labelSearchSources } = await import("../../src/lib/brainSourceKind.ts");

const transcript = { kind: "transcript", meta: "{}" };
const audio = { kind: "recording", meta: JSON.stringify({ status: "done", segments: [{ text: "hi" }] }) };
const replaced = { kind: "transcript", meta: JSON.stringify({ superseded: true }) };
const pdf = { kind: "document", meta: "{}" };

test("mail, attachments, transcripts and documents are told apart", () => {
    assert.equal(brainSourceKind("email-thread-19fd28a96e5c9b60", null), "email");
    assert.equal(brainSourceKind("att_0123abcd", pdf), "email_attachment", "an attachment is mail's, whatever its file row says");
    assert.equal(brainSourceKind("file_abc", transcript), "meeting_transcript");
    assert.equal(brainSourceKind("file_rec", audio), "meeting_transcript", "a finished recording outside a meeting is a transcript too");
    assert.equal(brainSourceKind("file_old", replaced), "document", "a replaced transcript is not indexed as one");
    assert.equal(brainSourceKind("file_pdf", pdf), "document");
    assert.equal(brainSourceKind("file_gone", null), "document", "a document whose row is gone is still a document");
    assert.equal(brainSourceKind("file_bad", { kind: "transcript", meta: "{not json" }), "meeting_transcript");
});

test("labelSearchSources adds source_kind to every hit, asks the store once per document, and keeps everything else", () => {
    const asked: string[] = [];
    const rows: Record<string, { kind: string; meta: string | null }> = { file_t: transcript, file_d: pdf };
    const body = {
        results: [
            { chunk_id: "a", document_id: "email-thread-1", content: "x", score: 0.9 },
            { chunk_id: "b", document_id: "file_t", content: "y", score: 0.8 },
            { chunk_id: "c", document_id: "file_t", content: "z", score: 0.7 },
            { chunk_id: "d", document_id: "att_9", content: "w", score: 0.6 },
            { chunk_id: "e", document_id: "file_d", content: "v", score: 0.5 },
            { chunk_id: "f", content: "no id" },
        ],
        dense_used: true,
        rerank_used: true,
    };
    const out = labelSearchSources(body, (id: string) => (asked.push(id), rows[id] ?? null)) as {
        results: { source_kind?: string; content?: string }[];
        dense_used?: boolean;
    };
    assert.deepEqual(
        out.results.map((r) => r.source_kind),
        ["email", "meeting_transcript", "meeting_transcript", "email_attachment", "document", undefined],
    );
    assert.deepEqual(asked, ["file_t", "file_d"], "mail ids never touch the store, and each file is looked up once");
    assert.equal(out.dense_used, true);
    assert.equal(out.results[0]!.content, "x");
    assert.deepEqual(body.results[0], { chunk_id: "a", document_id: "email-thread-1", content: "x", score: 0.9 }, "the input is not changed");
});

test("anything that is not a search answer passes through, and a store that throws leaves the hit a document", () => {
    assert.equal(labelSearchSources(null, () => null), null);
    assert.deepEqual(labelSearchSources({ error: "x" }, () => null), { error: "x" });
    const out = labelSearchSources({ results: [{ document_id: "file_x" }] }, () => {
        throw new Error("store down");
    }) as { results: { source_kind: string }[] };
    assert.equal(out.results[0]!.source_kind, "document");
});
