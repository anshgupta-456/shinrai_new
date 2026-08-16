/**
 * Intent → recipe_id + tool_ref mapping (closed, deterministic).
 */

import { resolveIntentDef } from "./intentRegistry.ts";
import type { IntentId, ToolRequirement } from "./types.ts";

export type RecipeMapping = {
    intent_id: IntentId;
    recipe_id: string;
    tool_ref: string;
    tool_requirements: ToolRequirement[];
};

export function mapIntentToRecipe(intentId: IntentId): RecipeMapping | null {
    const def = resolveIntentDef(intentId);
    if (!def) return null;
    return {
        intent_id: def.intent_id,
        recipe_id: def.recipe_id,
        tool_ref: def.tool_ref,
        tool_requirements: [
            {
                tool_ref: def.tool_ref,
                required: true,
                arg_keys: def.arg_keys,
            },
        ],
    };
}
