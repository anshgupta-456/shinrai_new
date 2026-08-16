/**
 * WR-1 Workspace Lifecycle types.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * States: `idle` collapsed into `open` (WR-1 brief §5.1 allowance) — `open`
 * means bound and usable with no active workspace session; `running` means at
 * least one active session.
 */

/** Canonical WR-1 lifecycle states (no extras). */
export type WorkspaceState =
    | "creating"
    | "open"
    | "running"
    | "suspended"
    | "restoring"
    | "closing"
    | "closed"
    | "destroying"
    | "destroyed"
    | "failed";

export const WORKSPACE_STATES: readonly WorkspaceState[] = [
    "creating",
    "open",
    "running",
    "suspended",
    "restoring",
    "closing",
    "closed",
    "destroying",
    "destroyed",
    "failed",
] as const;

export type WorkspaceRow = {
    workspace_id: string;
    tenant_id: string;
    product: string;
    owner_principal_id: string;
    title: string;
    labels_json: string;
    state: WorkspaceState;
    default_project_id: string | null;
    checkpoint_ref: string | null;
    checkpoint_json: string | null;
    created_at: string;
    updated_at: string;
    closed_at: string | null;
    destroyed_at: string | null;
    fail_reason: string | null;
};

export type WorkspaceProjectRow = {
    project_id: string;
    workspace_id: string;
    tenant_id: string;
    product: string;
    name: string;
    created_at: string;
    /** WR-2 lifecycle (defaults to active for legacy rows). */
    state: ProjectState;
    owner_principal_id: string;
    metadata_json: string;
    labels_json: string;
    updated_at: string;
    archived_at: string | null;
    destroyed_at: string | null;
};

/** WR-2 project lifecycle states (workspace lifecycle stays WR-1). */
export type ProjectState =
    | "creating"
    | "active"
    | "archived"
    | "restoring"
    | "destroyed";

export const PROJECT_STATES: readonly ProjectState[] = [
    "creating",
    "active",
    "archived",
    "restoring",
    "destroyed",
] as const;

export type WorkspaceSessionRow = {
    session_id: string;
    workspace_id: string;
    tenant_id: string;
    product: string;
    principal_id: string;
    created_at: string;
    expires_at: string;
    invalidated_at: string | null;
};

/** Artifact reference kinds — references only; no payload duplication. */
export type ArtifactKind =
    | "document"
    | "cad"
    | "meeting_transcript"
    | "knowledge_entry"
    | "memory_id";

export const ARTIFACT_KINDS: readonly ArtifactKind[] = [
    "document",
    "cad",
    "meeting_transcript",
    "knowledge_entry",
    "memory_id",
] as const;

/** Deterministic relationship edge labels — closed set. */
export type RelationshipType =
    | "contains"
    | "references"
    | "produced_by"
    | "derived_from"
    | "related_to"
    | "meeting_output"
    | "factory_output";

export const RELATIONSHIP_TYPES: readonly RelationshipType[] = [
    "contains",
    "references",
    "produced_by",
    "derived_from",
    "related_to",
    "meeting_output",
    "factory_output",
] as const;

/** Graph node kinds for relationship endpoints. */
export type GraphNodeKind = "workspace" | "project" | "artifact" | "agent";

export type ArtifactRefRow = {
    artifact_ref_id: string;
    tenant_id: string;
    product: string;
    workspace_id: string;
    project_id: string;
    kind: ArtifactKind;
    external_id: string;
    label: string;
    metadata_json: string;
    created_at: string;
    detached_at: string | null;
};

export type RelationshipRow = {
    relationship_id: string;
    tenant_id: string;
    product: string;
    workspace_id: string;
    project_id: string;
    rel_type: RelationshipType;
    from_kind: GraphNodeKind;
    from_id: string;
    to_kind: GraphNodeKind;
    to_id: string;
    created_at: string;
    removed_at: string | null;
};

/** WR-3 persistent agent lifecycle states. */
export type AgentState =
    | "creating"
    | "idle"
    | "running"
    | "paused"
    | "checkpointing"
    | "restoring"
    | "completed"
    | "cancelled"
    | "failed"
    | "destroyed";

export const AGENT_STATES: readonly AgentState[] = [
    "creating",
    "idle",
    "running",
    "paused",
    "checkpointing",
    "restoring",
    "completed",
    "cancelled",
    "failed",
    "destroyed",
] as const;

export type AgentRow = {
    agent_id: string;
    workspace_id: string;
    project_id: string;
    tenant_id: string;
    product: string;
    owner_principal_id: string;
    display_name: string;
    description: string;
    labels_json: string;
    metadata_json: string;
    state: AgentState;
    config_json: string;
    last_activity_at: string | null;
    execution_pointer: string | null;
    fail_reason: string | null;
    created_at: string;
    updated_at: string;
    destroyed_at: string | null;
};

export type AgentSessionRow = {
    session_id: string;
    agent_id: string;
    workspace_id: string;
    project_id: string;
    tenant_id: string;
    product: string;
    principal_id: string;
    created_at: string;
    detached_at: string | null;
};

export type AgentCheckpointRow = {
    checkpoint_id: string;
    agent_id: string;
    workspace_id: string;
    project_id: string;
    tenant_id: string;
    product: string;
    /** Orchestration-only payload (no Spark/GPU/LLM/tool state). */
    payload_json: string;
    created_at: string;
};

/** WR-4 workspace scheduler task states (orchestration only). */
export type TaskState =
    | "queued"
    | "waiting"
    | "running"
    | "paused"
    | "retry_wait"
    | "completed"
    | "cancelled"
    | "failed";

export const TASK_STATES: readonly TaskState[] = [
    "queued",
    "waiting",
    "running",
    "paused",
    "retry_wait",
    "completed",
    "cancelled",
    "failed",
] as const;

/** Orchestration task metadata — never holds inference / Spark / GPU state. */
export type TaskRow = {
    task_id: string;
    workspace_id: string;
    project_id: string;
    agent_id: string | null;
    tenant_id: string;
    product: string;
    owner_principal_id: string;
    display_name: string;
    /** Static recipe reference id (not a SIL run). */
    recipe_ref: string | null;
    /** Tool reference id (metadata only — WR does not execute tools). */
    tool_ref: string | null;
    state: TaskState;
    /** Higher = earlier in the priority queue. */
    priority: number;
    background: number;
    retry_count: number;
    max_retries: number;
    retry_reason: string | null;
    backoff_until: string | null;
    backoff_json: string;
    metadata_json: string;
    labels_json: string;
    last_activity_at: string | null;
    fail_reason: string | null;
    created_at: string;
    updated_at: string;
    completed_at: string | null;
    cancelled_at: string | null;
};

export type TaskDependencyRow = {
    dependency_id: string;
    tenant_id: string;
    product: string;
    workspace_id: string;
    project_id: string;
    task_id: string;
    depends_on_task_id: string;
    created_at: string;
};

/** Per-workspace orchestration scheduler control plane (not Spark). */
export type SchedulerStateRow = {
    workspace_id: string;
    tenant_id: string;
    product: string;
    paused: number;
    last_tick_at: string | null;
    metadata_json: string;
    updated_at: string;
};

export type WorkspaceEventType =
    | "workspace_created"
    | "workspace_opened"
    | "workspace_closed"
    | "workspace_paused"
    | "workspace_resumed"
    | "workspace_destroyed"
    | "workspace_failed"
    // WR-2 additive
    | "project_created"
    | "project_updated"
    | "project_archived"
    | "project_restored"
    | "project_deleted"
    | "artifact_attached"
    | "artifact_detached"
    | "relationship_created"
    | "relationship_removed"
    // WR-3 additive
    | "agent_created"
    | "agent_started"
    | "agent_paused"
    | "agent_resumed"
    | "agent_checkpointed"
    | "agent_restored"
    | "agent_cancelled"
    | "agent_completed"
    | "agent_failed"
    | "agent_destroyed"
    // WR-4 additive
    | "task_created"
    | "task_started"
    | "task_waiting"
    | "task_retry"
    | "task_paused"
    | "task_resumed"
    | "task_completed"
    | "task_cancelled"
    | "task_failed"
    // WR-5 additive
    | "recipe_validated"
    | "recipe_started"
    | "recipe_progress"
    | "recipe_completed"
    | "recipe_failed"
    | "recipe_cancelled"
    // WR-6 additive
    | "tool_invocation_authorized"
    | "tool_invocation_started"
    | "tool_invocation_progress"
    | "tool_invocation_completed"
    | "tool_invocation_failed"
    | "tool_invocation_cancelled"
    // WR-7 additive
    | "pipeline_started"
    | "pipeline_progress"
    | "pipeline_stage"
    | "pipeline_completed"
    | "pipeline_failed"
    | "pipeline_cancelled"
    // WR-8 additive
    | "coordinator_created"
    | "coordinator_started"
    | "worker_assigned"
    | "worker_unassigned"
    | "coordination_started"
    | "coordination_completed"
    | "coordination_failed"
    | "coordination_cancelled";

/** WR-5 recipe run lifecycle (orchestration metadata only). */
export type RecipeRunState =
    | "pending"
    | "validating"
    | "running"
    | "completed"
    | "failed"
    | "cancelled";

export const RECIPE_RUN_STATES: readonly RecipeRunState[] = [
    "pending",
    "validating",
    "running",
    "completed",
    "failed",
    "cancelled",
] as const;

export type RecipeRunRow = {
    run_id: string;
    task_id: string;
    workspace_id: string;
    project_id: string;
    agent_id: string | null;
    tenant_id: string;
    product: string;
    recipe_id: string;
    recipe_version: string;
    state: RecipeRunState;
    sil_run_id: string | null;
    progress_json: string;
    result_json: string;
    fail_reason: string | null;
    created_at: string;
    updated_at: string;
    completed_at: string | null;
};

export type WorkspaceEventRecord = {
    event_id: string;
    workspace_id: string;
    tenant_id: string;
    product: string;
    type: WorkspaceEventType;
    seq: number;
    ts: string;
    payload_json: string;
};

export class WorkspaceError extends Error {
    readonly code: string;
    readonly httpStatus: number;

    constructor(code: string, message: string, httpStatus = 400) {
        super(message);
        this.name = "WorkspaceError";
        this.code = code;
        this.httpStatus = httpStatus;
    }
}

export class IllegalTransitionError extends WorkspaceError {
    constructor(from: WorkspaceState | ProjectState, to: WorkspaceState | ProjectState) {
        super(
            "illegal_transition",
            `illegal workspace transition: ${from} → ${to}`,
            409,
        );
        this.name = "IllegalTransitionError";
    }
}

export class IllegalProjectTransitionError extends WorkspaceError {
    constructor(from: ProjectState, to: ProjectState) {
        super(
            "illegal_project_transition",
            `illegal project transition: ${from} → ${to}`,
            409,
        );
        this.name = "IllegalProjectTransitionError";
    }
}

export class IllegalAgentTransitionError extends WorkspaceError {
    constructor(from: AgentState, to: AgentState) {
        super(
            "illegal_agent_transition",
            `illegal agent transition: ${from} → ${to}`,
            409,
        );
        this.name = "IllegalAgentTransitionError";
    }
}

export class IllegalTaskTransitionError extends WorkspaceError {
    constructor(from: TaskState, to: TaskState) {
        super(
            "illegal_task_transition",
            `illegal task transition: ${from} → ${to}`,
            409,
        );
        this.name = "IllegalTaskTransitionError";
    }
}

export class IllegalRecipeRunTransitionError extends WorkspaceError {
    constructor(from: RecipeRunState, to: RecipeRunState) {
        super(
            "illegal_recipe_run_transition",
            `illegal recipe run transition: ${from} → ${to}`,
            409,
        );
        this.name = "IllegalRecipeRunTransitionError";
    }
}

/** WR-6 tool invocation lifecycle (ToolPort-delegated only). */
export type ToolInvocationState =
    | "pending"
    | "authorizing"
    | "running"
    | "completed"
    | "failed"
    | "cancelled";

export const TOOL_INVOCATION_STATES: readonly ToolInvocationState[] = [
    "pending",
    "authorizing",
    "running",
    "completed",
    "failed",
    "cancelled",
] as const;

export type ToolInvocationRow = {
    invocation_id: string;
    workspace_id: string;
    project_id: string;
    tenant_id: string;
    product: string;
    tool_ref: string;
    tool_class: string;
    recipe_run_id: string | null;
    task_id: string | null;
    agent_id: string | null;
    state: ToolInvocationState;
    sil_run_id: string | null;
    sil_recipe_id: string;
    args_json: string;
    progress_json: string;
    result_json: string;
    fail_reason: string | null;
    requested_by: string;
    created_at: string;
    updated_at: string;
    completed_at: string | null;
};

export type ToolAuditRow = {
    audit_id: string;
    invocation_id: string;
    workspace_id: string;
    tenant_id: string;
    product: string;
    action: string;
    from_state: string | null;
    to_state: string | null;
    principal_id: string;
    detail_json: string;
    created_at: string;
};

export class IllegalToolInvocationTransitionError extends WorkspaceError {
    constructor(from: ToolInvocationState, to: ToolInvocationState) {
        super(
            "illegal_tool_invocation_transition",
            `illegal tool invocation transition: ${from} → ${to}`,
            409,
        );
        this.name = "IllegalToolInvocationTransitionError";
    }
}

/** WR-7 execution pipeline lifecycle (orchestration chain only). */
export type PipelineState =
    | "pending"
    | "scheduling"
    | "recipe"
    | "tools"
    | "completing"
    | "completed"
    | "failed"
    | "cancelled";

export const PIPELINE_STATES: readonly PipelineState[] = [
    "pending",
    "scheduling",
    "recipe",
    "tools",
    "completing",
    "completed",
    "failed",
    "cancelled",
] as const;

export type PipelineRow = {
    pipeline_id: string;
    task_id: string;
    workspace_id: string;
    project_id: string;
    tenant_id: string;
    product: string;
    agent_id: string | null;
    state: PipelineState;
    recipe_run_id: string | null;
    tool_invocation_id: string | null;
    sil_run_id: string | null;
    context_json: string;
    progress_json: string;
    result_json: string;
    fail_reason: string | null;
    requested_by: string;
    created_at: string;
    updated_at: string;
    completed_at: string | null;
};

export type PipelineAuditRow = {
    audit_id: string;
    pipeline_id: string;
    workspace_id: string;
    tenant_id: string;
    product: string;
    action: string;
    from_state: string | null;
    to_state: string | null;
    principal_id: string;
    detail_json: string;
    created_at: string;
};

export class IllegalPipelineTransitionError extends WorkspaceError {
    constructor(from: PipelineState, to: PipelineState) {
        super(
            "illegal_pipeline_transition",
            `illegal pipeline transition: ${from} → ${to}`,
            409,
        );
        this.name = "IllegalPipelineTransitionError";
    }
}

/** WR-8 multi-agent coordinator lifecycle (orchestration only). */
export type CoordinatorState =
    | "creating"
    | "idle"
    | "coordinating"
    | "paused"
    | "completed"
    | "cancelled"
    | "failed"
    | "destroyed";

export const COORDINATOR_STATES: readonly CoordinatorState[] = [
    "creating",
    "idle",
    "coordinating",
    "paused",
    "completed",
    "cancelled",
    "failed",
    "destroyed",
] as const;

export type CoordinatorRow = {
    coordinator_id: string;
    workspace_id: string;
    tenant_id: string;
    product: string;
    owner_principal_id: string;
    display_name: string;
    description: string;
    state: CoordinatorState;
    active_session_id: string | null;
    metadata_json: string;
    fail_reason: string | null;
    created_at: string;
    updated_at: string;
    destroyed_at: string | null;
};

export type CoordinationSessionRow = {
    session_id: string;
    coordinator_id: string;
    workspace_id: string;
    tenant_id: string;
    product: string;
    state: string;
    metadata_json: string;
    created_at: string;
    closed_at: string | null;
};

export type CoordinationMemberRow = {
    member_id: string;
    session_id: string;
    coordinator_id: string;
    agent_id: string;
    workspace_id: string;
    tenant_id: string;
    product: string;
    role: string;
    assigned_at: string;
    unassigned_at: string | null;
};

export type AssignmentKind = "task" | "project" | "recipe";

export type AssignmentState =
    | "pending"
    | "dispatched"
    | "running"
    | "completed"
    | "failed"
    | "cancelled";

export const ASSIGNMENT_STATES: readonly AssignmentState[] = [
    "pending",
    "dispatched",
    "running",
    "completed",
    "failed",
    "cancelled",
] as const;

export type AssignmentRow = {
    assignment_id: string;
    coordinator_id: string;
    session_id: string;
    agent_id: string;
    workspace_id: string;
    project_id: string;
    tenant_id: string;
    product: string;
    kind: AssignmentKind;
    task_id: string | null;
    recipe_ref: string | null;
    tool_ref: string | null;
    pipeline_id: string | null;
    state: AssignmentState;
    result_ref_json: string;
    metadata_json: string;
    fail_reason: string | null;
    created_at: string;
    updated_at: string;
    completed_at: string | null;
};

export type CoordinationAuditRow = {
    audit_id: string;
    coordinator_id: string;
    workspace_id: string;
    tenant_id: string;
    product: string;
    action: string;
    from_state: string | null;
    to_state: string | null;
    principal_id: string;
    detail_json: string;
    created_at: string;
};

export class IllegalCoordinatorTransitionError extends WorkspaceError {
    constructor(from: CoordinatorState, to: CoordinatorState) {
        super(
            "illegal_coordinator_transition",
            `illegal coordinator transition: ${from} → ${to}`,
            409,
        );
        this.name = "IllegalCoordinatorTransitionError";
    }
}
