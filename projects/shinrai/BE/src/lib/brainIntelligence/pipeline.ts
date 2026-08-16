/**
 * BI-local orchestration pipeline (not WR redesign).
 */

import { randomUUID } from "node:crypto";
import type { BrainRecipeId, PipelineStage, PipelineTrace } from "./types.ts";

export function beginPipeline(
    recipeId: BrainRecipeId,
    query: string | null,
    knowledgeId: string | null,
): PipelineTrace {
    return {
        run_id: `bi_${randomUUID().replace(/-/g, "").slice(0, 16)}`,
        recipe_id: recipeId,
        query,
        knowledge_id: knowledgeId,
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
