/**
 * Programme D — Brain Intelligence types.
 * Presentation + deterministic orchestration over GBrain / MemoryPort seams.
 * Stores references only — never embeddings or a second vector index.
 */

export type BrainRecipeId =
    | "brain.search_v1"
    | "brain.related_v1"
    | "brain.summary_v1"
    | "brain.workspace_context_v1"
    | "brain.references_v1";

export type BrainRecipeDef = {
    recipe_id: BrainRecipeId;
    version: string;
    display_name: string;
    description: string;
    requires: readonly ("query" | "knowledge" | "catalog" | "citations")[];
};

export type KnowledgeFolder =
    | "documents"
    | "meetings"
    | "factory"
    | "conversations"
    | "code"
    | "workspace"
    | "inbox"
    | "recent";

export type KnowledgeStatus = "indexed" | "partial" | "missing" | "unknown";

/** Reference-only knowledge item (no embedding payload). */
export type KnowledgeItem = {
    knowledge_id: string;
    kind:
        | "document"
        | "meeting"
        | "factory_report"
        | "conversation"
        | "code"
        | "workspace"
        | "citation"
        | "artifact";
    title: string;
    folder: KnowledgeFolder;
    status: KnowledgeStatus;
    document_id: string | null;
    source_ref: string | null;
    product: string | null;
    project_id: string | null;
    snippet: string;
    updated_at: string;
    meta?: Record<string, unknown>;
};

export type KnowledgeCollection = {
    collection_id: string;
    name: string;
    description: string;
    knowledge_ids: string[];
    created_at: string;
};

export type BrainCitation = {
    ref: number;
    document_id: string;
    title: string;
    chunk_id: string;
    chunk_index: number;
    page_start: number;
    page_end: number;
    quote: string;
    evidence_type: string;
};

export type BrainSearchHit = {
    kind:
        | "document"
        | "citation"
        | "artifact"
        | "conversation"
        | "meeting"
        | "factory_report"
        | "developer"
        | "project";
    score: number;
    snippet: string;
    knowledge_id: string | null;
    document_id: string | null;
    product: string | null;
    meta?: Record<string, unknown>;
};

export type BrainRelation = {
    from_id: string;
    to_id: string;
    relation:
        | "cites"
        | "related_doc"
        | "related_meeting"
        | "related_factory"
        | "related_code"
        | "related_conversation"
        | "in_workspace"
        | "same_project";
    label: string;
};

export type BrainGraphNodeKind = KnowledgeItem["kind"] | "project";

export type BrainGraph = {
    nodes: Array<{
        id: string;
        kind: BrainGraphNodeKind;
        title: string;
    }>;
    edges: BrainRelation[];
};

export type BrainMemory = {
    seed_id: string | null;
    related_documents: KnowledgeItem[];
    related_meetings: KnowledgeItem[];
    related_engineering_reports: KnowledgeItem[];
    related_code: KnowledgeItem[];
    related_conversations: KnowledgeItem[];
    related_workspaces: KnowledgeItem[];
    workspace_context: Record<string, unknown>;
};

export type BrainReport = {
    report_id: string;
    kind: "knowledge" | "project" | "workspace" | "cross_project" | "citation";
    title: string;
    markdown: string;
    created_at: string;
};

export type PipelineStage =
    | "select_recipe"
    | "load_gbrain"
    | "run_recipe"
    | "persist_view"
    | "complete"
    | "failed"
    | "recovered";

export type PipelineTrace = {
    run_id: string;
    recipe_id: BrainRecipeId;
    query: string | null;
    knowledge_id: string | null;
    stages: Array<{ stage: PipelineStage; at: string; detail?: string }>;
    ok: boolean;
};
