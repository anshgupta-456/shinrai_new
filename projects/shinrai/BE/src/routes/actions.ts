/**
 * routes/actions.ts — the Action Center API (A3).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * ONE API, EVERY SURFACE. Home, Email, Brain, Assistant and a future Task Center
 * all read `GET /agent/actions`. There is no per-surface action endpoint and no
 * per-surface filtering logic — the service owns ordering and filters so the
 * surfaces cannot disagree about what matters.
 *
 * SECURITY: `requireAuth` + `productOf`/`tenantOf` — the same ns gate as every
 * other route. `product` comes from the verified header/context, never a body
 * field. No connector credential is reachable from here: routes see Actions,
 * which contain labels and evidence refs only.
 *
 * NO EXECUTION: `POST /:id/status` records a human decision and writes an audit
 * row. It never sends, schedules or approves anything. Real-world execution
 * stays behind the HMAC approve-then-send moat, untouched by this milestone.
 */
import { Router } from "express";
import { principalOf, productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import {
    InvalidTransitionError,
    extractActions,
    getAction,
    getActionHistory,
    listActions,
    transitionAction,
    type ActionQuery,
} from "../lib/actions/service.ts";
import { ACTION_TRANSITIONS, type ActionStatus } from "../lib/actions/types.ts";
import type { ConnectorId } from "../lib/connectors/types.ts";

const VALID_STATUS = new Set<string>(Object.keys(ACTION_TRANSITIONS));

function parseQuery(raw: Record<string, unknown>): ActionQuery {
    const q: ActionQuery = {};
    const status = typeof raw.status === "string" ? raw.status.split(",").map((s) => s.trim()) : [];
    const valid = status.filter((s): s is ActionStatus => VALID_STATUS.has(s));
    if (valid.length > 0) q.status = valid;
    if (typeof raw.connector === "string" && raw.connector) q.connector = raw.connector as ConnectorId;
    if (typeof raw.action_type === "string" && raw.action_type) q.action_type = raw.action_type as ActionQuery["action_type"];
    if (typeof raw.priority === "string" && raw.priority) q.priority = raw.priority as ActionQuery["priority"];
    if (typeof raw.source_id === "string" && raw.source_id) q.source_id = raw.source_id.slice(0, 200);
    if (typeof raw.q === "string" && raw.q.trim()) q.q = raw.q.trim().slice(0, 200);
    if (typeof raw.due_before === "string" && raw.due_before) q.due_before = raw.due_before;
    const limit = Number(raw.limit);
    if (Number.isFinite(limit) && limit > 0) q.limit = limit;
    return q;
}

export function actionsRouter(): Router {
    const router = Router();

    /**
     * GET /agent/actions — the shared read path.
     * Pure store read: no connector call, no model call, so it is safe on every
     * page render (the "do not invoke the model during every page render" rule).
     */
    router.get("/actions", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const actions = listActions(
                tenantOf(res),
                product,
                parseQuery(req.query as Record<string, unknown>),
            );
            res.set("Cache-Control", "no-store");
            res.json({ actions, count: actions.length });
        } catch (err) {
            // eslint-disable-next-line no-console
            console.error("[actions] list failed:", err);
            res.status(500).json({ error: "actions_list_failed" });
        }
    });

    /**
     * POST /agent/actions/extract — refresh from connectors.
     * Deliberately explicit rather than automatic on render: it touches connectors
     * and may (only when `llm=1` AND a passage is compositional) spend inference.
     * A connector failure is reported in `failures`, never thrown — every other
     * source still yields its Actions.
     */
    router.post("/actions/extract", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        try {
            const result = await extractActions(tenantOf(res), product, {
                limit: Number(req.query.limit) || undefined,
                allowLlm: req.query.llm === "1",
            });
            res.set("Cache-Control", "no-store");
            res.json(result);
        } catch (err) {
            // eslint-disable-next-line no-console
            console.error("[actions] extract failed:", err);
            res.status(500).json({ error: "actions_extract_failed" });
        }
    });

    /** GET /agent/actions/:id — one Action with its full lifecycle history. */
    router.get("/actions/:id", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const id = String(req.params.id || "");
        const action = getAction(tenantOf(res), product, id);
        if (!action) {
            res.status(404).json({ error: "action_not_found" });
            return;
        }
        res.set("Cache-Control", "no-store");
        res.json({ action, history: getActionHistory(tenantOf(res), product, id) });
    });

    /**
     * POST /agent/actions/:id/status — record a human decision.
     * RECORDS INTENT ONLY. Accepting "Approve the purchase order" does not
     * approve anything; it marks that the user intends to. Execution remains
     * behind the moat (mint → approve → executor).
     */
    router.post("/actions/:id/status", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const id = String(req.params.id || "");
        const body = (req.body || {}) as { status?: unknown; note?: unknown };
        const to = typeof body.status === "string" ? body.status : "";
        if (!VALID_STATUS.has(to)) {
            res.status(400).json({ error: "invalid_status", allowed: [...VALID_STATUS] });
            return;
        }
        // The actor is the AUTHENTICATED principal, never a body field — the same
        // rule that keeps tenant/product unspoofable.
        const actor = principalOf(res);
        try {
            const action = transitionAction(tenantOf(res), product, id, to as ActionStatus, actor, {
                ...(typeof body.note === "string" ? { note: body.note.slice(0, 500) } : {}),
            });
            res.set("Cache-Control", "no-store");
            res.json({ action, history: getActionHistory(tenantOf(res), product, id) });
        } catch (err) {
            if (err instanceof InvalidTransitionError) {
                res.status(409).json({ error: "invalid_transition", message: err.message });
                return;
            }
            if (err instanceof Error && err.message === "action_not_found") {
                res.status(404).json({ error: "action_not_found" });
                return;
            }
            // eslint-disable-next-line no-console
            console.error("[actions] transition failed:", err);
            res.status(500).json({ error: "actions_transition_failed" });
        }
    });

    return router;
}
