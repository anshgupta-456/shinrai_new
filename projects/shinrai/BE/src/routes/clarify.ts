/**
 * routes/clarify.ts — answer a pending mid-run clarify question (P9·2).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The run registry inside agentRuntime binds run_id → (tenant, product) at
 * run start; an answer from any other namespace is 404 (404-as-separation,
 * the files.ts doctrine). The response lands in the hermes clarify gateway
 * and unblocks the agent thread; the run's SSE stream simply continues.
 */
import { Router } from "express";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import { answerClarify, ClarifyForbidden } from "../lib/agentRuntime.ts";

export function clarifyRouter(): Router {
    const router = Router();

    router.post("/clarify", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");
        const body = (req.body ?? {}) as Record<string, unknown>;
        const runId = body.run_id;
        const clarifyId = body.clarify_id;
        const response = body.response;
        if (
            typeof runId !== "string" ||
            typeof clarifyId !== "string" ||
            typeof response !== "string" ||
            !runId ||
            !clarifyId ||
            response.length > 4000
        ) {
            res.status(400).json({
                error: "bad_request",
                message: "run_id, clarify_id, response (≤4000 chars) required",
            });
            return;
        }
        try {
            const r = await answerClarify({
                tenant: tenantOf(res),
                product,
                runId,
                clarifyId,
                response,
            });
            if (!r.ok) {
                res.status(r.status === 409 ? 409 : 502).json({ error: "clarify_failed" });
                return;
            }
            res.json({ ok: true });
        } catch (err) {
            if (err instanceof ClarifyForbidden) {
                res.status(404).json({ error: "not_found" });
                return;
            }
            // eslint-disable-next-line no-console
            console.error("[clarify] forward failed:", err);
            res.status(502).json({ error: "clarify_failed" });
        }
    });

    return router;
}
