/**
 * routes/pageAgent.ts — in-page DOM agent planner (PageAgent lane).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { Router } from "express";
import { productOf, requireAuth } from "../middleware/auth.ts";
import { parseUiPlanRequest, planUiStep } from "../lib/pageAgentPlan.ts";

export function pageAgentRouter(): Router {
    const router = Router();

    router.post("/ui/plan", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");

        if (process.env.SHINRAI_PAGE_AGENT === "0") {
            res.status(503).json({ error: "page_agent_disabled" });
            return;
        }

        const parsed = parseUiPlanRequest((req.body ?? {}) as Record<string, unknown>);
        if (!parsed) {
            res.status(400).json({ error: "bad_request", message: "instruction, page, elements required" });
            return;
        }

        try {
            const plan = await planUiStep(parsed);
            res.json({ ok: true, plan, product });
        } catch (err) {
            // eslint-disable-next-line no-console
            console.error("[pageAgent] plan failed:", err);
            res.status(502).json({ error: "plan_failed" });
        }
    });

    return router;
}
