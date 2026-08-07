/**
 * FI-local orchestration pipeline (not WR redesign).
 */

import { randomUUID } from "node:crypto";
import type { FactoryRecipeId, PipelineStage, PipelineTrace } from "./types.ts";

export function beginPipeline(
    recipeId: FactoryRecipeId,
    caseId: string | null,
    jobId: string | null,
): PipelineTrace {
    return {
        run_id: `fi_${randomUUID().replace(/-/g, "").slice(0, 16)}`,
        recipe_id: recipeId,
        case_id: caseId,
        job_id: jobId,
        stages: [{ stage: "select_recipe", at: now(), detail: recipeId }],
        ok: false,
    };
}

export function pushStage(trace: PipelineTrace, stage: PipelineStage, detail?: string): void {
    trace.stages.push({ stage, at: now(), detail });
    if (stage === "complete") trace.ok = true;
    if (stage === "failed") trace.ok = false;
}

function now(): string {
    return new Date().toISOString();
}
