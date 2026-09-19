/**
 * grading-turn.smoke.mjs — read → mint → evidence as ONE path (D-005).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Unit + mint-contract + gradeEvidence each pass in isolation. A wiring break
 * between "the agent can read this sheet" and "Core verifies the minted quote
 * against that same file" still looked green. This drives the live seams:
 *
 *   1. GET /internal/read/files/:id/text  (the agent's eyes — GBrain documentText)
 *   2. the REAL Python `grading_commit` handler (HMAC mint, not a fixture body)
 *   3. checkGradeEvidence against that submission_id (advisory meta on the draft)
 *
 * No GPU. A fake GBrain serves the sheet text. Hermes venv missing → skip,
 * same contract as mint-contract.smoke.
 *
 * Mutation-shaped: own-ns 200 is required on the read (a missing route cannot
 * pass). A quote that is not on the sheet lands `review`, not `ok`.
 */
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync, mkdtempSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const __dir = dirname(fileURLToPath(import.meta.url));
const AGENTS = join(__dir, "..", "..", "agents");
const VENV = join(AGENTS, "hermes", ".venv", "Scripts", "python.exe");
const VENV_POSIX = join(AGENTS, "hermes", ".venv", "bin", "python");
const PY = existsSync(VENV) ? VENV : existsSync(VENV_POSIX) ? VENV_POSIX : null;

if (PY === null) {
    console.log("grading-turn.smoke: SKIPPED (no hermes venv on this box)");
    process.exit(0);
}

const dir = mkdtempSync(join(tmpdir(), "shinrai-gturn-"));
const TENANT = "tenant-gturn";
const FILE_ID = "sub_photosynthesis";
const QUOTE = "光を使って養分を作る過程";
const SHEET = `Q1. 光合成とは何か。\n解答: ${QUOTE}である。`;
const SECRET = "m".repeat(48);
const SERVICE_KEY = "k".repeat(48);

process.env.SHINRAI_DB_PATH = join(dir, "gturn.db");
process.env.SUPABASE_JWT_SECRET = "a".repeat(48);
process.env.SHINRAI_MOAT_SECRET = SECRET;
process.env.SHINRAI_RUNTIME_SERVICE_KEY = SERVICE_KEY;
delete process.env.SHINRAI_LOCAL_FIRST;
delete process.env.SHINRAI_MOAT_UNSIGNED_INTENT;
delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_EMAIL;
delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE;

const brainSeen = [];
const fakeBrain = createServer((req, res) => {
    if (req.method === "POST" && req.url === "/document/text") {
        let raw = "";
        req.on("data", (c) => {
            raw += c;
        });
        req.on("end", () => {
            const body = JSON.parse(raw || "{}");
            brainSeen.push(body);
            const own =
                body.tenant_id === TENANT &&
                body.product === "education" &&
                body.document_id === FILE_ID;
            res.writeHead(200, { "content-type": "application/json" });
            res.end(JSON.stringify({ text: own ? SHEET : "" }));
        });
        return;
    }
    res.writeHead(404).end();
});
await new Promise((r) => fakeBrain.listen(0, "127.0.0.1", r));
process.env.SHINRAI_BRAIN_URL = `http://127.0.0.1:${fakeBrain.address().port}`;

const { getDb } = await import("../src/db/shinraiDb.ts");
const { buildApp } = await import("../src/app.ts");
const { checkGradeEvidence } = await import("../src/lib/gradeEvidence.ts");

const edu = getDb().open(TENANT, "education");
edu.insertFile({
    file_id: FILE_ID,
    name: "photosynthesis.txt",
    kind: "submission",
    folder: "/",
    size_bytes: Buffer.byteLength(SHEET),
    meta: JSON.stringify({ blob_ext: ".txt" }),
});

const server = buildApp().listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const BE = `http://127.0.0.1:${server.address().port}`;

const H = (over = {}) => ({
    "x-shinrai-service-key": SERVICE_KEY,
    "x-shinrai-tenant": TENANT,
    "x-shinrai-product": "education",
    ...over,
});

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

function mintGradingCommit({ submissionId, quote, awarded = 5 }) {
    const sheet = JSON.stringify([
        {
            question_id: "q1",
            prompt: "光合成とは何か。",
            awarded,
            max: 5,
            evidence_quote: quote,
        },
    ]);
    const probe = `
import json, os, sys
sys.path.insert(0, r${JSON.stringify(join(AGENTS, "hermes"))})
sys.path.insert(0, r${JSON.stringify(AGENTS)})
os.environ["MOAT_SECRET"] = ${JSON.stringify(SECRET)}
os.environ["SHINRAI_PRODUCT"] = "education"
os.environ["HERMES_SESSION_USER_ID"] = ${JSON.stringify(TENANT)}
os.environ.pop("SHINRAI_MOAT_UNSIGNED_INTENT", None)
import shinrai.tools
from tools.registry import registry
entry = registry.get_entry("grading_commit")
raw = entry.handler({
    "submission_id": ${JSON.stringify(submissionId)},
    "score": ${JSON.stringify(String(awarded))},
    "per_question_json": ${JSON.stringify(sheet)},
    "rubric_notes": "keyed from the sheet",
    "feedback_md": "ok",
})
parsed = json.loads(raw)
if "content" in parsed:
    parsed = json.loads(parsed["content"])
print(json.dumps(parsed))
`;
    const out = execFileSync(PY, ["-c", probe], {
        encoding: "utf8",
        timeout: 120000,
        env: {
            ...process.env,
            MOAT_SECRET: SECRET,
            SHINRAI_PRODUCT: "education",
            HERMES_SESSION_USER_ID: TENANT,
        },
    });
    return JSON.parse(out.trim().split("\n").pop());
}

async function waitEvidence(draftId, timeoutMs = 4000) {
    const start = Date.now();
    while (Date.now() - start < timeoutMs) {
        const row = edu.getDraft(draftId);
        if (row?.meta) {
            try {
                const meta = JSON.parse(row.meta);
                if (meta.evidence && typeof meta.evidence === "object") {
                    return meta.evidence;
                }
            } catch {
                /* keep polling */
            }
        }
        await new Promise((r) => setTimeout(r, 40));
    }
    throw new Error("evidence meta never landed on the draft");
}

function persistMint(parsed) {
    assert.equal(parsed.error, undefined, `mint refused: ${parsed.error}`);
    assert.equal(parsed.__shinrai_approval_draft__, true, "expected a signed approval draft");
    edu.insertDraft({
        draft_id: parsed.draft_id,
        action_kind: parsed.action_kind,
        token: parsed.token,
        title: parsed.title,
        summary: parsed.summary,
        expires_at: parsed.expires_at,
    });
    return parsed;
}

await check("own-ns file_read returns the sheet (missing route cannot pass)", async () => {
    const r = await fetch(`${BE}/internal/read/files/${FILE_ID}/text`, { headers: H() });
    assert.equal(r.status, 200, `expected 200, got ${r.status}`);
    const body = await r.json();
    assert.equal(body.file_id, FILE_ID);
    assert.match(body.text, new RegExp(QUOTE));
    assert.ok(body.total_chars > 0, "empty text is not a successful read");
    assert.ok(
        brainSeen.some((c) => c.document_id === FILE_ID && c.product === "education"),
        "read must have asked GBrain for THIS document, not a fixture",
    );
});

await check("foreign product cannot read the education sheet", async () => {
    const r = await fetch(`${BE}/internal/read/files/${FILE_ID}/text`, {
        headers: H({ "x-shinrai-product": "corporate" }),
    });
    assert.equal(r.status, 404);
});

await check("minted quote that occurs on the sheet verifies ok", async () => {
    const parsed = persistMint(mintGradingCommit({ submissionId: FILE_ID, quote: QUOTE }));
    checkGradeEvidence({
        tenant: TENANT,
        product: "education",
        draftId: parsed.draft_id,
        body: {
            submission_id: FILE_ID,
            score: "5",
            per_question_json: JSON.stringify([
                {
                    question_id: "q1",
                    prompt: "光合成とは何か。",
                    awarded: 5,
                    max: 5,
                    evidence_quote: QUOTE,
                },
            ]),
        },
    });
    const evidence = await waitEvidence(parsed.draft_id);
    assert.equal(evidence.state, "ok", JSON.stringify(evidence));
    assert.ok(evidence.items > 0, "a score with no items is not a gradesheet");
    assert.equal(evidence.verified, 1);
    assert.equal(evidence.submission_id, FILE_ID);
});

await check("a fabricated quote is review, not a clean seal", async () => {
    const lie = "this sentence is not on the sheet at all";
    const parsed = persistMint(mintGradingCommit({ submissionId: FILE_ID, quote: lie }));
    checkGradeEvidence({
        tenant: TENANT,
        product: "education",
        draftId: parsed.draft_id,
        body: {
            submission_id: FILE_ID,
            score: "5",
            per_question_json: JSON.stringify([
                {
                    question_id: "q1",
                    awarded: 5,
                    max: 5,
                    evidence_quote: lie,
                },
            ]),
        },
    });
    const evidence = await waitEvidence(parsed.draft_id);
    assert.equal(evidence.state, "review", JSON.stringify(evidence));
    assert.equal(evidence.verified, 0);
    assert.ok(
        (evidence.flagged ?? []).some((f) => f.evidence === "not_found"),
        "teacher must see the unevidenced item",
    );
});

await check("grading a missing submission is unreadable, not ok", async () => {
    const parsed = persistMint(mintGradingCommit({ submissionId: "no_such_file", quote: QUOTE }));
    checkGradeEvidence({
        tenant: TENANT,
        product: "education",
        draftId: parsed.draft_id,
        body: {
            submission_id: "no_such_file",
            score: "5",
            per_question_json: JSON.stringify([
                { question_id: "q1", awarded: 5, max: 5, evidence_quote: QUOTE },
            ]),
        },
    });
    const evidence = await waitEvidence(parsed.draft_id);
    assert.equal(evidence.state, "unreadable", JSON.stringify(evidence));
    assert.equal(evidence.items, undefined);
});

server.close();
fakeBrain.close();
if (failures > 0) process.exit(1);
console.log(`grading-turn.smoke: ${5 - failures}/5`);
