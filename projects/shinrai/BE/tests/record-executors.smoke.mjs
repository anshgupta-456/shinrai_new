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
const { executeGradingCommit, executeExamPublish, executeMeetingMinutesWriteback } = await import(
    "../src/lib/recordExecutors.ts"
);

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
    executeGradingCommit(payload("education", { submission_id: "sub-1", grades_json: "{\"q1\":8}", feedback_md: "good" }));
    const rows = getDb().open("tenant-rec", "education").listFiles().filter((f) => f.kind === "grade");
    assert.equal(rows.length, 1);
    assert.equal(rows[0].name, "grade:sub-1");
    assert.ok(rows[0].meta.includes("q1"));
    // separation: invisible from corporate
    assert.equal(getDb().open("tenant-rec", "corporate").listFiles().filter((f) => f.kind === "grade").length, 0);
});

check("exam_publish persists an exam record", () => {
    executeExamPublish(payload("education", { exam_id: "ex-1", title: "Privacy Basics", questions_json: "[]" }));
    const rows = getDb().open("tenant-rec", "education").listFiles().filter((f) => f.kind === "exam");
    assert.equal(rows.length, 1);
    assert.equal(rows[0].name, "Privacy Basics");
});

check("meeting_minutes_writeback persists minutes", () => {
    executeMeetingMinutesWriteback(payload("corporate", { meeting_id: "m-1", minutes_md: "# notes" }));
    const rows = getDb().open("tenant-rec", "corporate").listFiles().filter((f) => f.kind === "minutes");
    assert.equal(rows.length, 1);
    assert.ok(rows[0].meta.includes("notes"));
});

check("missing required id fails closed", () => {
    assert.throws(() => executeGradingCommit(payload("education", { feedback_md: "x" })));
});

rmSync(dir, { recursive: true, force: true });
if (failures > 0) {
    console.error(`\nrecord-executors.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\nrecord-executors.smoke: ALL GREEN");
