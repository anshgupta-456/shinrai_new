/**
 * Drawing Intelligence — viewer metadata, revisions, annotations, review status.
 * Never opens CAD files or runs OCR.
 */

import {
    getJobSnapshot,
    addAnnotation,
    listAnnotations,
    recordRevision,
} from "./factoryRuntime.ts";
import type { DrawingReviewStatus, FactoryAnnotation, JobSnapshot } from "./types.ts";

export function buildDrawingView(jobId: string): {
    ok: boolean;
    drawing: {
        job_id: string;
        title: string | null;
        revision: string | null;
        review_status: DrawingReviewStatus;
        entity_count: number;
        feature_count: number;
        hole_count: number;
        status: string;
        readiness: string;
    } | null;
    annotations: FactoryAnnotation[];
    revisions: JobSnapshot["revisions"];
    error?: string;
} {
    const job = getJobSnapshot(jobId);
    if (!job) return { ok: false, drawing: null, annotations: [], revisions: [], error: "job_not_found" };
    let review_status: DrawingReviewStatus = "unknown";
    if (job.status === "failed") review_status = "failed";
    else if (job.quote_ready || job.readiness === "quote_ready") review_status = "quote_ready";
    else if (job.readiness === "review_required") review_status = "review_required";
    else if (job.clarify.length) review_status = "needs_clarify";
    else review_status = "in_review";

    return {
        ok: true,
        drawing: {
            job_id: job.job_id,
            title: job.ir_summary.title,
            revision: job.ir_summary.revision,
            review_status,
            entity_count: job.ir_summary.entity_count,
            feature_count: job.ir_summary.feature_count,
            hole_count: job.ir_summary.hole_count,
            status: job.status,
            readiness: job.readiness,
        },
        annotations: listAnnotations(jobId),
        revisions: job.revisions,
    };
}

export function annotateDrawing(
    jobId: string,
    input: { kind: FactoryAnnotation["kind"]; text: string },
): FactoryAnnotation | null {
    if (!getJobSnapshot(jobId)) return null;
    return addAnnotation(jobId, input);
}

export function bookmarkDrawing(jobId: string, label: string): FactoryAnnotation | null {
    return annotateDrawing(jobId, { kind: "bookmark", text: label });
}

export function highlightDrawing(jobId: string, text: string): FactoryAnnotation | null {
    return annotateDrawing(jobId, { kind: "highlight", text });
}

export function trackRevision(jobId: string, revision: string, note?: string) {
    return recordRevision(jobId, revision, note);
}

export function cadWorkflowStatus(jobId: string): {
    ok: boolean;
    import_status: string;
    processing_status: string;
    review_status: string;
    export_status: string;
    pipeline_history: JobSnapshot["pipeline_history"];
    error?: string;
} {
    const job = getJobSnapshot(jobId);
    if (!job) {
        return {
            ok: false,
            import_status: "unknown",
            processing_status: "unknown",
            review_status: "unknown",
            export_status: "unknown",
            pipeline_history: [],
            error: "job_not_found",
        };
    }
    const art = job.artifact_state || {};
    const export_status =
        art.step || art.dxf || art.scad || art.stl ? "available" : "pending";
    return {
        ok: true,
        import_status: ["pending", "extracting"].includes(job.status) ? job.status : "imported",
        processing_status: job.status,
        review_status: job.readiness,
        export_status: String(export_status),
        pipeline_history: job.pipeline_history,
    };
}
