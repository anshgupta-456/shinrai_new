/**
 * recordExecutors.test.mts — unit tests for src/lib/recordExecutors.ts
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The record executors are the SOLE post-moat landing site for education/meeting
 * /vault/task actions: a verified approval payload persists a ns-gated RECORD
 * into the files store (kind: grade|exam|minutes|task|vault) with the structured
 * `body` JSON collapsed into `meta`. There is NO new table and NO union widening.
 *
 * Invariants under test:
 *   #3 Edu⟂Corp separation — the (tenant_id, product) the record lands under comes
 *      from the verified payload, NEVER from a body field; a foreign-ns body field
 *      must not redirect the record, and a record is INVISIBLE from the other ns.
 *   #5 Fail-closed — missing tenant_id / invalid product / missing-or-empty body /
 *      missing required id all THROW before any write occurs.
 *   Bilingual JA/EN — JA names/payloads round-trip byte-intact into name/meta.
 *
 * Hermetic: the DB is an in-process SQLite at `:memory:` (SHINRAI_DB_PATH set
 * BEFORE the singleton is constructed) — no fs writes, no network, no subprocess,
 * no Date.now flakiness in the assertions (we never assert on timestamps). Each
 * test uses a UNIQUE tenant id so state never bleeds between tests despite the
 * shared process-wide singleton.
 */

import { test } from "node:test";
import assert from "node:assert/strict";

// Pin the DB to an in-memory store BEFORE the module (and its lazy singleton) load.
process.env.SHINRAI_DB_PATH = ":memory:";
// Keep dev-login seeding off — irrelevant to records and avoids bcrypt work.
delete process.env.SHINRAI_ALLOW_DEV_LOGIN;

const { getDb } = await import("../../src/db/shinraiDb.ts");
const {
    executeGradingCommit,
    executeExamPublish,
    executeMeetingMinutesWriteback,
    executeTaskCreate,
    executeTaskUpdate,
    executeVaultPut,
} = await import("../../src/lib/recordExecutors.ts");

type Payload = Record<string, unknown>;

let tenantCounter = 0;
/** A fresh tenant id per test → no cross-test bleed on the shared singleton. */
function freshTenant(): string {
    tenantCounter += 1;
    return `tenant-rec-${tenantCounter}`;
}

/** Build a verified-approval-payload shape: tenant_id + product + JSON body. */
function payload(product: string, body: unknown, tenantId: string): Payload {
    return { tenant_id: tenantId, product, body: JSON.stringify(body) };
}

/** All files of `kind` in (tenantId, product). */
function records(tenantId: string, product: "corporate" | "education", kind: string) {
    return getDb()
        .open(tenantId, product)
        .listFiles()
        .filter((f) => f.kind === kind);
}

/** The single record of `kind` (asserts exactly one). */
function onlyRecord(tenantId: string, product: "corporate" | "education", kind: string) {
    const rows = records(tenantId, product, kind);
    assert.equal(rows.length, 1, `expected exactly one ${kind} record, got ${rows.length}`);
    return rows[0];
}

// ===========================================================================
// executeGradingCommit
// ===========================================================================

test("executeGradingCommit persists a grade record in the education ns", () => {
    const t = freshTenant();
    executeGradingCommit(payload("education", { submission_id: "sub-1", grades_json: '{"q1":8}', feedback_md: "good" }, t));
    const row = onlyRecord(t, "education", "grade");
    assert.equal(row.kind, "grade");
    assert.equal(row.name, "grade:sub-1");
    assert.equal(row.folder, "/grades");
    assert.equal(row.size_bytes, 0);
    assert.match(row.file_id, /^grade_[0-9a-f]{20}$/);
    const meta = JSON.parse(row.meta) as Record<string, string>;
    assert.equal(meta.submission_id, "sub-1");
    assert.equal(meta.grades_json, '{"q1":8}');
    assert.equal(meta.feedback_md, "good");
});

test("executeGradingCommit fails closed when submission_id is missing", () => {
    const t = freshTenant();
    assert.throws(
        () => executeGradingCommit(payload("education", { feedback_md: "x" }, t)),
        /grading_commit requires submission_id/,
    );
    assert.equal(records(t, "education", "grade").length, 0, "no write on a fail-closed path");
});

test("executeGradingCommit fails closed when submission_id is empty string", () => {
    const t = freshTenant();
    assert.throws(
        () => executeGradingCommit(payload("education", { submission_id: "" }, t)),
        /grading_commit requires submission_id/,
    );
    assert.equal(records(t, "education", "grade").length, 0);
});

test("executeGradingCommit coerces a numeric submission_id via String()", () => {
    const t = freshTenant();
    executeGradingCommit(payload("education", { submission_id: 12345 }, t));
    const row = onlyRecord(t, "education", "grade");
    assert.equal(row.name, "grade:12345");
    assert.equal((JSON.parse(row.meta) as Record<string, string>).submission_id, "12345");
});

// ===========================================================================
// executeExamPublish
// ===========================================================================

test("executeExamPublish uses the title as the record name when present", () => {
    const t = freshTenant();
    executeExamPublish(payload("education", { exam_id: "ex-1", title: "Privacy Basics", questions_json: "[]" }, t));
    const row = onlyRecord(t, "education", "exam");
    assert.equal(row.name, "Privacy Basics");
    assert.equal(row.folder, "/exams");
    assert.match(row.file_id, /^exam_[0-9a-f]{20}$/);
});

test("executeExamPublish falls back to exam:<id> when title is absent", () => {
    const t = freshTenant();
    executeExamPublish(payload("education", { exam_id: "ex-2" }, t));
    assert.equal(onlyRecord(t, "education", "exam").name, "exam:ex-2");
});

test("executeExamPublish falls back to exam:<id> when title is empty string (|| short-circuit)", () => {
    const t = freshTenant();
    executeExamPublish(payload("education", { exam_id: "ex-3", title: "" }, t));
    assert.equal(onlyRecord(t, "education", "exam").name, "exam:ex-3");
});

test("executeExamPublish fails closed when exam_id is missing", () => {
    const t = freshTenant();
    assert.throws(
        () => executeExamPublish(payload("education", { title: "no id" }, t)),
        /exam_publish requires exam_id/,
    );
    assert.equal(records(t, "education", "exam").length, 0);
});

// ===========================================================================
// executeMeetingMinutesWriteback
// ===========================================================================

test("executeMeetingMinutesWriteback persists minutes in the corporate ns", () => {
    const t = freshTenant();
    executeMeetingMinutesWriteback(payload("corporate", { meeting_id: "m-1", minutes_md: "# notes" }, t));
    const row = onlyRecord(t, "corporate", "minutes");
    assert.equal(row.name, "minutes:m-1");
    assert.equal(row.folder, "/minutes");
    assert.match(JSON.parse(row.meta).minutes_md, /notes/);
});

test("executeMeetingMinutesWriteback fails closed when meeting_id is missing", () => {
    const t = freshTenant();
    assert.throws(
        () => executeMeetingMinutesWriteback(payload("corporate", { minutes_md: "# notes" }, t)),
        /meeting_minutes_writeback requires meeting_id/,
    );
    assert.equal(records(t, "corporate", "minutes").length, 0);
});

// ===========================================================================
// executeTaskCreate
// ===========================================================================

test("executeTaskCreate persists a task record named after the title", () => {
    const t = freshTenant();
    executeTaskCreate(payload("corporate", { title: "Send Q3 report", due_at: "2026-07-01" }, t));
    const row = onlyRecord(t, "corporate", "task");
    assert.equal(row.name, "Send Q3 report");
    assert.equal(row.folder, "/tasks");
    assert.match(row.file_id, /^task_[0-9a-f]{20}$/);
});

test("executeTaskCreate fails closed when title is missing", () => {
    const t = freshTenant();
    assert.throws(
        () => executeTaskCreate(payload("corporate", { notes: "no title" }, t)),
        /task_create requires title/,
    );
    assert.equal(records(t, "corporate", "task").length, 0);
});

test("executeTaskCreate fails closed when title is empty string", () => {
    const t = freshTenant();
    assert.throws(
        () => executeTaskCreate(payload("corporate", { title: "" }, t)),
        /task_create requires title/,
    );
    assert.equal(records(t, "corporate", "task").length, 0);
});

// ===========================================================================
// executeTaskUpdate (two required-field guards)
// ===========================================================================

test("executeTaskUpdate persists a task-update record (kind task, /tasks folder)", () => {
    const t = freshTenant();
    executeTaskUpdate(payload("corporate", { task_id: "t-1", notes: "moved deadline" }, t));
    const row = onlyRecord(t, "corporate", "task");
    assert.equal(row.name, "task-update:t-1");
    assert.equal(row.folder, "/tasks");
    assert.equal(JSON.parse(row.meta).notes, "moved deadline");
});

test("executeTaskUpdate fails closed when task_id is missing", () => {
    const t = freshTenant();
    assert.throws(
        () => executeTaskUpdate(payload("corporate", { notes: "orphan note" }, t)),
        /task_update requires task_id/,
    );
    assert.equal(records(t, "corporate", "task").length, 0);
});

test("executeTaskUpdate fails closed when notes is missing (second guard)", () => {
    const t = freshTenant();
    assert.throws(
        () => executeTaskUpdate(payload("corporate", { task_id: "t-1" }, t)),
        /task_update requires notes/,
    );
    assert.equal(records(t, "corporate", "task").length, 0);
});

test("executeTaskUpdate fails closed when notes is empty string", () => {
    const t = freshTenant();
    assert.throws(
        () => executeTaskUpdate(payload("corporate", { task_id: "t-1", notes: "" }, t)),
        /task_update requires notes/,
    );
    assert.equal(records(t, "corporate", "task").length, 0);
});

// ===========================================================================
// executeVaultPut (two required-field guards)
// ===========================================================================

test("executeVaultPut persists a vault record named after the path", () => {
    const t = freshTenant();
    executeVaultPut(payload("corporate", { path: "/notes/q3.md", content_md: "# Q3", reason: "summary" }, t));
    const row = onlyRecord(t, "corporate", "vault");
    assert.equal(row.name, "/notes/q3.md");
    assert.equal(row.folder, "/vault");
    assert.match(JSON.parse(row.meta).content_md, /Q3/);
});

test("executeVaultPut fails closed when path is missing", () => {
    const t = freshTenant();
    assert.throws(
        () => executeVaultPut(payload("corporate", { content_md: "# Q3" }, t)),
        /vault_put requires path/,
    );
    assert.equal(records(t, "corporate", "vault").length, 0);
});

test("executeVaultPut fails closed when content_md is missing (second guard)", () => {
    const t = freshTenant();
    assert.throws(
        () => executeVaultPut(payload("corporate", { path: "/x" }, t)),
        /vault_put requires content_md/,
    );
    assert.equal(records(t, "corporate", "vault").length, 0);
});

test("executeVaultPut fails closed when content_md is empty string", () => {
    const t = freshTenant();
    assert.throws(
        () => executeVaultPut(payload("corporate", { path: "/x", content_md: "" }, t)),
        /vault_put requires content_md/,
    );
    assert.equal(records(t, "corporate", "vault").length, 0);
});

// ===========================================================================
// ctx() — payload tenant_id / product validation (shared by all executors)
// ===========================================================================

test("ctx fails closed when tenant_id is missing", () => {
    assert.throws(
        () => executeTaskCreate({ product: "corporate", body: JSON.stringify({ title: "x" }) }),
        /missing tenant_id/,
    );
});

test("ctx fails closed when tenant_id is empty string", () => {
    assert.throws(
        () => executeTaskCreate({ tenant_id: "", product: "corporate", body: JSON.stringify({ title: "x" }) }),
        /missing tenant_id/,
    );
});

test("ctx fails closed when tenant_id is a non-string", () => {
    assert.throws(
        () => executeTaskCreate({ tenant_id: 123, product: "corporate", body: JSON.stringify({ title: "x" }) }),
        /missing tenant_id/,
    );
});

test("ctx fails closed on an invalid product (default-deny, fail-closed)", () => {
    for (const bad of ["marketing", "Corporate", "EDUCATION", "corp", "edu", "", " corporate", undefined, null, 1]) {
        assert.throws(
            () => executeTaskCreate({ tenant_id: "t", product: bad, body: JSON.stringify({ title: "x" }) }),
            /invalid product in payload/,
            `expected reject for product=${JSON.stringify(bad)}`,
        );
    }
});

test("ctx tenant check runs before the product check — missing tenant short-circuits", () => {
    assert.throws(
        () => executeTaskCreate({ product: "education", body: JSON.stringify({ title: "x" }) }),
        /missing tenant_id/,
    );
});

// ===========================================================================
// bodyOf() — body parsing, coercion, and the fail-closed paths.
// (Each executor calls bodyOf() FIRST, so a bad body throws before ctx.)
// ===========================================================================

test("bodyOf fails closed when body is missing entirely", () => {
    assert.throws(
        () => executeTaskCreate({ tenant_id: "t", product: "corporate" }),
        /missing body/,
    );
});

test("bodyOf fails closed when body is an empty string", () => {
    assert.throws(
        () => executeTaskCreate({ tenant_id: "t", product: "corporate", body: "" }),
        /missing body/,
    );
});

test("bodyOf fails closed when body is not a string (object)", () => {
    assert.throws(
        () => executeTaskCreate({ tenant_id: "t", product: "corporate", body: { title: "x" } }),
        /missing body/,
    );
});

test("bodyOf throws (JSON parse error) when body is not valid JSON", () => {
    assert.throws(
        () => executeTaskCreate({ tenant_id: "t", product: "corporate", body: "{not json" }),
        SyntaxError,
    );
});

test("bodyOf drops null-valued fields, keeps 0 and false (only null/undefined dropped)", () => {
    const t = freshTenant();
    executeTaskCreate(payload("corporate", { title: "keep", dropped_null: null, kept_zero: 0, kept_false: false }, t));
    const meta = JSON.parse(onlyRecord(t, "corporate", "task").meta) as Record<string, string>;
    assert.equal(meta.title, "keep");
    assert.equal("dropped_null" in meta, false, "null field must be dropped");
    assert.equal(meta.kept_zero, "0");
    assert.equal(meta.kept_false, "false");
});

test("bodyOf String()-coerces every kept value (numbers, booleans, arrays, objects)", () => {
    const t = freshTenant();
    executeTaskCreate(payload("corporate", { title: "coerce", num: 42, bool: true, arr: [1, 2, 3], obj: { a: 1 } }, t));
    const meta = JSON.parse(onlyRecord(t, "corporate", "task").meta) as Record<string, string>;
    assert.equal(typeof meta.num, "string");
    assert.equal(meta.num, "42");
    assert.equal(meta.bool, "true");
    assert.equal(meta.arr, "1,2,3"); // Array → "1,2,3"
    assert.equal(meta.obj, "[object Object]"); // Object → "[object Object]" (String() semantics)
});

test("bodyOf accepts an empty JSON object — the executor's own field guard then rejects", () => {
    assert.throws(
        () => executeTaskCreate({ tenant_id: "t", product: "corporate", body: "{}" }),
        /task_create requires title/,
    );
});

// ===========================================================================
// Edu⟂Corp separation — the ns key comes from the payload, never from the body
// ===========================================================================

test("separation: a foreign 'product' field inside the body cannot redirect the ns", () => {
    const t = freshTenant();
    // Attacker stuffs product:"corporate" + a corp tenant into the body of an edu action.
    executeTaskCreate({
        tenant_id: t,
        product: "education",
        body: JSON.stringify({ title: "edu task", product: "corporate", tenant_id: "tenant-corp-evil" }),
    });
    // The record lands in EDUCATION (from payload.product) — visible there,
    // INVISIBLE from corporate (404-as-separation).
    assert.equal(records(t, "education", "task").length, 1, "record must land in payload's education ns");
    assert.equal(records(t, "corporate", "task").length, 0, "record must NOT appear in corporate ns");
    assert.equal(records("tenant-corp-evil", "corporate", "task").length, 0, "body tenant must not be used");
    // The body fields survive only as inert metadata.
    const meta = JSON.parse(records(t, "education", "task")[0].meta) as Record<string, string>;
    assert.equal(meta.product, "corporate");
    assert.equal(meta.tenant_id, "tenant-corp-evil");
});

test("separation: a corporate record is invisible from the education ns and vice versa", () => {
    const t = freshTenant();
    executeTaskCreate(payload("corporate", { title: "corp-only" }, t));
    executeGradingCommit(payload("education", { submission_id: "edu-only" }, t));
    // Same tenant id, two products → two disjoint namespaces.
    assert.equal(records(t, "corporate", "task").length, 1);
    assert.equal(records(t, "education", "task").length, 0, "corp task invisible from edu");
    assert.equal(records(t, "education", "grade").length, 1);
    assert.equal(records(t, "corporate", "grade").length, 0, "edu grade invisible from corp");
});

test("separation: a foreign tenant cannot see another tenant's record (same product)", () => {
    const t = freshTenant();
    const other = freshTenant();
    executeTaskCreate(payload("corporate", { title: "mine" }, t));
    assert.equal(records(t, "corporate", "task").length, 1);
    assert.equal(records(other, "corporate", "task").length, 0, "foreign tenant sees nothing");
});

// ===========================================================================
// Bilingual JA/EN — names and meta carry CJK byte-intact
// ===========================================================================

test("bilingual: a JA exam title is the record name byte-intact", () => {
    const t = freshTenant();
    executeExamPublish(payload("education", { exam_id: "ex-ja", title: "情報セキュリティ基礎試験" }, t));
    assert.equal(onlyRecord(t, "education", "exam").name, "情報セキュリティ基礎試験");
});

test("bilingual: JA minutes content round-trips through meta", () => {
    const t = freshTenant();
    executeMeetingMinutesWriteback(payload("corporate", { meeting_id: "m-ja", minutes_md: "# 議事録\n決定事項: 予算承認" }, t));
    const meta = JSON.parse(onlyRecord(t, "corporate", "minutes").meta) as Record<string, string>;
    assert.equal(meta.minutes_md, "# 議事録\n決定事項: 予算承認");
});

test("bilingual: a JA vault path is preserved as the record name", () => {
    const t = freshTenant();
    executeVaultPut(payload("corporate", { path: "/メモ/四半期.md", content_md: "第3四半期" }, t));
    const row = onlyRecord(t, "corporate", "vault");
    assert.equal(row.name, "/メモ/四半期.md");
    assert.equal((JSON.parse(row.meta) as Record<string, string>).content_md, "第3四半期");
});

// ===========================================================================
// file_id minting — kind-prefixed, hex, length, uniqueness
// ===========================================================================

test("file_id is kind-prefixed, 20 lowercase-hex chars, and unique across calls", () => {
    const t = freshTenant();
    const seen = new Set<string>();
    for (let i = 0; i < 50; i++) {
        executeTaskCreate(payload("corporate", { title: `t-${i}` }, t));
    }
    const rows = records(t, "corporate", "task");
    assert.equal(rows.length, 50);
    for (const r of rows) {
        assert.match(r.file_id, /^task_[0-9a-f]{20}$/);
        assert.equal(seen.has(r.file_id), false, "file_id collision");
        seen.add(r.file_id);
    }
});

test("file_id prefix matches the kind for every executor", () => {
    const t = freshTenant();
    executeGradingCommit(payload("education", { submission_id: "s" }, t));
    executeExamPublish(payload("education", { exam_id: "e" }, t));
    executeMeetingMinutesWriteback(payload("corporate", { meeting_id: "m" }, t));
    executeTaskCreate(payload("corporate", { title: "tt" }, t));
    executeVaultPut(payload("corporate", { path: "/p", content_md: "c" }, t));
    assert.ok(onlyRecord(t, "education", "grade").file_id.startsWith("grade_"));
    assert.ok(onlyRecord(t, "education", "exam").file_id.startsWith("exam_"));
    assert.ok(onlyRecord(t, "corporate", "minutes").file_id.startsWith("minutes_"));
    assert.ok(onlyRecord(t, "corporate", "task").file_id.startsWith("task_"));
    assert.ok(onlyRecord(t, "corporate", "vault").file_id.startsWith("vault_"));
});

// ===========================================================================
// Return type / shape — executors are void, size_bytes always 0
// ===========================================================================

test("every executor returns undefined (void) on the happy path", () => {
    const t = freshTenant();
    assert.equal(executeTaskCreate(payload("corporate", { title: "t" }, t)), undefined);
    assert.equal(executeGradingCommit(payload("education", { submission_id: "s" }, t)), undefined);
    assert.equal(executeExamPublish(payload("education", { exam_id: "e" }, t)), undefined);
    assert.equal(executeMeetingMinutesWriteback(payload("corporate", { meeting_id: "m" }, t)), undefined);
    assert.equal(executeVaultPut(payload("corporate", { path: "/p", content_md: "c" }, t)), undefined);
});

test("size_bytes is always 0 (a record, not a blob)", () => {
    const t = freshTenant();
    executeTaskCreate(payload("corporate", { title: "t" }, t));
    assert.equal(onlyRecord(t, "corporate", "task").size_bytes, 0);
});

// ===========================================================================
// GAPS ADDED BY THE COVERAGE CRITIC
// ===========================================================================

// --- executeTaskUpdate missing from the void-return roster ------------------
test("executeTaskUpdate also returns undefined (void) on the happy path", () => {
    const t = freshTenant();
    assert.equal(executeTaskUpdate(payload("corporate", { task_id: "tu", notes: "n" }, t)), undefined);
});

// --- size_bytes == 0 holds for EVERY kind, not just task -------------------
test("size_bytes is 0 for every kind (grade/exam/minutes/task/vault)", () => {
    const t = freshTenant();
    executeGradingCommit(payload("education", { submission_id: "s" }, t));
    executeExamPublish(payload("education", { exam_id: "e" }, t));
    executeMeetingMinutesWriteback(payload("corporate", { meeting_id: "m" }, t));
    executeTaskCreate(payload("corporate", { title: "t" }, t));
    executeVaultPut(payload("corporate", { path: "/p", content_md: "c" }, t));
    assert.equal(onlyRecord(t, "education", "grade").size_bytes, 0);
    assert.equal(onlyRecord(t, "education", "exam").size_bytes, 0);
    assert.equal(onlyRecord(t, "corporate", "minutes").size_bytes, 0);
    assert.equal(onlyRecord(t, "corporate", "task").size_bytes, 0);
    assert.equal(onlyRecord(t, "corporate", "vault").size_bytes, 0);
});

// --- The order-of-operations branch: each executor calls bodyOf() FIRST -----
// (its own field guard) so a missing required field rejects BEFORE ctx is ever
// consulted — even when tenant_id/product are ALSO invalid. Prove the body/field
// guard fires first (the error message is the field guard's, not ctx's).
test("field guard fires before ctx: missing field + bad product → field error, no write", () => {
    assert.throws(
        // product is invalid AND title is missing; the field guard must win.
        () => executeTaskCreate({ tenant_id: "t-order", product: "marketing", body: JSON.stringify({}) }),
        /task_create requires title/,
    );
    // No write under any plausible ns.
    assert.equal(records("t-order", "corporate", "task").length, 0);
    assert.equal(records("t-order", "education", "task").length, 0);
});

// --- ctx rejection with an OTHERWISE-VALID payload must still write NOTHING --
// The existing ctx tests use valid bodies but never assert zero-write. ctx() is
// reached only inside persistRecord (after the field guard passes), so this is
// the real fail-closed path for a well-formed action aimed at a bad ns.
test("invalid product with a fully valid body writes nothing (fail-closed at ctx)", () => {
    assert.throws(
        () => executeTaskCreate({ tenant_id: "t-badprod", product: "corp", body: JSON.stringify({ title: "real task" }) }),
        /invalid product in payload/,
    );
    assert.equal(records("t-badprod", "corporate", "task").length, 0);
    assert.equal(records("t-badprod", "education", "task").length, 0);
});

test("missing tenant_id with a fully valid body writes nothing (fail-closed at ctx)", () => {
    // No tenant to inspect post-hoc, but the throw itself + the contract is the guarantee;
    // we additionally confirm a sibling well-formed write under a real ns is unaffected.
    const t = freshTenant();
    executeTaskCreate(payload("corporate", { title: "legit" }, t));
    assert.throws(
        () => executeTaskCreate({ product: "corporate", body: JSON.stringify({ title: "orphan" }) }),
        /missing tenant_id/,
    );
    assert.equal(records(t, "corporate", "task").length, 1, "the legit write is the only one");
});

// --- Falsy-but-coerced-truthy required values: numeric/boolean ids ----------
// The guards test the STRING produced by bodyOf (String()-coerced), not the raw
// JSON value. So a numeric 0 / boolean false id becomes "0"/"false" — TRUTHY
// strings — and PASSES the `!body.x` guard. Document this real branch so a future
// "fix" that special-cases numeric-0 cannot regress silently.
test("numeric-zero submission_id is coerced to '0' (truthy string) and PASSES the guard", () => {
    const t = freshTenant();
    executeGradingCommit(payload("education", { submission_id: 0 }, t));
    const row = onlyRecord(t, "education", "grade");
    assert.equal(row.name, "grade:0");
    assert.equal((JSON.parse(row.meta) as Record<string, string>).submission_id, "0");
});

test("boolean-false exam_id is coerced to 'false' (truthy) and PASSES the guard", () => {
    const t = freshTenant();
    executeExamPublish(payload("education", { exam_id: false }, t));
    assert.equal(onlyRecord(t, "education", "exam").name, "exam:false");
});

test("numeric-zero title is coerced to '0' (truthy) and becomes the task name", () => {
    const t = freshTenant();
    executeTaskCreate(payload("corporate", { title: 0 }, t));
    assert.equal(onlyRecord(t, "corporate", "task").name, "0");
});

// --- A numeric-zero TITLE on exam_publish is truthy → used over the fallback -
// `body.title || \`exam:<id>\`` — title "0" is truthy so it wins. Pins the ||.
test("exam title of numeric-zero ('0') is truthy and wins the || over the fallback", () => {
    const t = freshTenant();
    executeExamPublish(payload("education", { exam_id: "ex-z", title: 0 }, t));
    assert.equal(onlyRecord(t, "education", "exam").name, "0");
});

// --- Whitespace-only required field is truthy → it PASSES the guard ---------
// `!body.submission_id` is false for " ". Document the actual (non-trimming) behavior.
test("whitespace-only required field is non-empty → passes the guard (no trimming)", () => {
    const t = freshTenant();
    executeGradingCommit(payload("education", { submission_id: " " }, t));
    const row = onlyRecord(t, "education", "grade");
    assert.equal(row.name, "grade: ");
    assert.equal((JSON.parse(row.meta) as Record<string, string>).submission_id, " ");
});

// --- task_update second guard: notes present but task_id falsy-coerced ------
// task_id 0 → "0" truthy → first guard passes; notes "" → second guard rejects.
test("executeTaskUpdate with numeric-zero task_id passes guard 1 but rejects on empty notes", () => {
    const t = freshTenant();
    assert.throws(
        () => executeTaskUpdate(payload("corporate", { task_id: 0, notes: "" }, t)),
        /task_update requires notes/,
    );
    assert.equal(records(t, "corporate", "task").length, 0);
});

// --- vault_put second guard: numeric-zero content_md → "0" truthy → PASSES ---
test("executeVaultPut numeric-zero content_md coerces to '0' (truthy) and persists", () => {
    const t = freshTenant();
    executeVaultPut(payload("corporate", { path: "/z", content_md: 0 }, t));
    const row = onlyRecord(t, "corporate", "vault");
    assert.equal(row.name, "/z");
    assert.equal((JSON.parse(row.meta) as Record<string, string>).content_md, "0");
});

// --- bodyOf is invoked TWICE per call (executor guard + persistRecord). A JSON
// array body parses but Object.entries over an array yields index keys — and the
// REQUIRED named field is absent → field guard rejects. Pins array-body handling.
test("a JSON-array body has no named fields → required-field guard rejects, no write", () => {
    const t = freshTenant();
    assert.throws(
        () => executeTaskCreate(payload("corporate", ["title", "x"], t)),
        /task_create requires title/,
    );
    assert.equal(records(t, "corporate", "task").length, 0);
});

// --- A JSON body of literal null parses to null; Object.entries(null) THROWS --
// (TypeError) — a different fail mode than missing-body. Document fail-closed.
test("a body of literal 'null' throws (fail-closed, not a silent empty record)", () => {
    const t = freshTenant();
    assert.throws(
        () => executeTaskCreate({ tenant_id: t, product: "corporate", body: "null" }),
        // Object.entries(null) → TypeError
        TypeError,
    );
    assert.equal(records(t, "corporate", "task").length, 0);
});

// --- Two records of the SAME kind in the SAME ns coexist (no overwrite) ------
test("two task records in the same ns coexist (insert, never upsert/overwrite)", () => {
    const t = freshTenant();
    executeTaskCreate(payload("corporate", { title: "first" }, t));
    executeTaskCreate(payload("corporate", { title: "second" }, t));
    const rows = records(t, "corporate", "task");
    assert.equal(rows.length, 2);
    const names = rows.map((r) => r.name).sort();
    assert.deepEqual(names, ["first", "second"]);
});

// --- Separation proven for a NON-task kind too (grade across products) -------
test("separation: an education grade is invisible from the corporate ns (grade kind)", () => {
    const t = freshTenant();
    executeGradingCommit(payload("education", { submission_id: "s-x" }, t));
    assert.equal(records(t, "education", "grade").length, 1);
    assert.equal(records(t, "corporate", "grade").length, 0, "edu grade must not leak to corp");
});

// --- A foreign-ns 'kind' field in the body cannot change the stored kind -----
// The kind is supplied by the executor (persistRecord arg), never the body.
test("separation: a body 'kind' field cannot override the executor-chosen kind", () => {
    const t = freshTenant();
    executeTaskCreate(payload("corporate", { title: "k", kind: "vault", folder: "/evil" }, t));
    // Stored kind is "task" (executor arg), NOT the body's "vault".
    assert.equal(records(t, "corporate", "task").length, 1);
    assert.equal(records(t, "corporate", "vault").length, 0, "body kind must not redirect storage");
    const row = onlyRecord(t, "corporate", "task");
    assert.equal(row.folder, "/tasks", "body folder must not override the executor folder");
    // The foreign fields survive only as inert meta.
    const meta = JSON.parse(row.meta) as Record<string, string>;
    assert.equal(meta.kind, "vault");
    assert.equal(meta.folder, "/evil");
});

// --- A body 'file_id' field cannot override the minted file_id --------------
test("a body 'file_id' field cannot override the minted, kind-prefixed file_id", () => {
    const t = freshTenant();
    executeTaskCreate(payload("corporate", { title: "fi", file_id: "INJECTED-NOT-HEX" }, t));
    const row = onlyRecord(t, "corporate", "task");
    assert.match(row.file_id, /^task_[0-9a-f]{20}$/, "file_id is minted, not taken from the body");
    assert.notEqual(row.file_id, "INJECTED-NOT-HEX");
});

// --- file_id uniqueness ACROSS kinds and executors (not just within task) ---
test("file_id is unique across mixed-kind executor calls", () => {
    const t = freshTenant();
    const ids = new Set<string>();
    for (let i = 0; i < 10; i++) {
        executeGradingCommit(payload("education", { submission_id: `s${i}` }, t));
        executeExamPublish(payload("education", { exam_id: `e${i}` }, t));
        executeVaultPut(payload("corporate", { path: `/p${i}`, content_md: "c" }, t));
    }
    const lanes: ReadonlyArray<readonly ["corporate" | "education", string]> = [
        ["education", "grade"],
        ["education", "exam"],
        ["corporate", "vault"],
    ];
    for (const [product, kind] of lanes) {
        for (const r of records(t, product, kind)) {
            assert.equal(ids.has(r.file_id), false, `collision on ${r.file_id}`);
            ids.add(r.file_id);
        }
    }
    assert.equal(ids.size, 30, "30 distinct file_ids across 3 kinds × 10");
});

test("executeGradingCommit lands a gradesheet with duplicate question_ids", () => {
    const t = freshTenant();
    const sheet = JSON.stringify([
        { question_id: "q1", awarded: 1, max: 1, evidence_quote: "a" },
        { question_id: "q1", awarded: 0, max: 1, evidence_quote: "b" },
    ]);
    executeGradingCommit(
        payload("education", { submission_id: "sub-dup", per_question_json: sheet, score: "1/2" }, t),
    );
    assert.equal(records(t, "education", "grade").length, 1);
    const items = getDb().open(t, "education").listGradeItems(
        getDb().open(t, "education").listGrades()[0]!.grade_id,
    );
    assert.equal(items.length, 2);
    assert.equal(items[0]?.question_id, "q1");
    assert.equal(items[1]?.question_id, "q1#2");
});
