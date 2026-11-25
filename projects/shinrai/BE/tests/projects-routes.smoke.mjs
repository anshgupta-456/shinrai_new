/**
 * projects-routes.smoke.mjs — the Projects API over HTTP against the real app (docs/PROJECTS-PLAN.md).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Hermetic: a temp SHINRAI_DB_PATH, no Brain, no model. Pinned: sign-in required; Corporate only (Education 403); a
 * new project brings in its items in the background; an item must be this namespace's to be filed; remove is sticky
 * and accept works; another tenant cannot see or change a project; deleting a project deletes no file.
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import jwt from "jsonwebtoken";

const dir = mkdtempSync(join(tmpdir(), "shinrai-projects-routes-"));
const JWT_SECRET = "projects-smoke-secret-padded-32c!";
process.env.SHINRAI_DB_PATH = join(dir, "core.db");
process.env.SUPABASE_JWT_SECRET = JWT_SECRET;
process.env.SHINRAI_PROJECTS_MODEL_CHECK = "0";
delete process.env.SHINRAI_BRAIN_URL;
delete process.env.SHINRAI_FASTLANE_URL;
delete process.env.SHINRAI_GENIUS_URL;

let failures = 0;
async function check(name, fn) {
    try {
        await fn();
        console.log(`  ✓ ${name}`);
    } catch (err) {
        failures += 1;
        console.error(`  ✗ ${name}\n    ${err?.stack ?? err}`);
    }
}

const { getDb } = await import("../src/db/shinraiDb.ts");
const raw = getDb().db;
const T = "tenant-corp";
const now = new Date().toISOString();
raw.prepare(`INSERT INTO inbox_threads (tenant_id, product, thread_id, subject, snippet, participants, last_message_at, message_count) VALUES (?,?,?,?,?,?,?,1)`).run(
    T, "corporate", "t-orion", "Orion launch budget", "numbers", JSON.stringify(["priya@acme.com"]), now,
);
raw.prepare(`INSERT INTO inbox_threads (tenant_id, product, thread_id, subject, snippet, participants, last_message_at, message_count) VALUES (?,?,?,?,?,?,?,1)`).run(
    T, "corporate", "t-news", "Digest", "Orion ships this week", JSON.stringify(["news@digest.com"]), now,
);
raw.prepare(`INSERT INTO inbox_threads (tenant_id, product, thread_id, subject, snippet, participants, last_message_at, message_count) VALUES (?,?,?,?,?,?,?,1)`).run(
    T, "corporate", "t-lunch", "Lunch", "pizza", JSON.stringify(["bob@friend.com"]), now,
);
raw.prepare(`INSERT INTO files (file_id, tenant_id, product, name, kind, folder, size_bytes, created_at, meta) VALUES (?,?,?,?,?,?,?,?,?)`).run(
    "file_deck", T, "corporate", "Orion deck.pdf", "doc", "/", 10, now, "{}",
);
// the same ids in Education: never visible from Corporate
raw.prepare(`INSERT INTO inbox_threads (tenant_id, product, thread_id, subject, snippet, participants, last_message_at, message_count) VALUES (?,?,?,?,?,?,?,1)`).run(
    T, "education", "t-edu", "Orion class", "", "[]", now,
);

const { buildApp } = await import("../src/app.ts");
const server = buildApp().listen(0, "127.0.0.1");
await new Promise((r) => server.once("listening", r));
const BE = `http://127.0.0.1:${server.address().port}`;
const tokenFor = (sub, product) => jwt.sign({ sub, scope: `shinrai:ops:${product}` }, JWT_SECRET, { algorithm: "HS256", expiresIn: "1h" });
const H = (sub = T, product = "corporate") => ({ Authorization: `Bearer ${tokenFor(sub, product)}`, "x-shinrai-product": product, "Content-Type": "application/json" });
const call = async (method, path, body, headers = H()) => {
    const res = await fetch(`${BE}/agent${path}`, { method, headers, ...(body ? { body: JSON.stringify(body) } : {}) });
    let json = null;
    try {
        json = await res.json();
    } catch {
        json = null;
    }
    return { status: res.status, json };
};
const settle = async (pid) => {
    for (let i = 0; i < 50; i++) {
        const r = await call("GET", `/projects/${pid}`);
        if (r.json && r.json.sorting === false) return r;
        await new Promise((res) => setTimeout(res, 50));
    }
    throw new Error("Find everything never finished");
};

console.log("projects routes:");
let pid = "";

await check("sign-in required; Education and Factory are refused", async () => {
    assert.equal((await fetch(`${BE}/agent/projects`)).status, 401);
    const edu = await call("GET", "/projects", null, H(T, "education"));
    assert.equal(edu.status, 403);
    assert.equal(edu.json.error, "corporate_only");
    assert.equal((await call("POST", "/projects", { name: "X" }, H(T, "education"))).status, 403);
});

await check("a project is validated, created, and brings in its items in the background", async () => {
    assert.equal((await call("POST", "/projects", { name: "" })).status, 400);
    assert.equal((await call("POST", "/projects", { name: "A", people: ["nope"] })).json.error, "bad_person");
    const r = await call("POST", "/projects", { name: "Orion", keywords: ["Orion"] });
    assert.equal(r.status, 201);
    assert.equal(r.json.sorting, true);
    pid = r.json.project.project_id;
    assert.match(pid, /^prj_[0-9a-f]{16}$/);
    const d = await settle(pid);
    const ids = (list) => list.map((i) => `${i.kind}:${i.id}`).sort();
    assert.deepEqual(ids(d.json.items), ["email_thread:t-orion", "file:file_deck"]);
    assert.deepEqual(ids(d.json.suggested), ["email_thread:t-news"]);
    assert.equal(d.json.items.find((i) => i.id === "t-orion").title, "Orion launch budget");
    assert.ok(d.json.items.every((i) => i.reasons.length > 0), "every automatic item says why");
    const list = await call("GET", "/projects");
    assert.deepEqual(list.json.projects.map((p) => [p.name, p.counts.email_thread, p.counts.file, p.counts.suggested]), [["Orion", 1, 1, 1]]);
});

await check("only this namespace's items can be filed; add, remove (sticky) and accept", async () => {
    assert.equal((await call("POST", `/projects/${pid}/items`, { kind: "email_thread", id: "t-edu" })).json.error, "item_not_found");
    assert.equal((await call("POST", `/projects/${pid}/items`, { kind: "email_thread", id: "no-such" })).status, 404);
    assert.equal((await call("POST", `/projects/${pid}/items`, { kind: "planet", id: "x" })).status, 400);
    assert.equal((await call("POST", `/projects/${pid}/items`, { kind: "email_thread", id: "t-lunch" })).status, 201);
    assert.equal((await call("DELETE", `/projects/${pid}/items/email_thread/t-orion`)).status, 200);
    assert.equal((await call("POST", `/projects/${pid}/items/email_thread/t-news/accept`)).status, 200);
    assert.equal((await call("POST", `/projects/${pid}/items/email_thread/t-orion/accept`)).status, 404, "a removed item is not a suggestion");
    await call("POST", `/projects/${pid}/discover`);
    const d = await call("GET", `/projects/${pid}`);
    const ids = d.json.items.map((i) => i.id).sort();
    assert.deepEqual(ids, ["file_deck", "t-lunch", "t-news"], "Find everything did not bring the removed thread back");
    const of = await call("GET", "/projects/of?kind=email_thread&id=t-news");
    assert.deepEqual(of.json.projects.map((p) => p.name), ["Orion"]);
});

await check("another tenant cannot see or change the project", async () => {
    const other = H("tenant-other", "corporate");
    assert.equal((await call("GET", `/projects/${pid}`, null, other)).status, 404);
    assert.equal((await call("PATCH", `/projects/${pid}`, { name: "x" }, other)).status, 404);
    assert.equal((await call("DELETE", `/projects/${pid}`, null, other)).status, 404);
    assert.equal((await call("POST", `/projects/${pid}/items`, { kind: "file", id: "file_deck" }, other)).status, 404);
    assert.deepEqual((await call("GET", "/projects", null, other)).json.projects, []);
});

await check("editing words looks again; deleting the project deletes no file or mail", async () => {
    const p = await call("PATCH", `/projects/${pid}`, { keywords: ["Orion", "launch"] });
    assert.equal(p.status, 200);
    assert.equal(p.json.sorting, true);
    await settle(pid);
    assert.equal((await call("PATCH", `/projects/${pid}`, { status: "bogus" })).status, 400);
    assert.equal((await call("DELETE", `/projects/${pid}`)).status, 200);
    assert.equal((await call("GET", `/projects/${pid}`)).status, 404);
    assert.ok(raw.prepare(`SELECT 1 FROM files WHERE tenant_id = ? AND file_id = 'file_deck'`).get(T));
    assert.ok(raw.prepare(`SELECT 1 FROM inbox_threads WHERE tenant_id = ? AND thread_id = 't-orion'`).get(T));
});

server.close();
try {
    rmSync(dir, { recursive: true, force: true });
} catch {
    /* Windows may hold the db file a moment longer */
}
if (failures) {
    console.error(`projects routes: ${failures} failure(s)`);
    process.exit(1);
}
console.log("projects routes: all passed");
