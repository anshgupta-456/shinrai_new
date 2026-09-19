/**
 * toBrainIndexChunk — ingest sidecar fields that must reach GBrain /index.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { toBrainIndexChunk } from "../../src/lib/brainIndexChunk.ts";

test("forwards section_id and section_path so identity header is not just the filename", () => {
    const row = toBrainIndexChunk(
        {
            content: "国内子会社にも適用する。",
            char_start: 10,
            char_end: 22,
            page_start: 2,
            page_end: 2,
            section_id: "s1",
            section_path: "第1章 総則 › 1.2 適用範囲",
        },
        3,
        [1, 2, 3, 4],
    );
    assert.ok(row);
    assert.equal(row.index, 3);
    assert.equal(row.content, "国内子会社にも適用する。");
    assert.equal(row.section_id, "s1");
    assert.equal(row.section_path, "第1章 総則 › 1.2 適用範囲");
    assert.deepEqual(row.bbox, [1, 2, 3, 4]);
});

test("omits section keys when absent so pre-section corpora stay byte-compatible", () => {
    const row = toBrainIndexChunk({ content: "bare", page_start: 1 }, 0);
    assert.ok(row);
    assert.ok(!("section_id" in row));
    assert.ok(!("section_path" in row));
    assert.ok(!("primary_content" in row));
});

test("forwards primary_content so citations can quote the clean span", () => {
    const row = toBrainIndexChunk(
        {
            content: "tail overlap\n\nCash from operations 340.1",
            primary_content: "Cash from operations 340.1",
            char_start: 14,
            char_end: 42,
            page_start: 7,
        },
        1,
    );
    assert.ok(row);
    assert.equal(row.primary_content, "Cash from operations 340.1");
    assert.equal(row.content, "tail overlap\n\nCash from operations 340.1");
});

test("forwards table-row meta so retrieval_text can carry column headers", () => {
    const row = toBrainIndexChunk(
        {
            content: "Cash from Operations     340.1",
            meta: {
                block_type: "table_row",
                row_label: "Activity: Cash from Operations, USD mm: 340.1",
                numbers: ["340.1"],
            },
        },
        2,
    );
    assert.ok(row);
    assert.equal(row.meta?.block_type, "table_row");
    assert.equal(row.meta?.row_label, "Activity: Cash from Operations, USD mm: 340.1");
});

test("forwards Stage 3 envelope keys and drops unknown meta", () => {
    const row = toBrainIndexChunk(
        {
            content: "Cash from operations was 340.1 million USD.",
            meta: {
                block_type: "prose",
                numbers: ["340.1"],
                dates: ["FY2023", "Q2"],
                currencies: ["USD"],
                units: ["million USD"],
                entities: ["VanArsdel Ltd."],
                lang: "en",
                position_ratio: 0.25,
                chunks_total: 8,
                source_lane: "deterministic",
                char_density: 812,
                secret: "nope",
            },
        },
        0,
    );
    assert.ok(row);
    assert.equal(row.meta?.block_type, "prose");
    assert.deepEqual(row.meta?.numbers, ["340.1"]);
    assert.deepEqual(row.meta?.dates, ["FY2023", "Q2"]);
    assert.deepEqual(row.meta?.entities, ["VanArsdel Ltd."]);
    assert.equal(row.meta?.position_ratio, 0.25);
    assert.ok(!("secret" in (row.meta ?? {})));
});

test("returns null for empty content", () => {
    assert.equal(toBrainIndexChunk({ content: "   " }, 0), null);
});
