/**
 * moat-loop.smoke.mjs — THE MOAT-IN-THE-LOOP MUTATION-PROOF GATE (P4·5·9).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Proves the full mint→frame→persist→approve→land chain over live HTTP with
 * the REAL pieces at both ends: the draft is minted by the REAL Python mint
 * handler (hermes venv, shinrai.tools registry, session contextvar tenant) and
 * landed through the REAL Express app (CAS → byte-intact Node verify → ns
 * cross-check → sole-side-effect dispatch). Cross-language byte-parity is
 * therefore in the loop, not mocked.
 *
 * Mutants (every one must stay RED if its defense is removed):
 *   A wrong secret at mint        → 403 verification_failed, sink count 0
 *   B constant/stripped signature → 403, no effect
 *   C replay + concurrent race    → exactly one 200; 409s; sink count 1
 *   D send-path                   → AST: no I/O-sink import under agents/shinrai/tools/
 *   E separation                  → foreign tenant/product 409; cross-tenant token 403
 *   F expiry/union                → past expiry 403; out-of-union kind never persisted
 *   G no-re-sign                  → landed token byte-identical to the Python mint
 */
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, mkdtempSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import jwt from "jsonwebtoken";

const HERE = dirname(fileURLToPath(import.meta.url));
const AGENTS_DIR = join(HERE, "../../agents");
// A virtualenv puts its interpreter at `bin/python` on POSIX and `Scripts/python.exe` on
// Windows. Hardcoding the POSIX form meant this gate could never run on a Windows checkout:
// it died with `python mint failed: undefined` — spawnSync reporting ENOENT with no stderr —
// which reads as a broken signer rather than a missing path. This is the byte-parity check
// between the Python and Node HMAC implementations (sacred invariant #1), so it failing
// silently by platform is the worst way for it to be unavailable.
const HERMES_PY = (() => {
    const posix = join(AGENTS_DIR, "hermes/.venv/bin/python");
    const windows = join(AGENTS_DIR, "hermes/.venv/Scripts/python.exe");
    return existsSync(windows) ? windows : posix;
})();

// Python opens files and stdio with the *locale* encoding by default, which on Windows is
// cp1252. The import-wall checks below `ast.parse` real source files, and a single byte
// outside cp1252 — a JA comment, a curly quote — raises UnicodeDecodeError and the check
// reports a breach that is really a mojibake. UTF-8 mode makes the interpreter read the
// tree the same way every other tool in this repo does.
const PY_ENV = { ...process.env, PYTHONUTF8: "1", PYTHONIOENCODING: "utf-8" };

const dir = mkdtempSync(join(tmpdir(), "shinrai-moat-loop-"));
const JWT_SECRET = "moat-loop-jwt-secret-padded-to-32!";
const RUNTIME_KEY = "k".repeat(64);
const MOAT_SECRET = "moat-loop-secret-0123456789abcdef";

process.env.SHINRAI_DB_PATH = join(dir, "moat-loop.db");
process.env.SUPABASE_JWT_SECRET = JWT_SECRET;
process.env.SHINRAI_MOAT_SECRET = MOAT_SECRET;
process.env.SHINRAI_TURN_TIMEOUT_MS = "15000";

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

/** Mint a REAL draft via the registered Python handler (the actual agent path:
 *  registry → _mint → moat_signer shim → shipped approvals.py). */
function pythonMint({ tool, args, tenant, product, secret }) {
    const script = `
import json, os, sys
sys.path.insert(0, ${JSON.stringify(join(AGENTS_DIR, "hermes"))})
sys.path.insert(0, ${JSON.stringify(AGENTS_DIR)})
import shinrai.tools  # registration
from tools.registry import registry
from gateway.session_context import set_session_vars
set_session_vars(platform="api_server", user_id=${JSON.stringify(tenant ?? "")})
entry = registry.get_entry(${JSON.stringify(tool)})
print(entry.handler(json.loads(sys.argv[1])))
`;
    const res = spawnSync(HERMES_PY, ["-c", script, JSON.stringify(args)], {
        env: {
            ...PY_ENV,
            MOAT_SECRET: secret,
            SHINRAI_PRODUCT: product,
            HERMES_HOME: dir,
        },
        encoding: "utf8",
    });
    if (res.status !== 0) throw new Error(`python mint failed: ${res.stderr}`);
    return JSON.parse(res.stdout.trim().split("\n").at(-1));
}

// ── the FAKE runtime: replays whatever draft the test scripted ───────────────
let scriptedDrafts = [];
const fakeRuntime = createServer((req, res) => {
    if ((req.headers.authorization ?? "") !== `Bearer ${RUNTIME_KEY}`) {
        res.writeHead(401).end();
        return;
    }
    if (req.method === "POST" && req.url === "/v1/runs") {
        let body = "";
        req.on("data", (c) => (body += c));
        req.on("end", () => {
            res.writeHead(202, { "content-type": "application/json" });
            res.end(JSON.stringify({ run_id: "run_moat01", status: "started" }));
        });
        return;
    }
    if (req.method === "GET" && req.url === "/v1/runs/run_moat01/events") {
        res.writeHead(200, { "content-type": "text/event-stream" });
        const send = (obj) => res.write(`data: ${JSON.stringify(obj)}\n\n`);
        send({ event: "tool.started", run_id: "run_moat01", timestamp: 1, tool: "task_create", preview: "drafting" });
        send({ event: "tool.completed", run_id: "run_moat01", timestamp: 2, tool: "task_create", duration: 0.05, error: false });
        for (const d of scriptedDrafts) {
            send({ event: "tool.result", run_id: "run_moat01", timestamp: 3, tool: "task_create", approval_draft: d });
        }
        send({ event: "run.completed", run_id: "run_moat01", timestamp: 4, output: "ドラフトを作成しました。", usage: {} });
        res.write(`: stream closed\n\n`);
        res.end();
        return;
    }
    if (req.method === "POST" && req.url?.endsWith("/stop")) {
        res.writeHead(200).end(JSON.stringify({}));
        return;
    }
    res.writeHead(404).end();
});
await new Promise((r) => fakeRuntime.listen(0, "127.0.0.1", r));
process.env.SHINRAI_AGENT_RUNTIME_URL_CORPORATE = `http://127.0.0.1:${fakeRuntime.address().port}`;
process.env.SHINRAI_AGENT_RUNTIME_KEY_CORPORATE = RUNTIME_KEY;

// ── boot the real app + the counting side-effect sink ───────────────────────
const { buildApp } = await import("../src/app.ts");
const { registerActionExecutor } = await import("../src/lib/actionExecutors.ts");
let sinkCount = 0;
const sinkPayloads = [];
registerActionExecutor("task_create", (payload) => {
    sinkCount += 1;
    sinkPayloads.push(payload);
});

const server = buildApp().listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const BE = `http://127.0.0.1:${server.address().port}`;

// Product-scoped ops token: unscoped sub-only tokens are denied by requireAuth.
const tokenFor = (sub, product) => jwt.sign(
    { sub, scope: `shinrai:ops:${product}` },
    JWT_SECRET,
    { algorithm: "HS256", expiresIn: "1h" },
);
const H = (product, sub = "tenant-corp") => ({
    Authorization: `Bearer ${tokenFor(sub, product)}`,
    "x-shinrai-product": product,
    "content-type": "application/json",
});

async function runTurn(drafts) {
    scriptedDrafts = drafts;
    const res = await fetch(`${BE}/agent/chats/chat-m/turns`, {
        method: "POST",
        headers: H("corporate"),
        body: JSON.stringify({ message: "タスクを作成して" }),
    });
    assert.equal(res.status, 200);
    const text = await res.text();
    return text
        .split("\n\n")
        .filter((b) => b.startsWith("data: "))
        .map((b) => JSON.parse(b.slice(6)));
}

console.log("moat-loop.smoke — mint→frame→persist→approve→land, mutation-proven");

// Seed the corporate chat.
await fetch(`${BE}/agent/chats`, {
    method: "POST",
    headers: H("corporate"),
    body: JSON.stringify({ chat_id: "chat-m", title: "Moat chat" }),
});

// THE REAL MINT (Python, correct secret, tenant from contextvar).
const goodDraft = pythonMint({
    tool: "task_create",
    args: { title: "見積書を送る", due_at: "2026-06-12", notes: "経理向け" },
    tenant: "tenant-corp",
    product: "corporate",
    secret: MOAT_SECRET,
});

await check("POSITIVE: python-minted draft → approval_draft event, token NOT in SSE, byte-intact in DB (G)", async () => {
    assert.equal(goodDraft.__shinrai_approval_draft__, true);
    const events = await runTurn([goodDraft]);
    const draftEv = events.find((e) => e.type === "approval_draft");
    assert.ok(draftEv, "approval_draft event must be emitted");
    assert.equal(draftEv.draft_id, goodDraft.draft_id);
    assert.equal(draftEv.action_kind, "task_create");
    assert.equal(draftEv.token, undefined, "token must NOT leak into the SSE frame");
    // Mutant G: the token in the DB === the token Python minted, byte for byte.
    const { getDb } = await import("../src/db/shinraiDb.ts");
    const row = getDb().open("tenant-corp", "corporate").getDraft(goodDraft.draft_id);
    assert.ok(row, "draft must be persisted in DB");
    assert.equal(row.token, goodDraft.token, "DB token must be byte-identical to the Python mint");
});

await check("POSITIVE: draft listed pending, token NEVER in the list payload", async () => {
    const res = await fetch(`${BE}/agent/approvals?status=pending`, { headers: H("corporate") });
    assert.equal(res.status, 200);
    const { approvals } = await res.json();
    const row = approvals.find((a) => a.draft_id === goodDraft.draft_id);
    assert.ok(row, "pending draft must be listed");
    assert.equal(row.token, undefined, "token must not leave Core via the list");
    // E1.5: the SIGNED BODY is exposed for review (a human cannot approve what
    // they cannot see) — but the token still never leaves, anywhere in the payload.
    assert.ok(row.body, "the signed body must be exposed for review");
    assert.equal(row.body.title, "見積書を送る", "body must be the bytes that were signed");
    assert.equal(row.body.due_at, "2026-06-12");
    assert.equal(row.body.notes, "経理向け");
    assert.ok(!row.body_unavailable, "a verifiable draft must not be marked unavailable");
    assert.ok(
        !JSON.stringify(row).includes(goodDraft.token),
        "the token must not appear ANYWHERE in the serialized list row",
    );
});

await check("NEGATIVE: an unverifiable draft exposes NO body, and says so", async () => {
    // A row whose token does not verify under the deployment secret must never
    // render as content: the card has to be able to say "unverified", not show
    // one thing while the executor would land another.
    const { getDb: getDb2 } = await import("../src/db/shinraiDb.ts");
    const h = getDb2().open("tenant-corp", "corporate");
    const forgedId = "draft_" + "b".repeat(32);
    h.insertDraft({
        draft_id: forgedId,
        action_kind: "task_create",
        token: "notavalidtoken.signature",
        title: "forged",
        summary: "forged",
        expires_at: new Date(Date.now() + 600000).toISOString(),
    });
    const list = await (
        await fetch(`${BE}/agent/approvals?status=pending`, { headers: H("corporate") })
    ).json();
    const forged = list.approvals.find((a) => a.draft_id === forgedId);
    assert.ok(forged, "the row is still listed");
    assert.equal(forged.body, undefined, "no body may be shown for an unverifiable token");
    assert.equal(forged.body_unavailable, true, "and the UI must be told why");
});

await check("POSITIVE: /agent/approve lands EXACTLY once; payload tenant from contextvar", async () => {
    const res = await fetch(`${BE}/agent/approve`, {
        method: "POST",
        headers: H("corporate"),
        body: JSON.stringify({ draft_id: goodDraft.draft_id }),
    });
    assert.equal(res.status, 200);
    assert.deepEqual(await res.json(), { draft_id: goodDraft.draft_id, outcome: "approved" });
    assert.equal(sinkCount, 1, "side-effect sink must fire exactly once");
    assert.equal(sinkPayloads[0].tenant_id, "tenant-corp");
    assert.equal(sinkPayloads[0].product, "corporate");
    const body = JSON.parse(sinkPayloads[0].body);
    assert.equal(body.title, "見積書を送る");
});

await check("Mutant C: replay → 409, sink count still 1", async () => {
    const res = await fetch(`${BE}/agent/approve`, {
        method: "POST",
        headers: H("corporate"),
        body: JSON.stringify({ draft_id: goodDraft.draft_id }),
    });
    assert.equal(res.status, 409);
    assert.equal(sinkCount, 1);
});

await check("Mutant A: wrong secret at mint → 403, draft rejected, sink untouched", async () => {
    const bad = pythonMint({
        tool: "task_create",
        args: { title: "forged" },
        tenant: "tenant-corp",
        product: "corporate",
        secret: "the-wrong-secret-entirely",
    });
    await runTurn([bad]);
    const res = await fetch(`${BE}/agent/approve`, {
        method: "POST",
        headers: H("corporate"),
        body: JSON.stringify({ draft_id: bad.draft_id }),
    });
    assert.equal(res.status, 403);
    assert.equal((await res.json()).error, "verification_failed");
    assert.equal(sinkCount, 1);
    const list = await (await fetch(`${BE}/agent/approvals?status=rejected`, { headers: H("corporate") })).json();
    assert.ok(list.approvals.some((a) => a.draft_id === bad.draft_id), "draft must be rejected");
});

await check("Mutant B: constant/stripped signature → 403, no effect", async () => {
    const forged = {
        ...goodDraft,
        draft_id: "draft_" + "b".repeat(32),
        token: goodDraft.token.split(".")[0] + ".AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
    };
    await runTurn([forged]);
    const res = await fetch(`${BE}/agent/approve`, {
        method: "POST",
        headers: H("corporate"),
        body: JSON.stringify({ draft_id: forged.draft_id }),
    });
    assert.equal(res.status, 403);
    assert.equal(sinkCount, 1);
});

await check("Mutant C': concurrent double-approve race → exactly one lands", async () => {
    const d = pythonMint({
        tool: "task_create",
        args: { title: "race" },
        tenant: "tenant-corp",
        product: "corporate",
        secret: MOAT_SECRET,
    });
    await runTurn([d]);
    const before = sinkCount;
    const [r1, r2] = await Promise.all([
        fetch(`${BE}/agent/approve`, { method: "POST", headers: H("corporate"), body: JSON.stringify({ draft_id: d.draft_id }) }),
        fetch(`${BE}/agent/approve`, { method: "POST", headers: H("corporate"), body: JSON.stringify({ draft_id: d.draft_id }) }),
    ]);
    const statuses = [r1.status, r2.status].sort();
    assert.deepEqual(statuses, [200, 409]);
    assert.equal(sinkCount, before + 1, "the race must land exactly once");
});

await check("Mutant E: foreign tenant + foreign product → 409 (claim-as-separation)", async () => {
    const d = pythonMint({
        tool: "task_create",
        args: { title: "mine" },
        tenant: "tenant-corp",
        product: "corporate",
        secret: MOAT_SECRET,
    });
    await runTurn([d]);
    const before = sinkCount;
    // Foreign tenant principal: the draft does not exist in their ns.
    const rTenant = await fetch(`${BE}/agent/approve`, {
        method: "POST",
        headers: H("corporate", "tenant-EVIL"),
        body: JSON.stringify({ draft_id: d.draft_id }),
    });
    assert.equal(rTenant.status, 409);
    // Foreign product, same tenant: other side of the wall.
    const rProduct = await fetch(`${BE}/agent/approve`, {
        method: "POST",
        headers: H("education"),
        body: JSON.stringify({ draft_id: d.draft_id }),
    });
    assert.ok(rProduct.status === 409 || rProduct.status === 503, `got ${rProduct.status}`);
    assert.equal(sinkCount, before);
    // Cleanup: legitimate owner rejects.
    await fetch(`${BE}/agent/reject`, { method: "POST", headers: H("corporate"), body: JSON.stringify({ draft_id: d.draft_id }) });
});

await check("Mutant E': cross-tenant token INSIDE the ns → 403 namespace_mismatch", async () => {
    // A runtime gone hostile mints for tenant-OTHER but streams it down
    // tenant-corp's turn. Persisted in corp's ns; the verified payload names
    // the other tenant → the route's cross-check must refuse.
    const evil = pythonMint({
        tool: "task_create",
        args: { title: "cross" },
        tenant: "tenant-OTHER",
        product: "corporate",
        secret: MOAT_SECRET,
    });
    await runTurn([evil]);
    const before = sinkCount;
    const res = await fetch(`${BE}/agent/approve`, {
        method: "POST",
        headers: H("corporate"),
        body: JSON.stringify({ draft_id: evil.draft_id }),
    });
    assert.equal(res.status, 403);
    assert.equal((await res.json()).error, "namespace_mismatch");
    assert.equal(sinkCount, before);
});

await check("Mutant F: expired token → 403; out-of-union kind never persisted", async () => {
    // Expired: sign a REAL-shaped payload with a past expires_at via Node's
    // signer (the verifier's expiry check is the target, not the minting path).
    const { signApprovalToken } = await import("../src/lib/moat.ts");
    const draftId = "draft_" + "f".repeat(32);
    const expired = signApprovalToken(
        {
            action_kind: "task_create",
            tenant_id: "tenant-corp",
            product: "corporate",
            draft_id: draftId,
            nonce: "f".repeat(32),
            expires_at: "2020-01-01T00:00:00.000Z",
            title: "old",
            summary: "old",
            body: "{}",
        },
        MOAT_SECRET,
    );
    await runTurn([{
        __shinrai_approval_draft__: true,
        draft_id: draftId,
        action_kind: "task_create",
        title: "old",
        summary: "old",
        token: expired,
        expires_at: "2020-01-01T00:00:00.000Z",
    }]);
    const before = sinkCount;
    const res = await fetch(`${BE}/agent/approve`, {
        method: "POST",
        headers: H("corporate"),
        body: JSON.stringify({ draft_id: draftId }),
    });
    assert.equal(res.status, 403);
    assert.equal(sinkCount, before);

    // Out-of-union: the adapter's fail-closed validation must drop the frame
    // entirely — no event, no row.
    const events = await runTurn([{ ...goodDraft, draft_id: "draft_" + "0".repeat(32), action_kind: "rm_rf" }]);
    assert.ok(!events.some((e) => e.type === "approval_draft"), "out-of-union kind must not surface");
    const list = await (await fetch(`${BE}/agent/approvals`, { headers: H("corporate") })).json();
    assert.ok(!list.approvals.some((a) => a.draft_id === "draft_" + "0".repeat(32)));
});

await check("Mutant D: no I/O-sink import anywhere under agents/shinrai/ (AST)", async () => {
    const script = `
import ast, pathlib, sys
FORBIDDEN = {"smtplib", "imaplib", "poplib", "caldav", "socket", "ssl",
             "http", "urllib", "requests", "aiohttp", "httpx", "ftplib",
             "subprocess", "telnetlib", "xmlrpc"}
SANCTIONED_READ_WEB = {
    ("web_research.py", "urllib.parse"),
    ("web_research.py", "urllib.request"),
}
bad = []
root = pathlib.Path(${JSON.stringify(join(AGENTS_DIR, "shinrai"))})
for p in root.rglob("*.py"):
    if "tests" in p.parts:
        continue
    tree = ast.parse(p.read_text(), filename=str(p))
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            names = [node.module]
        for n in names:
            if (p.name, n) in SANCTIONED_READ_WEB:
                continue
            if n.split(".")[0] in FORBIDDEN:
                bad.append(f"{p}:{node.lineno}:{n}")
print(json.dumps(bad) if (json := __import__("json")) else None)
sys.exit(1 if bad else 0)
`;
    const res = spawnSync(HERMES_PY, ["-c", script], { encoding: "utf8", env: PY_ENV });
    assert.equal(res.status, 0, `forbidden I/O-sink imports: ${res.stdout} ${res.stderr}`);
});

await check("Mutant D': shinrai_read never imports the moat NOR a write-capable sink (AST)", async () => {
    // The READ package may speak loopback HTTP (urllib) to the Core's
    // service-key channel — but reading and minting never share a module:
    // no moat/signer import, and no send-capable protocol library, ever.
    const script = `
import ast, pathlib, sys, json
FORBIDDEN = {"smtplib", "imaplib", "poplib", "caldav", "ftplib", "telnetlib",
             "xmlrpc", "subprocess", "socket", "ssl"}
FORBIDDEN_MODULES = {"shinrai.moat_signer", "shinrai.tools._mint"}
SANCTIONED_READ_WEB = {
    ("web_tools.py", "socket"),  # DNS-only SSRF validation before urllib fetch/render.
}
bad = []
root = pathlib.Path(${JSON.stringify(join(AGENTS_DIR, "shinrai_read"))})
for p in root.rglob("*.py"):
    if "tests" in p.parts:
        continue
    tree = ast.parse(p.read_text(), filename=str(p))
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            names = [node.module]
        for n in names:
            if (p.name, n) in SANCTIONED_READ_WEB:
                continue
            if n.split(".")[0] in FORBIDDEN or n in FORBIDDEN_MODULES or n.startswith("shinrai.moat") or n.endswith("._mint"):
                bad.append(f"{p}:{node.lineno}:{n}")
print(json.dumps(bad))
sys.exit(1 if bad else 0)
`;
    const res = spawnSync(HERMES_PY, ["-c", script], { encoding: "utf8", env: PY_ENV });
    assert.equal(res.status, 0, `read-package wall breached: ${res.stdout} ${res.stderr}`);
});

await check("fail-closed: approve with no SHINRAI_MOAT_SECRET → 403", async () => {
    const d = pythonMint({
        tool: "task_create",
        args: { title: "nosecret-target" },
        tenant: "tenant-corp",
        product: "corporate",
        secret: MOAT_SECRET,
    });
    await runTurn([d]);
    const saved = process.env.SHINRAI_MOAT_SECRET;
    delete process.env.SHINRAI_MOAT_SECRET;
    try {
        const res = await fetch(`${BE}/agent/approve`, {
            method: "POST",
            headers: H("corporate"),
            body: JSON.stringify({ draft_id: d.draft_id }),
        });
        assert.equal(res.status, 403);
    } finally {
        process.env.SHINRAI_MOAT_SECRET = saved;
    }
});

await check("reject path: CAS + no side effect", async () => {
    const d = pythonMint({
        tool: "task_create",
        args: { title: "to-reject" },
        tenant: "tenant-corp",
        product: "corporate",
        secret: MOAT_SECRET,
    });
    await runTurn([d]);
    const before = sinkCount;
    const res = await fetch(`${BE}/agent/reject`, {
        method: "POST",
        headers: H("corporate"),
        body: JSON.stringify({ draft_id: d.draft_id }),
    });
    assert.equal(res.status, 200);
    assert.equal((await res.json()).outcome, "rejected");
    // approve after reject → 409; sink untouched
    const r2 = await fetch(`${BE}/agent/approve`, {
        method: "POST",
        headers: H("corporate"),
        body: JSON.stringify({ draft_id: d.draft_id }),
    });
    assert.equal(r2.status, 409);
    assert.equal(sinkCount, before);
});

server.close();
fakeRuntime.close();
if (failures > 0) {
    console.error(`moat-loop.smoke: ${failures} FAILURE(S)`);
    process.exit(1);
}
console.log("moat-loop.smoke: ALL GREEN");
process.exit(0);
