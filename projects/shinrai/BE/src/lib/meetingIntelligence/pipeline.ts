/**
 * MI-local orchestration pipeline (not WR redesign).
 * Stages: select → load Meetings Runtime → run recipe → complete.
 */

import { randomUUID } from "node:crypto";
import type { MeetingRecipeId, PipelineStage, PipelineTrace } from "./types.ts";

export function beginPipeline(recipeId: MeetingRecipeId, meetingId: string | null): PipelineTrace {
    return {
        run_id: `mi_${randomUUID().replace(/-/g, "").slice(0, 16)}`,
        recipe_id: recipeId,
        meeting_id: meetingId,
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
