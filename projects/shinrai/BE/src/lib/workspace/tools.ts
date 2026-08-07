/**
 * WR-6 Tool Registry + Capability Resolver + Permissions.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Closed deterministic catalogue aligned with SIL ToolPort allowlists.
 * Not a planner, plugin runtime, or marketplace.
 */
import type { Product } from "../product.ts";
import { WorkspaceError } from "./types.ts";
import { resolveRecipe, type RecipeDefinition } from "./recipes.ts";
import { planToolPortInvocation, rejectDirectMint } from "./toolPort.ts";

export type ToolCapabilityClass = "read" | "mint";

/** SIL ToolPort path (default) or Phase 6 Wave 1 Core-local sandbox. */
export type ToolExecutionClass = "toolport_sil_delegated" | "local_sandbox";

export type ToolCapability = {
    tool_ref: string;
    display_name: string;
    description: string;
    tool_class: ToolCapabilityClass;
    /** SIL / WR recipe id used for ToolPort planning or local_sandbox bookkeeping. */
    sil_recipe_id: string;
    products: readonly Product[];
    requires_toolport: boolean;
    /**
     * Default toolport_sil_delegated (WR-6).
     * local_sandbox = Phase 6 Wave 1 developer tools (no SIL/Spark; sandboxed Core FS).
     */
    execution: ToolExecutionClass;
};

/** Hard-forbidden: moat land/approve must stay on Core /agent/approve. */
const FORBIDDEN_TOOL_REFS = new Set([
    "shinrai_approve",
    "shinrai_land",
    "shinrai_send",
    "approve",
    "land",
    "action_execute",
    "moat_land",
]);

const ALL_PRODUCTS: readonly Product[] = ["corporate", "education", "factory"];

const SIL_DELEGATED: ToolExecutionClass = "toolport_sil_delegated";
const LOCAL_SANDBOX: ToolExecutionClass = "local_sandbox";

const CATALOGUE: readonly ToolCapability[] = [
    // ── SIL ToolPort read tools ───────────────────────────────────────────
    {
        tool_ref: "shinrai_files_read",
        display_name: "Files read",
        description: "Read files via SIL ToolPort (UNTRUSTED fence)",
        tool_class: "read",
        sil_recipe_id: "agent.tool_loop_v1",
        products: ALL_PRODUCTS,
        requires_toolport: true,
        execution: SIL_DELEGATED,
    },
    {
        tool_ref: "shinrai_brain_search",
        display_name: "Brain search",
        description: "GBrain search via SIL ToolPort",
        tool_class: "read",
        sil_recipe_id: "rag.hybrid_v1",
        products: ALL_PRODUCTS,
        requires_toolport: true,
        execution: SIL_DELEGATED,
    },
    {
        tool_ref: "shinrai_email_read",
        display_name: "Email read",
        description: "Read email via SIL ToolPort",
        tool_class: "read",
        sil_recipe_id: "agent.tool_loop_v1",
        products: ["corporate"],
        requires_toolport: true,
        execution: SIL_DELEGATED,
    },
    {
        tool_ref: "shinrai_calendar_read",
        display_name: "Calendar read",
        description: "Read calendar via SIL ToolPort",
        tool_class: "read",
        sil_recipe_id: "agent.tool_loop_v1",
        products: ["corporate"],
        requires_toolport: true,
        execution: SIL_DELEGATED,
    },
    // ── WR-5 recipe-aligned utility refs ──────────────────────────────────
    {
        tool_ref: "ocr",
        display_name: "OCR",
        description: "OCR via SIL ocr.extract_v1 (ToolPort-delegated)",
        tool_class: "read",
        sil_recipe_id: "ocr.extract_v1",
        products: ALL_PRODUCTS,
        requires_toolport: false,
        execution: SIL_DELEGATED,
    },
    {
        tool_ref: "product.ocr",
        display_name: "Product OCR",
        description: "Product OCR via SIL ocr.extract_v1",
        tool_class: "read",
        sil_recipe_id: "ocr.extract_v1",
        products: ALL_PRODUCTS,
        requires_toolport: false,
        execution: SIL_DELEGATED,
    },
    {
        tool_ref: "search",
        display_name: "Search",
        description: "Federated search via SIL search.federated_v1",
        tool_class: "read",
        sil_recipe_id: "search.federated_v1",
        products: ALL_PRODUCTS,
        requires_toolport: false,
        execution: SIL_DELEGATED,
    },
    {
        tool_ref: "omnisearch",
        display_name: "Omnisearch",
        description: "Federated omnisearch via SIL search.federated_v1",
        tool_class: "read",
        sil_recipe_id: "search.federated_v1",
        products: ALL_PRODUCTS,
        requires_toolport: false,
        execution: SIL_DELEGATED,
    },
    // ── SIL ToolPort mint tools (draft only — never land) ─────────────────
    {
        tool_ref: "shinrai_send_email",
        display_name: "Send email (mint)",
        description: "Mint email draft via SIL ToolPort; land is Core /agent/approve",
        tool_class: "mint",
        sil_recipe_id: "agent.tool_loop_v1",
        products: ["corporate"],
        requires_toolport: true,
        execution: SIL_DELEGATED,
    },
    {
        tool_ref: "shinrai_calendar_create",
        display_name: "Create calendar (mint)",
        description: "Mint calendar draft via SIL ToolPort",
        tool_class: "mint",
        sil_recipe_id: "agent.tool_loop_v1",
        products: ["corporate"],
        requires_toolport: true,
        execution: SIL_DELEGATED,
    },
    {
        tool_ref: "shinrai_meetings_minutes_writeback",
        display_name: "Meeting minutes writeback (mint)",
        description: "Mint minutes writeback via SIL ToolPort",
        tool_class: "mint",
        sil_recipe_id: "agent.tool_loop_v1",
        products: ["corporate"],
        requires_toolport: true,
        execution: SIL_DELEGATED,
    },
    {
        tool_ref: "shinrai_grading_draft",
        display_name: "Grading draft (mint)",
        description: "Mint grading draft via SIL ToolPort",
        tool_class: "mint",
        sil_recipe_id: "agent.tool_loop_v1",
        products: ["education"],
        requires_toolport: true,
        execution: SIL_DELEGATED,
    },
    {
        tool_ref: "shinrai_exams_draft",
        display_name: "Exams draft (mint)",
        description: "Mint exams draft via SIL ToolPort",
        tool_class: "mint",
        sil_recipe_id: "agent.tool_loop_v1",
        products: ["education"],
        requires_toolport: true,
        execution: SIL_DELEGATED,
    },
    // ── Phase 6 Wave 1 — Developer Foundation (local sandbox; no SIL/Spark) ─
    {
        tool_ref: "dev.fs_read",
        display_name: "Dev FS read",
        description: "Sandboxed file read (no shell, no traversal)",
        tool_class: "read",
        sil_recipe_id: "code.fs_read_v1",
        products: ALL_PRODUCTS,
        requires_toolport: false,
        execution: LOCAL_SANDBOX,
    },
    {
        tool_ref: "dev.fs_list",
        display_name: "Dev FS list",
        description: "Sandboxed directory list",
        tool_class: "read",
        sil_recipe_id: "code.explore_v1",
        products: ALL_PRODUCTS,
        requires_toolport: false,
        execution: LOCAL_SANDBOX,
    },
    {
        tool_ref: "dev.fs_stat",
        display_name: "Dev FS stat",
        description: "Sandboxed path stat",
        tool_class: "read",
        sil_recipe_id: "code.explore_v1",
        products: ALL_PRODUCTS,
        requires_toolport: false,
        execution: LOCAL_SANDBOX,
    },
    {
        tool_ref: "dev.explore",
        display_name: "Workspace explore",
        description: "Workspace explorer list (sandboxed)",
        tool_class: "read",
        sil_recipe_id: "code.explore_v1",
        products: ALL_PRODUCTS,
        requires_toolport: false,
        execution: LOCAL_SANDBOX,
    },
    {
        tool_ref: "dev.search",
        display_name: "Repository search",
        description: "Sandboxed repository text search (no shell)",
        tool_class: "read",
        sil_recipe_id: "code.search_v1",
        products: ALL_PRODUCTS,
        requires_toolport: false,
        execution: LOCAL_SANDBOX,
    },
    {
        tool_ref: "dev.diff",
        display_name: "Diff engine",
        description: "Unified diff preview (no apply, no git mutation)",
        tool_class: "read",
        sil_recipe_id: "code.diff_v1",
        products: ALL_PRODUCTS,
        requires_toolport: false,
        execution: LOCAL_SANDBOX,
    },
    {
        tool_ref: "dev.patch_preview",
        display_name: "Patch preview",
        description: "Generate unified patch preview (Wave 1 — never applies)",
        tool_class: "read",
        sil_recipe_id: "code.patch_preview_v1",
        products: ALL_PRODUCTS,
        requires_toolport: false,
        execution: LOCAL_SANDBOX,
    },
    {
        tool_ref: "dev.terminal_readonly",
        display_name: "Read-only terminal",
        description: "Virtual RO terminal (pwd/ls/cat/stat/find/grep) — no child_process",
        tool_class: "read",
        sil_recipe_id: "code.terminal_readonly_v1",
        products: ALL_PRODUCTS,
        requires_toolport: false,
        execution: LOCAL_SANDBOX,
    },
    {
        tool_ref: "dev.code_index",
        display_name: "Code index",
        description: "Lightweight path/extension inventory (no embeddings)",
        tool_class: "read",
        sil_recipe_id: "code.index_v1",
        products: ALL_PRODUCTS,
        requires_toolport: false,
        execution: LOCAL_SANDBOX,
    },
    // ── Phase 6 Wave 2 — Developer Actions (local sandbox) ────────────────
    {
        tool_ref: "dev.git_status",
        display_name: "Git status",
        description: "Sandboxed git status (no network)",
        tool_class: "read",
        sil_recipe_id: "code.git_status_v1",
        products: ALL_PRODUCTS,
        requires_toolport: false,
        execution: LOCAL_SANDBOX,
    },
    {
        tool_ref: "dev.git_log",
        display_name: "Git log",
        description: "Sandboxed git log",
        tool_class: "read",
        sil_recipe_id: "code.git_log_v1",
        products: ALL_PRODUCTS,
        requires_toolport: false,
        execution: LOCAL_SANDBOX,
    },
    {
        tool_ref: "dev.git_branch",
        display_name: "Git branch",
        description: "List/create branch (no push)",
        tool_class: "read",
        sil_recipe_id: "code.git_branch_v1",
        products: ALL_PRODUCTS,
        requires_toolport: false,
        execution: LOCAL_SANDBOX,
    },
    {
        tool_ref: "dev.git_checkout",
        display_name: "Git checkout",
        description: "Checkout/create branch locally",
        tool_class: "read",
        sil_recipe_id: "code.git_checkout_v1",
        products: ALL_PRODUCTS,
        requires_toolport: false,
        execution: LOCAL_SANDBOX,
    },
    {
        tool_ref: "dev.git_stage",
        display_name: "Git stage",
        description: "Stage paths (git add) inside jail",
        tool_class: "read",
        sil_recipe_id: "code.git_stage_v1",
        products: ALL_PRODUCTS,
        requires_toolport: false,
        execution: LOCAL_SANDBOX,
    },
    {
        tool_ref: "dev.git_commit",
        display_name: "Git commit",
        description: "Local commit only (no push)",
        tool_class: "read",
        sil_recipe_id: "code.git_commit_v1",
        products: ALL_PRODUCTS,
        requires_toolport: false,
        execution: LOCAL_SANDBOX,
    },
    {
        tool_ref: "dev.git_revert",
        display_name: "Git revert",
        description: "Local git revert --no-edit",
        tool_class: "read",
        sil_recipe_id: "code.git_revert_v1",
        products: ALL_PRODUCTS,
        requires_toolport: false,
        execution: LOCAL_SANDBOX,
    },
    {
        tool_ref: "dev.patch_apply",
        display_name: "Patch apply",
        description: "Apply previewed patch with rollback journal",
        tool_class: "read",
        sil_recipe_id: "code.patch_apply_v1",
        products: ALL_PRODUCTS,
        requires_toolport: false,
        execution: LOCAL_SANDBOX,
    },
    {
        tool_ref: "dev.patch_rollback",
        display_name: "Patch rollback",
        description: "Rollback a prior patch apply by rollback_id",
        tool_class: "read",
        sil_recipe_id: "code.patch_rollback_v1",
        products: ALL_PRODUCTS,
        requires_toolport: false,
        execution: LOCAL_SANDBOX,
    },
    {
        tool_ref: "dev.diagnostics",
        display_name: "Diagnostics",
        description: "Lint / typecheck / compile via allowlisted runners",
        tool_class: "read",
        sil_recipe_id: "code.diagnostics_v1",
        products: ALL_PRODUCTS,
        requires_toolport: false,
        execution: LOCAL_SANDBOX,
    },
    {
        tool_ref: "dev.build",
        display_name: "Build runner",
        description: "Project build (watch forbidden)",
        tool_class: "read",
        sil_recipe_id: "code.build_v1",
        products: ALL_PRODUCTS,
        requires_toolport: false,
        execution: LOCAL_SANDBOX,
    },
    {
        tool_ref: "dev.test",
        display_name: "Test runner",
        description: "Unit/integration/filtered tests (watch forbidden)",
        tool_class: "read",
        sil_recipe_id: "code.test_v1",
        products: ALL_PRODUCTS,
        requires_toolport: false,
        execution: LOCAL_SANDBOX,
    },
    {
        tool_ref: "dev.terminal_exec",
        display_name: "Terminal execute",
        description: "Allowlisted sandboxed process execution with timeout/limits",
        tool_class: "read",
        sil_recipe_id: "code.terminal_exec_v1",
        products: ALL_PRODUCTS,
        requires_toolport: false,
        execution: LOCAL_SANDBOX,
    },
];

const BY_REF = new Map<string, ToolCapability>(
    CATALOGUE.map((t) => [t.tool_ref, t]),
);

export function listTools(): ToolCapability[] {
    return [...CATALOGUE];
}

export function listToolsForProduct(product: Product): ToolCapability[] {
    return CATALOGUE.filter((t) => t.products.includes(product));
}

/** Resolve a tool_ref to a capability. Fail-closed on unknown/forbidden. */
export function resolveToolCapability(toolRef: string | null | undefined): ToolCapability {
    const id = (toolRef ?? "").trim();
    if (!id) {
        throw new WorkspaceError("tool_ref_required", "tool_ref required", 400);
    }
    if (FORBIDDEN_TOOL_REFS.has(id) || /land|approve/i.test(id)) {
        throw new WorkspaceError(
            "tool_forbidden",
            `tool_ref ${id} forbidden (moat land/approve is Core-only)`,
            403,
        );
    }
    const cap = BY_REF.get(id);
    if (!cap) {
        throw new WorkspaceError("tool_unknown", `unknown tool_ref: ${id}`, 404);
    }
    return cap;
}

export function isRegisteredToolRef(toolRef: string): boolean {
    return BY_REF.has(toolRef);
}

export type ToolPermissionContext = {
    product: Product;
    toolRef: string;
    args?: Record<string, unknown>;
};

/**
 * Authorize a tool invocation for a product. Never grants land/approve.
 * Returns the capability + SIL recipe used for ToolPort delegation.
 */
export function authorizeToolInvocation(ctx: ToolPermissionContext): {
    capability: ToolCapability;
    recipe: RecipeDefinition;
} {
    const capability = resolveToolCapability(ctx.toolRef);
    if (!capability.products.includes(ctx.product)) {
        throw new WorkspaceError(
            "tool_product_forbidden",
            `tool_ref ${capability.tool_ref} not allowed for product ${ctx.product}`,
            403,
        );
    }
    const args = ctx.args ?? {};
    for (const banned of [
        "token",
        "signature",
        "moat_token",
        "land",
        "approve",
        "spark",
        "gpu",
        "model",
        "llm",
        "hermes",
        "bypass_toolport",
    ]) {
        if (Object.prototype.hasOwnProperty.call(args, banned)) {
            throw new WorkspaceError(
                "tool_args_forbidden",
                `tool args must not include ${banned}`,
                400,
            );
        }
    }
    // Mint tools execute inside SIL ToolPort only; WR never lands/approves.
    if (capability.tool_class === "mint" && args.land === true) {
        rejectDirectMint();
    }
    const recipe = resolveRecipe(capability.sil_recipe_id);
    if (capability.execution === "local_sandbox") {
        if (recipe.execution !== "local_sandbox") {
            throw new WorkspaceError(
                "tool_recipe_mismatch",
                `local_sandbox tool ${capability.tool_ref} requires local_sandbox recipe`,
                500,
            );
        }
        planToolPortInvocation({
            kind: "local_sandbox",
            recipe,
            toolRef: capability.tool_ref,
        });
    } else {
        // ToolPort plan is mandatory — execution is sil_delegated only.
        planToolPortInvocation({
            kind: "sil_delegated",
            recipe,
            toolRef: capability.tool_ref,
        });
    }
    return { capability, recipe };
}

export function toolPublicJson(cap: ToolCapability): Record<string, unknown> {
    return {
        tool_ref: cap.tool_ref,
        display_name: cap.display_name,
        description: cap.description,
        tool_class: cap.tool_class,
        sil_recipe_id: cap.sil_recipe_id,
        products: [...cap.products],
        requires_toolport: cap.requires_toolport,
        execution: cap.execution,
    };
}

/** Strip inference / moat secrets from args before persistence. */
export function sanitizeToolArgs(args: Record<string, unknown> | null | undefined): Record<string, unknown> {
    if (!args || typeof args !== "object" || Array.isArray(args)) return {};
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(args)) {
        const key = k.toLowerCase();
        if (
            key.includes("token") ||
            key.includes("signature") ||
            key.includes("secret") ||
            key === "spark" ||
            key === "gpu" ||
            key === "model" ||
            key === "llm" ||
            key === "hermes" ||
            key === "land" ||
            key === "approve"
        ) {
            continue;
        }
        out[k] = v;
    }
    return out;
}
