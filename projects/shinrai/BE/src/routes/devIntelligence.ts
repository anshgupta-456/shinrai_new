/**
 * Phase 6 Wave 4 — Developer Intelligence HTTP façade.
 * Mounted only when WR + DEV_RUNTIME + DEV_INTELLIGENCE are enabled.
 * Resolve only — never executes tools / schedules / calls SIL/Spark.
 */
import { Router, type Request, type Response } from "express";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import { isWorkspaceRuntimeEnabled } from "../lib/workspace/flag.ts";
import { isDevRuntimeEnabled } from "../lib/devRuntime/flag.ts";
import {
    isDevIntelligenceEnabled,
    listIntents,
    discoverCapabilities,
    resolveDeveloperIntent,
    suggestFromHistory,
    listIntentEvents,
} from "../lib/devIntelligence/index.ts";
import type { Product } from "../lib/product.ts";

function requireFlags(_req: Request, res: Response, next: () => void): void {
    if (
        !isWorkspaceRuntimeEnabled() ||
        !isDevRuntimeEnabled() ||
        !isDevIntelligenceEnabled()
    ) {
        res.status(404).json({ error: "not_found" });
        return;
    }
    next();
}

export function devIntelligenceRouter(): Router {
    const router = Router();
    router.use(requireFlags);

    router.get("/dev/intents", requireAuth, (_req, res) => {
        res.json({
            wave: "p6-w4",
            intents: listIntents().map((d) => ({
                intent_id: d.intent_id,
                category: d.category,
                display_name: d.display_name,
                description: d.description,
                recipe_id: d.recipe_id,
                tool_ref: d.tool_ref,
                arg_keys: d.arg_keys,
            })),
        });
    });

    router.get("/dev/capabilities", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        res.json(discoverCapabilities(product as Product));
    });

    router.post("/dev/resolve", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const utterance =
            typeof req.body?.utterance === "string"
                ? req.body.utterance
                : typeof req.body?.message === "string"
                  ? req.body.message
                  : "";
        if (!utterance.trim() && !req.body?.intent_id) {
            res.status(400).json({ error: "invalid_request", message: "utterance required" });
            return;
        }
        const context =
            req.body?.context && typeof req.body.context === "object" ? req.body.context : {};
        // Flatten common top-level context fields.
        for (const k of [
            "workspace_id",
            "project_id",
            "workspace_root",
            "path",
            "query",
            "cwd",
            "locale",
        ]) {
            if (req.body?.[k] !== undefined && context[k] === undefined) {
                context[k] = req.body[k];
            }
        }
        if (req.body?.recent && !context.recent) context.recent = req.body.recent;

        const out = resolveDeveloperIntent({
            utterance: utterance || String(req.body?.intent_id || ""),
            tenantId: tenantOf(res),
            product: product as Product,
            context,
            intent_id: typeof req.body?.intent_id === "string" ? req.body.intent_id : null,
            accept_low_confidence: req.body?.accept_low_confidence === true,
        });

        res.status(out.ok ? 200 : 409).json({
            ok: out.ok,
            intent_id: out.intent_id,
            recipe_id: out.recipe_id,
            tool_requirements: out.tool_requirements,
            workspace_context: out.workspace_context,
            execution: out.execution,
            classification: out.classification,
            validation: out.validation,
            events: out.events,
            suggestions: out.suggestions,
            recovery: out.recovery,
            note: "Resolver does not execute. Pass execution fields to POST /agent/dev/run.",
        });
    });

    router.post("/dev/suggest", requireAuth, (req, res) => {
        const context =
            req.body?.context && typeof req.body.context === "object" ? req.body.context : {};
        if (Array.isArray(req.body?.recent)) context.recent = req.body.recent;
        const limit = typeof req.body?.limit === "number" ? req.body.limit : 8;
        res.json({
            suggestions: suggestFromHistory(context, limit),
            wave: "p6-w4",
        });
    });

    router.get("/dev/intent-events", requireAuth, (req, res) => {
        const workspaceId =
            typeof req.query.workspace_id === "string" ? req.query.workspace_id : null;
        const limit =
            typeof req.query.limit === "string" ? Number(req.query.limit) : 50;
        res.json({
            events: listIntentEvents(tenantOf(res), workspaceId, Number.isFinite(limit) ? limit : 50),
        });
    });

    return router;
}
