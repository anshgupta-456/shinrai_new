/**
 * knowledgeGate.test.mts — exam sources stay out of retrieval until approved.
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
    withholdPendingHits,
} from "../../src/lib/knowledgeGate.ts";

test("only education exam_source is gated", () => {
    assert.equal(needsKnowledgeApproval("education", "exam_source"), true);
    assert.equal(needsKnowledgeApproval("education", "submission"), false);
    assert.equal(needsKnowledgeApproval("education", "doc"), false);
    assert.equal(needsKnowledgeApproval("corporate", "exam_source"), false);
    assert.equal(needsKnowledgeApproval("corporate", "doc"), false);
});

test("ingest meta is pending only for the gated kind", () => {
    assert.deepEqual(knowledgeIngestMeta("education", "exam_source"), {
        knowledge_status: "pending",
    });
    assert.deepEqual(knowledgeIngestMeta("education", "submission"), {});
    assert.deepEqual(knowledgeIngestMeta("corporate", "exam_source"), {});
});

test("absent knowledge_status is approved (grandfathered rows stay searchable)", () => {
    assert.equal(knowledgeStatusOf(""), "approved");
    assert.equal(knowledgeStatusOf("{}"), "approved");
    assert.equal(knowledgeStatusOf('{"knowledge_status":"pending"}'), "pending");
    assert.equal(knowledgeStatusOf('{"knowledge_status":"approved"}'), "approved");
    assert.equal(knowledgeStatusOf("not-json"), "approved");
});

test("pending ids and withhold are ns-local to the file list given", () => {
    const pending = pendingKnowledgeIds([
        { file_id: "src-a", meta: '{"knowledge_status":"pending"}' },
        { file_id: "src-b", meta: "{}" },
        { file_id: "src-c", meta: '{"knowledge_status":"approved"}' },
    ]);
    assert.deepEqual([...pending], ["src-a"]);
    const hits = withholdPendingHits(
        [
            { document_id: "src-a", quote: "hidden" },
            { document_id: "src-b", quote: "ok" },
        ],
        pending,
    );
    assert.deepEqual(hits.map((h) => h.document_id), ["src-b"]);
});

test("ingest status rewrites do not un-approve a teacher confirmation", () => {
    const merged = mergeKnowledgeMeta(
        "education",
        "exam_source",
        '{"knowledge_status":"approved","status":"done"}',
        { status: "embedding", blob_ext: "pdf" },
    );
    assert.equal(merged.knowledge_status, "approved");
    const stillPending = mergeKnowledgeMeta(
        "education",
        "exam_source",
        '{"knowledge_status":"pending"}',
        { status: "done" },
    );
    assert.equal(stillPending.knowledge_status, "pending");
});
