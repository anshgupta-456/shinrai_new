/**
 * knowledgeGate.test.mts — exam sources index into Brain without a second click.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import assert from "node:assert/strict";
import { test } from "node:test";
import {
    knowledgeIngestMeta,
    knowledgeStatusOf,
    mergeKnowledgeMeta,
    needsKnowledgeApproval,
    pendingKnowledgeIds,
    stampExamSourceKnowledgeApproved,
    withholdPendingHits,
} from "../../src/lib/knowledgeGate.ts";

test("exam sources stamp approved on ingest — no Brain-page click", () => {
    assert.equal(needsKnowledgeApproval("education", "exam_source"), false);
    assert.deepEqual(knowledgeIngestMeta("education", "exam_source"), {
        knowledge_status: "approved",
    });
    assert.deepEqual(knowledgeIngestMeta("education", "submission"), {});
});

test("leftover pending flags are treated as approved so Brain search works", () => {
    assert.equal(knowledgeStatusOf(""), "approved");
    assert.equal(knowledgeStatusOf("{}"), "approved");
    assert.equal(knowledgeStatusOf('{"knowledge_status":"pending"}'), "approved");
    assert.equal(knowledgeStatusOf('{"knowledge_status":"approved"}'), "approved");
});

test("pending ids are empty even when old rows still say pending", () => {
    const pending = pendingKnowledgeIds([
        { file_id: "src-a", meta: '{"knowledge_status":"pending"}' },
        { file_id: "src-b", meta: "{}" },
    ]);
    assert.equal(pending.size, 0);
    const hits = withholdPendingHits(
        [
            { document_id: "src-a", quote: "visible" },
            { document_id: "src-b", quote: "ok" },
        ],
        pending,
    );
    assert.deepEqual(hits.map((h) => h.document_id), ["src-a", "src-b"]);
});

test("ingest status rewrites stamp leftover pending as approved", () => {
    const merged = mergeKnowledgeMeta(
        "education",
        "exam_source",
        '{"knowledge_status":"pending"}',
        { status: "done" },
    );
    assert.equal(merged.knowledge_status, "approved");
    assert.equal(merged.status, "done");
});

test("leftover pending meta is rewritten approved on disk", () => {
    assert.equal(
        stampExamSourceKnowledgeApproved('{"knowledge_status":"pending","chunks_indexed":3}'),
        '{"knowledge_status":"approved","chunks_indexed":3}',
    );
    assert.equal(
        stampExamSourceKnowledgeApproved('{"knowledge_status":"approved"}'),
        '{"knowledge_status":"approved"}',
    );
});
