import assert from "node:assert/strict";
import test from "node:test";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { createFailureMemo, needsLiveFetch, storedAttachments } from "../../src/lib/google/threadLive.ts";

test("a thread needs the network only if some message was never fetched in full", () => {
    assert.equal(needsLiveFetch([{ attachments: "" }]), true, "never fetched");
    assert.equal(needsLiveFetch([{}]), true, "no value at all counts as never fetched");
    assert.equal(needsLiveFetch([{ attachments: "[]" }]), false, "fetched, none: a fact, not a gap");
    assert.equal(needsLiveFetch([{ attachments: '[{"filename":"a.pdf","attachment_id":"x","mime_type":"application/pdf","size":1}]' }]), false);
    assert.equal(needsLiveFetch([{ attachments: "[]" }, { attachments: "" }]), true, "one unfetched message is enough");
    assert.equal(needsLiveFetch([]), false);
});

test("stored attachments are read defensively", () => {
    const one = '[{"attachment_id":"a1","filename":"quote.pdf","mime_type":"application/pdf","size":2048}]';
    assert.deepEqual(storedAttachments(one), [{ attachment_id: "a1", filename: "quote.pdf", mime_type: "application/pdf", size: 2048 }]);
    assert.equal(storedAttachments("[]"), undefined);
    assert.equal(storedAttachments(""), undefined);
    assert.equal(storedAttachments(null), undefined);
    assert.equal(storedAttachments("not json"), undefined);
    assert.equal(storedAttachments('{"a":1}'), undefined);
    assert.deepEqual(storedAttachments('[{"nope":1},{"attachment_id":"a","filename":"f.txt","mime_type":"text/plain","size":3}]')?.length, 1, "junk entries are dropped");
});

test("a failed fetch is remembered for the TTL, per thread, and then forgotten", () => {
    let t = 1_000;
    const memo = createFailureMemo({ ttlMs: 60_000, now: () => t });
    assert.equal(memo.recent("a"), false);
    memo.note("a");
    assert.equal(memo.recent("a"), true);
    assert.equal(memo.recent("b"), false, "another thread is not affected");
    t += 59_999;
    assert.equal(memo.recent("a"), true);
    t += 2;
    assert.equal(memo.recent("a"), false, "after the TTL it may be tried again");
    assert.equal(memo.size(), 0, "and the entry is gone");
});

test("the memo is bounded", () => {
    const memo = createFailureMemo({ max: 3, now: () => 1 });
    for (const k of ["a", "b", "c", "d"]) memo.note(k);
    assert.ok(memo.size() <= 3);
});

test("the store: a write that did not fetch the message never erases attachments it already knows; a full fetch replaces them", async () => {
    const dir = mkdtempSync(join(tmpdir(), "shinrai-attstore-"));
    process.env.SHINRAI_DB_PATH = join(dir, "a.db");
    const { getDb } = await import("../../src/db/shinraiDb.ts");
    try {
        const h = getDb().open("att-a", "corporate");
        const base = { message_id: "m1", thread_id: "t1", from_addr: "x@y.example", sent_at: "2026-10-01T00:00:00.000Z", body_text: "hi" };
        h.upsertInboxMessage(base);
        assert.equal(h.listThreadMessages("t1")[0].attachments, "", "a message written without a full fetch is 'unknown'");
        const known = '[{"attachment_id":"a1","filename":"q.pdf","mime_type":"application/pdf","size":9}]';
        h.upsertInboxMessage({ ...base, attachments: known });
        assert.equal(h.listThreadMessages("t1")[0].attachments, known);
        h.upsertInboxMessage({ ...base, body_text: "edited" }); // e.g. a metadata-only refresh: says nothing about attachments
        assert.equal(h.listThreadMessages("t1")[0].attachments, known, "the known value survives");
        h.upsertInboxMessage({ ...base, attachments: "[]" }); // a full fetch that found none
        assert.equal(h.listThreadMessages("t1")[0].attachments, "[]", "a full fetch is the truth");
        // the lean read carries it too
        assert.equal(h.listThreadMessagesLite("t1")[0].attachments, "[]");
    } finally {
        getDb().close();
        rmSync(dir, { recursive: true, force: true });
    }
});
