/**
 * routes/brain.ts — FE-facing GBrain search proxy (ns-gated, read-only).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Thin authed seam over the loopback brain: tenant/product come from the
 * verified principal — NEVER the body. Honest-503 when grounding is off.
 */
import { Router } from "express";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import { brainBaseUrl, forgetMemoryFact, listMemory, searchRaw } from "../lib/gbrainClient.ts";
import { scheduleMemoryConsolidation } from "../lib/memoryFabric.ts";
import { openNs } from "../lib/nsDb.ts";

const MAX_QUERY_CHARS = 2000;

export function brainRouter(): Router {
    const router = Router();

    router.post("/brain/search", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");
        if (brainBaseUrl(product) === null) {
            res.status(503).json({ error: "brain_unavailable" });
            return;
        }
        const query = (req.body ?? {})["query"];
        if (typeof query !== "string" || query.trim().length === 0 || query.length > MAX_QUERY_CHARS) {
            res.status(400).json({ error: "bad_request", message: "query required (≤2000 chars)" });
            return;
        }
        const out = await searchRaw(tenantOf(res), product, query);
        if (out.ok) {
            res.json(out.body);
            return;
        }
        // reachable non-200 carries the upstream status; an exception does not
        // (the client already logged `[brain-proxy] search failed:`).
        res.status(502).json(
            out.status !== undefined
                ? { error: "brain_upstream_failed", status: out.status }
                : { error: "brain_upstream_failed" },
        );
    });

    // GET /brain/memory — the FE "what the agent remembers about me" panel
    // (memory v2 / M-A). Read-only; tenant/product come from the verified
    // principal — NEVER the body. ns-gated by construction in the GBrain lane.
    router.get("/brain/memory", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");
        if (brainBaseUrl(product) === null) {
            res.status(503).json({ error: "brain_unavailable" });
            return;
        }
        const out = await listMemory(tenantOf(res), product, 100);
        if (out.ok) {
            res.json(out.body);
            return;
        }
        res.status(502).json(
            out.status !== undefined
                ? { error: "brain_upstream_failed", status: out.status }
                : { error: "brain_upstream_failed" },
        );
    });

    // Candidate ledger inspection. The verified principal owns the namespace;
    // neither tenant nor product can be supplied by the browser.
    router.get("/brain/memory/observations", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");
        res.json({ observations: openNs(tenantOf(res), product).listMemoryObservations(undefined, 100) });
    });

    // A manual nudge only processes persisted source-linked candidates; it never
    // accepts a browser-supplied memory body.
    router.post("/brain/memory/consolidate", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        scheduleMemoryConsolidation(tenantOf(res), product);
        res.status(202).json({ accepted: true });
    });

    router.delete("/brain/memory/:factId", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        const factId = req.params.factId;
        if (typeof factId !== "string" || !factId.trim() || factId.length > 256) {
            res.status(400).json({ error: "bad_request", message: "fact_id required (≤256 chars)" });
            return;
        }
        const forgotten = await forgetMemoryFact(tenantOf(res), product, factId);
        if (forgotten === null) {
            res.status(503).json({ error: "brain_unavailable" });
            return;
        }
        if (!forgotten) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        openNs(tenantOf(res), product).markMemoryObservationForgotten(factId);
        res.status(204).end();
    });

    return router;
}
