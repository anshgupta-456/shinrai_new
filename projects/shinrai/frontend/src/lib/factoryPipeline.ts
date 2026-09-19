/** Factory sketch pipeline progress — stage bus for the live progress dock. */

import type { FactoryJob } from "./coreClient";

export const SKETCH_PIPELINE_START = "shinrai:sketch-pipeline-start";
export const SKETCH_PIPELINE_PROGRESS = "shinrai:sketch-pipeline-progress";
export const SKETCH_PIPELINE_END = "shinrai:sketch-pipeline-end";

export type SketchPipelineStage = "accepted" | "extracting" | "emitting" | "rendering" | "ready" | "failed" | "clarify";

export type SketchPipelineSnapshot = {
    jobId: string;
    sourceName: string | null;
    status: string;
    stage: SketchPipelineStage;
    elapsedMs: number;
    errors?: string[];
    active: boolean;
    docLane?: string | null;
    docPages?: number | null;
};

const STAGE_ORDER: SketchPipelineStage[] = ["accepted", "extracting", "emitting", "rendering", "ready"];

export function pipelineStageFromStatus(status: string): SketchPipelineStage {
    switch (status) {
        case "pending":
            return "accepted";
        case "extracting":
            return "extracting";
        case "emitting":
            return "emitting";
        case "rendering":
            return "rendering";
        case "ready":
            return "ready";
        case "needs_clarify":
        case "proposed":
            return "clarify";
        case "failed":
            return "failed";
        default:
            return "extracting";
    }
}

export function stageIndex(stage: SketchPipelineStage): number {
    // Clarify parks at "extracting" so only the first two steps show done —
    // after Generate reaches ready, stageIndex("ready") marks all steps complete.
    if (stage === "clarify" || stage === "failed") {
        return STAGE_ORDER.indexOf("extracting");
    }
    const i = STAGE_ORDER.indexOf(stage);
    return i >= 0 ? i : 0;
}

export function formatPipelineElapsed(ms: number): string {
    const sec = Math.floor(ms / 1000);
    if (sec < 60) return `${sec}s`;
    const m = Math.floor(sec / 60);
    const s = sec % 60;
    return `${m}m ${s}s`;
}

let snapshot: SketchPipelineSnapshot | null = null;

export function getSketchPipelineSnapshot(): SketchPipelineSnapshot | null {
    return snapshot;
}

export function publishSketchPipelineStart(jobId: string, sourceName: string | null): void {
    snapshot = {
        jobId,
        sourceName,
        status: "pending",
        stage: "accepted",
        elapsedMs: 0,
        active: true,
    };
    window.dispatchEvent(new CustomEvent(SKETCH_PIPELINE_START, { detail: snapshot }));
}

export function publishSketchPipelineProgress(job: FactoryJob, elapsedMs: number, sourceName: string | null): void {
    snapshot = {
        jobId: job.id,
        sourceName,
        status: job.status,
        stage: pipelineStageFromStatus(job.status),
        elapsedMs,
        errors: job.errors,
        active: true,
        docLane: job.doc_lane ?? null,
        docPages: job.doc_pages ?? null,
    };
    window.dispatchEvent(new CustomEvent(SKETCH_PIPELINE_PROGRESS, { detail: snapshot }));
}

export function publishSketchPipelineEnd(job: FactoryJob, elapsedMs: number, sourceName: string | null): void {
    snapshot = {
        jobId: job.id,
        sourceName,
        status: job.status,
        stage: pipelineStageFromStatus(job.status),
        elapsedMs,
        errors: job.errors,
        active: false,
        docLane: job.doc_lane ?? null,
        docPages: job.doc_pages ?? null,
    };
    window.dispatchEvent(new CustomEvent(SKETCH_PIPELINE_END, { detail: snapshot }));
}
