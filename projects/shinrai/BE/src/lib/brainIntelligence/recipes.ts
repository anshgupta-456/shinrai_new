/**
 * Closed deterministic Brain recipes — Programme D.
 * Never invents DAGs; never owns embeddings; never calls Spark/SIL.
 */

import type { BrainRecipeDef, BrainRecipeId } from "./types.ts";

const CATALOGUE: readonly BrainRecipeDef[] = [
    {
        recipe_id: "brain.search_v1",
        version: "1",
        display_name: "Knowledge search",
        description: "Cross-project / citation / artifact / conversation / meeting / factory / developer search via GBrain + product facades",
        requires: ["query", "catalog"],
    },
    {
        recipe_id: "brain.related_v1",
        version: "1",
        display_name: "Related knowledge",
        description: "Related documents, meetings, factory reports, code, conversations, workspaces",
        requires: ["knowledge"],
    },
    {
        recipe_id: "brain.summary_v1",
        version: "1",
        display_name: "Brain summary",
        description: "Deterministic knowledge / project / workspace / citation summary markdown",
        requires: ["knowledge", "citations"],
    },
    {
        recipe_id: "brain.workspace_context_v1",
        version: "1",
        display_name: "Workspace context",
        description: "Assemble workspace context from GBrain memory + knowledge references",
        requires: ["catalog"],
    },
    {
        recipe_id: "brain.references_v1",
        version: "1",
        display_name: "References graph",
        description: "Read-only relationship graph and citation references",
        requires: ["knowledge", "citations"],
    },
];

const BY_ID = new Map(CATALOGUE.map((r) => [r.recipe_id, r]));

export function listBrainRecipes(): BrainRecipeDef[] {
    return [...CATALOGUE];
}

export function resolveBrainRecipe(id: string | null | undefined): BrainRecipeDef | null {
    if (!id) return null;
    return BY_ID.get(id as BrainRecipeId) ?? null;
}

export function isBrainRecipeId(id: string): id is BrainRecipeId {
    return BY_ID.has(id as BrainRecipeId);
}
