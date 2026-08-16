/**
 * Execution request builder — metadata only. NEVER executes / schedules / calls SIL/Spark.
 */

import type { ClassificationResult, ExecutionRequest, IntentId, WorkspaceContextInput } from "./types.ts";
import { extractArgs } from "./context.ts";
import type { RecipeMapping } from "./recipeMap.ts";

export function buildExecutionRequest(input: {
    mapping: RecipeMapping;
    utterance: string;
    context?: WorkspaceContextInput;
    classification: ClassificationResult;
    recovery?: string | null;
}): ExecutionRequest {
    const ctx = input.context || {};
    const args = extractArgs(input.mapping.intent_id, input.utterance, ctx);
    return {
        project_id: ctx.project_id || null,
        recipe_ref: input.mapping.recipe_id,
        tool_ref: input.mapping.tool_ref,
        workspace_root: ctx.workspace_root || null,
        args,
        message: input.utterance,
        metadata: {
            intent_id: input.mapping.intent_id as IntentId,
            wave: "p6-w4",
            confidence: input.classification.confidence,
            source: "intent_resolver",
            resolved_at: new Date().toISOString(),
            recovery: input.recovery ?? null,
        },
    };
}
