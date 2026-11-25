/**
 * emailBrainIndex.test.mts — what a synced thread becomes in the Brain (src/lib/google/emailBrainIndex.ts).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Pure functions only: no network, db or fs. They pin the rules that decide whether mail is findable and
 * citable — the thread id stamp the reply tool depends on, a document id the Brain will actually accept,
 * and which end of a very long thread survives the chunk cap.
 */
import assert from "node:assert/strict";
import test from "node:test";
import type { IndexArgs } from "../../src/lib/gbrainClient.ts";
import {
    EMAIL_THREAD_DOC_PREFIX,
    buildEmailIndexArgs,
    emailThreadDocumentId,
    type EmailIndexMessage,
} from "../../src/lib/google/emailBrainIndex.ts";

// IndexArgs.chunks is unknown[] (its shape differs by lane); the email lane always writes these two fields.
type Chunk = { index: number; content: string };
const chunksOf = (args: IndexArgs | null): Chunk[] => (args?.chunks ?? []) as Chunk[];

const msg = (n: number, text: string): EmailIndexMessage => ({
    message_id: `m${n}`,
    from_addr: `sender${n}@example.com`,
    sent_at: `2026-10-03T09:${String(n % 60).padStart(2, "0")}:00Z`,
    body_text: text,
});

// ── document ids ─────────────────────────────────────────────────────────────

test("the prefix is the one the frontend strips to build an Inbox link", () => {
    assert.equal(EMAIL_THREAD_DOC_PREFIX, "email-thread-");
});

test("ids the Brain accepts pass through unchanged, so a citation can still link back to its thread", () => {
    assert.equal(emailThreadDocumentId("18f3a2b4c5d6e7f8"), "email-thread-18f3a2b4c5d6e7f8");
    assert.equal(emailThreadDocumentId("imap-subj:quasar-9 warranty terms"), "email-thread-imap-subj:quasar-9 warranty terms");
    assert.equal(emailThreadDocumentId("imap-subj:見積書のご確認"), "email-thread-imap-subj:見積書のご確認");
});

test("an id over the limit becomes a stable hashed id the Brain will accept", () => {
    const long = `imap-subj:${"northern warehouse ".repeat(20)}`; // ~370 characters
    const id = emailThreadDocumentId(long);
    assert.match(id, /^email-thread-h-[0-9a-f]{40}$/);
    assert.ok(Array.from(id).length <= 256, "the Brain refuses ids over 256 code points");
    assert.equal(emailThreadDocumentId(long), id, "the same thread must always map to the same document");
    assert.notEqual(emailThreadDocumentId(`${long}!`), id, "different threads must not collide");
});

test("an id holding a control character becomes a hashed id (the Brain refuses C0 and C1 controls)", () => {
    for (const bad of ["imap-subj:tab\tbed", "imap-subj:bell\u0007", "imap-subj:next-line\u0085", "imap-subj:del\u007f"]) {
        assert.match(emailThreadDocumentId(bad), /^email-thread-h-[0-9a-f]{40}$/, JSON.stringify(bad));
    }
});

test("the length limit counts code points, not UTF-16 units, and has a sharp boundary", () => {
    const room = 200 - EMAIL_THREAD_DOC_PREFIX.length;
    assert.equal(emailThreadDocumentId("a".repeat(room)), `${EMAIL_THREAD_DOC_PREFIX}${"a".repeat(room)}`, "exactly at the limit: unchanged");
    assert.match(emailThreadDocumentId("a".repeat(room + 1)), /-h-[0-9a-f]{40}$/, "one over: hashed");
    const emoji = "😀".repeat(150); // 150 code points, 300 UTF-16 units
    assert.equal(emailThreadDocumentId(emoji), `${EMAIL_THREAD_DOC_PREFIX}${emoji}`, "astral characters count once");
});

// ── what gets indexed ────────────────────────────────────────────────────────

test("a text part that is really an HTML page is indexed as its words, not its markup", () => {
    const page =
        '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN" "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">\r\n' +
        '<html><head><style>.x{color:red}</style></head><body><table><tr><td><p>r/NITJalandhar: <b>PLACEMENT STATS 2026</b></p>' +
        "<p>These are the official placement stats.</p></td></tr></table></body></html>";
    const content = chunksOf(buildEmailIndexArgs("th-html", "PLACEMENT STATS 2026", [msg(1, page)])).map((c) => c.content).join("\n");
    assert.ok(!/<!DOCTYPE|<html|<td|<style|color:red/i.test(content), content);
    assert.match(content, /PLACEMENT STATS 2026/);
    assert.match(content, /official placement stats/);
    // Ordinary text that merely mentions a tag, or starts with "<" for another reason, is left exactly as written.
    const plain = "<b> is bold in HTML. See https://example.com/<path>";
    assert.match(chunksOf(buildEmailIndexArgs("th-txt", "S", [msg(2, plain)])).map((c) => c.content).join("\n"), /<b> is bold in HTML/);
    const quoted = "<tanaka@partner.example> wrote:\n> the venue is fixed";
    assert.match(chunksOf(buildEmailIndexArgs("th-q", "S", [msg(3, quoted)])).map((c) => c.content).join("\n"), /<tanaka@partner\.example> wrote:/);
});

test("every chunk carries the thread id and subject: the reply tool can only learn thread_id from the text", () => {
    const args = buildEmailIndexArgs("th-1", "Quasar-9 warranty", [msg(1, "first"), msg(2, "second")]);
    assert.ok(args);
    assert.equal(args.source_kind, "email");
    assert.equal(args.title, "Quasar-9 warranty");
    assert.equal(args.document_id, "email-thread-th-1");
    for (const c of chunksOf(args)) {
        assert.ok(c.content.startsWith("[Email thread_id: th-1 | Subject: Quasar-9 warranty]\n"), c.content.slice(0, 80));
    }
});

test("a blank subject falls back to a placeholder; a thread with no text at all is not indexed", () => {
    assert.equal(buildEmailIndexArgs("th-2", "   ", [msg(1, "text")])?.title, "(no subject)");
    assert.equal(buildEmailIndexArgs("th-3", "S", [msg(1, ""), msg(2, "   \n ")]), null);
    assert.equal(buildEmailIndexArgs("th-4", "S", []), null);
});

test("messages stay in order, packed together with their sender and date", () => {
    const args = buildEmailIndexArgs("th-5", "S", [msg(1, "FIRST-BODY"), msg(2, "SECOND-BODY")]);
    assert.ok(args);
    assert.equal(chunksOf(args).length, 1, "two short messages share one chunk");
    const text = chunksOf(args)[0].content;
    assert.ok(text.indexOf("FIRST-BODY") < text.indexOf("SECOND-BODY"));
    assert.ok(text.includes("From: sender1@example.com") && text.includes("From: sender2@example.com"));
});

test("a very long single message is split into bounded chunks without losing its tail", () => {
    const body = `START ${"x".repeat(9000)} END-MARKER`;
    const args = buildEmailIndexArgs("th-6", "S", [msg(1, body)]);
    assert.ok(args);
    assert.ok(chunksOf(args).length >= 3);
    for (const c of chunksOf(args)) assert.ok(c.content.length <= 3000 + 200, `chunk of ${c.content.length} chars`); // + the stamp
    assert.ok(chunksOf(args).map((c) => c.content).join("").includes("END-MARKER"));
});

test("a thread longer than the cap keeps its NEWEST messages, renumbered from zero", () => {
    // each ~2900-char message fills a chunk of its own: 60 messages -> 60 chunks, over the cap of 40
    const messages = Array.from({ length: 60 }, (_, i) => msg(i, `MSG-${String(i).padStart(2, "0")} ${"y".repeat(2850)}`));
    const args = buildEmailIndexArgs("th-7", "S", messages);
    assert.ok(args);
    assert.equal(chunksOf(args).length, 40);
    assert.deepEqual(chunksOf(args).map((c) => c.index), Array.from({ length: 40 }, (_, i) => i));
    const all = chunksOf(args).map((c) => c.content).join("\n");
    assert.ok(all.includes("MSG-59"), "the latest message must survive");
    assert.ok(all.includes("MSG-20"), "the 40th-newest message is the oldest one kept");
    assert.ok(!all.includes("MSG-19"), "older messages are what the cap drops");
    assert.ok(!all.includes("MSG-00"));
});
