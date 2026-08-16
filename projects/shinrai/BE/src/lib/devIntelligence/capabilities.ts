/**
 * Capability discovery — introspect closed intent registry + WR catalogues.
 * Read-only; never executes.
 */

import { listRecipes, isRegisteredRecipeId } from "../workspace/recipes.ts";
import { listToolsForProduct, isRegisteredToolRef } from "../workspace/tools.ts";
import type { Product } from "../product.ts";
import { listIntents } from "./intentRegistry.ts";
import type { CapabilitySnapshot } from "./types.ts";

export function discoverCapabilities(product: Product = "corporate"): CapabilitySnapshot {
    const intents = listIntents().map((d) => ({
        intent_id: d.intent_id,
        category: d.category,
        display_name: d.display_name,
        recipe_id: d.recipe_id,
        tool_ref: d.tool_ref,
    }));

    const recipes = listRecipes()
        .filter((r) => r.execution === "local_sandbox")
        .map((r) => r.recipe_id)
        .filter((id) => isRegisteredRecipeId(id));

    const tools = listToolsForProduct(product)
        .filter((t) => t.execution === "local_sandbox")
        .map((t) => t.tool_ref)
        .filter((ref) => isRegisteredToolRef(ref));

    return {
        wave: "p6-w4",
        execution: "local_sandbox",
        intents,
        recipes,
        tools,
    };
}
