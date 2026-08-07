/**
 * Cross-product permissions — derived from flags + product plane (no ACL redesign).
 */

import type { Product } from "../product.ts";
import { listPlatformFlags } from "./flags.ts";
import type { PermissionGrant, ProductModuleId } from "./types.ts";

const BASE_ACTIONS = ["read", "search", "navigate"] as const;
const WRITE_ACTIONS = ["annotate", "run_recipe", "export"] as const;

export function resolvePermissions(
    product: Product,
    env: NodeJS.ProcessEnv = process.env,
): PermissionGrant[] {
    const flags = listPlatformFlags(env);
    const on = (envName: string) => flags.find((f) => f.env === envName)?.enabled === true;

    const grants: PermissionGrant[] = [];

    if (on("SHINRAI_DEV_RUNTIME") || on("SHINRAI_DEV_INTELLIGENCE")) {
        grants.push({
            module: "developer",
            actions: [...BASE_ACTIONS, ...(on("SHINRAI_DEV_RUNTIME") ? ["run_recipe"] : [])],
            reason: "Dev Runtime / Intelligence flag",
        });
    }

    if (on("SHINRAI_MEETING_INTELLIGENCE") && (product === "corporate" || product === "education")) {
        grants.push({
            module: "meetings",
            actions: [...BASE_ACTIONS, ...WRITE_ACTIONS],
            reason: "Meeting Intelligence + corporate/education product",
        });
    }

    if (on("SHINRAI_FACTORY_INTELLIGENCE") && (product === "factory" || product === "corporate")) {
        // Factory data plane is factory; corporate may navigate but factory ops prefer factory product
        grants.push({
            module: "factory",
            actions:
                product === "factory"
                    ? [...BASE_ACTIONS, ...WRITE_ACTIONS]
                    : [...BASE_ACTIONS],
            reason:
                product === "factory"
                    ? "Factory Intelligence on factory product"
                    : "Factory Intelligence read/nav from corporate",
        });
    }

    if (on("SHINRAI_BRAIN_INTELLIGENCE")) {
        grants.push({
            module: "brain",
            actions: [...BASE_ACTIONS, "export", "run_recipe"],
            reason: "Brain Intelligence flag",
        });
    }

    if (on("SHINRAI_WORKSPACE_RUNTIME")) {
        grants.push({
            module: "workspace_runtime",
            actions: [...BASE_ACTIONS, "run_recipe"],
            reason: "Workspace Runtime flag",
        });
    }

    if (env.SHINRAI_DESKTOP_EXPERIENCE === "1") {
        grants.push({
            module: "desktop",
            actions: ["read", "navigate"],
            reason: "Desktop Experience flag",
        });
    }

    return grants;
}

export function canAccessModule(
    product: Product,
    module: ProductModuleId,
    action: string,
    env: NodeJS.ProcessEnv = process.env,
): boolean {
    const grants = resolvePermissions(product, env);
    const g = grants.find((x) => x.module === module);
    return !!g && g.actions.includes(action);
}
