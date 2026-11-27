/**
 * email-ingest.smoke.mjs — synced mail reaches the Brain by itself (Gmail lane, end to end).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * With no human action the Gmail poller must index each synced thread into the Brain (a stable document id,
 * every chunk stamped with its thread id so the Assistant can draft a reply) and push each document attachment
 * through the SAME pipeline a Files upload gets (sidecar parse -> Brain index -> done): downloaded once, never
 * for a type the pipeline would reject, never again when the thread is re-synced, Corporate only, with a kill
 * switch. A dead Brain or a failed download must never break sync, and must not poison a later retry.
 *
 * Runs against fake Google / Brain / ingest-sidecar servers on loopback: no mailbox, no models, no network.
 * The IMAP lane is covered at the function level (ingestImapAttachments); its imapflow loop has NOT been run
 * against a server.
 */
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { createServer } from "node:http";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-email-ingest-"));
process.env.SHINRAI_DB_PATH = join(dir, "email.db"); // blobs live beside the DB, so this isolates them too
process.env.SHINRAI_LOCAL_FIRST = "0";
// Anything that would send a document to a model, or switch the lanes off, must not leak in from the shell.
for (const k of [
    "SHINRAI_EMAIL_INGEST",
    "SHINRAI_INGEST_CONTEXTUAL_PREFIX",
    "SHINRAI_INGEST_IDENTITY_LLM",
    "SHINRAI_FASTLANE_URL",
]) {
    delete process.env[k];
}

// ── fixtures ─────────────────────────────────────────────────────────────────
const b64 = (s) => Buffer.from(s, "utf8").toString("base64url");
const filler = "Filler paragraph so the document clears the minimum attachment size. ".repeat(30);
const DOC = Buffer.from(
    `# Quasar-9 warranty terms\n\nThe Quasar-9 pump carries an 18 month warranty from delivery.\n\n${filler}`,
    "utf8",
);
const DOC_KS = Buffer.from(`# Kill switch notes\n\nKS-NOTES-MARKER body text.\n\n${filler}`, "utf8");
const DOC_FAIL = Buffer.from(`# Invoice 2026-10\n\nINVOICE-MARKER total 4,250 yen.\n\n${filler}`, "utf8");

const hdrs = (subject) => [
    { name: "From", value: "tanaka@example.co.jp" },
    { name: "To", value: "you@example.co.jp" },
    { name: "Subject", value: subject },
];
const part = (filename, mimeType, attachmentId, size) => ({ mimeType, filename, body: { attachmentId, size } });
const THREADS = {
    "th-att": {
        subject: "Quasar-9 warranty terms",
        text: "Please see the attached warranty terms. The renewal date is 15 November.",
        attachments: [
            part("quasar9-warranty-terms.md", "text/markdown", "ATT-DOC", DOC.length),
            part("logo.png", "image/png", "ATT-LOGO", 4000), // a signature logo
            part("setup.exe", "application/x-msdownload", "ATT-EXE", 50_000), // a type the pipeline rejects
        ],
    },
    "th-plain": { subject: "Lunch on Friday", text: "Shall we meet at noon on Friday?", attachments: [] },
    // HTML only: no text/plain part at all (airline, receipt and newsletter mail is often like this)
    "th-html": {
        subject: "Your itinerary",
        html: '<html><head><style>body{font-family:Arial}</style></head><body><div class="x"><p>Your flight <b>NH 205</b> departs at 09:40 on 15 November.</p><p>Gate &amp; terminal: T2 &mdash; see you there.</p></div></body></html>',
        attachments: [],
    },
    "th-ks": {
        subject: "Kill switch probe",
        text: "This thread carries a document.",
        attachments: [part("ks-notes.md", "text/markdown", "ATT-KS", DOC_KS.length)],
    },
    "th-fail": {
        subject: "Invoice 2026-10",
        text: "Invoice attached.",
        attachments: [part("invoice-2026-10.md", "text/markdown", "ATT-FAIL", DOC_FAIL.length)],
    },
};
const ATTACHMENT_BYTES = { "th-att-m1/ATT-DOC": DOC, "th-ks-m1/ATT-KS": DOC_KS, "th-fail-m1/ATT-FAIL": DOC_FAIL };

function gmailThread(tid) {
    const t = THREADS[tid];
    if (t.html) {
        const payload = {
            mimeType: "multipart/alternative",
            headers: hdrs(t.subject),
            parts: [{ mimeType: "text/html", body: { data: b64(t.html) } }],
        };
        return { id: tid, messages: [{ id: `${tid}-m1`, threadId: tid, internalDate: "1781200000000", labelIds: ["INBOX"], payload }] };
    }
    const payload = t.attachments.length
        ? {
              mimeType: "multipart/mixed",
              headers: hdrs(t.subject),
              parts: [{ mimeType: "text/plain", body: { data: b64(t.text) } }, ...t.attachments],
          }
        : { mimeType: "text/plain", headers: hdrs(t.subject), body: { data: b64(t.text) } };
    // Inbox messages, as Gmail labels them: a thread with no INBOX message left is not the inbox's (sync.ts inboxMessagesOf).
    const messages = [{ id: `${tid}-m1`, threadId: tid, internalDate: "1781200000000", labelIds: ["INBOX"], payload }];
    if (t.reply) {
        // a later reply: what makes Gmail report the thread as changed
        messages.push({
            id: `${tid}-m2`,
            threadId: tid,
            internalDate: "1781200900000",
            labelIds: ["INBOX"],
            payload: { mimeType: "text/plain", headers: hdrs(`Re: ${t.subject}`), body: { data: b64(t.reply) } },
        });
    }
    return { id: tid, messages };
}

// ── fake Google + Brain + ingest sidecar, one loopback server (the paths do not collide) ──────────
const gmailCalls = []; // pathnames
const brainIndexed = []; // every POST /index, with whether the fake accepted it
const sidecarCalls = []; // every POST /ingest
let historyId = "1000";
let changed = []; // thread ids the history endpoint reports as changed
let brainFail = false;
let attachmentFail = false;

async function readBody(req) {
    const chunks = [];
    for await (const c of req) chunks.push(c);
    return Buffer.concat(chunks);
}

const fake = createServer(async (req, res) => {
    const url = new URL(req.url, "http://x");
    const send = (obj, code = 200) => {
        res.writeHead(code, { "content-type": "application/json" });
        res.end(JSON.stringify(obj));
    };

    if (req.method === "POST" && url.pathname === "/index") {
        const payload = JSON.parse((await readBody(req)).toString("utf8"));
        brainIndexed.push({ ...payload, _ok: !brainFail });
        if (brainFail) return send({ error: "brain down" }, 500);
        return send({ ok: true, chunks_indexed: payload.chunks.length });
    }

    if (req.method === "POST" && url.pathname === "/ingest") {
        const text = (await readBody(req)).toString("utf8");
        const filename = /filename="([^"]+)"/.exec(text)?.[1] ?? "";
        const field = (name) => new RegExp(`name="${name}"\\r\\n\\r\\n([^\\r]+)`).exec(text)?.[1] ?? "";
        const start = text.indexOf("\r\n\r\n", text.indexOf('name="file"')) + 4;
        const fileText = text.slice(start, text.indexOf("\r\n--", start));
        sidecarCalls.push({ filename, tenant: field("tenant_id"), product: field("product"), text: fileText });
        return send({
            source_kind: "text", // not office / image: no vision-enrichment pass is queued
            page_count: 1,
            ocr_used: false,
            chunks: [
                { index: 0, content: fileText.slice(0, 1500), char_start: 0, char_end: fileText.length, page_start: 1, page_end: 1 },
            ],
            regions: [],
        });
    }

    gmailCalls.push(url.pathname);
    if (url.pathname === "/gmail/v1/users/me/threads") {
        return send({ threads: [{ id: "th-att" }, { id: "th-plain" }] });
    }
    const att = /^\/gmail\/v1\/users\/me\/messages\/([^/]+)\/attachments\/([^/]+)$/.exec(url.pathname);
    if (att) {
        const key = `${att[1]}/${att[2]}`;
        if (attachmentFail && key === "th-fail-m1/ATT-FAIL") return send({ error: "boom" }, 500);
        const bytes = ATTACHMENT_BYTES[key];
        return bytes ? send({ size: bytes.length, data: bytes.toString("base64url") }) : send({ error: "no such attachment" }, 404);
    }
    const thr = /^\/gmail\/v1\/users\/me\/threads\/([^/]+)$/.exec(url.pathname);
    if (thr) {
        const id = decodeURIComponent(thr[1]);
        return THREADS[id] ? send(gmailThread(id)) : send({ error: "no such thread" }, 404);
    }
    if (url.pathname === "/gmail/v1/users/me/profile") return send({ historyId });
    if (url.pathname === "/gmail/v1/users/me/history") {
        return send({ historyId, history: changed.map((id) => ({ messages: [{ threadId: id }] })) });
    }
    send({ error: "unknown" }, 404);
});
await new Promise((r) => fake.listen(0, "127.0.0.1", r));
const base = `http://127.0.0.1:${fake.address().port}`;
process.env.SHINRAI_GMAIL_API_BASE = base; // read at import time: set BEFORE the imports below
process.env.SHINRAI_BRAIN_URL = base;
process.env.SHINRAI_INGEST_URL = base;

const { getDb } = await import("../src/db/shinraiDb.ts");
const { openMirrorStore } = await import("../src/lib/localFirst/index.ts");
const { syncInboxOnce } = await import("../src/lib/google/sync.ts");
const { ingestImapAttachments } = await import("../src/lib/google/emailAttachmentIngest.ts");
const { DRAWING_THREAD_LABEL } = await import("../src/lib/drawingEmailHook.ts");
const { getFactoryDb } = await import("../src/db/shinraiDb.ts");

// ── helpers ──────────────────────────────────────────────────────────────────
const T = { token: "tok" };
const store = () => openMirrorStore("tenant-ei", "corporate");
const attId = (mid, name, size) =>
    `att_${createHash("sha1").update(`${mid}|${name}|${size}`).digest("hex").slice(0, 20)}`; // the documented formula
const brainDocs = (id) => brainIndexed.filter((p) => p._ok && p.document_id === id);
const brainAttempts = (id) => brainIndexed.filter((p) => p.document_id === id);
const downloads = (mid, aid) =>
    gmailCalls.filter((p) => p === `/gmail/v1/users/me/messages/${mid}/attachments/${aid}`).length;
const rowStatus = (id) => {
    const r = store().getFile(id);
    return r ? JSON.parse(r.meta || "{}").status : undefined;
};
const settle = (ms = 500) => new Promise((r) => setTimeout(r, ms));
async function until(cond, what, ms = 10_000) {
    const t0 = Date.now();
    while (Date.now() - t0 < ms) {
        if (cond()) return;
        await settle(40);
    }
    assert.fail(`timed out waiting for: ${what}`);
}

let failures = 0;
async function check(name, fn) {
    try {
        await fn();
        console.log(`  ✓ ${name}`);
    } catch (err) {
        failures++;
        console.error(`  ✗ ${name}:`, err.message);
    }
}

const DOC_ID = attId("th-att-m1", "quasar9-warranty-terms.md", DOC.length);
const KS_ID = attId("th-ks-m1", "ks-notes.md", DOC_KS.length);
const FAIL_ID = attId("th-fail-m1", "invoice-2026-10.md", DOC_FAIL.length);

// ── the checks ───────────────────────────────────────────────────────────────
await check("bootstrap: threads are indexed under stable ids, every chunk stamped with its thread id", async () => {
    const r = await syncInboxOnce("tenant-ei", "corporate", T);
    assert.equal(r.mode, "bootstrap");
    assert.equal(r.threads_synced, 2);
    await until(
        () => brainDocs("email-thread-th-att").length >= 1 && brainDocs("email-thread-th-plain").length >= 1,
        "both threads reach the Brain",
    );
    const p = brainDocs("email-thread-th-att")[0];
    assert.equal(p.tenant_id, "tenant-ei");
    assert.equal(p.product, "corporate");
    assert.equal(p.source_kind, "email");
    assert.equal(p.title, "Quasar-9 warranty terms");
    for (const c of p.chunks) {
        // email_send_reply_draft needs a thread_id the model can only learn from the chunk text
        assert.ok(
            c.content.startsWith("[Email thread_id: th-att | Subject: Quasar-9 warranty terms]\n"),
            `chunk is not stamped: ${c.content.slice(0, 80)}`,
        );
    }
    assert.ok(p.chunks.map((c) => c.content).join("\n").includes("renewal date is 15 November"));
});

await check("attachment: a document is downloaded once and runs the Files pipeline through to done", async () => {
    await until(() => sidecarCalls.length >= 1, "the attachment reaches the ingest sidecar");
    await until(() => brainDocs(DOC_ID).length >= 1, "the parsed attachment reaches the Brain");
    await until(() => rowStatus(DOC_ID) === "done", "the file row reaches done");
    const row = store().getFile(DOC_ID);
    assert.equal(row.name, "quasar9-warranty-terms.md");
    assert.equal(row.folder, "/Email attachments");
    assert.equal(JSON.parse(row.meta).chunks_indexed, 1);
    assert.equal(downloads("th-att-m1", "ATT-DOC"), 1);
    const call = sidecarCalls[0];
    assert.equal(call.filename, "quasar9-warranty-terms.md");
    assert.equal(call.tenant, "tenant-ei");
    assert.equal(call.product, "corporate");
    assert.ok(call.text.includes("18 month warranty"), "the REAL downloaded bytes must reach the parser");
    assert.ok(brainDocs(DOC_ID)[0].chunks[0].content.includes("18 month warranty"));
});

await check("bounds: a signature logo and an unsupported type are never downloaded", async () => {
    assert.equal(downloads("th-att-m1", "ATT-LOGO"), 0, "a 4 KB image is a logo, not a document");
    assert.equal(downloads("th-att-m1", "ATT-EXE"), 0, "the type gate must run BEFORE the download");
    assert.equal(sidecarCalls.length, 1);
    assert.ok(!store().getFile(attId("th-att-m1", "logo.png", 4000)));
    assert.ok(!store().getFile(attId("th-att-m1", "setup.exe", 50_000)));
});

await check("re-sync: a reply updates the thread's Brain entry in place and nothing is downloaded or ingested again", async () => {
    THREADS["th-att"].reply = "REPLY-MARKER Thanks, the terms are approved.";
    changed = ["th-att"];
    historyId = "1001";
    const before = brainDocs("email-thread-th-att").length;
    const r = await syncInboxOnce("tenant-ei", "corporate", T);
    assert.equal(r.mode, "delta");
    await until(() => brainDocs("email-thread-th-att").length === before + 1, "the thread is re-indexed under the SAME id");
    const text = brainDocs("email-thread-th-att").at(-1).chunks.map((c) => c.content).join("\n");
    assert.ok(text.includes("REPLY-MARKER") && text.includes("renewal date is 15 November"), "the whole thread, reply included");
    await settle();
    assert.equal(downloads("th-att-m1", "ATT-DOC"), 1, "a re-synced thread must not re-download");
    assert.equal(sidecarCalls.length, 1, "...nor re-ingest");
    // and an unchanged thread costs nothing: Gmail can report a thread whose content did not move (a label change)
    const settled = brainDocs("email-thread-th-att").length;
    historyId = "1001b";
    await syncInboxOnce("tenant-ei", "corporate", T);
    await settle();
    assert.equal(brainDocs("email-thread-th-att").length, settled, "an unchanged thread is not indexed again");
});

await check("html-only mail: the Brain, the stored body and the inbox snippet get its text, never its markup", async () => {
    changed = ["th-html"];
    historyId = "1001a";
    const r = await syncInboxOnce("tenant-ei", "corporate", T);
    assert.equal(r.mode, "delta");
    await until(() => brainDocs("email-thread-th-html").length >= 1, "the thread reaches the Brain");
    const text = brainDocs("email-thread-th-html")[0].chunks.map((c) => c.content).join("\n");
    assert.ok(text.includes("Your flight NH 205 departs at 09:40"), "the visible text must be indexed");
    assert.ok(text.includes("Gate & terminal"), "entities must be decoded");
    for (const markup of ["<style", "<div", "<p>", "font-family", "&amp;"]) {
        assert.ok(!text.includes(markup), `markup leaked into the Brain: ${markup}`);
    }
    const msg = store().listThreadMessages("th-html")[0];
    assert.ok(!/[<>]/.test(msg.body_text), "body_text must be text");
    assert.ok(msg.body_html.includes("<div"), "body_html must keep the markup for the reader");
    const thread = store().listInboxThreads().find((t) => t.thread_id === "th-html");
    assert.ok(thread && !/[<>]/.test(thread.snippet), "the inbox snippet must not be markup");
});

await check("scope: Education gets nothing, even from the same mailbox", async () => {
    const idx = brainIndexed.length;
    const dl = downloads("th-att-m1", "ATT-DOC");
    const sc = sidecarCalls.length;
    const r = await syncInboxOnce("tenant-ei", "education", T);
    assert.equal(r.mode, "bootstrap");
    await settle(700);
    assert.equal(brainIndexed.length, idx, "no Education thread may be indexed");
    assert.equal(downloads("th-att-m1", "ATT-DOC"), dl);
    assert.equal(sidecarCalls.length, sc);
});

await check("Factory: its mail and documents reach its own Brain; a sketch picture is left to the drawing intake", async () => {
    // 2026-11-27: Factory's Assistant answers from its own mail and files, like Corporate's. Its pictures are sketches and
    // photos of parts, which the drawing intake labels for Cases; they are not read through OCR into the Brain.
    const F = "tenant-ef";
    const ofFactory = (p) => p._ok && p.tenant_id === F && p.product === "factory";
    const r = await syncInboxOnce(F, "factory", T);
    assert.equal(r.mode, "bootstrap");
    await until(() => brainIndexed.some((p) => ofFactory(p) && p.document_id === "email-thread-th-att"), "the thread reaches Factory's Brain");
    await until(() => sidecarCalls.some((c) => c.product === "factory" && c.filename === "quasar9-warranty-terms.md"), "the document is read for Factory");
    await until(() => brainIndexed.some((p) => ofFactory(p) && p.document_id === DOC_ID), "and indexed into Factory's Brain");
    assert.ok(openMirrorStore(F, "factory").getFile(DOC_ID), "the attachment is a file of Factory's");
    assert.ok(!openMirrorStore(F, "corporate").getFile(DOC_ID), "and not of Corporate's under the same tenant");

    const SKETCH = Buffer.alloc(40_000, 7);
    const SPEC = Buffer.from(`# RFQ bracket spec\n\nSPEC-MARKER SPHC t3.2, 40 pieces.\n\n${filler}`, "utf8");
    THREADS["th-rfq"] = {
        subject: "RFQ: bracket",
        text: "Sketch and spec attached.",
        attachments: [part("bracket-sketch.png", "image/png", "ATT-SKETCH", SKETCH.length), part("rfq-spec.md", "text/markdown", "ATT-SPEC", SPEC.length)],
    };
    ATTACHMENT_BYTES["th-rfq-m1/ATT-SKETCH"] = SKETCH;
    ATTACHMENT_BYTES["th-rfq-m1/ATT-SPEC"] = SPEC;
    changed = ["th-rfq"];
    historyId = "1001c";
    await syncInboxOnce(F, "factory", T);
    await until(() => sidecarCalls.some((c) => c.product === "factory" && c.text.includes("SPEC-MARKER")), "the spec is read");
    await settle();
    assert.equal(downloads("th-rfq-m1", "ATT-SKETCH"), 0, "the picture is never downloaded for the Brain");
    assert.ok(!openMirrorStore(F, "factory").getFile(attId("th-rfq-m1", "bracket-sketch.png", SKETCH.length)));
    const labels = JSON.parse(openMirrorStore(F, "factory").listInboxThreads().find((t) => t.thread_id === "th-rfq").labels);
    assert.ok(labels.includes(DRAWING_THREAD_LABEL), "the drawing intake still labels the thread for Cases");

    // The IMAP lane decides the same way.
    const before = sidecarCalls.length;
    await ingestImapAttachments(F, "factory", "imap-rfq-1", [
        { filename: "photo-of-part.jpg", content: Buffer.alloc(40_000, 3), contentType: "image/jpeg", contentDisposition: "attachment" },
        { filename: "imap-spec.md", content: Buffer.from(`# Spec\n\nIMAP-SPEC-MARKER\n\n${filler}`, "utf8"), contentType: "text/markdown", contentDisposition: "attachment" },
    ]);
    await until(() => sidecarCalls.some((c) => c.product === "factory" && c.text.includes("IMAP-SPEC-MARKER")), "the IMAP document is read");
    await settle();
    assert.deepEqual(sidecarCalls.slice(before).map((c) => c.filename), ["imap-spec.md"], "and the photo is not");
});

await check("kill switch: SHINRAI_EMAIL_INGEST=0 stops both lanes, and lifting it brings them back", async () => {
    process.env.SHINRAI_EMAIL_INGEST = "0";
    try {
        changed = ["th-ks"];
        historyId = "1002";
        await syncInboxOnce("tenant-ei", "corporate", T);
        await settle(700);
        assert.equal(brainAttempts("email-thread-th-ks").length, 0, "the body lane must be off");
        assert.equal(downloads("th-ks-m1", "ATT-KS"), 0, "the attachment lane must be off");
        assert.ok(store().listInboxThreads().some((t) => t.thread_id === "th-ks"), "sync itself must still run");
    } finally {
        delete process.env.SHINRAI_EMAIL_INGEST;
    }
    changed = ["th-ks"];
    historyId = "1003";
    await syncInboxOnce("tenant-ei", "corporate", T);
    await until(() => brainDocs("email-thread-th-ks").length >= 1, "the thread is indexed once the switch is lifted");
    await until(() => rowStatus(KS_ID) === "done", "the attachment is ingested once the switch is lifted");
});

await check("fail-soft: a dead Brain and a failing download never break sync, and the next sync retries", async () => {
    brainFail = true;
    attachmentFail = true;
    changed = ["th-fail"];
    historyId = "1004";
    const r = await syncInboxOnce("tenant-ei", "corporate", T); // must not throw
    assert.equal(r.threads_synced, 1);
    assert.ok(store().listInboxThreads().some((t) => t.thread_id === "th-fail"), "the thread itself still landed");
    await settle(700);
    assert.ok(brainAttempts("email-thread-th-fail").length >= 1, "the Brain was attempted");
    assert.equal(brainDocs("email-thread-th-fail").length, 0, "...and refused");
    assert.ok(downloads("th-fail-m1", "ATT-FAIL") >= 1, "the download was attempted");
    assert.ok(!store().getFile(FAIL_ID), "a failed download must leave no row that would block the retry");

    brainFail = false;
    attachmentFail = false;
    changed = ["th-fail"];
    historyId = "1005";
    await syncInboxOnce("tenant-ei", "corporate", T);
    await until(() => brainDocs("email-thread-th-fail").length >= 1, "the retry indexes the thread");
    await until(() => rowStatus(FAIL_ID) === "done", "the retry ingests the attachment");
    assert.ok(sidecarCalls.some((c) => c.text.includes("INVOICE-MARKER")));
});

await check("imap lane: inline and related parts and small images are skipped; a document is ingested once", async () => {
    const imapDoc = Buffer.from(`# Service agreement\n\nIMAP-MARKER renews every April.\n\n${filler}`, "utf8");
    const parts = [
        { filename: "service-agreement.md", content: imapDoc, contentType: "text/markdown", contentDisposition: "attachment" },
        { filename: "signature.png", content: Buffer.alloc(40_000, 1), contentType: "image/png", related: true },
        { filename: "inline.pdf", content: Buffer.alloc(5000, 2), contentType: "application/pdf", contentDisposition: "inline" },
        { filename: "pixel.png", content: Buffer.alloc(2000, 3), contentType: "image/png", contentDisposition: "attachment" },
    ];
    const before = sidecarCalls.length;
    await ingestImapAttachments("tenant-ei", "corporate", "imap-msg-1", parts);
    await until(() => sidecarCalls.length === before + 1, "exactly one document reaches the sidecar");
    const id = attId("imap-msg-1", "service-agreement.md", imapDoc.length);
    await until(() => rowStatus(id) === "done", "the IMAP attachment reaches done");
    await ingestImapAttachments("tenant-ei", "corporate", "imap-msg-1", parts); // a re-synced message
    await settle();
    assert.equal(sidecarCalls.length, before + 1, "a second pass must not re-ingest");
    assert.ok(sidecarCalls.at(-1).text.includes("IMAP-MARKER"));
    for (const [name, size] of [
        ["signature.png", 40_000],
        ["inline.pdf", 5000],
        ["pixel.png", 2000],
    ]) {
        assert.ok(!store().getFile(attId("imap-msg-1", name, size)), `${name} must be skipped`);
    }
});

// A forwarded message, attached as a file (Outlook "forward as attachment"): its own body and its own attachment.
const INNER_DOC = Buffer.from(`# PO 4471\n\nINNER-MARKER 300 pumps at 4,250 yen.\n\n${filler}`, "utf8");
const FORWARDED_EML = Buffer.from(
    [
        "From: sato@example.co.jp",
        "To: you@example.co.jp",
        "Subject: Quasar-9 PO 4471",
        "Date: Mon, 05 Oct 2026 09:00:00 +0900",
        "MIME-Version: 1.0",
        'Content-Type: multipart/mixed; boundary="b1"',
        "",
        "--b1",
        "Content-Type: text/plain; charset=utf-8",
        "",
        "FWD-MARKER: the purchase order is attached. Delivery by 20 November.",
        "--b1",
        'Content-Type: text/markdown; name="po-4471.md"',
        'Content-Disposition: attachment; filename="po-4471.md"',
        "Content-Transfer-Encoding: base64",
        "",
        INNER_DOC.toString("base64"),
        "--b1--",
        "",
    ].join("\r\n"),
    "utf8",
);

await check("imap lane: every file is read — past five, screenshots, faxes, GIFs, a forwarded message and its attachment — and Outlook signature pictures are not", async () => {
    const docs = Array.from({ length: 8 }, (_, i) => ({
        filename: `report-${i + 1}.md`,
        content: Buffer.from(`# Report ${i + 1}\n\nMANY-MARKER-${i + 1}\n\n${filler}`, "utf8"),
        contentType: "text/markdown",
        contentDisposition: "attachment",
    }));
    const parts = [
        ...docs,
        { filename: "screenshot.png", content: Buffer.alloc(12_000, 4), contentType: "image/png", contentDisposition: "attachment" },
        { filename: "image001.png", content: Buffer.alloc(12_000, 5), contentType: "image/png", contentDisposition: "attachment" },
        { filename: "fax.tif", content: Buffer.alloc(50_000, 6), contentType: "image/tiff", contentDisposition: "attachment" },
        { filename: "scan.gif", content: Buffer.alloc(40_000, 7), contentType: "image/gif", contentDisposition: "attachment" },
        { filename: "tracking.gif", content: Buffer.alloc(2000, 8), contentType: "image/gif", contentDisposition: "attachment" },
        { filename: "FW_ Quasar-9 PO.eml", content: FORWARDED_EML, contentType: "message/rfc822", contentDisposition: "attachment" },
    ];
    const id = (name, bytes) => attId("imap-msg-2", name, bytes.length);
    await ingestImapAttachments("tenant-ei", "corporate", "imap-msg-2", parts);
    const expected = [
        ...docs.map((d) => id(d.filename, d.content)),
        id("screenshot.png", parts[8].content),
        id("fax.tif", parts[10].content),
        id("scan.gif", parts[11].content),
        id("FW_ Quasar-9 PO.eml", FORWARDED_EML),
        id("po-4471.md", INNER_DOC),
    ];
    await until(() => expected.every((x) => store().getFile(x)), "every expected file has a row", 15_000);
    assert.ok(!store().getFile(id("image001.png", parts[9].content)), "an Outlook signature picture is skipped");
    assert.ok(!store().getFile(id("tracking.gif", parts[12].content)), "a tiny image is skipped");
    const fwdRow = store().getFile(id("FW_ Quasar-9 PO.eml", FORWARDED_EML));
    assert.equal(fwdRow.name, "Quasar-9 PO 4471.md", "the forwarded message is named after its subject");
    await until(() => sidecarCalls.some((c) => c.filename === "Quasar-9 PO 4471.md"), "the forwarded message is parsed");
    const fwdText = sidecarCalls.find((c) => c.filename === "Quasar-9 PO 4471.md").text;
    assert.ok(fwdText.includes("FWD-MARKER") && fwdText.includes("sato@example.co.jp"), "its body and who sent it");
    await until(() => sidecarCalls.some((c) => c.text.includes("INNER-MARKER")), "the forwarded message's own attachment is read");
});

await check("gmail lane: a forwarded message with no file name is downloaded once and read", async () => {
    THREADS["th-fwd"] = {
        subject: "FW: Quasar-9 PO",
        text: "See the forwarded PO.",
        attachments: [{ mimeType: "message/rfc822", filename: "", body: { attachmentId: "ATT-FWD", size: FORWARDED_EML.length } }],
    };
    ATTACHMENT_BYTES["th-fwd-m1/ATT-FWD"] = FORWARDED_EML;
    changed = ["th-fwd"];
    historyId = "1003";
    await syncInboxOnce("tenant-ei", "corporate", T);
    const fid = attId("th-fwd-m1", "forwarded-message.eml", FORWARDED_EML.length);
    await until(() => store().getFile(fid), "the forwarded message has a row");
    assert.equal(store().getFile(fid).name, "Quasar-9 PO 4471.md");
    assert.equal(downloads("th-fwd-m1", "ATT-FWD"), 1);
});

fake.close();
// Close the singleton before removing its directory: Windows refuses to delete an open SQLite file (EBUSY).
getDb().close();
getFactoryDb().close();
rmSync(dir, { recursive: true, force: true });
if (failures > 0) {
    console.error(`\nemail-ingest.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\nemail-ingest.smoke: ALL GREEN");
process.exit(0);
