/**
 * WR-5 Recipe Registry + Resolver + Validation.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Closed deterministic catalogue aligned with SIL static recipes.
 * Phase 6 Wave 1 adds local_sandbox developer recipes (no SIL/Spark).
 * Never invents DAGs, never selects models, never calls Spark.
 */
import { WorkspaceError } from "./types.ts";

/** Closed recipe ids (SIL catalogue + Phase 6 Wave 1 local_sandbox). */
export type RegisteredRecipeId =
    | "chat.simple"
    | "rag.hybrid_v1"
    | "ocr.extract_v1"
    | "search.federated_v1"
    | "agent.tool_loop_v1"
    | "doc.qa_v1"
    | "code.fs_read_v1"
    | "code.explore_v1"
    | "code.search_v1"
    | "code.diff_v1"
    | "code.patch_preview_v1"
    | "code.terminal_readonly_v1"
    | "code.index_v1"
    | "code.git_status_v1"
    | "code.git_log_v1"
    | "code.git_branch_v1"
    | "code.git_checkout_v1"
    | "code.git_stage_v1"
    | "code.git_commit_v1"
    | "code.git_revert_v1"
    | "code.patch_apply_v1"
    | "code.patch_rollback_v1"
    | "code.diagnostics_v1"
    | "code.build_v1"
    | "code.test_v1"
    | "code.terminal_exec_v1";

export type RecipeExecutionClass = "sil" | "local_sandbox";

export type RecipeDefinition = {
    recipe_id: RegisteredRecipeId;
    version: string;
    /** SIL catalogue id, or local bookkeeping id for local_sandbox recipes. */
    sil_recipe_id: string;
    display_name: string;
    description: string;
    /** When true, tools run inside SIL ToolPort — WR must not bypass. */
    requires_toolport: boolean;
    /** Optional tool_ref allowlist for task.tool_ref validation. */
    allowed_tool_refs: readonly string[];
    execution: RecipeExecutionClass;
};

const CATALOGUE: readonly RecipeDefinition[] = [
    {
        recipe_id: "chat.simple",
        version: "1",
        sil_recipe_id: "chat.simple",
        display_name: "Simple chat",
        description: "Deterministic SIL chat.simple recipe",
        requires_toolport: false,
        allowed_tool_refs: [],
        execution: "sil",
    },
    {
        recipe_id: "rag.hybrid_v1",
        version: "1",
        sil_recipe_id: "rag.hybrid_v1",
        display_name: "Hybrid RAG",
        description: "Deterministic SIL rag.hybrid_v1 recipe",
        requires_toolport: false,
        allowed_tool_refs: [],
        execution: "sil",
    },
    {
        recipe_id: "ocr.extract_v1",
        version: "1",
        sil_recipe_id: "ocr.extract_v1",
        display_name: "OCR extract",
        description: "Deterministic SIL ocr.extract_v1 recipe (product OCR via SIL)",
        requires_toolport: false,
        allowed_tool_refs: ["ocr", "product.ocr"],
        execution: "sil",
    },
    {
        recipe_id: "search.federated_v1",
        version: "1",
        sil_recipe_id: "search.federated_v1",
        display_name: "Federated search",
        description: "Deterministic SIL search.federated_v1 recipe",
        requires_toolport: false,
        allowed_tool_refs: ["search", "omnisearch"],
        execution: "sil",
    },
    {
        recipe_id: "agent.tool_loop_v1",
        version: "1",
        sil_recipe_id: "agent.tool_loop_v1",
        display_name: "Agent tool loop",
        description: "SIL agent.tool_loop_v1 — ToolPort mint/read inside SIL only",
        requires_toolport: true,
        allowed_tool_refs: ["*"],
        execution: "sil",
    },
    {
        recipe_id: "doc.qa_v1",
        version: "1",
        sil_recipe_id: "doc.qa_v1",
        display_name: "Document QA",
        description: "Deterministic SIL doc.qa_v1 recipe",
        requires_toolport: false,
        allowed_tool_refs: [],
        execution: "sil",
    },
    // ── Phase 6 Wave 1 — Developer Foundation (deterministic local_sandbox) ─
    {
        recipe_id: "code.fs_read_v1",
        version: "1",
        sil_recipe_id: "code.fs_read_v1",
        display_name: "Code FS read",
        description: "Sandboxed filesystem read via Tool Runtime local_sandbox",
        requires_toolport: false,
        allowed_tool_refs: ["dev.fs_read"],
        execution: "local_sandbox",
    },
    {
        recipe_id: "code.explore_v1",
        version: "1",
        sil_recipe_id: "code.explore_v1",
        display_name: "Workspace explore",
        description: "Workspace explorer list/stat via local_sandbox",
        requires_toolport: false,
        allowed_tool_refs: ["dev.explore", "dev.fs_list", "dev.fs_stat"],
        execution: "local_sandbox",
    },
    {
        recipe_id: "code.search_v1",
        version: "1",
        sil_recipe_id: "code.search_v1",
        display_name: "Repository search",
        description: "Sandboxed repository search (no shell)",
        requires_toolport: false,
        allowed_tool_refs: ["dev.search"],
        execution: "local_sandbox",
    },
    {
        recipe_id: "code.diff_v1",
        version: "1",
        sil_recipe_id: "code.diff_v1",
        display_name: "Diff engine",
        description: "Unified diff preview (no git mutation)",
        requires_toolport: false,
        allowed_tool_refs: ["dev.diff"],
        execution: "local_sandbox",
    },
    {
        recipe_id: "code.patch_preview_v1",
        version: "1",
        sil_recipe_id: "code.patch_preview_v1",
        display_name: "Patch preview",
        description: "Generate patch preview — Wave 1 never applies",
        requires_toolport: false,
        allowed_tool_refs: ["dev.patch_preview"],
        execution: "local_sandbox",
    },
    {
        recipe_id: "code.terminal_readonly_v1",
        version: "1",
        sil_recipe_id: "code.terminal_readonly_v1",
        display_name: "Read-only terminal",
        description: "Virtual RO terminal — no child_process / no git mutation",
        requires_toolport: false,
        allowed_tool_refs: ["dev.terminal_readonly"],
        execution: "local_sandbox",
    },
    {
        recipe_id: "code.index_v1",
        version: "1",
        sil_recipe_id: "code.index_v1",
        display_name: "Code index",
        description: "Lightweight code path index (no embeddings)",
        requires_toolport: false,
        allowed_tool_refs: ["dev.code_index"],
        execution: "local_sandbox",
    },
    // ── Phase 6 Wave 2 — Developer Actions ────────────────────────────────
    {
        recipe_id: "code.git_status_v1",
        version: "1",
        sil_recipe_id: "code.git_status_v1",
        display_name: "Git status",
        description: "Sandboxed git status",
        requires_toolport: false,
        allowed_tool_refs: ["dev.git_status"],
        execution: "local_sandbox",
    },
    {
        recipe_id: "code.git_log_v1",
        version: "1",
        sil_recipe_id: "code.git_log_v1",
        display_name: "Git log",
        description: "Sandboxed git log",
        requires_toolport: false,
        allowed_tool_refs: ["dev.git_log"],
        execution: "local_sandbox",
    },
    {
        recipe_id: "code.git_branch_v1",
        version: "1",
        sil_recipe_id: "code.git_branch_v1",
        display_name: "Git branch",
        description: "List/create branch locally",
        requires_toolport: false,
        allowed_tool_refs: ["dev.git_branch"],
        execution: "local_sandbox",
    },
    {
        recipe_id: "code.git_checkout_v1",
        version: "1",
        sil_recipe_id: "code.git_checkout_v1",
        display_name: "Git checkout",
        description: "Checkout branch locally",
        requires_toolport: false,
        allowed_tool_refs: ["dev.git_checkout"],
        execution: "local_sandbox",
    },
    {
        recipe_id: "code.git_stage_v1",
        version: "1",
        sil_recipe_id: "code.git_stage_v1",
        display_name: "Git stage",
        description: "Stage paths inside jail",
        requires_toolport: false,
        allowed_tool_refs: ["dev.git_stage"],
        execution: "local_sandbox",
    },
    {
        recipe_id: "code.git_commit_v1",
        version: "1",
        sil_recipe_id: "code.git_commit_v1",
        display_name: "Git commit",
        description: "Local commit (no push)",
        requires_toolport: false,
        allowed_tool_refs: ["dev.git_commit"],
        execution: "local_sandbox",
    },
    {
        recipe_id: "code.git_revert_v1",
        version: "1",
        sil_recipe_id: "code.git_revert_v1",
        display_name: "Git revert",
        description: "Local revert",
        requires_toolport: false,
        allowed_tool_refs: ["dev.git_revert"],
        execution: "local_sandbox",
    },
    {
        recipe_id: "code.patch_apply_v1",
        version: "1",
        sil_recipe_id: "code.patch_apply_v1",
        display_name: "Patch apply",
        description: "Apply patch with rollback journal",
        requires_toolport: false,
        allowed_tool_refs: ["dev.patch_apply"],
        execution: "local_sandbox",
    },
    {
        recipe_id: "code.patch_rollback_v1",
        version: "1",
        sil_recipe_id: "code.patch_rollback_v1",
        display_name: "Patch rollback",
        description: "Rollback prior patch apply",
        requires_toolport: false,
        allowed_tool_refs: ["dev.patch_rollback"],
        execution: "local_sandbox",
    },
    {
        recipe_id: "code.diagnostics_v1",
        version: "1",
        sil_recipe_id: "code.diagnostics_v1",
        display_name: "Diagnostics",
        description: "Lint/typecheck/compile",
        requires_toolport: false,
        allowed_tool_refs: ["dev.diagnostics"],
        execution: "local_sandbox",
    },
    {
        recipe_id: "code.build_v1",
        version: "1",
        sil_recipe_id: "code.build_v1",
        display_name: "Build",
        description: "Project build runner",
        requires_toolport: false,
        allowed_tool_refs: ["dev.build"],
        execution: "local_sandbox",
    },
    {
        recipe_id: "code.test_v1",
        version: "1",
        sil_recipe_id: "code.test_v1",
        display_name: "Test",
        description: "Test runner (watch disabled)",
        requires_toolport: false,
        allowed_tool_refs: ["dev.test"],
        execution: "local_sandbox",
    },
    {
        recipe_id: "code.terminal_exec_v1",
        version: "1",
        sil_recipe_id: "code.terminal_exec_v1",
        display_name: "Terminal execute",
        description: "Allowlisted sandboxed process execution",
        requires_toolport: false,
        allowed_tool_refs: ["dev.terminal_exec"],
        execution: "local_sandbox",
    },
];

const BY_ID = new Map<string, RecipeDefinition>(
    CATALOGUE.map((r) => [r.recipe_id, r]),
);

export function listRecipes(): RecipeDefinition[] {
    return [...CATALOGUE];
}

export function resolveRecipe(recipeRef: string | null | undefined): RecipeDefinition {
    const id = (recipeRef ?? "").trim();
    if (!id) {
        throw new WorkspaceError("recipe_required", "recipe_ref required", 400);
    }
    const def = BY_ID.get(id);
    if (!def) {
        throw new WorkspaceError("recipe_unknown", `unknown recipe: ${id}`, 404);
    }
    return def;
}

export function isRegisteredRecipeId(id: string): id is RegisteredRecipeId {
    return BY_ID.has(id);
}

export type RecipeValidationInput = {
    recipeRef: string | null | undefined;
    toolRef?: string | null;
    agentId?: string | null;
    message?: string | null;
    metadata?: Record<string, unknown>;
};

export type RecipeValidationResult = {
    ok: true;
    recipe: RecipeDefinition;
    message: string;
};

/**
 * Validate a task is eligible to run a deterministic recipe.
 * Fail-closed on unknown recipes, ToolPort bypass, or empty message.
 */
export function validateRecipeRequest(input: RecipeValidationInput): RecipeValidationResult {
    const recipe = resolveRecipe(input.recipeRef);
    const message = (input.message ?? "").trim();
    if (!message) {
        throw new WorkspaceError("invalid_message", "recipe message required", 400);
    }
    const toolRef = (input.toolRef ?? "").trim();
    if (toolRef) {
        const allow = recipe.allowed_tool_refs;
        const ok =
            allow.includes("*") ||
            allow.length === 0 ||
            allow.includes(toolRef);
        if (!ok) {
            throw new WorkspaceError(
                "tool_ref_forbidden",
                `tool_ref ${toolRef} not allowed for ${recipe.recipe_id}`,
                409,
            );
        }
    } else if (recipe.execution === "local_sandbox") {
        throw new WorkspaceError(
            "tool_ref_required",
            `local_sandbox recipe ${recipe.recipe_id} requires tool_ref`,
            400,
        );
    }
    // Reject metadata that tries to select models / Spark / bypass ToolPort.
    const meta = input.metadata ?? {};
    for (const banned of [
        "model",
        "spark",
        "gpu",
        "llm",
        "bypass_toolport",
        "direct_spark",
        "hermes",
    ]) {
        if (Object.prototype.hasOwnProperty.call(meta, banned)) {
            throw new WorkspaceError(
                "invalid_metadata",
                `recipe metadata must not include ${banned}`,
                400,
            );
        }
    }
    return { ok: true, recipe, message };
}

export function recipePublicJson(def: RecipeDefinition): Record<string, unknown> {
    return {
        recipe_id: def.recipe_id,
        version: def.version,
        sil_recipe_id: def.sil_recipe_id,
        display_name: def.display_name,
        description: def.description,
        requires_toolport: def.requires_toolport,
        allowed_tool_refs: [...def.allowed_tool_refs],
        execution: def.execution,
    };
}
