/**
 * mint-contract.smoke.mjs — the agent↔Core seam, tested as ONE contract (E4.1).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * THE GAP THIS CLOSES. Python declares a mint tool's fields, `_mint` builds the
 * approval body from THOSE KEYS ONLY, TypeScript reads the body back, and no
 * test crossed the boundary. So `exam_publish` could name `questions_json` in a
 * prompt, omit it from the schema, and have the cockpit render it — every suite
 * green while every published exam landed with zero questions. It shipped, and
 * only a line-by-line read found it.
 *
 * Two properties, checked against the REAL Python handler rather than a fixture:
 *
 *   1. NOTHING IS SILENTLY DROPPED — the minted body's keys are exactly the
 *      declared properties, so a field the model sends but nobody declared
 *      cannot vanish without trace.
 *   2. NOTHING IS READ THAT IS NOT DECLARED — every `body.<field>` the Core
 *      consumers read is a field some tool actually mints. This is the direction
 *      that failed, and it is checked by SCANNING the consumers, so a future
 *      reader of an undeclared field fails here without anyone updating a list.
 *
 * Requires the hermes venv. Skips (does not fail) when it is absent, so the
 * suite still runs on a box without the Python side installed.
 */
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const __dir = dirname(fileURLToPath(import.meta.url));
const AGENTS = join(__dir, "..", "..", "agents");
const VENV = join(AGENTS, "hermes", ".venv", "Scripts", "python.exe");
const VENV_POSIX = join(AGENTS, "hermes", ".venv", "bin", "python");
const PY = existsSync(VENV) ? VENV : existsSync(VENV_POSIX) ? VENV_POSIX : null;

let failures = 0;
function check(name, fn) {
    try {
        fn();
        console.log(`  ✓ ${name}`);
    } catch (err) {
        failures++;
        console.error(`  ✗ ${name}: ${err.message}`);
    }
}

if (PY === null) {
    console.log("mint-contract.smoke: SKIPPED (no hermes venv on this box)");
    process.exit(0);
}

// ── 1. Ask the REAL registry what each tool declares, and what it mints ──────
// Full arg sets deliberately include fields NOT declared ("__undeclared__"), so
// the drop is observable rather than assumed.
const PROBE = `
import json, os, sys
sys.path.insert(0, r"${join(AGENTS, "hermes")}")
sys.path.insert(0, r"${AGENTS}")
os.environ.update(
    SHINRAI_MOAT_UNSIGNED_INTENT="1",
    SHINRAI_PRODUCT="education",
    HERMES_SESSION_USER_ID="tenant-contract",
)
import shinrai.tools
from shinrai.tools import SHINRAI_MINT_TOOL_NAMES
from tools.registry import registry

out = {}
for name in sorted(SHINRAI_MINT_TOOL_NAMES):
    entry = registry.get_entry(name)
    if entry is None:
        out[name] = {"registered": False}
        continue
    params = entry.schema["parameters"]
    props = sorted(params["properties"])
    args = {k: "x" for k in props}
    args["__undeclared__"] = "should never survive"
    raw = entry.handler(args)
    parsed = json.loads(raw)
    if "content" in parsed:
        parsed = json.loads(parsed["content"])
    body = json.loads(parsed["body"]) if "body" in parsed else None
    out[name] = {
        "registered": True,
        "properties": props,
        "required": params["required"],
        "body_keys": sorted(body) if body is not None else None,
        "error": parsed.get("error"),
    }
print(json.dumps(out))
`;

let tools;
try {
    const raw = execFileSync(PY, ["-c", PROBE], { encoding: "utf8", timeout: 120000 });
    tools = JSON.parse(raw.trim().split("\n").pop());
} catch (err) {
    console.error("mint-contract.smoke: could not drive the Python registry:", err.message);
    process.exit(1);
}

const names = Object.keys(tools);

check("every frozen mint tool is registered", () => {
    assert.ok(names.length >= 10, `expected the 10 frozen kinds, saw ${names.length}`);
    for (const [name, t] of Object.entries(tools)) {
        assert.equal(t.registered, true, `${name} is not registered`);
    }
});

check("the minted body carries EXACTLY the declared properties", () => {
    for (const [name, t] of Object.entries(tools)) {
        assert.ok(!t.error, `${name} refused a full arg set: ${t.error}`);
        assert.deepEqual(
            t.body_keys,
            t.properties,
            `${name}: body keys diverge from declared properties`,
        );
    }
});

check("an UNDECLARED field never reaches the body — silently, which is the danger", () => {
    for (const [name, t] of Object.entries(tools)) {
        assert.ok(
            !(t.body_keys ?? []).includes("__undeclared__"),
            `${name} carried an undeclared field into the signed body`,
        );
    }
});

check("every required field is also a declared property", () => {
    for (const [name, t] of Object.entries(tools)) {
        for (const r of t.required) {
            assert.ok(
                t.properties.includes(r),
                `${name}: required "${r}" is not in properties — it can never be satisfied`,
            );
        }
    }
});

// ── 2. Scan the Core consumers for fields they read off the approval body ────
// Scanning rather than listing is the point: a NEW consumer reading a field
// nobody declared fails here without anyone remembering to update a manifest.
const CONSUMERS = [
    "src/lib/recordExecutors.ts",
    "src/lib/gradeEvidence.ts",
    "../frontend/src/components/approvals/ApprovalDetail.tsx",
];

/** Fields that are body METADATA rather than tool-declared payload. */
const NOT_TOOL_FIELDS = new Set(["length", "title_of", "summary_of"]);

const declared = new Set(Object.values(tools).flatMap((t) => t.properties ?? []));

function bodyReads(file) {
    const src = readFileSync(join(__dir, "..", file), "utf8");
    const found = new Set();
    // body.foo / body["foo"] / body?.foo — the shapes the consumers actually use.
    for (const m of src.matchAll(/\bbody\??\.([A-Za-z_][A-Za-z0-9_]*)/g)) found.add(m[1]);
    for (const m of src.matchAll(/\bbody\[["']([A-Za-z_][A-Za-z0-9_]*)["']\]/g)) found.add(m[1]);
    return [...found].filter((f) => !NOT_TOOL_FIELDS.has(f));
}

check("every body field a Core consumer reads is declared by some mint tool", () => {
    const undeclaredReads = [];
    for (const file of CONSUMERS) {
        for (const field of bodyReads(file)) {
            if (!declared.has(field)) undeclaredReads.push(`${file} reads body.${field}`);
        }
    }
    assert.deepEqual(
        undeclaredReads,
        [],
        `these fields are read but no tool mints them:\n    ${undeclaredReads.join("\n    ")}`,
    );
});

check("the fields the Education cockpits depend on are really declared", () => {
    // The regression itself, named explicitly: these are the fields whose
    // absence made a published exam empty and a grade unshowable.
    for (const [tool, field] of [
        ["exam_publish", "questions_json"],
        ["exam_publish", "title"],
        ["grading_commit", "per_question_json"],
        ["grading_commit", "submission_id"],
        ["grading_commit", "score"],
    ]) {
        assert.ok(
            tools[tool].properties.includes(field),
            `${tool} must declare ${field} — the cockpit reads it`,
        );
    }
});

// ── 3. The INVERSE gap: a field minted but never read ───────────────────────
// F2 was "read but not declared". Its mirror is "declared, told to the model,
// and consumed by nobody" — which is how source_file_ids shipped: added to fix
// the exam-to-source linkage, named in the exams persona, and never wired to a
// reader, so the linkage it was meant to fix stayed broken while looking fixed.
//
// Not every declared field needs a consumer (notes, opens_at are for the human
// on the card). The testable rule is narrower and exactly right: if a PERSONA
// instructs the model to produce a field, something must read it.
const PERSONAS = join(AGENTS, "shinrai", "personas");

/**
 * Code only — comments removed.
 *
 * Without this the check passes on a field that is merely NAMED in a comment,
 * which is exactly how it first "passed": the mutation that deleted the real
 * reader left a comment mentioning the field, and the search found that. A
 * guard satisfied by prose is not a guard.
 */
function stripComments(src) {
    return src.replace(/\/\*[\s\S]*?\*\//g, " ").replace(/\/\/[^\n]*/g, " ");
}

/** Every .ts/.tsx under a root, for a whole-tree name search. */
function sourceFiles(root) {
    const out = [];
    const walk = (d) => {
        for (const e of readdirSync(d, { withFileTypes: true })) {
            const full = join(d, e.name);
            if (e.isDirectory()) walk(full);
            else if (/\.(ts|tsx)$/.test(e.name)) out.push(full);
        }
    };
    walk(root);
    return out;
}

check("a field a persona tells the model to send has a reader", () => {
    const personas = readdirSync(PERSONAS)
        .filter((f) => f.endsWith(".yaml"))
        .map((f) => readFileSync(join(PERSONAS, f), "utf8"))
        .join("|");

    // A whole-tree name search, NOT a regex over a hand-listed set of files.
    // The first version of this check guessed at consumers and at how they
    // dereference the body, and produced two false positives immediately
    // (body_text IS read, in the email executors; source_file_ids IS read, in
    // ExamRecords). A guard that cries wolf gets deleted, so this asks the
    // simplest question that cannot be wrong: does the name appear ANYWHERE a
    // consumer could read it? A smell detector, not a proof.
    const tree = [
        ...sourceFiles(join(__dir, "..", "src")),
        ...sourceFiles(join(__dir, "..", "..", "frontend", "src")),
    ]
        .map((f) => stripComments(readFileSync(f, "utf8")))
        .join("|");

    const orphans = [];
    for (const [name, t] of Object.entries(tools)) {
        for (const field of t.properties ?? []) {
            // Only unambiguous tokens: "to" and "cc" occur in prose, so a
            // substring test over personas would match every field.
            if (!field.includes("_")) continue;
            // `\\b` — in a TEMPLATE LITERAL `\b` is the backspace character,
            // not a word boundary. Written the wrong way this regex matches
            // nothing, every field is skipped by the `continue` above, and the
            // whole check passes vacuously. It did, until a mutation caught it.
            const word = new RegExp(`\\b${field}\\b`);
            if (!word.test(personas)) continue;
            if (!word.test(tree)) orphans.push(`${name}.${field}`);
        }
    }
    assert.deepEqual(
        orphans,
        [],
        "a persona tells the model to produce these, but nothing in BE/src or " +
            "frontend/src ever mentions them: " + orphans.join(", "),
    );
});

check("an exam cannot mint without its questions, nor a grade without its sheet", () => {
    assert.ok(tools.exam_publish.required.includes("questions_json"));
    assert.ok(tools.grading_commit.required.includes("per_question_json"));
});

if (failures > 0) {
    console.error(`\nmint-contract.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\nmint-contract.smoke: ALL GREEN");
