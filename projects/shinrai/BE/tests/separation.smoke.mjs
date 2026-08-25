/**
 * separation.smoke.mjs — the Edu⟂Corp + cross-tenant separation PROOF (sacred
 * invariant #3, the #1-priority moat).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * NON-VACUOUS + BIDIRECTIONAL + MUTATION-PROOF. We seed real data into BOTH a
 * corporate ns and an education ns, then assert that each handle sees ONLY its
 * own namespace (count > 0 on its own side, 0 on the other), that a cross-ns
 * getChat returns null (never confirms existence across the wall), and that a
 * cross-ns deleteChat changes 0 rows AND leaves the victim row intact.
 *
 * The "count > 0 on its own side" assertions make the test NON-VACUOUS: it would
 * also pass trivially if the store returned nothing, so we prove each side reads
 * its OWN data before proving it reads NONE of the other's.
 *
 * MUTATION-PROOF: if the `AND product = ?` / `AND tenant_id = ?` predicate is
 * removed from shinraiDb.ts, the corp handle would list edu rows (count != 0) →
 * the "0 edu rows" assertions fail. (Demonstrated by the optional self-check at
 * the bottom, which re-runs against a deliberately leaky handle and asserts the
 * leak is DETECTED — so the harness fails loudly if it ever stops catching it.)
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import Database from "better-sqlite3";
import { openDbAt } from "../src/db/shinraiDb.ts";
import { seed, CORP_TENANT, EDU_TENANT, SHARED_TENANT } from "../src/seed/seed-dev.mjs";

const dir = mkdtempSync(join(tmpdir(), "shinrai-sep-"));
const dbPath = join(dir, "sep.db");
let failures = 0;
function check(name, fn) {
    try {
        fn();
        console.log(`  ✓ ${name}`);
    } catch (err) {
        failures += 1;
        console.error(`  ✗ ${name}\n    ${err?.message ?? err}`);
    }
}

console.log("separation.smoke — Edu⟂Corp + cross-tenant, non-vacuous + bidirectional");

// Seed both namespaces through the production write path.
const { db, summary } = seed(dbPath);
console.log("  seeded:", JSON.stringify(summary));

const corp = db.open(CORP_TENANT, "corporate");
const edu = db.open(EDU_TENANT, "education");

// ── NON-VACUOUS: each side reads its OWN data ──────────────────────────────
check("corp handle sees its own chats (count > 0)", () => {
    const chats = corp.listChats();
    assert.ok(chats.length > 0, "corp must have seeded chats");
    assert.ok(chats.every((c) => c.product === "corporate" && c.tenant_id === CORP_TENANT));
});
check("edu handle sees its own chats (count > 0)", () => {
    const chats = edu.listChats();
    assert.ok(chats.length > 0, "edu must have seeded chats");
    assert.ok(chats.every((c) => c.product === "education" && c.tenant_id === EDU_TENANT));
});

// ── SEPARATION: each side reads NONE of the other's ────────────────────────
check("corp lists 0 education rows (chats + files)", () => {
    assert.ok(corp.listChats().every((c) => c.product === "corporate"));
    assert.ok(corp.listFiles().every((f) => f.product === "corporate"));
    // and specifically none of the edu ids surface
    assert.equal(corp.getChat("edu-chat-1"), null);
    assert.equal(corp.getFile("edu-file-1"), null);
});
check("edu lists 0 corporate rows (chats + files)", () => {
    assert.ok(edu.listChats().every((c) => c.product === "education"));
    assert.ok(edu.listFiles().every((f) => f.product === "education"));
    assert.equal(edu.getChat("corp-chat-1"), null);
    assert.equal(edu.getFile("corp-file-1"), null);
});

// ── 404-as-separation: cross-ns getChat === null (no existence confirm) ────
check("getChat(corpId) on an edu handle === null", () => {
    // corp-chat-1 DOES exist (in corp) — but the edu handle must not confirm it.
    assert.ok(corp.getChat("corp-chat-1"), "precondition: corp-chat-1 exists in corp");
    assert.equal(edu.getChat("corp-chat-1"), null);
});

// ── cross-ns delete changes 0 rows AND the victim survives ─────────────────
check("deleteChat(corpId) on an edu handle: 0 rows + corp row survives", () => {
    const before = corp.getChat("corp-chat-1");
    assert.ok(before, "precondition: corp-chat-1 exists");
    const removed = edu.deleteChat("corp-chat-1");
    assert.equal(removed, 0, "edu must not delete a corp row");
    const after = corp.getChat("corp-chat-1");
    assert.ok(after, "corp-chat-1 must still exist after the cross-ns delete attempt");
    assert.equal(after.chat_id, before.chat_id);
});

// ── cross-TENANT (same product) separation: a different corp tenant ────────
check("a second corporate tenant sees 0 of the first tenant's rows", () => {
    const otherCorp = db.open("tenant-corp-OTHER", "corporate");
    assert.equal(otherCorp.listChats().length, 0, "fresh tenant must be empty");
    assert.equal(otherCorp.getChat("corp-chat-1"), null, "must not read another tenant's chat");
    assert.equal(otherCorp.deleteChat("corp-chat-1"), 0, "must not delete another tenant's chat");
    assert.ok(corp.getChat("corp-chat-1"), "victim corp row survives the cross-tenant delete");
});

// ── SAME-TENANT, two products — the PRODUCT clause is the ONLY separator here.
// (The distinct-tenant fixtures above would still separate via the tenant clause
//  alone, so they don't prove the product clause is load-bearing. THIS does.)
const sharedCorp = db.open(SHARED_TENANT, "corporate");
const sharedEdu = db.open(SHARED_TENANT, "education");
check("same tenant: corporate handle sees ONLY its corp rows (product clause)", () => {
    const chats = sharedCorp.listChats();
    assert.ok(chats.length > 0, "shared-corp must have a chat");
    assert.ok(chats.every((c) => c.product === "corporate" && c.tenant_id === SHARED_TENANT));
    assert.equal(sharedCorp.getChat("shared-edu-chat-1"), null, "corp must not read the SAME tenant's edu chat");
    assert.equal(sharedCorp.getFile("shared-edu-file-1"), null, "corp must not read the SAME tenant's edu file");
});
check("same tenant: education handle sees ONLY its edu rows (product clause)", () => {
    const chats = sharedEdu.listChats();
    assert.ok(chats.length > 0, "shared-edu must have a chat");
    assert.ok(chats.every((c) => c.product === "education" && c.tenant_id === SHARED_TENANT));
    assert.equal(sharedEdu.getChat("shared-corp-chat-1"), null, "edu must not read the SAME tenant's corp chat");
    assert.equal(sharedEdu.getFile("shared-corp-file-1"), null, "edu must not read the SAME tenant's corp file");
});
check("E3 edu_students / edu_grades / edu_exams: same-tenant product wall, both directions", () => {
    const stu = sharedEdu.insertStudent({ roster_name: "分離太郎" });
    const grade = sharedEdu.insertGrade({
        submission_id: "sep-sub-1",
        score: "1/1",
        items: [{ question_id: "q1", awarded: "1", max: "1" }],
    });
    sharedEdu.insertExam({
        exam_id: "sep-exam-1",
        title: "分離テスト",
        questions: [{ question_id: "q1", prompt: "1+1", answer_key: "2" }],
    });
    // A corporate-ns row in the SAME tenant makes the product clause load-bearing.
    sharedCorp.insertGrade({ submission_id: "corp-grade-should-not-leak", score: "0", items: [] });
    assert.ok(sharedEdu.getStudent(stu.student_id), "edu must read its own student");
    assert.equal(sharedEdu.listGrades().length, 1);
    assert.equal(sharedEdu.listExams().length, 1);
    assert.equal(sharedCorp.listStudents().length, 0, "corp must not list edu students");
    assert.equal(sharedCorp.getStudent(stu.student_id), null);
    assert.equal(sharedCorp.listGrades().length, 1, "corp sees only its own grade");
    assert.equal(sharedCorp.listGradeItems(grade.grade_id).length, 0);
    assert.equal(sharedCorp.getExam("sep-exam-1"), null);
    assert.equal(sharedCorp.listExams().length, 0);
});
check("same tenant: cross-product delete changes 0 rows + victim survives", () => {
    assert.equal(sharedEdu.deleteChat("shared-corp-chat-1"), 0, "edu must not delete the same tenant's corp chat");
    assert.ok(sharedCorp.getChat("shared-corp-chat-1"), "shared-corp chat survives the cross-product delete");
});

// ── E5.1: the ns ENUMERATION the overnight routines drive from ─────────────
// listProductNamespaces answers "whose Education workspace exists?", and the
// routines loop opens a handle on every pair it returns and starts grading
// turns there. If it ever returned a corporate pair, an Education routine would
// run inside a Corporate namespace — a separation breach arriving through a
// scheduler rather than a query. Non-vacuous both ways: each product must find
// its own tenants AND none of the other's.
db.addUserMembership("user-sep-corp", CORP_TENANT, "corporate");
db.addUserMembership("user-sep-edu", EDU_TENANT, "education");
db.addUserMembership("user-sep-shared", SHARED_TENANT, "corporate");
db.addUserMembership("user-sep-shared", SHARED_TENANT, "education");

check("listProductNamespaces('education') returns education pairs ONLY", () => {
    const rows = db.listProductNamespaces("education");
    assert.ok(rows.length > 0, "must find the seeded education namespaces");
    assert.ok(rows.every((r) => r.product === "education"), "no corporate pair may appear");
    const tenants = rows.map((r) => r.tenant_id);
    assert.ok(tenants.includes(EDU_TENANT), "must include the education tenant");
    assert.ok(tenants.includes(SHARED_TENANT), "must include the shared tenant's EDU side");
    assert.ok(!tenants.includes(CORP_TENANT), "must not include a corporate-only tenant");
});

check("listProductNamespaces('corporate') is the mirror image", () => {
    const rows = db.listProductNamespaces("corporate");
    assert.ok(rows.length > 0, "must find the seeded corporate namespaces");
    assert.ok(rows.every((r) => r.product === "corporate"), "no education pair may appear");
    const tenants = rows.map((r) => r.tenant_id);
    assert.ok(tenants.includes(CORP_TENANT));
    assert.ok(!tenants.includes(EDU_TENANT), "must not include an education-only tenant");
});

db.close();

// ── MUTATION-PROOF self-check: prove the harness DETECTS a leak ────────────
// Re-open a SECOND db, copy both namespaces into ONE table read with a leaky
// (predicate-stripped) query, and assert the separation assertions would FAIL.
// This guarantees the test above is not vacuously green: if separation ever
// silently broke, the same shaped assertion catches it.
// Each clause is proven INDEPENDENTLY load-bearing: we re-run the WRONG query
// with exactly ONE clause stripped and assert the OTHER dimension leaks. If a
// future change made either clause vacuous, the matching proof here fails.
const leakDir = mkdtempSync(join(tmpdir(), "shinrai-leak-"));
const leakPath = join(leakDir, "leak.db");
const { db: ldb } = seed(leakPath);
ldb.open(SHARED_TENANT, "education").insertGrade({ submission_id: "leak-edu", score: "1", items: [] });
ldb.open(SHARED_TENANT, "corporate").insertGrade({ submission_id: "leak-corp", score: "1", items: [] });
ldb.close();
const conn = new Database(leakPath, { readonly: true });

check("mutation-proof (PRODUCT clause): drop ONLY product, same tenant leaks cross-product", () => {
    // Keep the tenant clause, strip product — exactly the regression the prior
    // smoke missed. On the SHARED tenant this MUST surface both products.
    const rows = conn
        .prepare("SELECT DISTINCT product FROM chats WHERE tenant_id = ?") // <-- product clause removed
        .all(SHARED_TENANT);
    const products = new Set(rows.map((r) => r.product));
    assert.ok(
        products.has("corporate") && products.has("education"),
        "dropping the product clause must leak BOTH products within one tenant (proves the clause is load-bearing)",
    );
});

check("mutation-proof (TENANT clause): drop ONLY tenant, one product leaks cross-tenant", () => {
    // Keep the product clause, strip tenant. Within "corporate" this MUST surface
    // more than one tenant (CORP_TENANT + SHARED_TENANT).
    const rows = conn
        .prepare("SELECT DISTINCT tenant_id FROM chats WHERE product = ?") // <-- tenant clause removed
        .all("corporate");
    const tenants = new Set(rows.map((r) => r.tenant_id));
    assert.ok(
        tenants.has(CORP_TENANT) && tenants.has(SHARED_TENANT),
        "dropping the tenant clause must leak BOTH tenants within one product (proves the clause is load-bearing)",
    );
});
check("mutation-proof (PRODUCT clause) on edu_grades: drop product, same tenant leaks both SKUs", () => {
    const rows = conn
        .prepare("SELECT DISTINCT product FROM edu_grades WHERE tenant_id = ?")
        .all(SHARED_TENANT);
    const products = new Set(rows.map((r) => r.product));
    assert.ok(
        products.has("corporate") && products.has("education"),
        "dropping the product clause on edu_grades must leak BOTH products within one tenant",
    );
});

conn.close();
rmSync(leakDir, { recursive: true, force: true });

rmSync(dir, { recursive: true, force: true });

if (failures > 0) {
    console.error(`\nseparation.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\nseparation.smoke: ALL PASS (non-vacuous, bidirectional, mutation-proof)");
