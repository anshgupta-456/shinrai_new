/**
 * educationDomain.test.mts — E3.1 ns wall for Education tables.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * A grade in the education ns must be invisible from corporate, and a
 * corporate insert must not appear in education. Vacuous empty-on-both-sides
 * is not a pass: each side first proves it can read its OWN row.
 */
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { openDbAt } from "../../src/db/shinraiDb.ts";

function tmpDb() {
    const dir = mkdtempSync(join(tmpdir(), "shinrai-edu-dom-"));
    return openDbAt(join(dir, "edu.db"));
}

test("edu_students: own ns reads the row; foreign ns does not", () => {
    const db = tmpDb();
    const edu = db.open("tenant-a", "education");
    const corp = db.open("tenant-a", "corporate");
    const row = edu.insertStudent({ roster_name: "山田太郎", class_name: "3-A" });
    assert.ok(row.student_id);
    assert.equal(edu.listStudents().length, 1);
    assert.equal(edu.getStudent(row.student_id)?.roster_name, "山田太郎");
    assert.equal(corp.listStudents().length, 0);
    assert.equal(corp.getStudent(row.student_id), null);
    db.close();
});

test("edu_grades + items: Edu⟂Corp both directions", () => {
    const db = tmpDb();
    const edu = db.open("t1", "education");
    const corp = db.open("t1", "corporate");
    const g = edu.insertGrade({
        submission_id: "file_sub1",
        score: "12/20",
        items: [{ question_id: "q1", awarded: "4", max: "5", evidence_quote: "光合成" }],
    });
    assert.equal(edu.listGrades().length, 1);
    assert.equal(edu.listGradeItems(g.grade_id).length, 1);
    assert.equal(corp.listGrades().length, 0);
    assert.equal(corp.listGradeItems(g.grade_id).length, 0);
    db.close();
});

test("edu_exams + questions: foreign tenant cannot see the paper", () => {
    const db = tmpDb();
    const a = db.open("school-a", "education");
    const b = db.open("school-b", "education");
    a.insertExam({
        exam_id: "ex-1",
        title: "中間",
        questions: [{ question_id: "q1", prompt: "光合成とは何か。", answer_key: "二酸化炭素" }],
    });
    assert.equal(a.listExams().length, 1);
    assert.equal(a.listExamQuestions("ex-1").length, 1);
    assert.equal(b.listExams().length, 0);
    assert.equal(b.getExam("ex-1"), null);
    db.close();
});

test("a student is never auto-bound to a grade", () => {
    const db = tmpDb();
    const edu = db.open("t1", "education");
    const student = edu.insertStudent({ roster_name: "佐藤" });
    const g = edu.insertGrade({ submission_id: "file_x", score: "1/1", items: [] });
    assert.equal(g.student_id, "");
    const bound = edu.bindGradeStudent(g.grade_id, student.student_id);
    assert.equal(bound?.student_id, student.student_id);
    db.close();
});

test("JA 名簿 CSV imports; duplicate names skip; propose never binds", () => {
    const db = tmpDb();
    const edu = db.open("t1", "education");
    const csv = "\uFEFF氏名,出席番号,クラス,ふりがな\n山田太郎,1,3-A,やまだたろう\n佐藤花子,2,3-A,さとうはなこ\n";
    const result = edu.importRosterCsv(csv);
    assert.equal(result.inserted.length, 2);
    assert.equal(edu.listStudents().length, 2);
    const again = edu.importRosterCsv(csv);
    assert.equal(again.inserted.length, 0);
    assert.equal(again.skipped_duplicates, 2);
    const g = edu.insertGrade({ submission_id: "file_y", score: "0", items: [] });
    const proposed = edu.proposeStudentsForName("山田");
    assert.equal(proposed[0]?.roster_name, "山田太郎");
    assert.equal(edu.getGrade(g.grade_id)?.student_id, "");
    db.close();
});

test("edu_rubrics stay inside the education ns", () => {
    const db = tmpDb();
    const edu = db.open("t1", "education");
    const corp = db.open("t1", "corporate");
    const rub = edu.upsertRubric({
        title: "光合成ルーブリック",
        criteria: [{ label: "定義", max_points: "5", description: "二酸化炭素に言及" }],
    });
    assert.equal(edu.listRubrics().length, 1);
    assert.equal(edu.listRubricCriteria(rub.rubric_id).length, 1);
    assert.equal(corp.listRubrics().length, 0);
    assert.equal(corp.listRubricCriteria(rub.rubric_id).length, 0);
    db.close();
});

test("promote a file to a rubric is idempotent and ns-gated", () => {
    const db = tmpDb();
    const edu = db.open("t1", "education");
    const corp = db.open("t1", "corporate");
    const file = edu.insertFile({
        file_id: "file_rubric1",
        name: "中間ルーブリック.pdf",
        kind: "doc",
        size_bytes: 12,
    });
    const a = edu.promoteRubricFromFile(file.file_id);
    const b = edu.promoteRubricFromFile(file.file_id);
    // Both promotions must have produced a rubric; asserting it is the precondition
    // the idempotency check below rests on, and `null` here is a distinct failure.
    assert.ok(a);
    assert.ok(b);
    assert.equal(a.rubric_id, b.rubric_id);
    assert.equal(a.source_file_id, file.file_id);
    assert.equal(corp.promoteRubricFromFile(file.file_id), null);
    db.close();
});

test("a grade is not auto-bound to a rubric; teacher bind is ns-local", () => {
    const db = tmpDb();
    const edu = db.open("t1", "education");
    const corp = db.open("t1", "corporate");
    const rub = edu.upsertRubric({ title: "R", criteria: [{ label: "A", max_points: "1" }] });
    const g = edu.insertGrade({ submission_id: "s1", score: "1", items: [] });
    assert.equal(g.rubric_id, "");
    assert.equal(edu.bindGradeRubric(g.grade_id, rub.rubric_id)?.rubric_id, rub.rubric_id);
    assert.equal(corp.bindGradeRubric(g.grade_id, rub.rubric_id), null);
    db.close();
});

test("backfill copies file-row grades once and never auto-binds a student", () => {
    const db = tmpDb();
    const edu = db.open("t1", "education");
    edu.insertStudent({ roster_name: "山田" });
    edu.insertFile({
        file_id: "grade_legacy1",
        name: "grade:sub-old",
        kind: "grade",
        folder: "/grades",
        size_bytes: 0,
        meta: JSON.stringify({
            submission_id: "sub-old",
            score: "9",
            student_id: "should-be-ignored",
            per_question_json: JSON.stringify([{ question_id: "q1", awarded: 9, max: 10 }]),
        }),
    });
    const first = edu.backfillEducationRecords();
    assert.equal(first.grades, 1);
    assert.equal(edu.backfillEducationRecords().grades, 0);
    const [g] = edu.listGrades();
    assert.equal(g.submission_id, "sub-old");
    assert.equal(g.student_id, "");
    assert.equal(g.file_record_id, "grade_legacy1");
    assert.equal(edu.listGradeItems(g.grade_id).length, 1);
    db.close();
});

test("insertGrade lands duplicate question_ids instead of throwing UNIQUE", () => {
    const db = tmpDb();
    const edu = db.open("t1", "education");
    const g = edu.insertGrade({
        submission_id: "file_dup",
        score: "2/2",
        items: [
            { question_id: "q1", awarded: "1", max: "1", evidence_quote: "first" },
            { question_id: "q1", awarded: "1", max: "1", evidence_quote: "second" },
        ],
    });
    const items = edu.listGradeItems(g.grade_id);
    assert.equal(items.length, 2);
    assert.equal(items[0]?.question_id, "q1");
    assert.equal(items[1]?.question_id, "q1#2");
    assert.equal(items[1]?.evidence_quote, "second");
    db.close();
});
