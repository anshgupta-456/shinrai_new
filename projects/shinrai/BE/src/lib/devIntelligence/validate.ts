/**
 * Recipe / tool validation against WR closed catalogues.
 * Fail-closed; never invents recipes.
 */

import { isRegisteredRecipeId, resolveRecipe } from "../workspace/recipes.ts";
import { isRegisteredToolRef, resolveToolCapability } from "../workspace/tools.ts";
import type { Product } from "../product.ts";
import type { RecipeMapping } from "./recipeMap.ts";

export type ValidationResult = {
    ok: boolean;
    errors: string[];
};

export function validateMapping(
    mapping: RecipeMapping,
    product: Product = "corporate",
): ValidationResult {
    const errors: string[] = [];
    if (!isRegisteredRecipeId(mapping.recipe_id)) {
        errors.push(`unknown_recipe:${mapping.recipe_id}`);
    } else {
        try {
            const recipe = resolveRecipe(mapping.recipe_id);
            if (recipe.execution !== "local_sandbox") {
                errors.push(`recipe_not_local_sandbox:${mapping.recipe_id}`);
            }
            const allow = recipe.allowed_tool_refs;
            if (
                allow.length &&
                !allow.includes("*") &&
                !allow.includes(mapping.tool_ref)
            ) {
                errors.push(`tool_not_allowed_for_recipe:${mapping.tool_ref}`);
            }
        } catch (err) {
            errors.push(`recipe_resolve_failed:${String((err as Error)?.message || err)}`);
        }
    }

    if (!isRegisteredToolRef(mapping.tool_ref)) {
        errors.push(`unknown_tool:${mapping.tool_ref}`);
    } else {
        try {
            const tool = resolveToolCapability(mapping.tool_ref);
            if (tool.execution !== "local_sandbox") {
                errors.push(`tool_not_local_sandbox:${mapping.tool_ref}`);
            }
            if (!tool.products.includes(product)) {
                errors.push(`tool_product_mismatch:${mapping.tool_ref}`);
            }
        } catch (err) {
            errors.push(`tool_resolve_failed:${String((err as Error)?.message || err)}`);
        }
    }

    return { ok: errors.length === 0, errors };
}
