/**
 * routes/brain.ts — FE-facing GBrain search proxy (ns-gated, read-only).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Thin authed seam over the loopback brain: tenant/product come from the
 * verified principal — NEVER the body. Honest-503 when grounding is off.
 */
import { Router } from "express";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";

const TIMEOUT_MS = 8000;
const MAX_QUERY_CHARS = 2000;

export function brainRouter(): Router {
    const router = Router();

    router.post("/brain/search", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");
        const base = process.env.SHINRAI_BRAIN_URL;
        if (!base) {
            res.status(503).json({ error: "brain_unavailable" });
            return;
        }
        const query = (req.body ?? {})["query"];
        if (typeof query !== "string" || query.trim().length === 0 || query.length > MAX_QUERY_CHARS) {
            res.status(400).json({ error: "bad_request", message: "query required (≤2000 chars)" });
            return;
        }
        try {
            const r = await fetch(`${base.replace(/\/+$/, "")}/search`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                signal: AbortSignal.timeout(TIMEOUT_MS),
                body: JSON.stringify({
                    tenant_id: tenantOf(res),
                    product,
                    query,
                    top_k: 8,
                }),
            });
            if (!r.ok) {
                res.status(502).json({ error: "brain_upstream_failed", status: r.status });
                return;
            }
            res.json(await r.json());
        } catch (err) {
            // eslint-disable-next-line no-console
            console.error("[brain-proxy] search failed:", err);
            res.status(502).json({ error: "brain_upstream_failed" });
        }
    });

    // GET /brain/memory — the FE "what the agent remembers about me" panel
    // (memory v2 / M-A). Read-only; tenant/product come from the verified
    // principal — NEVER the body. ns-gated by construction in the GBrain lane.
    router.get("/brain/memory", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");
        const base = process.env.SHINRAI_BRAIN_URL;
        if (!base) {
            res.status(503).json({ error: "brain_unavailable" });
            return;
        }
        try {
            const r = await fetch(`${base.replace(/\/+$/, "")}/memory/list`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                signal: AbortSignal.timeout(TIMEOUT_MS),
                body: JSON.stringify({ tenant_id: tenantOf(res), product, limit: 100 }),
            });
            if (!r.ok) {
                res.status(502).json({ error: "brain_upstream_failed", status: r.status });
                return;
            }
            res.json(await r.json());
        } catch (err) {
            // eslint-disable-next-line no-console
            console.error("[brain-proxy] memory list failed:", err);
            res.status(502).json({ error: "brain_upstream_failed" });
        }
    });

    return router;
}
