import assert from "node:assert/strict";
import { test } from "node:test";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-paging-"));
process.env.SHINRAI_DB_PATH = join(dir, "paging.db");
const { getDb } = await import("../../src/db/shinraiDb.ts");

function seed(tenant: string, n: number, sameStamp = false) {
    const h = getDb().open(tenant, "corporate");
    for (let i = 0; i < n; i++) {
        h.upsertInboxThread({
            thread_id: `t${String(i).padStart(4, "0")}`,
            account_id: "google-primary",
            subject: `subject ${i}`,
            snippet: "",
            participants: "[]",
            labels: '["INBOX"]',
            unread: 0,
            message_count: 1,
            // newest first by index; or every thread on the same instant (a bulk import)
            last_message_at: sameStamp ? "2026-10-01T00:00:00.000Z" : new Date(Date.UTC(2026, 9, 1) + (n - i) * 1000).toISOString(),
        });
    }
    return h;
}

test("pages of 50 cover every thread exactly once, newest first, and the count is the total", () => {
    const h = seed("page-a", 130);
    assert.equal(h.countInboxThreads(), 130);
    const pages = [h.listInboxThreads(50, 0), h.listInboxThreads(50, 50), h.listInboxThreads(50, 100), h.listInboxThreads(50, 150)];
    assert.deepEqual(pages.map((p) => p.length), [50, 50, 30, 0]);
    const ids = pages.flat().map((t) => t.thread_id);
    assert.equal(new Set(ids).size, 130, "no thread twice across pages");
    assert.equal(ids[0], "t0000", "newest first");
    assert.deepEqual(ids, [...ids].sort(), "strictly in order across the page boundaries");
});

test("threads sharing one timestamp still page without gaps or repeats (stable tie-break)", () => {
    const h = seed("page-b", 120, true);
    const a = h.listInboxThreads(50, 0).map((t) => t.thread_id);
    const b = h.listInboxThreads(50, 50).map((t) => t.thread_id);
    const c = h.listInboxThreads(50, 100).map((t) => t.thread_id);
    assert.equal(new Set([...a, ...b, ...c]).size, 120);
    assert.equal(c.length, 20);
    assert.deepEqual(h.listInboxThreads(50, 0).map((t) => t.thread_id), a, "the same request gives the same page");
});

test("the count is per namespace: another tenant's inbox does not leak into the total", () => {
    seed("page-c", 7);
    assert.equal(getDb().open("page-c", "corporate").countInboxThreads(), 7);
    assert.equal(getDb().open("page-c", "education").countInboxThreads(), 0);
    assert.equal(getDb().open("page-b", "corporate").countInboxThreads(), 120);
});

test("a bad offset behaves like the first page", () => {
    const h = seed("page-d", 5);
    assert.equal(h.listInboxThreads(50, -3).length, 5);
    assert.equal(h.listInboxThreads(50, Number.NaN).length, 5);
});

test.after(() => {
    getDb().close();
    rmSync(dir, { recursive: true, force: true });
});
