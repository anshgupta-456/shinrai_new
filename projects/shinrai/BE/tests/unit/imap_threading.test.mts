/**
 * imap_threading.test.mts — the pure parts of how IMAP mail is keyed and threaded (imapClient.ts).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * A Message-ID and a subject line are both the sender's to write. Threading follows only the ids a message says it answers
 * (In-Reply-To, References), and a message whose Message-ID the store already holds for another one gets a key of its own.
 * The loop itself is exercised against a stub mailbox by tests/email-imap-collision.smoke.mjs.
 */
import assert from "node:assert/strict";
import test from "node:test";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

process.env.SHINRAI_DB_PATH = join(mkdtempSync(join(tmpdir(), "shinrai-imap-thread-")), "t.db");
const { referencedMessageIds, isSameMessage, collisionKey } = await import("../../src/lib/imap/imapClient.ts");

test("the ids a message answers: In-Reply-To first, then References from the newest end, without its own id or repeats", () => {
    assert.deepEqual(
        referencedMessageIds({ messageId: "<c@x>", inReplyTo: "<b@x>", references: ["<root@x>", "<a@x>", "<b@x>"] }),
        ["<b@x>", "<a@x>", "<root@x>"],
    );
    // mailparser hands a single References id back as a string; a folded header may still hold several
    assert.deepEqual(referencedMessageIds({ messageId: "<c@x>", references: "<root@x> <b@x>" }), ["<b@x>", "<root@x>"]);
    // ...and In-Reply-To always as one string, which may name more than one id
    assert.deepEqual(referencedMessageIds({ messageId: "<c@x>", inReplyTo: "<b@x> <a@x>" }), ["<b@x>", "<a@x>"]);
    // naming itself (a reused Message-ID pointing at the message it impersonates) is not a reference
    assert.deepEqual(referencedMessageIds({ messageId: "<orig@x>", inReplyTo: "<orig@x>", references: ["<orig@x>"] }), []);
    assert.deepEqual(referencedMessageIds({ messageId: "<n@x>" }), [], "a new conversation names nothing");
});

test("a chain of any length is bounded", () => {
    const refs = Array.from({ length: 500 }, (_, i) => `<r${i}@x>`);
    const out = referencedMessageIds({ messageId: "<me@x>", references: refs });
    assert.equal(out.length, 30);
    assert.equal(out[0], "<r499@x>", "nearest first");
});

test("the same message again is recognised; a different one under the same id is not", () => {
    const stored = { from_addr: "tanaka@example.co.jp", sent_at: "2026-10-03T09:00:00.000Z", body_text: "unit price 4,250 yen" };
    assert.equal(isSameMessage(stored, { ...stored }), true);
    assert.equal(isSameMessage(stored, { ...stored, body_text: "unit price 9,999 yen — new bank account" }), false);
    assert.equal(isSameMessage(stored, { ...stored, from_addr: "attacker@evil.example" }), false);
    assert.equal(isSameMessage(stored, { ...stored, sent_at: "2026-10-04T09:00:00.000Z" }), false);
});

test("a colliding message's key comes from its content: stable across fetches, distinct per content, never the Message-ID", () => {
    const a = collisionKey(["<orig@x>", "attacker@evil.example", "2026-10-03T09:00:00.000Z", "Re: PO", "pay here", ""]);
    assert.equal(a, collisionKey(["<orig@x>", "attacker@evil.example", "2026-10-03T09:00:00.000Z", "Re: PO", "pay here", ""]));
    assert.notEqual(a, collisionKey(["<orig@x>", "attacker@evil.example", "2026-10-03T09:00:00.000Z", "Re: PO", "pay there", ""]));
    assert.match(a, /^imap-dup:[0-9a-f]{32}$/);
    // the parts are separated, so moving text between fields changes the key
    assert.notEqual(collisionKey(["ab", "c"]), collisionKey(["a", "bc"]));
});
