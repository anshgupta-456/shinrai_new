/**
 * routes/brain.ts — FE-facing GBrain search proxy (ns-gated, read-only).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Thin authed seam over the loopback brain: tenant/product come from the
 * verified principal — NEVER the body. Honest-503 when grounding is off.
 * When SHINRAI_LOCAL_FIRST=1, search hits the laptop workspace index instead.
 */
import { Router } from "express";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import { brainAvailable, listMemory, searchRaw } from "../lib/gbrainClient.ts";
import { labelSearchSources } from "../lib/brainSourceKind.ts";
import { openMirrorStore } from "../lib/localFirst/index.ts";
import {
    isLocalFirst,
    LocalFirstConfigError,
    localSearch,
} from "../lib/localFirst/index.ts";

const MAX_QUERY_CHARS = 2000;

export function brainRouter(): Router {
    const router = Router();

    router.post("/brain/search", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");
        const query = (req.body ?? {})["query"];
        if (typeof query !== "string" || query.trim().length === 0 || query.length > MAX_QUERY_CHARS) {
            res.status(400).json({ error: "bad_request", message: "query required (≤2000 chars)" });
            return;
        }

        if (isLocalFirst()) {
            try {
                const body = await localSearch(tenantOf(res), product, query);
                res.json(labelSearchSources(body, (id) => openMirrorStore(tenantOf(res), product).getFile(id)));
                return;
            } catch (err) {
                if (err instanceof LocalFirstConfigError) {
                    res.status(503).json({ error: "local_first_misconfigured", message: err.message });
                    return;
                }
                // eslint-disable-next-line no-console
                console.error("[brain-proxy] local-first search failed:", err);
                res.status(502).json({ error: "local_first_search_failed" });
                return;
            }
        }

        if (!brainAvailable(product)) {
            res.status(503).json({ error: "brain_unavailable" });
            return;
        }
        const out = await searchRaw(tenantOf(res), product, query);
        if (out.ok) {
            res.json(labelSearchSources(out.body, (id) => openMirrorStore(tenantOf(res), product).getFile(id)));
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
        if (!brainAvailable(product)) {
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

    return router;
}
