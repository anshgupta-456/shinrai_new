/**
 * Phase 7 — Closed recipe catalogues referenced by the SDK (IDs only).
 * Sourced from workspace/recipes.ts · meeting/factory/brain Intelligence catalogues.
 */

export const PUBLIC_RECIPE_CATALOGUES = {
    workspace_runtime: [
        "chat.simple",
        "rag.hybrid_v1",
        "ocr.extract_v1",
        "search.federated_v1",
        "agent.tool_loop_v1",
        "doc.qa_v1",
    ],
    developer: [
        "code.fs_read_v1",
        "code.explore_v1",
        "code.search_v1",
        "code.diff_v1",
        "code.patch_preview_v1",
        "code.patch_apply_v1",
        "code.patch_rollback_v1",
        "code.terminal_readonly_v1",
        "code.index_v1",
        "code.git_status_v1",
        "code.git_log_v1",
        "code.git_branch_v1",
        "code.git_checkout_v1",
        "code.git_stage_v1",
        "code.git_commit_v1",
        "code.git_revert_v1",
        "code.diagnostics_v1",
        "code.build_v1",
        "code.test_v1",
        "code.terminal_exec_v1",
    ],
    meeting_intelligence: [
        "meeting.summary_v1",
        "meeting.timeline_v1",
        "meeting.actions_v1",
        "meeting.search_v1",
        "meeting.followup_v1",
    ],
    factory_intelligence: [
        "factory.qa_v1",
        "factory.review_v1",
        "factory.search_v1",
        "factory.report_v1",
        "factory.compare_revision_v1",
    ],
    brain_intelligence: [
        "brain.search_v1",
        "brain.related_v1",
        "brain.summary_v1",
        "brain.workspace_context_v1",
        "brain.references_v1",
    ],
} as const;

/** Tool references — symbolic only; execution stays in Core/WR ToolPort. */
export const PUBLIC_TOOL_REFERENCES = [
    "ToolPort → product runtime (never Spark/SIL direct from FE)",
    "shinrai_* hermes mint tools (moat) — product-gated",
    "dev.fs_read / patch / git / terminal (Developer Runtime)",
    "groundInBrain / gbrainClient (Core only)",
] as const;
