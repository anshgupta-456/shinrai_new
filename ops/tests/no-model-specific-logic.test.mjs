/**
 * no-model-specific-logic.test.mjs — the plugin boundary, enforced outside Spark.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Spark already enforces this on itself. `projects/spark/tests/architecture/
 * test_no_model_specific_logic.py` forbids a model family name anywhere in its
 * `src/`, and states the reason better than a summary could: the first violation
 * is never a branch, it is a NAME. A constant, a comment, a special case "just
 * for the vision model" — each individually reasonable, and together the reason
 * the plugin boundary stops being real and adding a model stops being a file drop.
 *
 * That test stops at Spark's source root. Everything downstream — the Core BE
 * that asks for a model by name, and the ops scripts that decide which engine is
 * "the genius" — was never covered, and both drifted:
 *
 *   · Three BE modules fell back to the literal "qwen35-9b-vision" when their env
 *     var was unset. On 2026-08-30 one of them was pointed at the Spark ALIAS
 *     ("factory-vlm") instead of the engine-served name, and every call 404'd —
 *     the two-naming-planes bug that a role lookup cannot have.
 *   · ops/h200-genius-openai-proxy.py identified its upstream by grepping
 *     /v1/models for "gemma|genius|llama|qwen". Bind the genius role to a family
 *     outside that list and discovery fails with "no chat OpenAI engine", which
 *     reads as an outage rather than as a swap the code refused to follow.
 *
 * The rule: downstream code names a ROLE (genius, embed, vision) or reads what an
 * endpoint says it serves. It never names a family. Swapping a model is then an
 * edit to deploy/model-plane/bindings.yaml and nothing else.
 */
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join, relative, resolve, sep } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const repo = resolve(dirname(fileURLToPath(import.meta.url)), "../..");

/**
 * Families this project has actually run, plus the ones a contributor would reach
 * for next. Deliberately not exhaustive — an allow-list of every model on earth is
 * not writable. It is a tripwire on the names that would really appear.
 *
 * "llama" needs care: llama.cpp is an ENGINE and downstream code may legitimately
 * name it, exactly as Spark's own test carves out. The distinction is the whole
 * point — knowing which runner you speak to is fine, knowing which FAMILY it hosts
 * is not.
 */
const FORBIDDEN = [
    /\bgemma\b/i,
    /\bllama(?![.\-_]?cpp)\b/i,
    /\bqwen\d*\b/i,
    /\bqwopus\b/i,
    /\bmistral\b/i,
    /\bdeepseek\b/i,
    /\bphi-3\b/i,
    /\bgpt-4\b/i,
    /\bbge-m3\b/i,
    /\bbge-reranker\b/i,
];

/** Roots that must stay family-agnostic, and why each one matters. */
const ROOTS = [
    { dir: "projects/shinrai/BE/src", exts: [".ts"] },
    { dir: "ops", exts: [".py"] },
];

/**
 * Paths carved out with a stated reason. Shrink-only: an entry here is a debt,
 * never a parking space. Anything added needs the reason written down.
 */
const EXEMPT = [
    // Names the switcher offers an operator are UI vocabulary, not runtime logic:
    // it is a menu of what a human may pick, and a menu has to say the names.
    "ops/ws-llm-switch.sh",
    // A stress harness names the artefacts it is stressing. It drives no product
    // traffic and binds no role — the names are the experiment, not runtime logic.
    "ops/h200-multidomain-128gb-stress.py",
];

function walk(dir, exts, out = []) {
    let entries;
    try {
        entries = readdirSync(dir, { withFileTypes: true });
    } catch {
        return out;
    }
    for (const e of entries) {
        const full = join(dir, e.name);
        if (/node_modules|__pycache__|\.venv|\.next|dist|build/.test(full)) continue;
        if (e.isDirectory()) walk(full, exts, out);
        else if (exts.some((x) => e.name.endsWith(x)) && !/\.(test|spec)\./.test(e.name)) out.push(full);
    }
    return out;
}

/**
 * Strip comments and docstrings before matching.
 *
 * Not a nicety — a detector that reads its own explanation is worthless, and this
 * exact mistake was made three times in one session on other gates. The files
 * being scanned document the very bug this test exists to prevent, naming the
 * families in prose on purpose. Prose is how the knowledge survives; code is
 * where it does damage.
 */
function codeOnly(source, ext) {
    let s = source;
    if (ext === ".ts") {
        s = s.replace(/\/\*[\s\S]*?\*\//g, "");
        s = s.replace(/(^|[^:])\/\/.*$/gm, "$1");
    } else {
        s = s.replace(/"""[\s\S]*?"""/g, "");
        s = s.replace(/'''[\s\S]*?'''/g, "");
        s = s.replace(/(^|\s)#.*$/gm, "$1");
    }
    return s;
}

test("no model family is named in downstream runtime code", () => {
    const violations = [];
    for (const { dir, exts } of ROOTS) {
        for (const file of walk(join(repo, dir), exts)) {
            const rel = relative(repo, file).split(sep).join("/");
            if (EXEMPT.includes(rel)) continue;
            const code = codeOnly(readFileSync(file, "utf8"), exts.find((x) => file.endsWith(x)));
            code.split(/\r?\n/).forEach((line, i) => {
                for (const re of FORBIDDEN) {
                    if (re.test(line)) {
                        violations.push(`${rel}:${i + 1}  ${line.trim().slice(0, 96)}`);
                        break;
                    }
                }
            });
        }
    }
    assert.deepEqual(
        violations,
        [],
        "downstream code must name a ROLE or read what the endpoint serves, never a " +
            `model family. Swapping a model should be an edit to bindings.yaml alone:\n  ` +
            violations.join("\n  "),
    );
});

test("bindings.yaml is the single swap point and still covers every role", () => {
    // If this file stops being the place a model is chosen, the test above is
    // enforcing a boundary that no longer has anything behind it.
    const raw = readFileSync(join(repo, "deploy/model-plane/bindings.yaml"), "utf8");
    assert.match(raw, /kind:\s*RoleBindings/, "bindings.yaml must still be the RoleBindings doc");
    for (const role of ["genius", "embed", "rerank", "ocr", "asr"]) {
        assert.match(
            raw,
            new RegExp(`^\\s{2}${role}:\\s*\\S+`, "m"),
            `role '${role}' must be bound in bindings.yaml`,
        );
    }
});
