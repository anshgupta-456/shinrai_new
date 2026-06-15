/**
 * actionExecutors.ts — the SOLE side-effect site of the moat.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * An executor performs ONE landed action_kind (send the email, create the
 * event, commit the grade, …) with Core-held credentials — the agent process
 * never has them. Executors are registered at BE wiring time (the real
 * IMAP/CalDAV/grading executors land with P4·6+ per EMAIL-CALENDAR-PLAN);
 * the mutation-proof gate registers counting test executors.
 *
 * Dispatch is reached EXCLUSIVELY from routes/approvals.ts AFTER the one-shot
 * CAS claim + byte-intact HMAC verify + tenant/product cross-check. No
 * executor → the landing fails closed (501); the draft returns to 'pending'.
 */
import type { ApprovalActionKind } from "../../../moat/hmac/agentApprovals.types.ts";

/** The verified token payload (string/bool leaves; `body` is the JSON-encoded
 *  structured fields the mint tool collapsed to one scalar). */
export type VerifiedApprovalPayload = Record<string, unknown>;

export type ActionExecutor = (payload: VerifiedApprovalPayload) => Promise<void> | void;

const executors = new Map<ApprovalActionKind, ActionExecutor>();

/** Install the executor for one action_kind (BE wiring / tests). */
export function registerActionExecutor(kind: ApprovalActionKind, fn: ActionExecutor): void {
    executors.set(kind, fn);
}

/** Kinds with an installed executor (completeness gates / diagnostics). */
export function registeredActionKinds(): readonly ApprovalActionKind[] {
    return [...executors.keys()];
}

export class ExecutorUnavailable extends Error {
    constructor(kind: string) {
        super(`no executor installed for action_kind "${kind}" (fail-closed)`);
        this.name = "ExecutorUnavailable";
    }
}

/**
 * A DETERMINISTIC precondition failed BEFORE any side effect fired (e.g. no
 * connected email account). Nothing happened, so the landing is safe to return to
 * 'pending' for retry once the user fixes the cause — unlike an indeterminate
 * mid-flight failure. Carries a short, user-facing `reason` (already safe to show).
 */
export class ExecutorPrecondition extends Error {
    readonly reason: string;
    constructor(reason: string) {
        super(`executor precondition not met: ${reason}`);
        this.name = "ExecutorPrecondition";
        this.reason = reason;
    }
}

/** Run the landed action. Throws ExecutorUnavailable when none is installed. */
export async function dispatchAction(
    kind: ApprovalActionKind,
    payload: VerifiedApprovalPayload,
): Promise<void> {
    const fn = executors.get(kind);
    if (!fn) throw new ExecutorUnavailable(kind);
    await fn(payload);
}
