/**
 * Programme C — Factory Intelligence types.
 * Presentation + deterministic orchestration over Factory Runtime.
 */

export type FactoryRecipeId =
    | "factory.qa_v1"
    | "factory.review_v1"
    | "factory.search_v1"
    | "factory.report_v1"
    | "factory.compare_revision_v1";

export type FactoryRecipeDef = {
    recipe_id: FactoryRecipeId;
    version: string;
    display_name: string;
    description: string;
    requires: readonly ("case" | "job" | "verify_report" | "ir" | "catalog")[];
};

export type FactoryFolder =
    | "email"
    | "drawings"
    | "files"
    | "sketch"
    | "quotes"
    | "approvals"
    | "inbox"
    | "recent";

export type DrawingReviewStatus =
    | "not_started"
    | "in_review"
    | "needs_clarify"
    | "review_required"
    | "quote_ready"
    | "failed"
    | "unknown";

export type FactoryWorkspaceItem = {
    case_id: string;
    title: string;
    customer: string;
    tier: string;
    stage: string;
    folder: FactoryFolder;
    priority: string;
    job_id: string | null;
    review_status: DrawingReviewStatus;
    due: string;
    updated_at: string;
};

/** Job snapshot consumed from Factory Runtime (never parsed from CAD kernels here). */
export type JobSnapshot = {
    job_id: string;
    status: string;
    readiness: string;
    quote_ready: boolean;
    verify_report: Record<string, unknown> | null;
    clarify: Array<Record<string, unknown>>;
    errors: string[];
    ir_summary: {
        entity_count: number;
        feature_count: number;
        hole_count: number;
        revision: string | null;
        title: string | null;
    };
    artifact_state: Record<string, unknown> | null;
    pipeline_history: Array<{ stage: string; at: string; detail?: string }>;
    revisions: Array<{ revision: string; at: string; note?: string }>;
    annotations: FactoryAnnotation[];
    updated_at: string;
};

export type FactoryAnnotation = {
    annotation_id: string;
    job_id: string;
    kind: "note" | "dimension" | "tolerance" | "standard" | "bookmark" | "highlight";
    text: string;
    created_at: string;
    meta?: Record<string, unknown>;
};

export type QaFinding = {
    finding_id: string;
    category: "tolerance" | "dimension" | "standard" | "note" | "verify" | "clarify" | "readiness";
    severity: "info" | "warn" | "error";
    message: string;
    source: string;
};

export type FactoryReport = {
    report_id: string;
    kind: "qa" | "engineering" | "inspection" | "review_summary";
    case_id: string | null;
    job_id: string | null;
    title: string;
    markdown: string;
    created_at: string;
};

export type FactorySearchHit = {
    kind: "drawing" | "revision" | "qa" | "component" | "project";
    case_id: string | null;
    job_id: string | null;
    score: number;
    snippet: string;
    meta?: Record<string, unknown>;
};

export type FactoryMemory = {
    case_id: string;
    related_drawings: FactoryWorkspaceItem[];
    related_reports: FactoryReport[];
    previous_inspections: QaFinding[];
    workspace_context: Record<string, unknown>;
    engineering_references: string[];
};

export type PipelineStage =
    | "select_recipe"
    | "load_factory_runtime"
    | "run_recipe"
    | "persist_view"
    | "complete"
    | "failed"
    | "recovered";

export type PipelineTrace = {
    run_id: string;
    recipe_id: FactoryRecipeId;
    case_id: string | null;
    job_id: string | null;
    stages: Array<{ stage: PipelineStage; at: string; detail?: string }>;
    ok: boolean;
};
