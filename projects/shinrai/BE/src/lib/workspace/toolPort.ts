/**
 * WR-5 ToolPort bridge — Core orchestration seam only.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * ToolPort lives in SIL for inference/mint tools. Phase 6 Wave 1 adds an
 * additive local_sandbox plan for developer foundation tools (sandboxed Core
 * FS) — still planned/authorized through this seam; never bypasses Moat mint/land.
 */
import { WorkspaceError } from "./types.ts";
import type { RecipeDefinition } from "./recipes.ts";

export type ToolPortInvokeKind = "sil_delegated" | "local_sandbox";

export type ToolPortInvokeRequest = {
    kind: ToolPortInvokeKind;
    recipe: RecipeDefinition;
    toolRef?: string | null;
};

export type ToolPortInvokePlan = {
    kind: ToolPortInvokeKind;
    sil_recipe_id: string;
    requires_toolport: boolean;
    note: string;
};

/**
 * Plan ToolPort invocation for a recipe.
 * sil_delegated → SIL ToolPort owns execution.
 * local_sandbox → Core sandboxed developer tools (Wave 1); no Spark/SIL.
 */
export function planToolPortInvocation(req: ToolPortInvokeRequest): ToolPortInvokePlan {
    if (req.kind === "local_sandbox") {
        if (req.recipe.execution !== "local_sandbox") {
            throw new WorkspaceError(
                "toolport_local_mismatch",
                "local_sandbox ToolPort plan requires local_sandbox recipe",
                403,
            );
        }
        return {
            kind: "local_sandbox",
            sil_recipe_id: req.recipe.sil_recipe_id,
            requires_toolport: false,
            note: "Phase 6 Wave 1 local sandbox — ToolPort-authorized; Core FS jail; no SIL/Spark",
        };
    }
    if (req.kind !== "sil_delegated") {
        throw new WorkspaceError(
            "toolport_bypass_forbidden",
            "Workspace Runtime must not invoke tools outside ToolPort plan",
            403,
        );
    }
    if (req.recipe.execution === "local_sandbox") {
        throw new WorkspaceError(
            "toolport_local_mismatch",
            "local_sandbox recipe cannot use sil_delegated ToolPort plan",
            403,
        );
    }
    return {
        kind: "sil_delegated",
        sil_recipe_id: req.recipe.sil_recipe_id,
        requires_toolport: req.recipe.requires_toolport,
        note: req.recipe.requires_toolport
            ? "tools execute inside SIL ToolPort during recipe run"
            : "no Core-side tool execution; SIL recipe owns compute path",
    };
}

/** Explicit reject for any attempt to mint/approve from WR. */
export function rejectDirectMint(): never {
    throw new WorkspaceError(
        "toolport_bypass_forbidden",
        "moat mint/land remains Core /agent/approve; WR must not mint",
        403,
    );
}
