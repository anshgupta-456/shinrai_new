/**
 * routes/approvals.ts — THE MOAT's landing gate (the only path to a side effect).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * POST /agent/approve {draft_id} — the ordered, fail-closed landing sequence:
 *   1. requireAuth (tenant = verified principal) + product header (default-DENY)
 *   2. claimDraft — the atomic ONE-SHOT CAS pending→approving. 0 rows → 409:
 *      replay, double-click, foreign-ns id and missing id are indistinguishable
 *      here (409-as-separation).
 *   3. verifyApprovalToken on the STORED token, byte-intact — Core NEVER
 *      re-signs (sacred invariant #1). null (bad sig / expired / out-of-union
 *      action_kind / malformed) → 403 + draft rejected.
 *   4. Cross-check the VERIFIED payload's tenant_id/product/draft_id against
 *      the request's verified ns — the backstop for a runtime that minted a
 *      cross-tenant token. Mismatch → 403 + rejected.
 *   5. dispatchAction — the SOLE side-effect site (Core-held creds). No
 *      executor installed → 501, draft returns to 'pending' (nothing fired).
 *      Executor threw → 502, draft STAYS 'approving' (indeterminate; an
 *      operator inspects — fail-closed, never silently retryable).
 *   6. resolveDraft 'approved' → 200 {outcome:"approved"}.
 *
 * POST /agent/reject {draft_id} — same CAS, then 'rejected' (no verify needed:
 * rejection performs no side effect).
 * POST /agent/approvals/:draft_id/correct — Education only. Teacher-edited
 * awards remint a NEW pending grading_commit (E-005). Never re-signs the
 * stored token; never auto-approves. Landing remains POST /agent/approve.
 * GET /agent/approvals[?status=] — list metadata; the token NEVER leaves Core
 * here (the FE approves by draft_id; only the agent stream carried the token).
 */
import { Router, type Request, type Response } from "express";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import { openNs } from "../lib/nsDb.ts";
import {
    isLocalFirst,
    LocalFirstConfigError,
    openLocalChatStore,
} from "../lib/localFirst/index.ts";
import { moatSecret, verifiedDraftBody, verifyApprovalToken } from "../lib/moat.ts";
import {
    dispatchAction,
    ExecutorUnavailable,
    ExecutorPrecondition,
} from "../lib/actionExecutors.ts";
import { checkGradeEvidence } from "../lib/gradeEvidence.ts";
import { recordRubricAdjustments } from "../lib/rubricLearning.ts";
import {
    GradeCorrectionError,
    mintCorrectedGradingCommit,
    type GradeCorrection,
} from "../lib/gradeCorrection.ts";
import type { ApprovalActionKind } from "../../../moat/hmac/agentApprovals.types.ts";
import type { ApprovalDraftStatus } from "../types/shinraiDb.d.ts";

const STATUSES: readonly ApprovalDraftStatus[] = ["pending", "approving", "approved", "rejected"];

/** Body-field cap for DISPLAY. Generous enough for a gradesheet or a question
 *  paper, bounded so one enormous draft cannot bloat the approvals list. */
const DISPLAY_FIELD_MAX = 20_000;

/**
 * The signed body of a draft, for display only (E1.5). Returns null when the
 * token does not verify — a card must never render unverified content as if it
 * were the decision. Never returns, logs, or echoes the token itself.
 */
function displayBodyOf(token: string, secret: string): Record<string, string> | null {
    // One reader of a signed body, shared with the advisory checks and the
    // Education routines (moat.verifiedDraftBody). The DISPLAY cap is this
    // caller's own concern and stays here.
    return verifiedDraftBody(token, { secret, maxFieldLen: DISPLAY_FIELD_MAX });
}

export function approvalsRouter(): Router {
    const router = Router();

    function handleFor(req: Request, res: Response) {
        const product = productOf(req, res);
        if (product === null) return null;
        res.setHeader("Cache-Control", "no-store");
        const tenant = tenantOf(res);
        if (isLocalFirst()) {
            try {
                return { h: openLocalChatStore(tenant, product), product };
            } catch (err) {
                if (err instanceof LocalFirstConfigError) {
                    res.status(503).json({ error: err.code, message: err.message });
                    return null;
                }
                throw err;
            }
        }
        return { h: openNs(tenant, product), product };
    }

    function draftIdOf(req: Request, res: Response): string | null {
        const draftId = (req.body as Record<string, unknown> | undefined)?.draft_id;
        if (typeof draftId !== "string" || !/^draft_[0-9a-f]{32}$/.test(draftId)) {
            res.status(400).json({ error: "invalid_draft_id" });
            return null;
        }
        return draftId;
    }

    // GET /agent/approvals — list drafts in this ns (metadata only, no token).
    router.get("/approvals", requireAuth, (req, res) => {
        const ctx = handleFor(req, res);
        if (!ctx) return;
        const rawStatus = req.query.status;
        let status: ApprovalDraftStatus | undefined;
        if (typeof rawStatus === "string") {
            if (!(STATUSES as readonly string[]).includes(rawStatus)) {
                res.status(400).json({ error: "invalid_status" });
                return;
            }
            status = rawStatus as ApprovalDraftStatus;
        }
        // E1.5 — expose the draft's structured BODY (never the token).
        //
        // A human cannot approve what they cannot see: an exam_publish card used
        // to read "Publish exam ex-1 / To Class 3B" with not one question on it,
        // and a grading_commit showed a score with no working. The body is the
        // substance of the decision, so it belongs on the card.
        //
        // The TOKEN still never leaves — it is the authorization, and it stays
        // server-side (P4·5). Verifying here is a READ: it proves the body we
        // display is the body that was signed, so the card can never show one
        // thing while the executor lands another. Landing re-verifies
        // independently in POST /agent/approve, which remains the only
        // execution path; nothing here authorizes anything.
        const secret = moatSecret();
        const drafts = ctx.h.listDrafts(status).map(({ token, ...meta }) => {
            const body = secret === null ? null : displayBodyOf(token, secret);
            // `body_unavailable` is honest UI state: the card must be able to say
            // "this draft's contents could not be verified" rather than render an
            // empty card that looks like an empty draft.
            return body === null ? { ...meta, body_unavailable: true } : { ...meta, body };
        });
        res.json({ approvals: drafts });
    });

    // POST /agent/approve — verify + land (the moat's only execution path).
    router.post("/approve", requireAuth, async (req, res) => {
        const ctx = handleFor(req, res);
        if (!ctx) return;
        const draftId = draftIdOf(req, res);
        if (draftId === null) return;
        const { h, product } = ctx;

        // 2. the one-shot CAS — exactly one approve can ever pass this line.
        if (!h.claimDraft(draftId)) {
            res.status(409).json({ error: "not_pending" });
            return;
        }
        const draft = h.getDraft(draftId);
        if (draft === null) {
            // Claimed then vanished — only possible via direct DB interference.
            res.status(500).json({ error: "internal_error" });
            return;
        }

        // 3. byte-intact verify of the STORED token. NEVER re-sign.
        const secret = moatSecret();
        const verdict = secret === null ? { ok: false } : verifyApprovalToken(draft.token, secret);
        if (!verdict.ok || !verdict.payload) {
            h.resolveDraft(draftId, "rejected");
            res.status(403).json({ error: "verification_failed" });
            return;
        }
        const payload = verdict.payload;

        // 4. ns cross-check (the backstop): the VERIFIED payload must name THIS
        //    tenant, product and draft. The route's ns comes from the verified
        //    principal + header, never the body.
        if (
            payload.tenant_id !== h.tenantId ||
            payload.product !== product ||
            payload.draft_id !== draftId
        ) {
            h.resolveDraft(draftId, "rejected");
            res.status(403).json({ error: "namespace_mismatch" });
            return;
        }

        // 5. the SOLE side-effect site.
        try {
            await dispatchAction(payload.action_kind as ApprovalActionKind, payload);
        } catch (err) {
            if (err instanceof ExecutorUnavailable) {
                // Nothing fired — inverse CAS back to 'pending' so the draft is
                // approvable again once the executor is wired.
                h.releaseClaim(draftId);
                res.status(501).json({ error: "executor_unavailable" });
                return;
            }
            if (err instanceof ExecutorPrecondition) {
                // A DETERMINISTIC precondition failed BEFORE any side effect (e.g. no
                // connected mailbox). Nothing fired → inverse CAS back to 'pending' so
                // the user can fix the cause and re-approve. 422 (not 502): a gateway
                // 502 gets masked by Cloudflare's error page, so the real, fixable
                // reason never reaches the FE. Carry the reason code in the body.
                h.releaseClaim(draftId);
                res.status(422).json({ error: "executor_precondition", reason: err.reason });
                return;
            }
            // Indeterminate (the executor may have partially fired). Leave
            // 'approving' — un-landable, operator-visible. Fail-closed. 500 (not 502):
            // a gateway 502 is replaced by Cloudflare's branded error page, hiding the
            // JSON; 500 passes the body through so the surface can report it.
            // eslint-disable-next-line no-console
            console.error(`[approvals] executor failed for ${draftId}:`, err);
            res.status(500).json({ error: "executor_failed" });
            return;
        }

        // 6. landed exactly once.
        h.resolveDraft(draftId, "approved");
        res.json({ draft_id: draftId, outcome: "approved" });
    });

    // POST /agent/reject — same CAS; rejection performs no side effect.
    router.post("/reject", requireAuth, (req, res) => {
        const ctx = handleFor(req, res);
        if (!ctx) return;
        const draftId = draftIdOf(req, res);
        if (draftId === null) return;
        if (!ctx.h.claimDraft(draftId)) {
            res.status(409).json({ error: "not_pending" });
            return;
        }
        ctx.h.resolveDraft(draftId, "rejected");
        res.json({ draft_id: draftId, outcome: "rejected" });
    });

    // POST /agent/approvals/:draft_id/correct — teacher numbers → new pending
    // grading_commit. CAS the old draft so two corrections cannot fork two
    // live grades for one submission. Failures before insert release the claim.
    router.post("/approvals/:draft_id/correct", requireAuth, (req, res) => {
        const ctx = handleFor(req, res);
        if (!ctx) return;
        const { h, product } = ctx;
        if (product !== "education") {
            res.status(404).json({ error: "not_found" });
            return;
        }
        const draftId = req.params.draft_id;
        if (typeof draftId !== "string" || !/^draft_[0-9a-f]{32}$/.test(draftId)) {
            res.status(400).json({ error: "invalid_draft_id" });
            return;
        }
        let corrections: GradeCorrection[];
        try {
            corrections = parseCorrectionItems((req.body as { items?: unknown } | undefined)?.items);
        } catch (err) {
            const code = err instanceof GradeCorrectionError ? err.code : "empty_corrections";
            res.status(400).json({ error: code });
            return;
        }

        if (!h.claimDraft(draftId)) {
            res.status(409).json({ error: "not_pending" });
            return;
        }
        const draft = h.getDraft(draftId);
        if (draft === null) {
            res.status(500).json({ error: "internal_error" });
            return;
        }
        if (draft.action_kind !== "grading_commit") {
            h.releaseClaim(draftId);
            res.status(400).json({ error: "wrong_kind" });
            return;
        }

        const secret = moatSecret();
        const verdict = secret === null ? { ok: false as const } : verifyApprovalToken(draft.token, secret);
        if (!verdict.ok || !verdict.payload) {
            h.resolveDraft(draftId, "rejected");
            res.status(403).json({ error: "verification_failed" });
            return;
        }
        const payload = verdict.payload;
        if (
            payload.tenant_id !== h.tenantId ||
            payload.product !== product ||
            payload.draft_id !== draftId
        ) {
            h.resolveDraft(draftId, "rejected");
            res.status(403).json({ error: "namespace_mismatch" });
            return;
        }
        const body = verifiedDraftBody(draft.token, { secret });
        if (body === null) {
            h.resolveDraft(draftId, "rejected");
            res.status(403).json({ error: "verification_failed" });
            return;
        }

        let signed;
        try {
            signed = mintCorrectedGradingCommit({
                tenant: h.tenantId,
                product,
                body,
                corrections,
            });
        } catch (err) {
            h.releaseClaim(draftId);
            if (err instanceof GradeCorrectionError) {
                res.status(400).json({ error: err.code });
                return;
            }
            res.status(503).json({ error: "mint_failed" });
            return;
        }

        try {
            h.insertDraft({
                draft_id: signed.draft_id,
                action_kind: signed.action_kind,
                token: signed.token,
                title: signed.title,
                summary: signed.summary,
                expires_at: signed.expires_at,
            });
        } catch (err) {
            h.releaseClaim(draftId);
            // eslint-disable-next-line no-console
            console.error(`[approvals] corrected draft persist failed for ${draftId}:`, err);
            res.status(500).json({ error: "persist_failed" });
            return;
        }

        h.resolveDraft(draftId, "rejected");
        // §5.1 rubric learning: the correction the teacher just made IS the
        // teaching signal — record it ns-gated so the NEXT grading session
        // starts calibrated (P9·6.2). Fail-soft inside: learning never blocks
        // the seal flow. Derived from the ORIGINAL body vs the corrections,
        // the same pair the mint itself used.
        recordRubricAdjustments({
            tenant: h.tenantId,
            product,
            originalBody: body,
            corrections,
        });
        const newBody = verifiedDraftBody(signed.token, { secret });
        if (newBody) {
            checkGradeEvidence({
                tenant: h.tenantId,
                product,
                draftId: signed.draft_id,
                body: newBody,
            });
        }
        res.json({
            draft_id: signed.draft_id,
            superseded: draftId,
            outcome: "corrected",
        });
    });

    return router;
}

function parseCorrectionItems(raw: unknown): GradeCorrection[] {
    if (!Array.isArray(raw) || raw.length === 0) {
        throw new GradeCorrectionError("empty_corrections", "items required");
    }
    const out: GradeCorrection[] = [];
    for (const row of raw) {
        if (!row || typeof row !== "object" || Array.isArray(row)) {
            throw new GradeCorrectionError("invalid_awarded", "malformed item");
        }
        const o = row as Record<string, unknown>;
        const question_id = typeof o.question_id === "string" ? o.question_id : "";
        const awarded = typeof o.awarded === "number" ? o.awarded : Number(o.awarded);
        const note = typeof o.note === "string" ? o.note : undefined;
        const item: GradeCorrection = { question_id, awarded };
        if (note !== undefined) item.note = note;
        out.push(item);
    }
    return out;
}
