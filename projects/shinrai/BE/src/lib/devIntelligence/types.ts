/**
 * Phase 6 Wave 4 — Developer Intelligence types.
 * Intent Resolver produces recipe_id + tool requirements + context + metadata only.
 * Never inference · models · Spark · SIL · tool execution · scheduling.
 */

export type IntentId =
    | "intent.dev.explore"
    | "intent.dev.search"
    | "intent.dev.read_file"
    | "intent.dev.stat"
    | "intent.dev.diff"
    | "intent.dev.patch_preview"
    | "intent.dev.patch_apply"
    | "intent.dev.patch_rollback"
    | "intent.dev.git_status"
    | "intent.dev.git_log"
    | "intent.dev.git_branch"
    | "intent.dev.git_checkout"
    | "intent.dev.git_stage"
    | "intent.dev.git_commit"
    | "intent.dev.git_revert"
    | "intent.dev.diagnostics"
    | "intent.dev.build"
    | "intent.dev.test"
    | "intent.dev.terminal_readonly"
    | "intent.dev.terminal_exec"
    | "intent.dev.index";

export type IntentCategory =
    | "explore"
    | "search"
    | "read"
    | "diff"
    | "patch"
    | "git"
    | "diagnostics"
    | "build"
    | "test"
    | "terminal"
    | "index";

export type IntentDefinition = {
    intent_id: IntentId;
    category: IntentCategory;
    display_name: string;
    description: string;
    recipe_id: string;
    tool_ref: string;
    /** Deterministic pattern fragments (lowercase). */
    patterns: readonly string[];
    /** Optional regex sources (case-insensitive). */
    regexes?: readonly string[];
    /** Default arg keys expected for validation. */
    arg_keys: readonly string[];
};

export type WorkspaceContextInput = {
    workspace_id?: string | null;
    project_id?: string | null;
    workspace_root?: string | null;
    product?: string | null;
    locale?: string | null;
    path?: string | null;
    query?: string | null;
    cwd?: string | null;
    /** Desktop-owned recent history labels (suggestions / recovery). */
    recent?: readonly HistoryHint[];
};

export type HistoryHint = {
    category?: string;
    label?: string;
    value?: string;
    intent_id?: string;
    recipe_id?: string;
    tool_ref?: string;
};

export type ClassificationCandidate = {
    intent_id: IntentId;
    score: number;
    matched: string[];
};

export type ClassificationResult = {
    utterance: string;
    primary: ClassificationCandidate | null;
    candidates: ClassificationCandidate[];
    ambiguous: boolean;
    confidence: "high" | "medium" | "low" | "none";
};

export type ToolRequirement = {
    tool_ref: string;
    required: boolean;
    arg_keys: readonly string[];
};

export type ExecutionRequest = {
    /** Ready for POST /agent/dev/run — resolver does NOT execute. */
    project_id: string | null;
    recipe_ref: string;
    tool_ref: string;
    workspace_root: string | null;
    args: Record<string, unknown>;
    message: string;
    metadata: {
        intent_id: IntentId;
        wave: "p6-w4";
        confidence: ClassificationResult["confidence"];
        source: "intent_resolver";
        resolved_at: string;
        recovery?: string | null;
    };
};

export type ResolveResult = {
    ok: boolean;
    intent_id: IntentId | null;
    recipe_id: string | null;
    tool_requirements: ToolRequirement[];
    workspace_context: Record<string, unknown>;
    execution: ExecutionRequest | null;
    classification: ClassificationResult;
    validation: { ok: boolean; errors: string[] };
    events: DeveloperIntentEvent[];
    suggestions?: Suggestion[];
    recovery?: RecoveryPlan | null;
};

export type Suggestion = {
    intent_id: IntentId;
    recipe_id: string;
    tool_ref: string;
    reason: "history" | "capability" | "recovery";
    score: number;
    display_name: string;
};

export type RecoveryPlan = {
    reason: "ambiguous" | "low_confidence" | "unknown" | "validation_failed";
    actions: Array<"clarify" | "suggest" | "retry_with_context" | "fallback_explore">;
    fallback_intent_id: IntentId | null;
    message: string;
};

export type DeveloperIntentEvent = {
    type:
        | "developer_intent_classified"
        | "developer_intent_mapped"
        | "developer_intent_validated"
        | "developer_intent_resolved"
        | "developer_intent_ambiguous"
        | "developer_intent_recovered"
        | "developer_intent_failed";
    at: string;
    intent_id?: IntentId | null;
    recipe_id?: string | null;
    payload?: Record<string, unknown>;
};

export type CapabilitySnapshot = {
    wave: "p6-w4";
    execution: "local_sandbox";
    intents: Array<{
        intent_id: IntentId;
        category: IntentCategory;
        display_name: string;
        recipe_id: string;
        tool_ref: string;
    }>;
    recipes: string[];
    tools: string[];
};
