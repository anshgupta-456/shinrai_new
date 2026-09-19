/**
 * gradingStatus.ts — cockpit chip for a submission row.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * graded  = a kind:grade file already points at this submission
 * pending = a grading_commit draft is waiting for the teacher seal
 * grading = ingest still running, or auto-grade has been queued
 * ungraded = nothing started yet (page-load autograde will pick it up)
 */
export type SubmissionStatus = "ungraded" | "grading" | "pending" | "graded";

type MetaBag = Record<string, unknown>;

function parseMeta(raw: string | undefined): MetaBag {
    if (!raw) return {};
    try {
        const parsed = JSON.parse(raw) as unknown;
        return parsed && typeof parsed === "object" && !Array.isArray(parsed)
            ? (parsed as MetaBag)
            : {};
    } catch {
        return {};
    }
}

export function submissionIdFromApproval(title: string, meta?: string): string | null {
    const m = parseMeta(meta);
    if (typeof m.submission_id === "string" && m.submission_id) return m.submission_id;
    const match = /\bfor\s+(\S+)\s*$/i.exec(title);
    return match?.[1] ?? null;
}

function ingestStillRunning(meta: MetaBag): boolean {
    return meta.status === "processing" || meta.status === "parsing" || meta.status === "embedding";
}

function autoGradeInProgress(meta: MetaBag): boolean {
    return meta.auto_grade === "queued" || meta.auto_grade === "running";
}

export function submissionStatus(
    file: { file_id: string; meta?: string },
    grades: { meta?: string }[],
    pending: { title: string; meta?: string }[],
): SubmissionStatus {
    if (grades.some((g) => parseMeta(g.meta).submission_id === file.file_id)) return "graded";
    if (pending.some((p) => submissionIdFromApproval(p.title, p.meta) === file.file_id)) {
        return "pending";
    }
    const meta = parseMeta(file.meta);
    if (ingestStillRunning(meta) || autoGradeInProgress(meta)) return "grading";
    return "ungraded";
}

export function anySubmissionGrading(
    files: { file_id: string; meta?: string }[],
    grades: { meta?: string }[],
    pending: { title: string; meta?: string }[],
): boolean {
    return files.some((f) => submissionStatus(f, grades, pending) === "grading");
}
