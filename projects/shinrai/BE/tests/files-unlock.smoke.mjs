/**
 * files-unlock.smoke.mjs — a password-protected PDF is opened with the password the owner types.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Bank, depository and tax statements arrive locked. POST /agent/files/:id/unlock {password, also_try_others} asks the parser for an
 * unlocked COPY and runs the normal reading job on it in memory. Real routes, store and job; fake parser and Brain.
 * The password must never be stored, logged or sent back; the stored original stays the locked file.
 */
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { createRequire } from "node:module";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const require = createRequire(import.meta.url);
const jwt = require("jsonwebtoken");

const dir = mkdtempSync(join(tmpdir(), "shinrai-unlock-"));
process.env.SHINRAI_DB_PATH = join(dir, "u.db");
process.env.SHINRAI_LOCAL_FIRST = "0";
const JWT_SECRET = "q".repeat(48);
process.env.SUPABASE_JWT_SECRET = JWT_SECRET;
process.env.SHINRAI_RESUME_INTERRUPTED = "0";
for (const k of ["SHINRAI_INGEST_CONTEXTUAL_PREFIX", "SHINRAI_INGEST_IDENTITY_LLM", "SHINRAI_FASTLANE_URL", "SHINRAI_UNLIMITED_OCR_URL", "SIL_PRODUCT_OCR_URL", "SHINRAI_QWEN9B_DOC_URL"]) {
    delete process.env[k];
}

// ── fake parser: reads an unlocked PDF, says "password-protected" for a locked one, unlocks with the right password ─────
const PASSWORD = "ABCDE1234F"; // statements from one bank share one
const OTHER_BANK_PASSWORD = "19900101"; // a statement from another bank
const LOCKED = (name) => Buffer.from(`%PDF-1.4 LOCKED ${name}`);
const parser = { ingestSeen: [], unlockCalls: 0, unlockDown: false };
const fake = createServer(async (req, res) => {
    const chunks = [];
    for await (const c of req) chunks.push(c);
    const body = Buffer.concat(chunks);
    const send = (obj, code = 200) => {
        res.writeHead(code, { "content-type": "application/json" });
        res.end(JSON.stringify(obj));
    };
    const text = body.toString("latin1");
    if (req.method === "POST" && req.url === "/unlock") {
        parser.unlockCalls += 1;
        if (parser.unlockDown) return send({ error: "down" }, 503);
        const pw = /name="password"\r\n\r\n([^\r]*)/.exec(text)?.[1] ?? "";
        const name = /filename="([^"]*)"/.exec(text)?.[1] ?? "";
        const need = name.startsWith("otherbank") ? OTHER_BANK_PASSWORD : PASSWORD;
        if (pw !== need) return send({ error: { en: "the password is incorrect for this PDF", ja: "このPDFのパスワードが正しくありません" } }, 422);
        res.writeHead(200, { "content-type": "application/pdf", "x-was-locked": "1" });
        return res.end(Buffer.from(`%PDF-1.4 UNLOCKED ${name}`));
    }
    if (req.method === "POST" && req.url === "/ingest") {
        parser.ingestSeen.push(text.includes("UNLOCKED") ? "unlocked" : "locked");
        if (!text.includes("UNLOCKED")) {
            return send({ error: { en: "this PDF is password-protected — remove the password (print it to a new PDF) and upload it again", ja: "このPDFはパスワードで保護されています" } }, 422);
        }
        const content = "Statement of account. Closing balance 1,275,000.00";
        return send({
            source_kind: "text",
            page_count: 1,
            ocr_used: false,
            regions: [],
            quality: { ocr_used: false, empty_pages: [], warnings: [] },
            chunks: [{ index: 0, content, char_start: 0, char_end: content.length, page_start: 1, page_end: 1 }],
        });
    }
    if (req.method === "POST" && req.url === "/index") return send({ ok: true, chunks_indexed: 1 });
    send({ error: "unknown" }, 404);
});
await new Promise((r) => fake.listen(0, "127.0.0.1", r));
const base = `http://127.0.0.1:${fake.address().port}`;
process.env.SHINRAI_INGEST_URL = base;
process.env.SHINRAI_BRAIN_URL = base;

const { getDb } = await import("../src/db/shinraiDb.ts");
const { buildApp } = await import("../src/app.ts");
const { readBlob } = await import("../src/lib/blobStore.ts");

const TENANT = "tenant-unlock";
const OTHER = "tenant-someone-else";
const app = buildApp().listen(0, "127.0.0.1");
await new Promise((r) => app.on("listening", r));
const BE = `http://127.0.0.1:${app.address().port}`;
const tokenFor = (tenant, scope = "shinrai:ops:corporate") => jwt.sign({ sub: tenant, scope }, JWT_SECRET, { algorithm: "HS256", expiresIn: "1h" });
const headersFor = (tenant, product = "corporate", scope) => ({ Authorization: `Bearer ${tokenFor(tenant, scope)}`, "x-shinrai-product": product, "content-type": "application/json" });
const auth = headersFor(TENANT);
const ns = () => getDb().open(TENANT, "corporate");
const meta = (id) => JSON.parse(ns().getFile(id)?.meta || "{}");
const settle = async (pred, what) => {
    for (let i = 0; i < 400; i++) {
        if (pred()) return;
        await new Promise((r) => setTimeout(r, 25));
    }
    assert.fail(`timed out waiting for ${what}`);
};
const unlock = (id, body, headers = auth) => fetch(`${BE}/agent/files/${encodeURIComponent(id)}/unlock`, { method: "POST", headers, body: JSON.stringify(body) });

// everything the process prints while the passwords are in play
const printed = [];
for (const k of ["log", "warn", "error", "info", "debug"]) {
    const orig = console[k].bind(console);
    console[k] = (...a) => {
        printed.push(a.map((x) => (typeof x === "string" ? x : (() => { try { return JSON.stringify(x); } catch { return String(x); } })())).join(" "));
        orig(...a);
    };
}

async function upload(name, bytes = LOCKED(name)) {
    const r = await fetch(`${BE}/agent/ingest?async=1&filename=${encodeURIComponent(name)}`, {
        method: "POST",
        headers: { ...auth, "content-type": "application/pdf" },
        body: bytes,
    });
    assert.ok([201, 202].includes(r.status), `upload answered ${r.status}`);
    return (await r.json()).file.file_id;
}
const lockedAndFailed = async (name) => {
    const id = await upload(name);
    await settle(() => meta(id).status === "failed", `${name} to fail as locked`);
    assert.match(meta(id).reason, /password-protected/);
    return id;
};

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

console.log("files-unlock.smoke");

let id;
await check("a locked PDF fails as password-protected, and a WRONG password changes nothing", async () => {
    id = await lockedAndFailed("axis_statement_sep.pdf");
    const sizeBefore = ns().getFile(id).size_bytes;
    const reads = parser.ingestSeen.length;
    const r = await unlock(id, { password: "not-it-at-all" });
    assert.equal(r.status, 422);
    assert.equal((await r.json()).error, "wrong_password");
    assert.equal(meta(id).status, "failed", "still failed");
    assert.match(meta(id).reason, /password-protected/, "the reason is untouched");
    assert.equal(ns().getFile(id).size_bytes, sizeBefore);
    assert.equal(parser.ingestSeen.length, reads, "nothing was read");
});

await check("the right password reads the file: the job gets the UNLOCKED copy; the stored original stays locked; the size is kept", async () => {
    const sizeBefore = ns().getFile(id).size_bytes;
    const rowsBefore = ns().listFiles().length;
    const r = await unlock(id, { password: PASSWORD });
    assert.equal(r.status, 202);
    const body = await r.json();
    assert.equal(body.file_id, id);
    assert.equal(body.also_unlocked, 0);
    await settle(() => meta(id).status === "done", "the reading");
    assert.equal(parser.ingestSeen.at(-1), "unlocked", "the parser read the unlocked copy");
    assert.match(meta(id).extracted_text ?? "", /Closing balance/);
    assert.equal(meta(id).reason, undefined, "the old failure reason is gone");
    assert.equal(ns().getFile(id).size_bytes, sizeBefore, "the size shown is the original's");
    assert.equal(ns().listFiles().length, rowsBefore, "no duplicate row");
    const stored = readBlob(TENANT, "corporate", id, meta(id).blob_ext);
    assert.match(stored.toString(), /LOCKED/, "the original on disk is still the locked file");
    assert.doesNotMatch(stored.toString(), /UNLOCKED/);
});

await check("also_try_others: the same password opens the other locked PDFs; one it does not open is left exactly as it was", async () => {
    const a = await lockedAndFailed("axis_statement_oct.pdf");
    const b = await lockedAndFailed("axis_statement_nov.pdf");
    const c = await lockedAndFailed("otherbank_statement.pdf");
    const reasonC = meta(c).reason;
    const first = await lockedAndFailed("axis_statement_dec.pdf");
    const r = await unlock(first, { password: PASSWORD, also_try_others: true });
    assert.equal(r.status, 202);
    const body = await r.json();
    assert.equal(body.also_unlocked, 2, "oct and nov");
    assert.equal(body.also_wrong_password, 1, "the other bank's statement");
    await settle(() => [first, a, b].every((x) => meta(x).status === "done"), "all three to be read");
    assert.equal(meta(c).status, "failed");
    assert.equal(meta(c).reason, reasonC, "untouched");
});

await check("only a PDF that failed for want of a password can be unlocked", async () => {
    const done = await upload("plain.pdf", Buffer.from("%PDF-1.4 UNLOCKED plain"));
    await settle(() => meta(done).status === "done", "a normal PDF to be read");
    const calls = parser.unlockCalls;
    const r = await unlock(done, { password: PASSWORD });
    assert.equal(r.status, 409);
    assert.equal((await r.json()).error, "not_locked");
    assert.equal(parser.unlockCalls, calls, "the parser was not even asked");
});

await check("bad requests: no password, an empty one, a huge one, and a missing / foreign / other-product file", async () => {
    const locked = await lockedAndFailed("axis_statement_jan.pdf");
    assert.equal((await unlock(locked, {})).status, 400);
    assert.equal((await unlock(locked, { password: "" })).status, 400);
    assert.equal((await unlock(locked, { password: 12345 })).status, 400);
    assert.equal((await unlock(locked, { password: "x".repeat(300) })).status, 400);
    assert.equal((await unlock("nope", { password: PASSWORD })).status, 404);
    assert.equal((await unlock(locked, { password: PASSWORD }, headersFor(OTHER))).status, 404, "another tenant cannot unlock it");
    assert.equal((await unlock(locked, { password: PASSWORD }, headersFor(TENANT, "education", "shinrai:ops:education"))).status, 404);
    assert.equal(meta(locked).status, "failed", "none of that touched the file");
});

await check("a parser that is away is a 503 and leaves the file as it was", async () => {
    const locked = await lockedAndFailed("axis_statement_feb.pdf");
    parser.unlockDown = true;
    const r = await unlock(locked, { password: PASSWORD });
    parser.unlockDown = false;
    assert.equal(r.status, 503);
    assert.equal(meta(locked).status, "failed");
});

await check("a file being read right now is not started a second time", async () => {
    const locked = await lockedAndFailed("axis_statement_mar.pdf");
    const row = ns().getFile(locked);
    ns().deleteFile(locked);
    ns().insertFile({ ...row, meta: JSON.stringify({ ...meta(locked), status: "processing" }) });
    const r = await unlock(locked, { password: PASSWORD });
    assert.equal(r.status, 409);
    assert.equal((await r.json()).error, "processing");
});

await check("the password is never stored, logged or sent back", async () => {
    const all = JSON.stringify(ns().listFiles());
    for (const pw of [PASSWORD, OTHER_BANK_PASSWORD, "not-it-at-all"]) {
        assert.ok(!all.includes(pw), `a stored row contains ${pw === PASSWORD ? "the password" : "a password"}`);
        assert.ok(!printed.some((l) => l.includes(pw)), "a log line contains a password");
    }
    const apr = await lockedAndFailed("axis_statement_apr.pdf");
    const r = await unlock(apr, { password: PASSWORD });
    assert.ok(!(await r.text()).includes(PASSWORD), "the response echoes the password");
    await settle(() => meta(apr).status === "done", "the last reading, before the store is closed");
    assert.ok(!JSON.stringify(ns().listFiles()).includes(PASSWORD), "still not stored after the reading");
});

app.close();
fake.close();
getDb().close();
rmSync(dir, { recursive: true, force: true });
if (failures > 0) {
    console.error(`\nfiles-unlock.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\nfiles-unlock.smoke: ALL GREEN");
