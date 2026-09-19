/**
 * recordExecutors.ts — grading/exam/minutes executors (post-moat landing).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * v1 doctrine (P8·7): a landed education/meeting action persists a RECORD into
 * the ns-gated files store (kind: grade | exam | minutes) with the structured
 * payload in `meta`. E3 dual-writes the same payload into edu_grades / edu_exams
 * on the SAME store (Core handle or local-first catalog) so the file-row stays
 * the cockpit fallback for one release. student_id is never taken from the mint
 * body — a grade lands unbound until the teacher confirms.
 *
 * LOCAL-FIRST: the store MUST be the branched one. routes/files.ts and
 * routes/ingest.ts both write and read file rows from the workspace catalog
 * under SHINRAI_LOCAL_FIRST, so writing a landed record to Core instead put it
 * where the cockpit does not look — the teacher sealed a grade, the moat landed
 * it correctly, and nothing appeared. That is the terminal step of the whole
 * approve-then-send loop failing silently, on the desktop plane only.
 */
import { randomUUID } from "node:crypto";
import { openMirrorStore } from "../lib/localFirst/index.ts";
import type { Product } from "./product.ts";
import type { VerifiedApprovalPayload } from "./actionExecutors.ts";
import { touchMeetingCatalog } from "./meetingCatalog.ts";
import { gradeItemsFromMintBody, hasEducationStore } from "./educationDomain.ts";
import type { FileRow } from "../types/shinraiDb.d.ts";

function ctx(payload: VerifiedApprovalPayload): { tenantId: string; product: Product } {
    const tenantId = payload.tenant_id;
    const product = payload.product;
    if (typeof tenantId !== "string" || tenantId.length === 0) {
        throw new Error("executor payload missing tenant_id");
    }
    if (product !== "corporate" && product !== "education") {
        throw new Error("invalid product in payload");
    }
    return { tenantId, product };
}

function bodyOf(payload: VerifiedApprovalPayload): Record<string, string> {
    const raw = payload.body;
    if (typeof raw !== "string" || raw.length === 0) {
        throw new Error("executor payload missing body");
    }
    const parsed = JSON.parse(raw) as Record<string, unknown>;
    const out: Record<string, string> = {};
    for (const [k, v] of Object.entries(parsed)) {
        if (v !== undefined && v !== null) out[k] = String(v);
    }
    return out;
}

function persistRecord(
    payload: VerifiedApprovalPayload,
    kind: "grade" | "exam" | "minutes" | "task" | "vault",
    name: string,
    folder: string,
): FileRow {
    const { tenantId, product } = ctx(payload);
    const body = bodyOf(payload);
    const h = openMirrorStore(tenantId, product);
    return h.insertFile({
        file_id: `${kind}_${randomUUID().replace(/-/g, "").slice(0, 20)}`,
        name,
        kind,
        folder,
        size_bytes: 0,
        meta: JSON.stringify(body),
    });
}

export function executeGradingCommit(payload: VerifiedApprovalPayload): void {
    const body = bodyOf(payload);
    if (!body.submission_id) throw new Error("grading_commit requires submission_id");
    // The whole body lands in meta, so `per_question_json` and `rubric_file_id`
    // persist with the record — the gradesheet the teacher validated IS the
    // record, not a score with the working thrown away.
    const file = persistRecord(payload, "grade", `grade:${body.submission_id}`, "/grades");
    const { tenantId, product } = ctx(payload);
    const store = openMirrorStore(tenantId, product);
    if (hasEducationStore(store)) {
        store.insertGrade({
            submission_id: body.submission_id,
            score: body.score ?? "",
            rubric_file_id: body.rubric_file_id ?? "",
            feedback_md: body.feedback_md ?? "",
            rubric_notes: body.rubric_notes ?? "",
            file_record_id: file.file_id,
            items: gradeItemsFromMintBody(body.per_question_json),
        });
    }
}

export function executeExamPublish(payload: VerifiedApprovalPayload): void {
    const body = bodyOf(payload);
    if (!body.exam_id) throw new Error("exam_publish requires exam_id");
    const file = persistRecord(payload, "exam", body.title || `exam:${body.exam_id}`, "/exams");
    const { tenantId, product } = ctx(payload);
    const store = openMirrorStore(tenantId, product);
    if (hasEducationStore(store)) {
        store.insertExam({
            exam_id: body.exam_id,
            title: body.title || `exam:${body.exam_id}`,
            audience: body.audience ?? "",
            source_file_ids: body.source_file_ids ?? "",
            questions_json: body.questions_json ?? "[]",
            file_record_id: file.file_id,
        });
    }
}

export function executeMeetingMinutesWriteback(payload: VerifiedApprovalPayload): void {
    const body = bodyOf(payload);
    if (!body.meeting_id) throw new Error("meeting_minutes_writeback requires meeting_id");
    const { tenantId, product } = ctx(payload);
    const committed_at = new Date().toISOString();
    const h = openMirrorStore(tenantId, product);
    h.insertFile({
        file_id: `minutes_${randomUUID().replace(/-/g, "").slice(0, 20)}`,
        name: `minutes:${body.meeting_id}`,
        kind: "minutes",
        folder: "/minutes",
        size_bytes: 0,
        meta: JSON.stringify({ ...body, committed_at }),
    });
    touchMeetingCatalog({
        tenant: tenantId,
        product,
        meetingId: body.meeting_id,
        title: body.title || body.meeting_id,
        status: "minutes_ready",
        has_minutes: true,
        has_transcript: true,
    });
}

export function executeTaskCreate(payload: VerifiedApprovalPayload): void {
    const body = bodyOf(payload);
    if (!body.title) throw new Error("task_create requires title");
    persistRecord(payload, "task", body.title, "/tasks");
}

export function executeTaskUpdate(payload: VerifiedApprovalPayload): void {
    const body = bodyOf(payload);
    if (!body.task_id) throw new Error("task_update requires task_id");
    if (!body.notes) throw new Error("task_update requires notes");
    persistRecord(payload, "task", `task-update:${body.task_id}`, "/tasks");
}

export function executeVaultPut(payload: VerifiedApprovalPayload): void {
    const body = bodyOf(payload);
    if (!body.path) throw new Error("vault_put requires path");
    if (!body.content_md) throw new Error("vault_put requires content_md");
    persistRecord(payload, "vault", body.path, "/vault");
}
