/**
 * educationSchema.ts — ns-gated Education tables (E3.1).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Additive, idempotent, Core-plane. Prefix `edu_` so these never collide with
 * `files.kind` values (`grade` / `exam` / `submission`). Every table carries
 * (tenant_id, product) in the PK; store methods bind the handle's ns on every
 * statement — the same wall as chats/files.
 *
 * Catalog (local-first) reuses this SQL: a workspace catalog is already one
 * (tenant, product), but the columns stay so Core and catalog share one module.
 */
import type Database from "better-sqlite3";

export function ensureEducationSchema(db: Database.Database): void {
    db.exec(`
        CREATE TABLE IF NOT EXISTS edu_students (
            student_id     TEXT NOT NULL,
            tenant_id      TEXT NOT NULL,
            product        TEXT NOT NULL,
            roster_name    TEXT NOT NULL,
            student_number TEXT NOT NULL DEFAULT '',
            class_name     TEXT NOT NULL DEFAULT '',
            kana           TEXT NOT NULL DEFAULT '',
            created_at     TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, student_id)
        );
        CREATE INDEX IF NOT EXISTS edu_students_class
            ON edu_students (tenant_id, product, class_name, roster_name);

        CREATE TABLE IF NOT EXISTS edu_rubrics (
            rubric_id      TEXT NOT NULL,
            tenant_id      TEXT NOT NULL,
            product        TEXT NOT NULL,
            title          TEXT NOT NULL DEFAULT '',
            source_file_id TEXT NOT NULL DEFAULT '',
            created_at     TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, rubric_id)
        );

        CREATE TABLE IF NOT EXISTS edu_rubric_criteria (
            criterion_id TEXT NOT NULL,
            tenant_id    TEXT NOT NULL,
            product      TEXT NOT NULL,
            rubric_id    TEXT NOT NULL,
            label        TEXT NOT NULL DEFAULT '',
            max_points   TEXT NOT NULL DEFAULT '',
            description  TEXT NOT NULL DEFAULT '',
            seq          INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (tenant_id, product, rubric_id, criterion_id)
        );

        CREATE TABLE IF NOT EXISTS edu_exams (
            exam_id         TEXT NOT NULL,
            tenant_id       TEXT NOT NULL,
            product         TEXT NOT NULL,
            title           TEXT NOT NULL DEFAULT '',
            audience        TEXT NOT NULL DEFAULT '',
            source_file_ids TEXT NOT NULL DEFAULT '',
            questions_json  TEXT NOT NULL DEFAULT '',
            file_record_id  TEXT NOT NULL DEFAULT '',
            created_at      TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, exam_id)
        );

        CREATE TABLE IF NOT EXISTS edu_exam_questions (
            question_id TEXT NOT NULL,
            tenant_id   TEXT NOT NULL,
            product     TEXT NOT NULL,
            exam_id     TEXT NOT NULL,
            prompt      TEXT NOT NULL DEFAULT '',
            answer_key  TEXT NOT NULL DEFAULT '',
            choices_json TEXT NOT NULL DEFAULT '',
            points      TEXT NOT NULL DEFAULT '',
            seq         INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (tenant_id, product, exam_id, question_id)
        );

        CREATE TABLE IF NOT EXISTS edu_grades (
            grade_id        TEXT NOT NULL,
            tenant_id       TEXT NOT NULL,
            product         TEXT NOT NULL,
            submission_id   TEXT NOT NULL,
            student_id      TEXT NOT NULL DEFAULT '',
            score           TEXT NOT NULL DEFAULT '',
            rubric_file_id  TEXT NOT NULL DEFAULT '',
            rubric_id       TEXT NOT NULL DEFAULT '',
            feedback_md     TEXT NOT NULL DEFAULT '',
            rubric_notes    TEXT NOT NULL DEFAULT '',
            file_record_id  TEXT NOT NULL DEFAULT '',
            created_at      TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, grade_id)
        );
        CREATE INDEX IF NOT EXISTS edu_grades_submission
            ON edu_grades (tenant_id, product, submission_id, created_at DESC);

        CREATE TABLE IF NOT EXISTS edu_grade_items (
            tenant_id        TEXT NOT NULL,
            product          TEXT NOT NULL,
            grade_id         TEXT NOT NULL,
            question_id      TEXT NOT NULL,
            prompt           TEXT NOT NULL DEFAULT '',
            awarded          TEXT NOT NULL DEFAULT '',
            max              TEXT NOT NULL DEFAULT '',
            evidence_quote   TEXT NOT NULL DEFAULT '',
            rubric_criterion TEXT NOT NULL DEFAULT '',
            confidence       TEXT NOT NULL DEFAULT '',
            clarify_code     TEXT NOT NULL DEFAULT '',
            seq              INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (tenant_id, product, grade_id, question_id)
        );

        CREATE TABLE IF NOT EXISTS edu_webhook_deliveries (
            tenant_id    TEXT NOT NULL,
            product      TEXT NOT NULL,
            route_id     TEXT NOT NULL,
            delivery_id  TEXT NOT NULL,
            claimed_at   TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, route_id, delivery_id)
        );

        -- §5.1 rubric learning: each teacher correction at the seal becomes a
        -- durable adjustment record. Stored HERE — ns-gated, (tenant, product)
        -- in the PK — precisely so the learned guidance can NEVER cross a
        -- tenant wall the way process-global hermes memory would (P9-6.4).
        CREATE TABLE IF NOT EXISTS edu_rubric_adjustments (
            adjustment_id    TEXT NOT NULL,
            tenant_id        TEXT NOT NULL,
            product          TEXT NOT NULL,
            submission_id    TEXT NOT NULL DEFAULT '',
            question_id      TEXT NOT NULL DEFAULT '',
            rubric_criterion TEXT NOT NULL DEFAULT '',
            prompt           TEXT NOT NULL DEFAULT '',
            before_awarded   TEXT NOT NULL DEFAULT '',
            after_awarded    TEXT NOT NULL DEFAULT '',
            max              TEXT NOT NULL DEFAULT '',
            note             TEXT NOT NULL DEFAULT '',
            created_at       TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, adjustment_id)
        );
        CREATE INDEX IF NOT EXISTS edu_rubric_adjustments_recent
            ON edu_rubric_adjustments (tenant_id, product, created_at DESC);
    `);
}
