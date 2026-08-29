/**
 * gradebook.ts — the class view, built from the records that already exist.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * D-001 says Education has "no gradebook, no per-question analytics, no export"
 * and blames the record shape: grades are rows in the `files` table with the
 * gradesheet as JSON in `meta`, because P8·7 chose not to add tables. That debt
 * is real and its repayment (E3) waits on a product decision.
 *
 * But the VALUE it withholds does not. Every landed grade already carries its
 * full per-question sheet, so the class view can be computed today. This module
 * does that, and it is written so the same output survives E3: when grades move
 * to real tables, only the row-reading changes.
 *
 * TWO HONESTY RULES, both load-bearing for a teacher:
 *
 *   A BLANK CELL IS NOT A ZERO. A student not graded on a question is absent
 *   from that column, never a 0 — averaging a missing mark as zero silently
 *   deflates a class and makes a grader look harsher than it was.
 *
 *   A DUPLICATE IS REPORTED, NEVER MERGED. If two grades exist for one
 *   submission (E2.5's case, when the model minted twice) the newest is used
 *   and the collision is surfaced. Quietly averaging or last-writing them would
 *   hide exactly the situation the teacher must adjudicate.
 */
import { parseGradesheet, type GradeItem } from "../../../shared/educationContract.ts";

export interface GradeRecordRow {
    file_id: string;
    name: string;
    kind: string;
    meta: string;
    created_at: string;
}

export interface StudentRow {
    submission_id: string;
    /** file_id of the grade record used (the newest, when several exist). */
    record_id: string;
    graded_at: string;
    awarded: number;
    max: number;
    /** question_id → awarded. A question absent here was not graded. */
    items: Record<string, number>;
    max_by_question: Record<string, number>;
}

export interface QuestionStats {
    question_id: string;
    /** How many students were graded on it — the denominator for `mean`. */
    graded: number;
    max: number;
    mean: number;
    full_marks: number;
    zero_marks: number;
}

export interface Gradebook {
    students: StudentRow[];
    /** Column order: first appearance across the sheets, so it matches the paper. */
    questions: QuestionStats[];
    class_mean: number | null;
    class_max: number;
    /** submission_ids with more than one grade record — for the teacher, not for us. */
    duplicates: { submission_id: string; record_ids: string[] }[];
    /** Students more than one standard deviation below the class mean. */
    needs_attention: string[];
}

/**
 * Which lane served the class view (D-001).
 *
 * `GET /agent/gradebook` prefers `edu_grades` and falls back to file rows, and
 * the two produce identical JSON — so "dual-write works" was unobservable from
 * outside, which is part of why the D-001 live proof never ran. This is the
 * rule that makes it observable, kept here (not inline in the route) so it can
 * be pinned by a test.
 *
 * Note `file_rows` vs `empty`: a namespace with no grades at all must NOT read
 * as "serving from the fallback" — that would make an empty class look like
 * evidence that the domain table is not being read.
 */
export type GradebookRecordSource = "edu_grades" | "file_rows" | "empty";

export function gradebookRecordSource(
    domainRowCount: number,
    servedRowCount: number,
): GradebookRecordSource {
    if (domainRowCount > 0) return "edu_grades";
    return servedRowCount > 0 ? "file_rows" : "empty";
}

function parseMeta(meta: string): Record<string, unknown> {
    try {
        const p = JSON.parse(meta || "{}") as unknown;
        return p && typeof p === "object" && !Array.isArray(p) ? (p as Record<string, unknown>) : {};
    } catch {
        return {};
    }
}

function itemsOf(meta: Record<string, unknown>): GradeItem[] {
    return parseGradesheet(meta.per_question_json);
}

/** Build the class view from `kind: "grade"` records. Pure — no I/O. */
export function buildGradebook(rows: GradeRecordRow[]): Gradebook {
    const grades = rows.filter((r) => r.kind === "grade");

    // submission_id → every record for it, newest first.
    const bySubmission = new Map<string, GradeRecordRow[]>();
    for (const row of grades) {
        const meta = parseMeta(row.meta);
        const sid = typeof meta.submission_id === "string" ? meta.submission_id.trim() : "";
        if (!sid) continue; // a grade with no subject cannot be placed in a class
        bySubmission.set(sid, [...(bySubmission.get(sid) ?? []), row]);
    }

    const duplicates: Gradebook["duplicates"] = [];
    const students: StudentRow[] = [];
    const questionOrder: string[] = [];
    const seenQuestion = new Set<string>();

    for (const [submission_id, recs] of bySubmission) {
        const ordered = [...recs].sort((a, b) => b.created_at.localeCompare(a.created_at));
        if (ordered.length > 1) {
            duplicates.push({ submission_id, record_ids: ordered.map((r) => r.file_id) });
        }
        const chosen = ordered[0];
        const meta = parseMeta(chosen.meta);
        const items = itemsOf(meta);

        const byQ: Record<string, number> = {};
        const maxByQ: Record<string, number> = {};
        for (const item of items) {
            byQ[item.question_id] = item.awarded;
            maxByQ[item.question_id] = item.max;
            if (!seenQuestion.has(item.question_id)) {
                seenQuestion.add(item.question_id);
                questionOrder.push(item.question_id);
            }
        }
        students.push({
            submission_id,
            record_id: chosen.file_id,
            graded_at: chosen.created_at,
            // Prefer the items' sum: it is the working the teacher validated.
            // The headline `score` is a restatement of it and can disagree
            // (verifyGradesheet reports that as score_matches_items:false).
            awarded: items.reduce((s, i) => s + i.awarded, 0),
            max: items.reduce((s, i) => s + i.max, 0),
            items: byQ,
            max_by_question: maxByQ,
        });
    }

    students.sort((a, b) => a.submission_id.localeCompare(b.submission_id));

    const questions: QuestionStats[] = questionOrder.map((qid) => {
        // ONLY students graded on this question. A blank is not a zero.
        const scored = students.filter((s) => qid in s.items);
        const max = Math.max(0, ...students.map((s) => s.max_by_question[qid] ?? 0));
        const total = scored.reduce((sum, s) => sum + s.items[qid], 0);
        return {
            question_id: qid,
            graded: scored.length,
            max,
            mean: scored.length ? Number((total / scored.length).toFixed(3)) : 0,
            full_marks: scored.filter((s) => max > 0 && s.items[qid] >= max).length,
            zero_marks: scored.filter((s) => s.items[qid] <= 0).length,
        };
    });

    const totals = students.map((s) => s.awarded);
    const class_mean = totals.length
        ? Number((totals.reduce((a, b) => a + b, 0) / totals.length).toFixed(3))
        : null;
    const class_max = Math.max(0, ...students.map((s) => s.max));

    let needs_attention: string[] = [];
    if (class_mean !== null && students.length > 1) {
        const variance =
            totals.reduce((sum, t) => sum + (t - class_mean) ** 2, 0) / totals.length;
        const sd = Math.sqrt(variance);
        // With no spread every student is "one SD below" — say nobody instead.
        if (sd > 0) {
            needs_attention = students
                .filter((s) => s.awarded < class_mean - sd)
                .map((s) => s.submission_id);
        }
    }

    return { students, questions, class_mean, class_max, duplicates, needs_attention };
}

function csvCell(v: string | number | undefined): string {
    if (v === undefined) return "";
    const s = String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

/**
 * The class as a spreadsheet.
 *
 * Leads with a UTF-8 BOM: without one, Excel on Windows renders Japanese names
 * and question ids as mojibake, and a gradebook a Japanese teacher cannot open
 * is not an export. An EMPTY cell means "not graded on this question" — the CSV
 * carries the same blank-is-not-zero rule as the view it comes from.
 */
export function gradebookCsv(gb: Gradebook): string {
    const header = ["submission_id", ...gb.questions.map((q) => q.question_id), "total", "max"];
    const lines = [header.map(csvCell).join(",")];

    for (const s of gb.students) {
        lines.push(
            [
                csvCell(s.submission_id),
                ...gb.questions.map((q) => csvCell(q.question_id in s.items ? s.items[q.question_id] : undefined)),
                csvCell(s.awarded),
                csvCell(s.max),
            ].join(","),
        );
    }

    lines.push("");
    lines.push(
        ["mean", ...gb.questions.map((q) => csvCell(q.mean)), csvCell(gb.class_mean ?? ""), csvCell(gb.class_max)].join(","),
    );
    lines.push(["graded", ...gb.questions.map((q) => csvCell(q.graded)), csvCell(gb.students.length), ""].join(","));

    return "﻿" + lines.join("\r\n") + "\r\n";
}
