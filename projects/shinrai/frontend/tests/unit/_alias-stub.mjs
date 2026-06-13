// Hermetic runtime stub for the ONE real (value) import that turnReducer.ts
// pulls in: parseApprovalDraft from the React client component @/components/trace/AgentThread.
// We re-implement parseApprovalDraft byte-for-byte from AgentThread.tsx so the
// reducer's approval_draft branch is exercised against the REAL parse logic
// without dragging in React/Next/CSS. All `import type` lines in the source are
// erased by --experimental-strip-types, so no other alias needs a runtime value.

/** Mirrors parseApprovalDraft in src/components/trace/AgentThread.tsx (value-identical). */
export function parseApprovalDraft(raw) {
    const draft_id = raw.draft_id;
    const action_kind = raw.action_kind;
    const title = raw.title;
    const summary = raw.summary;
    if (
        typeof draft_id !== "string" ||
        typeof action_kind !== "string" ||
        typeof title !== "string" ||
        typeof summary !== "string"
    ) {
        return null;
    }
    return {
        draft_id,
        action_kind,
        title,
        summary,
        expires_at: typeof raw.expires_at === "string" ? raw.expires_at : undefined,
    };
}

// Type-only re-exports are erased at compile; provide harmless runtime no-ops in
// case anything references them as values (nothing in turnReducer does).
export default { parseApprovalDraft };
