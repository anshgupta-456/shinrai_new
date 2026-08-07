/**
 * Closed deterministic Factory recipes — Programme C.
 * Never invents DAGs; never selects models; never calls Spark/SIL/CAD kernels.
 */

import type { FactoryRecipeDef, FactoryRecipeId } from "./types.ts";

const CATALOGUE: readonly FactoryRecipeDef[] = [
    {
        recipe_id: "factory.qa_v1",
        version: "1",
        display_name: "Factory QA",
        description: "Deterministic QA findings from verify_report + clarify + readiness",
        requires: ["job", "verify_report"],
    },
    {
        recipe_id: "factory.review_v1",
        version: "1",
        display_name: "Drawing review",
        description: "Review status, annotations, engineering notes over Factory Runtime job",
        requires: ["job"],
    },
    {
        recipe_id: "factory.search_v1",
        version: "1",
        display_name: "Factory search",
        description: "Search drawings, revisions, QA, components, projects",
        requires: ["catalog"],
    },
    {
        recipe_id: "factory.report_v1",
        version: "1",
        display_name: "Factory report",
        description: "QA / engineering / inspection / review summary markdown",
        requires: ["job"],
    },
    {
        recipe_id: "factory.compare_revision_v1",
        version: "1",
        display_name: "Compare revisions",
        description: "Deterministic revision delta from job revision history",
        requires: ["job"],
    },
];

const BY_ID = new Map(CATALOGUE.map((r) => [r.recipe_id, r]));

export function listFactoryRecipes(): FactoryRecipeDef[] {
    return [...CATALOGUE];
}

export function resolveFactoryRecipe(id: string | null | undefined): FactoryRecipeDef | null {
    if (!id) return null;
    return BY_ID.get(id as FactoryRecipeId) ?? null;
}

export function isFactoryRecipeId(id: string): id is FactoryRecipeId {
    return BY_ID.has(id as FactoryRecipeId);
}
