/**
 * educationDomain.ts — store ops + roster CSV for the Education tables (E3).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Every statement binds (tenant_id, product) from the handle. A student is
 * NEVER written onto a grade at insert time — bindGradeStudent is the only
 * path, and it is a teacher confirmation (E3.2).
 */
import { randomUUID } from "node:crypto";
import type Database from "better-sqlite3";
import type { Product } from "./product.ts";
import { answerOf, choicesOf, parseExamQuestions, parseGradesheet, stemOf } from "../../../shared/educationContract.ts";

export interface EduNs {
    db: Database.Database;
    tenantId: string;
    product: Product;
}

export interface EduStudentRow {
    student_id: string;
    tenant_id: string;
    product: Product;
    roster_name: string;
    student_number: string;
    class_name: string;
    kana: string;
    created_at: string;
}

export interface EduStudentInsert {
    student_id?: string;
    roster_name: string;
    student_number?: string;
    class_name?: string;
    kana?: string;
}

export interface EduGradeItemInput {
    question_id: string;
    prompt?: string;
    awarded: string | number;
    max: string | number;
    evidence_quote?: string;
    rubric_criterion?: string;
    confidence?: string | number;
    clarify_code?: string;
}

export interface EduGradeRow {
    grade_id: string;
    tenant_id: string;
    product: Product;
    submission_id: string;
    student_id: string;
    score: string;
    rubric_file_id: string;
    rubric_id: string;
    feedback_md: string;
    rubric_notes: string;
    file_record_id: string;
    created_at: string;
}

export interface EduGradeInsert {
    grade_id?: string;
    submission_id: string;
    score?: string;
    rubric_file_id?: string;
    rubric_id?: string;
    feedback_md?: string;
    rubric_notes?: string;
    file_record_id?: string;
    created_at?: string;
    items?: EduGradeItemInput[];
}

export interface EduGradeItemRow {
    tenant_id: string;
    product: Product;
    grade_id: string;
    question_id: string;
    prompt: string;
    awarded: string;
    max: string;
    evidence_quote: string;
    rubric_criterion: string;
    confidence: string;
    clarify_code: string;
    seq: number;
}

export interface EduExamQuestionInput {
    question_id?: string;
    prompt?: string;
    answer_key?: string;
    choices_json?: string;
    points?: string | number;
}

export interface EduExamRow {
    exam_id: string;
    tenant_id: string;
    product: Product;
    title: string;
    audience: string;
    source_file_ids: string;
    questions_json: string;
    file_record_id: string;
    created_at: string;
}

export interface EduExamInsert {
    exam_id: string;
    title?: string;
    audience?: string;
    source_file_ids?: string;
    questions_json?: string;
    file_record_id?: string;
    created_at?: string;
    questions?: EduExamQuestionInput[];
}

export interface EduExamQuestionRow {
    question_id: string;
    tenant_id: string;
    product: Product;
    exam_id: string;
    prompt: string;
    answer_key: string;
    choices_json: string;
    points: string;
    seq: number;
}

export interface EduRubricRow {
    rubric_id: string;
    tenant_id: string;
    product: Product;
    title: string;
    source_file_id: string;
    created_at: string;
}

export interface RosterImportResult {
    inserted: EduStudentRow[];
    skipped_duplicates: number;
    skipped_empty: number;
}

function ns(h: EduNs): [string, Product] {
    return [h.tenantId, h.product];
}

function newId(prefix: string): string {
    return `${prefix}_${randomUUID().replace(/-/g, "").slice(0, 20)}`;
}

function txt(v: unknown): string {
    return v === undefined || v === null ? "" : String(v);
}

/** PK is (ns, grade_id, question_id). A model gradesheet often repeats "q1".
 *  Landing must not UNIQUE-crash after the teacher already reviewed the card. */
function uniquifyGradeItemIds(items: readonly EduGradeItemInput[]): EduGradeItemInput[] {
    const seen = new Map<string, number>();
    return items.map((item) => {
        const base = txt(item.question_id).trim() || "q";
        const n = (seen.get(base) ?? 0) + 1;
        seen.set(base, n);
        return n === 1 ? { ...item, question_id: base } : { ...item, question_id: `${base}#${n}` };
    });
}

export function insertStudent(h: EduNs, input: EduStudentInsert): EduStudentRow {
    const name = input.roster_name.trim();
    if (!name) throw new Error("insertStudent requires roster_name");
    const student_id = input.student_id?.trim() || newId("stu");
    const created_at = new Date().toISOString();
    h.db
        .prepare(
            `INSERT INTO edu_students
             (student_id, tenant_id, product, roster_name, student_number, class_name, kana, created_at)
             VALUES (@student_id, @tenant_id, @product, @roster_name, @student_number, @class_name, @kana, @created_at)`,
        )
        .run({
            student_id,
            tenant_id: h.tenantId,
            product: h.product,
            roster_name: name,
            student_number: txt(input.student_number).trim(),
            class_name: txt(input.class_name).trim(),
            kana: txt(input.kana).trim(),
            created_at,
        });
    const row = getStudent(h, student_id);
    if (!row) throw new Error("insertStudent: row vanished after write");
    return row;
}

export function getStudent(h: EduNs, studentId: string): EduStudentRow | null {
    return (
        (h.db
            .prepare(
                `SELECT student_id, tenant_id, product, roster_name, student_number, class_name, kana, created_at
                 FROM edu_students WHERE tenant_id = ? AND product = ? AND student_id = ?`,
            )
            .get(...ns(h), studentId) as EduStudentRow | undefined) ?? null
    );
}

export function listStudents(h: EduNs): EduStudentRow[] {
    return h.db
        .prepare(
            `SELECT student_id, tenant_id, product, roster_name, student_number, class_name, kana, created_at
             FROM edu_students WHERE tenant_id = ? AND product = ?
             ORDER BY class_name ASC, roster_name ASC`,
        )
        .all(...ns(h)) as EduStudentRow[];
}

export function insertGrade(h: EduNs, input: EduGradeInsert): EduGradeRow {
    const submission_id = txt(input.submission_id);
    if (!submission_id) throw new Error("insertGrade requires submission_id");
    const grade_id = input.grade_id?.trim() || newId("grd");
    const created_at = input.created_at?.trim() || new Date().toISOString();
    h.db
        .prepare(
            `INSERT INTO edu_grades
             (grade_id, tenant_id, product, submission_id, student_id, score, rubric_file_id, rubric_id,
              feedback_md, rubric_notes, file_record_id, created_at)
             VALUES (@grade_id, @tenant_id, @product, @submission_id, '', @score, @rubric_file_id, @rubric_id,
                     @feedback_md, @rubric_notes, @file_record_id, @created_at)`,
        )
        .run({
            grade_id,
            tenant_id: h.tenantId,
            product: h.product,
            submission_id,
            score: txt(input.score),
            rubric_file_id: txt(input.rubric_file_id),
            rubric_id: txt(input.rubric_id),
            feedback_md: txt(input.feedback_md),
            rubric_notes: txt(input.rubric_notes),
            file_record_id: txt(input.file_record_id),
            created_at,
        });
    const items = uniquifyGradeItemIds(input.items ?? []);
    const insItem = h.db.prepare(
        `INSERT INTO edu_grade_items
         (tenant_id, product, grade_id, question_id, prompt, awarded, max, evidence_quote,
          rubric_criterion, confidence, clarify_code, seq)
         VALUES (@tenant_id, @product, @grade_id, @question_id, @prompt, @awarded, @max, @evidence_quote,
                 @rubric_criterion, @confidence, @clarify_code, @seq)`,
    );
    items.forEach((item, seq) => {
        insItem.run({
            tenant_id: h.tenantId,
            product: h.product,
            grade_id,
            question_id: item.question_id,
            prompt: txt(item.prompt),
            awarded: txt(item.awarded),
            max: txt(item.max),
            evidence_quote: txt(item.evidence_quote),
            rubric_criterion: txt(item.rubric_criterion),
            confidence: txt(item.confidence),
            clarify_code: txt(item.clarify_code),
            seq,
        });
    });
    const row = getGrade(h, grade_id);
    if (!row) throw new Error("insertGrade: row vanished after write");
    return row;
}

export function getGrade(h: EduNs, gradeId: string): EduGradeRow | null {
    return (
        (h.db
            .prepare(
                `SELECT grade_id, tenant_id, product, submission_id, student_id, score, rubric_file_id, rubric_id,
                        feedback_md, rubric_notes, file_record_id, created_at
                 FROM edu_grades WHERE tenant_id = ? AND product = ? AND grade_id = ?`,
            )
            .get(...ns(h), gradeId) as EduGradeRow | undefined) ?? null
    );
}

export function listGrades(h: EduNs): EduGradeRow[] {
    return h.db
        .prepare(
            `SELECT grade_id, tenant_id, product, submission_id, student_id, score, rubric_file_id, rubric_id,
                    feedback_md, rubric_notes, file_record_id, created_at
             FROM edu_grades WHERE tenant_id = ? AND product = ?
             ORDER BY created_at DESC`,
        )
        .all(...ns(h)) as EduGradeRow[];
}

export function listGradeItems(h: EduNs, gradeId: string): EduGradeItemRow[] {
    return h.db
        .prepare(
            `SELECT tenant_id, product, grade_id, question_id, prompt, awarded, max, evidence_quote,
                    rubric_criterion, confidence, clarify_code, seq
             FROM edu_grade_items WHERE tenant_id = ? AND product = ? AND grade_id = ?
             ORDER BY seq ASC`,
        )
        .all(...ns(h), gradeId) as EduGradeItemRow[];
}

/**
 * Teacher confirmation only. The student must already exist in THIS ns.
 * An unknown or foreign-ns student_id is a no-op (404-as-separation).
 */
export function bindGradeStudent(h: EduNs, gradeId: string, studentId: string): EduGradeRow | null {
    const sid = studentId.trim();
    if (!sid) return getGrade(h, gradeId);
    if (!getStudent(h, sid)) return null;
    const n = h.db
        .prepare(
            `UPDATE edu_grades SET student_id = ?
             WHERE tenant_id = ? AND product = ? AND grade_id = ?`,
        )
        .run(sid, ...ns(h), gradeId).changes;
    if (n === 0) return null;
    return getGrade(h, gradeId);
}

export function insertExam(h: EduNs, input: EduExamInsert): EduExamRow {
    const exam_id = input.exam_id.trim();
    if (!exam_id) throw new Error("insertExam requires exam_id");
    const created_at = input.created_at?.trim() || new Date().toISOString();
    const questions =
        input.questions && input.questions.length > 0
            ? input.questions
            : questionsFromJson(input.questions_json);
    const questions_json = input.questions_json ?? JSON.stringify(questions);
    h.db
        .prepare(
            `INSERT INTO edu_exams
             (exam_id, tenant_id, product, title, audience, source_file_ids, questions_json, file_record_id, created_at)
             VALUES (@exam_id, @tenant_id, @product, @title, @audience, @source_file_ids, @questions_json, @file_record_id, @created_at)
             ON CONFLICT (tenant_id, product, exam_id) DO UPDATE SET
                 title = excluded.title,
                 audience = excluded.audience,
                 source_file_ids = excluded.source_file_ids,
                 questions_json = excluded.questions_json,
                 file_record_id = excluded.file_record_id`,
        )
        .run({
            exam_id,
            tenant_id: h.tenantId,
            product: h.product,
            title: txt(input.title) || `exam:${exam_id}`,
            audience: txt(input.audience),
            source_file_ids: txt(input.source_file_ids),
            questions_json,
            file_record_id: txt(input.file_record_id),
            created_at,
        });
    h.db
        .prepare(`DELETE FROM edu_exam_questions WHERE tenant_id = ? AND product = ? AND exam_id = ?`)
        .run(...ns(h), exam_id);
    const insQ = h.db.prepare(
        `INSERT INTO edu_exam_questions
         (question_id, tenant_id, product, exam_id, prompt, answer_key, choices_json, points, seq)
         VALUES (@question_id, @tenant_id, @product, @exam_id, @prompt, @answer_key, @choices_json, @points, @seq)`,
    );
    questions.forEach((q, seq) => {
        insQ.run({
            question_id: q.question_id?.trim() || `q${seq + 1}`,
            tenant_id: h.tenantId,
            product: h.product,
            exam_id,
            prompt: txt(q.prompt),
            answer_key: txt(q.answer_key),
            choices_json: txt(q.choices_json),
            points: txt(q.points),
            seq,
        });
    });
    const row = getExam(h, exam_id);
    if (!row) throw new Error("insertExam: row vanished after write");
    return row;
}

function questionsFromJson(raw: string | undefined): EduExamQuestionInput[] {
    return parseExamQuestions(raw).map((q, i) => ({
        question_id: `q${i + 1}`,
        prompt: stemOf(q),
        answer_key: answerOf(q) ?? "",
        choices_json: JSON.stringify(choicesOf(q)),
        points: q.points === undefined ? "" : String(q.points),
    }));
}

export function getExam(h: EduNs, examId: string): EduExamRow | null {
    return (
        (h.db
            .prepare(
                `SELECT exam_id, tenant_id, product, title, audience, source_file_ids, questions_json, file_record_id, created_at
                 FROM edu_exams WHERE tenant_id = ? AND product = ? AND exam_id = ?`,
            )
            .get(...ns(h), examId) as EduExamRow | undefined) ?? null
    );
}

export function listExams(h: EduNs): EduExamRow[] {
    return h.db
        .prepare(
            `SELECT exam_id, tenant_id, product, title, audience, source_file_ids, questions_json, file_record_id, created_at
             FROM edu_exams WHERE tenant_id = ? AND product = ?
             ORDER BY created_at DESC`,
        )
        .all(...ns(h)) as EduExamRow[];
}

export function listExamQuestions(h: EduNs, examId: string): EduExamQuestionRow[] {
    return h.db
        .prepare(
            `SELECT question_id, tenant_id, product, exam_id, prompt, answer_key, choices_json, points, seq
             FROM edu_exam_questions WHERE tenant_id = ? AND product = ? AND exam_id = ?
             ORDER BY seq ASC`,
        )
        .all(...ns(h), examId) as EduExamQuestionRow[];
}

export interface EduRubricCriterionRow {
    criterion_id: string;
    tenant_id: string;
    product: Product;
    rubric_id: string;
    label: string;
    max_points: string;
    description: string;
    seq: number;
}

export interface EduCriterionInput {
    label: string;
    max_points?: string | number;
    description?: string;
}

export function insertRubric(h: EduNs, input: { rubric_id?: string; title: string; source_file_id?: string }): EduRubricRow {
    const title = input.title.trim();
    if (!title) throw new Error("insertRubric requires title");
    const rubric_id = input.rubric_id?.trim() || newId("rub");
    const created_at = new Date().toISOString();
    h.db
        .prepare(
            `INSERT INTO edu_rubrics (rubric_id, tenant_id, product, title, source_file_id, created_at)
             VALUES (@rubric_id, @tenant_id, @product, @title, @source_file_id, @created_at)`,
        )
        .run({
            rubric_id,
            tenant_id: h.tenantId,
            product: h.product,
            title,
            source_file_id: txt(input.source_file_id),
            created_at,
        });
    const row = getRubric(h, rubric_id);
    if (!row) throw new Error("insertRubric: row vanished after write");
    return row;
}

export function getRubric(h: EduNs, rubricId: string): EduRubricRow | null {
    return (
        (h.db
            .prepare(
                `SELECT rubric_id, tenant_id, product, title, source_file_id, created_at
                 FROM edu_rubrics WHERE tenant_id = ? AND product = ? AND rubric_id = ?`,
            )
            .get(...ns(h), rubricId) as EduRubricRow | undefined) ?? null
    );
}

export function listRubrics(h: EduNs): EduRubricRow[] {
    return h.db
        .prepare(
            `SELECT rubric_id, tenant_id, product, title, source_file_id, created_at
             FROM edu_rubrics WHERE tenant_id = ? AND product = ?
             ORDER BY created_at DESC`,
        )
        .all(...ns(h)) as EduRubricRow[];
}

export function listRubricCriteria(h: EduNs, rubricId: string): EduRubricCriterionRow[] {
    return h.db
        .prepare(
            `SELECT criterion_id, tenant_id, product, rubric_id, label, max_points, description, seq
             FROM edu_rubric_criteria WHERE tenant_id = ? AND product = ? AND rubric_id = ?
             ORDER BY seq ASC`,
        )
        .all(...ns(h), rubricId) as EduRubricCriterionRow[];
}

export function replaceRubricCriteria(
    h: EduNs,
    rubricId: string,
    criteria: readonly EduCriterionInput[],
): EduRubricCriterionRow[] {
    if (!getRubric(h, rubricId)) return [];
    h.db
        .prepare(`DELETE FROM edu_rubric_criteria WHERE tenant_id = ? AND product = ? AND rubric_id = ?`)
        .run(...ns(h), rubricId);
    const ins = h.db.prepare(
        `INSERT INTO edu_rubric_criteria
         (criterion_id, tenant_id, product, rubric_id, label, max_points, description, seq)
         VALUES (@criterion_id, @tenant_id, @product, @rubric_id, @label, @max_points, @description, @seq)`,
    );
    criteria.forEach((c, seq) => {
        const label = txt(c.label).trim();
        if (!label) return;
        ins.run({
            criterion_id: newId("cri"),
            tenant_id: h.tenantId,
            product: h.product,
            rubric_id: rubricId,
            label,
            max_points: txt(c.max_points),
            description: txt(c.description),
            seq,
        });
    });
    return listRubricCriteria(h, rubricId);
}

export function upsertRubric(
    h: EduNs,
    input: { rubric_id?: string; title: string; source_file_id?: string; criteria?: readonly EduCriterionInput[] },
): EduRubricRow {
    const existing = input.rubric_id?.trim() ? getRubric(h, input.rubric_id.trim()) : null;
    const row = existing
        ? (() => {
              h.db
                  .prepare(
                      `UPDATE edu_rubrics SET title = ?, source_file_id = ?
                       WHERE tenant_id = ? AND product = ? AND rubric_id = ?`,
                  )
                  .run(
                      input.title.trim() || existing.title,
                      txt(input.source_file_id) || existing.source_file_id,
                      ...ns(h),
                      existing.rubric_id,
                  );
              return getRubric(h, existing.rubric_id) ?? existing;
          })()
        : insertRubric(h, input);
    if (input.criteria) replaceRubricCriteria(h, row.rubric_id, input.criteria);
    return row;
}

/** Promote an in-ns file to a rubric. Null when the file is not in this ns. */
export function promoteRubricFromFileRow(
    h: EduNs,
    file: { file_id: string; name: string } | null,
): EduRubricRow | null {
    if (!file?.file_id) return null;
    const already = listRubrics(h).find((r) => r.source_file_id === file.file_id);
    if (already) return already;
    return insertRubric(h, { title: file.name || file.file_id, source_file_id: file.file_id });
}

export function parseCriterionInputs(raw: unknown): EduCriterionInput[] {
    if (!Array.isArray(raw)) return [];
    const out: EduCriterionInput[] = [];
    for (const item of raw) {
        if (!item || typeof item !== "object" || Array.isArray(item)) continue;
        const rec = item as Record<string, unknown>;
        const label = txt(rec.label).trim();
        if (!label) continue;
        out.push({
            label,
            max_points: txt(rec.max_points),
            description: txt(rec.description),
        });
    }
    return out;
}

export function bindGradeRubric(h: EduNs, gradeId: string, rubricId: string): EduGradeRow | null {
    const rid = rubricId.trim();
    if (!rid) return getGrade(h, gradeId);
    if (!getRubric(h, rid)) return null;
    const n = h.db
        .prepare(
            `UPDATE edu_grades SET rubric_id = ?
             WHERE tenant_id = ? AND product = ? AND grade_id = ?`,
        )
        .run(rid, ...ns(h), gradeId).changes;
    if (n === 0) return null;
    return getGrade(h, gradeId);
}

/** Fold a landed grading_commit body into insertGrade items. */
export function gradeItemsFromMintBody(perQuestionJson: string | undefined): EduGradeItemInput[] {
    return parseGradesheet(perQuestionJson).map((item) => ({
        question_id: item.question_id,
        prompt: item.prompt,
        awarded: item.awarded,
        max: item.max,
        evidence_quote: item.evidence_quote,
        rubric_criterion: item.rubric_criterion,
        confidence: item.confidence,
        clarify_code: item.clarify_code,
    }));
}

export interface FileRowLike {
    file_id: string;
    kind: string;
    name: string;
    meta?: string;
    created_at?: string;
}

export interface EducationBackfillResult {
    grades: number;
    exams: number;
}

function metaRecord(raw: string | undefined): Record<string, string> {
    try {
        const p = JSON.parse(raw || "{}") as unknown;
        if (!p || typeof p !== "object" || Array.isArray(p)) return {};
        const out: Record<string, string> = {};
        for (const [k, v] of Object.entries(p as Record<string, unknown>)) {
            if (v !== undefined && v !== null) out[k] = String(v);
        }
        return out;
    } catch {
        return {};
    }
}

/**
 * Copy pre-table `files.kind=grade|exam` rows into edu_* tables. Idempotent:
 * a file_record_id / exam_id already present is skipped. Never copies
 * student_id from meta — bind stays a teacher confirmation.
 */
export function backfillEducationFromFileRows(h: EduNs, files: readonly FileRowLike[]): EducationBackfillResult {
    const knownGradeFiles = new Set(listGrades(h).map((g) => g.file_record_id).filter(Boolean));
    const knownExams = new Set(listExams(h).map((e) => e.exam_id));
    const knownExamFiles = new Set(listExams(h).map((e) => e.file_record_id).filter(Boolean));
    let grades = 0;
    let exams = 0;
    for (const file of files) {
        const meta = metaRecord(file.meta);
        if (file.kind === "grade") {
            if (knownGradeFiles.has(file.file_id)) continue;
            const submission_id = meta.submission_id?.trim();
            if (!submission_id) continue;
            insertGrade(h, {
                submission_id,
                score: meta.score ?? "",
                rubric_file_id: meta.rubric_file_id ?? "",
                feedback_md: meta.feedback_md ?? "",
                rubric_notes: meta.rubric_notes ?? "",
                file_record_id: file.file_id,
                created_at: file.created_at,
                items: gradeItemsFromMintBody(meta.per_question_json),
            });
            knownGradeFiles.add(file.file_id);
            grades += 1;
        } else if (file.kind === "exam") {
            const exam_id = meta.exam_id?.trim();
            if (!exam_id) continue;
            if (knownExams.has(exam_id) || knownExamFiles.has(file.file_id)) continue;
            insertExam(h, {
                exam_id,
                title: meta.title || file.name,
                audience: meta.audience ?? "",
                source_file_ids: meta.source_file_ids ?? "",
                questions_json: meta.questions_json ?? "[]",
                file_record_id: file.file_id,
                created_at: file.created_at,
            });
            knownExams.add(exam_id);
            knownExamFiles.add(file.file_id);
            exams += 1;
        }
    }
    return { grades, exams };
}

// ── Roster CSV (E3.2) ────────────────────────────────────────────────────────

const NAME_HEADERS = new Set(["氏名", "名前", "生徒名", "姓名", "name", "roster_name", "full_name"]);
const NUMBER_HEADERS = new Set(["出席番号", "番号", "学籍番号", "生徒番号", "student_number", "no", "number"]);
const CLASS_HEADERS = new Set(["クラス", "組", "学級", "class", "class_name", "homeroom"]);
const KANA_HEADERS = new Set(["ふりがな", "フリガナ", "かな", "kana", "reading", "yomi"]);

export interface ParsedRosterRow {
    roster_name: string;
    student_number: string;
    class_name: string;
    kana: string;
}

function splitCsvLine(line: string): string[] {
    const out: string[] = [];
    let cur = "";
    let inQuotes = false;
    for (let i = 0; i < line.length; i += 1) {
        const ch = line[i];
        if (inQuotes) {
            if (ch === '"') {
                if (line[i + 1] === '"') {
                    cur += '"';
                    i += 1;
                } else {
                    inQuotes = false;
                }
            } else {
                cur += ch;
            }
        } else if (ch === '"') {
            inQuotes = true;
        } else if (ch === ",") {
            out.push(cur);
            cur = "";
        } else {
            cur += ch;
        }
    }
    out.push(cur);
    return out.map((c) => c.trim());
}

function headerKey(h: string): "roster_name" | "student_number" | "class_name" | "kana" | null {
    const key = h.replace(/^\uFEFF/, "").trim().toLowerCase();
    const raw = h.replace(/^\uFEFF/, "").trim();
    if (NAME_HEADERS.has(raw) || NAME_HEADERS.has(key)) return "roster_name";
    if (NUMBER_HEADERS.has(raw) || NUMBER_HEADERS.has(key)) return "student_number";
    if (CLASS_HEADERS.has(raw) || CLASS_HEADERS.has(key)) return "class_name";
    if (KANA_HEADERS.has(raw) || KANA_HEADERS.has(key)) return "kana";
    return null;
}

/** Parse a 名簿 CSV. First row is headers. Empty name rows are dropped, not invented. */
export function parseRosterCsv(csv: string): ParsedRosterRow[] {
    const text = csv.replace(/^\uFEFF/, "").replace(/\r\n/g, "\n").replace(/\r/g, "\n");
    const lines = text.split("\n").filter((l) => l.trim() !== "");
    if (lines.length === 0) return [];
    const headers = splitCsvLine(lines[0]).map(headerKey);
    if (!headers.includes("roster_name")) {
        throw new Error("roster CSV requires a name column (氏名 / 名前 / name)");
    }
    const rows: ParsedRosterRow[] = [];
    for (const line of lines.slice(1)) {
        const cells = splitCsvLine(line);
        const row: ParsedRosterRow = { roster_name: "", student_number: "", class_name: "", kana: "" };
        headers.forEach((kind, i) => {
            if (!kind) return;
            row[kind] = cells[i] ?? "";
        });
        if (row.roster_name) rows.push(row);
    }
    return rows;
}

export function importRosterCsv(h: EduNs, csv: string): RosterImportResult {
    const parsed = parseRosterCsv(csv);
    const existing = listStudents(h);
    const seen = new Set(existing.map((s) => `${s.roster_name}\0${s.student_number}`));
    const inserted: EduStudentRow[] = [];
    let skipped_duplicates = 0;
    let skipped_empty = 0;
    for (const row of parsed) {
        if (!row.roster_name) {
            skipped_empty += 1;
            continue;
        }
        const key = `${row.roster_name}\0${row.student_number}`;
        if (seen.has(key)) {
            skipped_duplicates += 1;
            continue;
        }
        seen.add(key);
        inserted.push(insertStudent(h, row));
    }
    return { inserted, skipped_duplicates, skipped_empty };
}

function foldName(s: string): string {
    return s.replace(/\s+/g, "").toLowerCase();
}

/**
 * Propose roster matches for a name block. NEVER binds. Exact folded match
 * first, then prefix; the teacher confirms via bindGradeStudent.
 */
export function proposeStudentsForName(h: EduNs, nameHint: string, limit = 5): EduStudentRow[] {
    const needle = foldName(nameHint);
    if (!needle) return [];
    const all = listStudents(h);
    const exact: EduStudentRow[] = [];
    const prefix: EduStudentRow[] = [];
    for (const s of all) {
        const name = foldName(s.roster_name);
        const kana = foldName(s.kana);
        if (name === needle || kana === needle) exact.push(s);
        else if (name.startsWith(needle) || kana.startsWith(needle) || needle.startsWith(name)) prefix.push(s);
    }
    return [...exact, ...prefix].slice(0, Math.max(1, limit));
}

/**
 * Labeled name block on a photographed / OCR'd sheet (D-001).
 *
 * Only a header label (氏名 / 名前 / なまえ / Name) counts. An essay that
 * happens to contain the word 氏名, a filename, or an unlabeled first line
 * is not a name. NEVER binds — proposeFromSheetText only returns candidates.
 */
const NAME_LABEL =
    /^(?:生徒\s*)?(?:氏名|名前|なまえ|Name)\s*[：:＝=]?\s*(.+)$/iu;
const LOOKS_LIKE_QUESTION = /^(?:q\s*\d+|問\s*\d+|\d+\s*[.．、]|解答\s*[：:])/i;
const LOOKS_LIKE_SENTENCE = /[。．?？]|である|とは|について/;
const LOOKS_LIKE_FILENAME = /\.(?:txt|pdf|png|jpe?g|md)$/i;
const TRAILING_FIELD = /\s*(?:クラス|学年|出席番号|番号|No\.?|Class)\b.*$/iu;

function cleanExtractedName(raw: string): string | null {
    let s = raw.replace(/\s+/g, " ").trim();
    s = s.replace(TRAILING_FIELD, "").trim();
    if (!s || LOOKS_LIKE_SENTENCE.test(s) || LOOKS_LIKE_FILENAME.test(s)) return null;
    if (s.length < 2 || s.length > 40) return null;
    if (/^[\d\s]+$/.test(s)) return null;
    return s;
}

export function extractNameBlock(text: string): string | null {
    const lines = text.split(/\r?\n/).map((l) => l.trim()).filter((l) => l.length > 0);
    const header: string[] = [];
    for (const line of lines) {
        if (LOOKS_LIKE_QUESTION.test(line)) break;
        header.push(line);
        if (header.length >= 12) break;
    }
    for (const line of header) {
        const m = NAME_LABEL.exec(line);
        if (!m) continue;
        const name = cleanExtractedName(m[1] ?? "");
        if (name) return name;
    }
    return null;
}

export function proposeFromSheetText(
    h: { proposeStudentsForName: (nameHint: string, limit?: number) => EduStudentRow[] },
    text: string,
    limit = 5,
): { name_hint: string | null; students: EduStudentRow[] } {
    const name_hint = extractNameBlock(text);
    if (!name_hint) return { name_hint: null, students: [] };
    return { name_hint, students: h.proposeStudentsForName(name_hint, limit) };
}

/**
 * First claim of `(route, delivery)` in this ns wins. `INSERT OR IGNORE` is
 * atomic, so a replay after restart still loses, and a concurrent twin in
 * the same process cannot both insert. Empty ids are not a claim — the
 * ingress already skips those.
 */
export function claimWebhookDelivery(h: EduNs, routeId: string, deliveryId: string): boolean {
    const route = txt(routeId).trim();
    const id = txt(deliveryId).trim();
    if (!route || !id) return false;
    const result = h.db
        .prepare(
            `INSERT OR IGNORE INTO edu_webhook_deliveries
             (tenant_id, product, route_id, delivery_id, claimed_at)
             VALUES (?, ?, ?, ?, ?)`,
        )
        .run(h.tenantId, h.product, route, id, new Date().toISOString());
    return result.changes === 1;
}

export interface EduRubricAdjustmentRow {
    adjustment_id: string;
    tenant_id: string;
    product: Product;
    submission_id: string;
    question_id: string;
    rubric_criterion: string;
    prompt: string;
    before_awarded: string;
    after_awarded: string;
    max: string;
    note: string;
    created_at: string;
}

export interface EduRubricAdjustmentInsert {
    submission_id?: string;
    question_id: string;
    rubric_criterion?: string;
    prompt?: string;
    before_awarded: string | number;
    after_awarded: string | number;
    max?: string | number;
    note?: string;
}

/** §5.1 rubric learning — one row per teacher-corrected item (E-005 signal). */
export function insertRubricAdjustments(
    h: EduNs,
    rows: readonly EduRubricAdjustmentInsert[],
): EduRubricAdjustmentRow[] {
    const created_at = new Date().toISOString();
    const stmt = h.db.prepare(
        `INSERT INTO edu_rubric_adjustments (adjustment_id, tenant_id, product, submission_id,
            question_id, rubric_criterion, prompt, before_awarded, after_awarded, max, note, created_at)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
    );
    const out: EduRubricAdjustmentRow[] = [];
    for (const row of rows) {
        const adjustment_id = newId("radj");
        stmt.run(
            adjustment_id,
            ...ns(h),
            txt(row.submission_id),
            txt(row.question_id),
            txt(row.rubric_criterion),
            txt(row.prompt).slice(0, 300),
            txt(row.before_awarded),
            txt(row.after_awarded),
            txt(row.max),
            txt(row.note).slice(0, 500),
            created_at,
        );
        out.push({
            adjustment_id,
            tenant_id: h.tenantId,
            product: h.product,
            submission_id: txt(row.submission_id),
            question_id: txt(row.question_id),
            rubric_criterion: txt(row.rubric_criterion),
            prompt: txt(row.prompt).slice(0, 300),
            before_awarded: txt(row.before_awarded),
            after_awarded: txt(row.after_awarded),
            max: txt(row.max),
            note: txt(row.note).slice(0, 500),
            created_at,
        });
    }
    return out;
}

export function listRecentRubricAdjustments(h: EduNs, limit = 20): EduRubricAdjustmentRow[] {
    const n = Math.max(1, Math.min(100, Math.floor(limit) || 20));
    return h.db
        .prepare(
            `SELECT adjustment_id, tenant_id, product, submission_id, question_id, rubric_criterion,
                    prompt, before_awarded, after_awarded, max, note, created_at
             FROM edu_rubric_adjustments WHERE tenant_id = ? AND product = ?
             ORDER BY created_at DESC, adjustment_id DESC LIMIT ${n}`,
        )
        .all(...ns(h)) as EduRubricAdjustmentRow[];
}

/** Duck-type: Core handle and local-first catalog both grow these methods. */
export function hasEducationStore(h: object): h is {
    insertGrade: (input: EduGradeInsert) => EduGradeRow;
    insertExam: (input: EduExamInsert) => EduExamRow;
    insertStudent: (input: EduStudentInsert) => EduStudentRow;
    listStudents: () => EduStudentRow[];
    listGrades: () => EduGradeRow[];
    listGradeItems: (gradeId: string) => EduGradeItemRow[];
    bindGradeStudent: (gradeId: string, studentId: string) => EduGradeRow | null;
    importRosterCsv: (csv: string) => RosterImportResult;
    proposeStudentsForName: (nameHint: string, limit?: number) => EduStudentRow[];
    getStudent: (studentId: string) => EduStudentRow | null;
    getExam: (examId: string) => EduExamRow | null;
    listExams: () => EduExamRow[];
    listExamQuestions: (examId: string) => EduExamQuestionRow[];
    listRubrics: () => EduRubricRow[];
    listRubricCriteria: (rubricId: string) => EduRubricCriterionRow[];
    insertRubric: (input: { rubric_id?: string; title: string; source_file_id?: string }) => EduRubricRow;
    upsertRubric: (input: {
        rubric_id?: string;
        title: string;
        source_file_id?: string;
        criteria?: readonly EduCriterionInput[];
    }) => EduRubricRow;
    promoteRubricFromFile: (fileId: string) => EduRubricRow | null;
    bindGradeRubric: (gradeId: string, rubricId: string) => EduGradeRow | null;
    getFile: (fileId: string) => { file_id: string; name: string; kind: string } | null;
    backfillEducationRecords: () => { grades: number; exams: number };
    insertRubricAdjustments: (rows: readonly EduRubricAdjustmentInsert[]) => EduRubricAdjustmentRow[];
    listRecentRubricAdjustments: (limit?: number) => EduRubricAdjustmentRow[];
} {
    return typeof (h as { insertGrade?: unknown }).insertGrade === "function";
}
