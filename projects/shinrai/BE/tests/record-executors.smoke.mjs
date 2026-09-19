/**
 * record-executors.smoke.mjs — grading/exam/minutes executors persist ns-gated
 * records via the files store (P8·7 BE executor ticket).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-recexec-"));
process.env.SHINRAI_DB_PATH = join(dir, "rec.db");

const { getDb } = await import("../src/db/shinraiDb.ts");
const {
    executeGradingCommit,
    executeExamPublish,
    executeMeetingMinutesWriteback,
    executeTaskCreate,
    executeTaskUpdate,
    executeVaultPut,
} = await import("../src/lib/recordExecutors.ts");

let failures = 0;
function check(name, fn) {
    try {
        fn();
        console.log(`  ✓ ${name}`);
    } catch (err) {
        failures++;
        console.error(`  ✗ ${name}:`, err.message);
    }
}

const payload = (product, body) => ({
    tenant_id: "tenant-rec",
    product,
    body: JSON.stringify(body),
});

check("grading_commit persists a grade record in the edu ns", () => {
    executeGradingCommit(
        payload("education", {
            submission_id: "sub-1",
            score: "8",
            grades_json: "{\"q1\":8}",
            per_question_json: JSON.stringify([{ question_id: "q1", awarded: 8, max: 10, evidence_quote: "ok" }]),
            feedback_md: "good",
        }),
    );
    const h = getDb().open("tenant-rec", "education");
    const rows = h.listFiles().filter((f) => f.kind === "grade");
    assert.equal(rows.length, 1);
    assert.equal(rows[0].name, "grade:sub-1");
    assert.ok(rows[0].meta.includes("q1"));
    // E3 dual-write: real table, student unbound
    const grades = h.listGrades();
    assert.equal(grades.length, 1);
    assert.equal(grades[0].submission_id, "sub-1");
    assert.equal(grades[0].student_id, "");
    assert.equal(grades[0].file_record_id, rows[0].file_id);
    assert.equal(h.listGradeItems(grades[0].grade_id).length, 1);
    // separation: invisible from corporate
    const corp = getDb().open("tenant-rec", "corporate");
    assert.equal(corp.listFiles().filter((f) => f.kind === "grade").length, 0);
    assert.equal(corp.listGrades().length, 0);
});

check("exam_publish persists an exam record", () => {
    executeExamPublish(
        payload("education", {
            exam_id: "ex-1",
            title: "Privacy Basics",
            questions_json: JSON.stringify([{ stem: "What is PII?", answer: "personal data", points: 5 }]),
        }),
    );
    const h = getDb().open("tenant-rec", "education");
    const rows = h.listFiles().filter((f) => f.kind === "exam");
    assert.equal(rows.length, 1);
    assert.equal(rows[0].name, "Privacy Basics");
    const exams = h.listExams();
    assert.equal(exams.length, 1);
    assert.equal(exams[0].exam_id, "ex-1");
    assert.equal(exams[0].file_record_id, rows[0].file_id);
    assert.ok(h.listExamQuestions("ex-1").length >= 1);
    assert.equal(getDb().open("tenant-rec", "corporate").listExams().length, 0);
});

check("meeting_minutes_writeback persists minutes", () => {
    executeMeetingMinutesWriteback(payload("corporate", { meeting_id: "m-1", minutes_md: "# notes" }));
    const rows = getDb().open("tenant-rec", "corporate").listFiles().filter((f) => f.kind === "minutes");
    assert.equal(rows.length, 1);
    assert.ok(rows[0].meta.includes("notes"));
    const meta = JSON.parse(rows[0].meta);
    assert.ok(typeof meta.committed_at === "string" && meta.committed_at.length > 10);
});

check("task_create persists a task record", () => {
    executeTaskCreate(payload("corporate", { title: "Send Q3 report", due_at: "2026-07-01" }));
    const rows = getDb().open("tenant-rec", "corporate").listFiles().filter((f) => f.kind === "task");
    assert.equal(rows.length, 1);
    assert.equal(rows[0].name, "Send Q3 report");
});

check("task_update persists a task-update record", () => {
    executeTaskUpdate(payload("corporate", { task_id: "t-1", notes: "moved deadline" }));
    const rows = getDb().open("tenant-rec", "corporate").listFiles().filter((f) => f.kind === "task");
    assert.equal(rows.length, 2);
    assert.ok(rows.some((r) => r.name === "task-update:t-1"));
});

check("vault_put persists a vault record", () => {
    executeVaultPut(payload("corporate", { path: "/notes/q3.md", content_md: "# Q3", reason: "summary" }));
    const rows = getDb().open("tenant-rec", "corporate").listFiles().filter((f) => f.kind === "vault");
    assert.equal(rows.length, 1);
    assert.equal(rows[0].name, "/notes/q3.md");
    assert.ok(rows[0].meta.includes("Q3"));
});

check("missing required id fails closed", () => {
    assert.throws(() => executeGradingCommit(payload("education", { feedback_md: "x" })));
    assert.throws(() => executeTaskCreate(payload("corporate", { notes: "no title" })));
    assert.throws(() => executeVaultPut(payload("corporate", { path: "/x" })));
});

// Completeness: with Google OAuth configured, every frozen-union kind must
// have an executor (registration checks env presence only, not validity).
process.env.GOOGLE_OAUTH_CLIENT_ID = "smoke-client-id";
process.env.GOOGLE_OAUTH_CLIENT_SECRET = "smoke-client-secret";
process.env.GOOGLE_OAUTH_REDIRECT_URI = "https://smoke.invalid/callback";
const { wireRecordExecutors } = await import("../src/lib/wireRecordExecutors.ts");
const { wireGoogleExecutors } = await import("../src/lib/wireGoogleExecutors.ts");
const { registeredActionKinds } = await import("../src/lib/actionExecutors.ts");
const { APPROVAL_ACTION_KINDS } = await import("../src/lib/moat.ts");

check("every frozen-union kind has an executor after full wiring (10/10)", () => {
    wireRecordExecutors();
    wireGoogleExecutors();
    const registered = registeredActionKinds();
    const missing = APPROVAL_ACTION_KINDS.filter((k) => !registered.includes(k));
    assert.deepEqual(missing, [], `kinds without executors: ${missing.join(", ")}`);
});

// Close the singleton before removing its directory. POSIX unlinks an open file happily,
// so this was invisible on Linux; Windows refuses with EBUSY and the smoke died on teardown
// after every assertion had already passed.
getDb().close();
rmSync(dir, { recursive: true, force: true });
if (failures > 0) {
    console.error(`\nrecord-executors.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\nrecord-executors.smoke: ALL GREEN");
