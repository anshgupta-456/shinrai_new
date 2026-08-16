/**
 * Programme D — Brain Intelligence HTTP façade.
 * Consumes GBrain via existing clients; never owns embeddings / Spark / SIL.
 * Mounted when SHINRAI_BRAIN_INTELLIGENCE=1.
 */
import { Router } from "express";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import {
    isBrainIntelligenceEnabled,
    listBrainRecipes,
    listKnowledgeWorkspace,
    getKnowledgeDetail,
    addKnowledgeCollection,
    ensureSeedWorkspaceRefs,
    searchBrainIntelligence,
    buildBrainMemory,
    buildKnowledgeGraph,
    buildBrainReport,
    executeBrainRecipe,
    gbrainGround,
    citationsFromGrounding,
    registerKnowledgeRef,
} from "../lib/brainIntelligence/index.ts";
import type { Product } from "../lib/product.ts";
import type { BrainReport, KnowledgeFolder } from "../lib/brainIntelligence/types.ts";

function requireFlag(_req: unknown, res: import("express").Response, next: () => void): void {
    if (!isBrainIntelligenceEnabled()) {
        res.status(404).json({ error: "not_found" });
        return;
    }
    next();
}

export function brainIntelligenceRouter(): Router {
    const router = Router();
    router.use(requireFlag);

    router.get("/brain-intel/recipes", requireAuth, (_req, res) => {
        res.json({ wave: "programme-d", recipes: listBrainRecipes() });
    });

    router.get("/brain-intel/workspace", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        ensureSeedWorkspaceRefs(product as Product);
        const folder =
            typeof req.query.folder === "string"
                ? (req.query.folder as KnowledgeFolder | "all")
                : "all";
        const limit =
            typeof req.query.limit === "string" ? Number(req.query.limit) : 100;
        res.json(
            listKnowledgeWorkspace(tenantOf(res), product as Product, {
                folder,
                limit: Number.isFinite(limit) ? limit : 100,
            }),
        );
    });

    router.get("/brain-intel/knowledge", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        ensureSeedWorkspaceRefs(product as Product);
        const folder =
            typeof req.query.folder === "string"
                ? (req.query.folder as KnowledgeFolder | "all")
                : "all";
        const view = listKnowledgeWorkspace(tenantOf(res), product as Product, {
            folder,
            limit: 200,
        });
        res.json({ items: view.items, collections: view.collections, status: view.status });
    });

    router.get("/brain-intel/knowledge/:id", requireAuth, (req, res) => {
        const item = getKnowledgeDetail(req.params.id);
        if (!item) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        res.json({ knowledge: item });
    });

    router.post("/brain-intel/collections", requireAuth, (req, res) => {
        const name = typeof req.body?.name === "string" ? req.body.name : "";
        if (!name) {
            res.status(400).json({ error: "invalid_request" });
            return;
        }
        const c = addKnowledgeCollection(
            name,
            typeof req.body?.description === "string" ? req.body.description : undefined,
            Array.isArray(req.body?.knowledge_ids) ? req.body.knowledge_ids.map(String) : undefined,
        );
        res.status(201).json({ collection: c });
    });

    /** Register a reference-only knowledge item (no embedding). */
    router.post("/brain-intel/knowledge", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const title = typeof req.body?.title === "string" ? req.body.title : "";
        if (!title) {
            res.status(400).json({ error: "invalid_request" });
            return;
        }
        const item = registerKnowledgeRef({
            kind: req.body?.kind || "document",
            title,
            folder: req.body?.folder || "documents",
            status: req.body?.status || "indexed",
            document_id: typeof req.body?.document_id === "string" ? req.body.document_id : null,
            source_ref: typeof req.body?.source_ref === "string" ? req.body.source_ref : null,
            product: product as Product,
            project_id: typeof req.body?.project_id === "string" ? req.body.project_id : null,
            snippet: typeof req.body?.snippet === "string" ? req.body.snippet : "",
        });
        res.status(201).json({ knowledge: item });
    });

    router.get("/brain-intel/related", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const knowledgeId =
            typeof req.query.knowledge_id === "string" ? req.query.knowledge_id : null;
        const query = typeof req.query.q === "string" ? req.query.q : null;
        const memory = await buildBrainMemory(
            tenantOf(res),
            product as Product,
            knowledgeId,
            query,
        );
        res.json({ memory });
    });

    router.get("/brain-intel/citations", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const q = typeof req.query.q === "string" ? req.query.q : "";
        if (!q) {
            res.status(400).json({ error: "invalid_request", message: "q required" });
            return;
        }
        const g = await gbrainGround(tenantOf(res), product as Product, q);
        res.json({ citations: citationsFromGrounding(g) });
    });

    router.get("/brain-intel/graph", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const knowledgeId =
            typeof req.query.knowledge_id === "string" ? req.query.knowledge_id : null;
        const q = typeof req.query.q === "string" ? req.query.q : null;
        let citations: import("../lib/brainIntelligence/types.ts").BrainCitation[] = [];
        if (q) {
            const g = await gbrainGround(tenantOf(res), product as Product, q);
            citations = citationsFromGrounding(g);
        }
        res.json({
            graph: buildKnowledgeGraph({ seed_id: knowledgeId, citations }),
        });
    });

    router.get("/brain-intel/search", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const q = typeof req.query.q === "string" ? req.query.q : "";
        const knowledgeId =
            typeof req.query.knowledge_id === "string" ? req.query.knowledge_id : null;
        const out = await searchBrainIntelligence(tenantOf(res), product as Product, q, {
            knowledge_id: knowledgeId,
        });
        res.json(out);
    });

    router.post("/brain-intel/reports", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const kind = (req.body?.kind || "knowledge") as BrainReport["kind"];
        const out = await buildBrainReport({
            tenant: tenantOf(res),
            product: product as Product,
            kind,
            query: typeof req.body?.query === "string" ? req.body.query : null,
            knowledge_id: typeof req.body?.knowledge_id === "string" ? req.body.knowledge_id : null,
        });
        if (!out.ok || !out.report) {
            res.status(409).json({ error: out.error || "report_failed" });
            return;
        }
        res.status(201).json({ report: out.report });
    });

    router.post("/brain-intel/run", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const out = await executeBrainRecipe({
            tenantId: tenantOf(res),
            product: product as Product,
            utterance: typeof req.body?.utterance === "string" ? req.body.utterance : null,
            recipe_id: typeof req.body?.recipe_id === "string" ? req.body.recipe_id : null,
            query: typeof req.body?.query === "string" ? req.body.query : null,
            knowledge_id: typeof req.body?.knowledge_id === "string" ? req.body.knowledge_id : null,
            report_kind:
                typeof req.body?.report_kind === "string"
                    ? (req.body.report_kind as BrainReport["kind"])
                    : null,
            accept_low_confidence: req.body?.accept_low_confidence === true,
        });
        res.status(out.ok ? 200 : 409).json(out);
    });

    return router;
}
