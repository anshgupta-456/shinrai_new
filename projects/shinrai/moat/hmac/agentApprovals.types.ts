/**
 * agentApprovals.types.ts — the PUBLIC type surface of the HMAC moat.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The frozen 10-member ApprovalActionKind union lives HERE (strict-clean, no
 * runtime code) so the rest of the codebase — events/protocol.ts, BE routes,
 * the FE — imports the TYPE without pulling in agentApprovals.ts, whose
 * parity-sliced helper bodies are deliberately un-annotated raw JS (their
 * correctness is asserted by byte_parity_test.mjs, not by tsc). The runtime
 * mirror APPROVAL_ACTION_KINDS + the canonicalJson/sign/verify logic stay in
 * agentApprovals.ts and import this type back.
 *
 * SACRED: this union NEVER widens (invariant #2). Adding a member is a moat
 * change requiring the byte-parity gate to be re-cut for the new kind.
 */
export type ApprovalActionKind =
    | "email_send_reply_draft"
    | "email_send_new_draft"
    | "calendar_create_event"
    | "calendar_update_event"
    | "task_create"
    | "task_update"
    | "meeting_minutes_writeback"
    | "vault_put"
    | "grading_commit"
    | "exam_publish";
