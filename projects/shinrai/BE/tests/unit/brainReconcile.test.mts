/**
 * brainReconcile.test.mts — a document Files calls indexed is in the Brain, or it is read again.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * 2026-11-27: 26 `done` documents (the user's résumé, job descriptions, reports) were in no Brain index — indexed into an
 * earlier deployment's Brain — and the Files preview still showed their text.
 */
import assert from "node:assert/strict";
import test from "node:test";

import type { FileRow } from "../../src/types/shinraiDb.d.ts";
import {
    MAX_REREADS_PER_PASS,
    RECHECK_AFTER_MS,
    SPAM_REASON,
    forgetReconcileMemory,
    reconcileBrainDocuments,
    type ReconcileDeps,
} from "../../src/lib/brainReconcile.ts";

function row(id: string, at: string, meta: Record<string, unknown>, over: Partial<FileRow> = {}): FileRow {
    return {
        file_id: id,
        tenant_id: "t",
        product: "corporate",
        name: `${id}.pdf`,
        kind: "doc",
        folder: "/",
        size_bytes: 10,
        created_at: at,
        meta: JSON.stringify(meta),
        ...over,
    } as FileRow;
}
const DONE = { status: "done", chunks_indexed: 6, blob_ext: ".pdf" };

function deps(held: Record<string, boolean | null>, over: Partial<ReconcileDeps> = {}) {
    const asked: string[] = [];
    const reread: string[] = [];
    const patched: Array<[string, Record<string, unknown>]> = [];
    let clock = Date.parse("2026-11-27T08:00:00Z");
    const d: ReconcileDeps = {
        inBrain: async (_t, _p, id) => (asked.push(id), id in held ? held[id]! : true),
        hasBrain: () => true,
        hasOriginal: () => true,
        isSpam: () => false,
        supported: (name) => /\.(pdf|docx|png)$/.test(name),
        patchMeta: (r, patch) => patched.push([r.file_id, patch]),
        reread: (r) => reread.push(r.file_id),
        now: () => clock,
        ...over,
    };
    return { d, asked, reread, patched, advance: (ms: number) => (clock += ms) };
}

test("a done document the Brain does not hold is read again from its original; one it holds is left alone", async () => {
    forgetReconcileMemory();
    const rows = [row("resume", "2026-08-23T10:00:00Z", DONE), row("report", "2026-08-22T10:00:00Z", DONE)];
    const s = deps({ resume: false, report: true });
    const r = await reconcileBrainDocuments(rows, s.d);
    assert.deepEqual(s.reread, ["resume"]);
    assert.deepEqual(r, { checked: 2, present: 1, reread: 1, spam: 0, no_original: 0, stopped: false });
    assert.deepEqual(s.patched, [["resume", { status: "processing", retryable: false, ocr_pending: false, reread_reason: "not found in the Brain" }]]);
});

test("only documents that were read and held text: not recordings, transcripts, failures or empty reads", async () => {
    forgetReconcileMemory();
    const rows = [
        row("rec", "2026-11-01T00:00:00Z", DONE, { kind: "recording", name: "a.webm" }),
        row("tr", "2026-11-01T00:00:00Z", DONE, { kind: "transcript" }),
        row("failed", "2026-11-01T00:00:00Z", { ...DONE, status: "failed" }),
        row("empty", "2026-11-01T00:00:00Z", { ...DONE, chunks_indexed: 0 }),
        row("noblob", "2026-11-01T00:00:00Z", { status: "done", chunks_indexed: 3 }),
        row("odd", "2026-11-01T00:00:00Z", DONE, { name: "notes.xyz" }),
    ];
    const s = deps(Object.fromEntries(rows.map((r) => [r.file_id, false])));
    const r = await reconcileBrainDocuments(rows, s.d);
    assert.deepEqual(s.asked, []);
    assert.equal(r.checked, 0);
});

test("when the Brain cannot answer, the pass stops and sends nothing to be read", async () => {
    forgetReconcileMemory();
    const rows = [row("a", "2026-11-03T00:00:00Z", DONE), row("b", "2026-11-02T00:00:00Z", DONE), row("c", "2026-11-01T00:00:00Z", DONE)];
    const s = deps({ a: null, b: false, c: false });
    const r = await reconcileBrainDocuments(rows, s.d);
    assert.equal(r.stopped, true);
    assert.deepEqual(s.asked, ["a"], "newest first, and nothing after the unanswered one");
    assert.deepEqual(s.reread, []);
    const thrown = deps({}, { inBrain: async () => { throw new Error("socket"); } });
    assert.equal((await reconcileBrainDocuments(rows, thrown.d)).stopped, true);
    assert.deepEqual(thrown.reread, []);
});

test("an attachment taken out as spam is not read back in; its row says why instead of done", async () => {
    forgetReconcileMemory();
    const s = deps({ promo: false }, { isSpam: (r) => r.file_id === "promo" });
    const r = await reconcileBrainDocuments([row("promo", "2026-11-27T00:00:00Z", DONE, { name: "promo.png" })], s.d);
    assert.deepEqual(s.reread, []);
    assert.deepEqual(s.patched, [["promo", { status: "failed", retryable: false, reason: SPAM_REASON }]]);
    assert.equal(r.spam, 1);
});

test("a missing document with no original left says so", async () => {
    forgetReconcileMemory();
    const s = deps({ gone: false }, { hasOriginal: () => false });
    const r = await reconcileBrainDocuments([row("gone", "2026-11-27T00:00:00Z", DONE)], s.d);
    assert.deepEqual(s.reread, []);
    assert.equal(r.no_original, 1);
    assert.equal(s.patched[0]![1].status, "failed");
});

test("a document found in the Brain is not asked about again for a day; a missing one is asked again next time", async () => {
    forgetReconcileMemory();
    const rows = [row("held", "2026-11-02T00:00:00Z", DONE)];
    const s = deps({ held: true });
    await reconcileBrainDocuments(rows, s.d);
    await reconcileBrainDocuments(rows, s.d);
    assert.deepEqual(s.asked, ["held"]);
    s.advance(RECHECK_AFTER_MS + 1);
    await reconcileBrainDocuments(rows, s.d);
    assert.deepEqual(s.asked, ["held", "held"]);
});

test("a product with no Brain is skipped, and one pass sends at most a bounded number", async () => {
    forgetReconcileMemory();
    const off = deps({ x: false }, { hasBrain: () => false });
    assert.equal((await reconcileBrainDocuments([row("x", "2026-11-01T00:00:00Z", DONE)], off.d)).checked, 0);
    const many = Array.from({ length: MAX_REREADS_PER_PASS + 5 }, (_, i) => row(`m${String(i).padStart(3, "0")}`, `2026-10-${String((i % 28) + 1).padStart(2, "0")}T00:00:00Z`, DONE));
    const s = deps(Object.fromEntries(many.map((r) => [r.file_id, false])));
    const r = await reconcileBrainDocuments(many, s.d);
    assert.equal(r.reread, MAX_REREADS_PER_PASS);
});
