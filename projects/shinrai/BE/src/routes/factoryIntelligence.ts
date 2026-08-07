/**
 * Programme C — Factory Intelligence HTTP façade.
 * Consumes Factory Runtime (cases + job snapshots); never calls Spark/SIL/CAD kernels.
 * Mounted when SHINRAI_FACTORY_INTELLIGENCE=1.
 */
import { Router } from "express";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import {
    isFactoryIntelligenceEnabled,
    listFactoryRecipes,
    listFactoryWorkspace,
    getFactoryMetadata,
    buildDrawingView,
    annotateDrawing,
    bookmarkDrawing,
    highlightDrawing,
    trackRevision,
    cadWorkflowStatus,
    runFactoryQa,
    buildFactoryReport,
    listFactoryReports,
    compareRevisions,
    searchFactoryIntelligence,
    buildFactoryMemory,
    executeFactoryRecipe,
    upsertJobSnapshot,
    jobSnapshotFromRuntimeJson,
} from "../lib/factoryIntelligence/index.ts";
import type { Product } from "../lib/product.ts";
import type { FactoryAnnotation, FactoryReport } from "../lib/factoryIntelligence/types.ts";

function requireFlag(_req: unknown, res: import("express").Response, next: () => void): void {
    if (!isFactoryIntelligenceEnabled()) {
        res.status(404).json({ error: "not_found" });
        return;
    }
    next();
}

export function factoryIntelligenceRouter(): Router {
    const router = Router();
    router.use(requireFlag);

    router.get("/factory-intel/recipes", requireAuth, (_req, res) => {
        res.json({ wave: "programme-c", recipes: listFactoryRecipes() });
    });

    router.get("/factory-intel/workspace", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const folder =
            typeof req.query.folder === "string" ? (req.query.folder as "all") : "all";
        const limit =
            typeof req.query.limit === "string" ? Number(req.query.limit) : 100;
        res.json({
            items: listFactoryWorkspace(tenantOf(res), product as Product, {
                folder,
                limit: Number.isFinite(limit) ? limit : 100,
            }),
        });
    });

    router.get("/factory-intel/cases/:id", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const out = getFactoryMetadata(tenantOf(res), product as Product, req.params.id);
        if (!out.case && !out.workspace) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        res.json(out);
    });

    router.get("/factory-intel/jobs/:jobId/drawing", requireAuth, (req, res) => {
        const out = buildDrawingView(req.params.jobId);
        res.status(out.ok ? 200 : 404).json(out);
    });

    router.get("/factory-intel/jobs/:jobId/workflow", requireAuth, (req, res) => {
        const out = cadWorkflowStatus(req.params.jobId);
        res.status(out.ok ? 200 : 404).json(out);
    });

    router.get("/factory-intel/jobs/:jobId/qa", requireAuth, (req, res) => {
        const out = runFactoryQa(req.params.jobId);
        res.status(out.ok ? 200 : 404).json(out);
    });

    router.get("/factory-intel/jobs/:jobId/revisions", requireAuth, (req, res) => {
        const out = compareRevisions(req.params.jobId);
        res.status(out.ok ? 200 : 404).json(out);
    });

    router.post("/factory-intel/jobs/:jobId/revisions", requireAuth, (req, res) => {
        const revision = typeof req.body?.revision === "string" ? req.body.revision : "";
        if (!revision) {
            res.status(400).json({ error: "invalid_request" });
            return;
        }
        const snap = trackRevision(
            req.params.jobId,
            revision,
            typeof req.body?.note === "string" ? req.body.note : undefined,
        );
        if (!snap) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        res.status(201).json({ job: snap });
    });

    router.post("/factory-intel/jobs/:jobId/annotations", requireAuth, (req, res) => {
        const kind = req.body?.kind as FactoryAnnotation["kind"];
        const allowed: FactoryAnnotation["kind"][] = [
            "note",
            "dimension",
            "tolerance",
            "standard",
            "bookmark",
            "highlight",
        ];
        if (!allowed.includes(kind)) {
            res.status(400).json({ error: "invalid_request" });
            return;
        }
        const text = typeof req.body?.text === "string" ? req.body.text : "";
        const a = annotateDrawing(req.params.jobId, { kind, text });
        if (!a) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        res.status(201).json({ annotation: a });
    });

    router.post("/factory-intel/jobs/:jobId/bookmarks", requireAuth, (req, res) => {
        const label = typeof req.body?.label === "string" ? req.body.label : "bookmark";
        const a = bookmarkDrawing(req.params.jobId, label);
        if (!a) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        res.status(201).json({ bookmark: a });
    });

    router.post("/factory-intel/jobs/:jobId/highlights", requireAuth, (req, res) => {
        const text = typeof req.body?.text === "string" ? req.body.text : "";
        const a = highlightDrawing(req.params.jobId, text);
        if (!a) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        res.status(201).json({ highlight: a });
    });

    router.post("/factory-intel/jobs/:jobId/reports", requireAuth, (req, res) => {
        const kind = (req.body?.kind || "qa") as FactoryReport["kind"];
        const allowed: FactoryReport["kind"][] = [
            "qa",
            "engineering",
            "inspection",
            "review_summary",
        ];
        if (!allowed.includes(kind)) {
            res.status(400).json({ error: "invalid_request" });
            return;
        }
        const out = buildFactoryReport({
            kind,
            job_id: req.params.jobId,
            case_id: typeof req.body?.case_id === "string" ? req.body.case_id : null,
        });
        if (!out.ok || !out.report) {
            res.status(404).json({ error: out.error || "not_found" });
            return;
        }
        res.status(201).json({ report: out.report });
    });

    router.get("/factory-intel/reports", requireAuth, (req, res) => {
        const id =
            typeof req.query.case_id === "string"
                ? req.query.case_id
                : typeof req.query.job_id === "string"
                  ? req.query.job_id
                  : "";
        if (!id) {
            res.status(400).json({ error: "invalid_request" });
            return;
        }
        res.json({ reports: listFactoryReports(id) });
    });

    router.get("/factory-intel/cases/:id/memory", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        res.json({
            memory: buildFactoryMemory(tenantOf(res), product as Product, req.params.id),
        });
    });

    router.get("/factory-intel/search", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const q = typeof req.query.q === "string" ? req.query.q : "";
        const caseId = typeof req.query.case_id === "string" ? req.query.case_id : null;
        const jobId = typeof req.query.job_id === "string" ? req.query.job_id : null;
        res.json({
            hits: searchFactoryIntelligence(tenantOf(res), product as Product, q, {
                case_id: caseId,
                job_id: jobId,
            }),
        });
    });

    /** Seed/hydrate job snapshot from Factory Runtime JSON (no CAD parse). */
    router.post("/factory-intel/jobs/hydrate", requireAuth, (req, res) => {
        if (req.body?.job_id && req.body?.ir_summary) {
            const snap = upsertJobSnapshot(req.body);
            res.status(201).json({ job: snap });
            return;
        }
        const raw =
            req.body?.job && typeof req.body.job === "object" ? req.body.job : req.body;
        if (!raw || typeof raw !== "object") {
            res.status(400).json({ error: "invalid_request" });
            return;
        }
        const obj = raw as Record<string, unknown>;
        if (!obj.id && !obj.job_id) {
            res.status(400).json({ error: "invalid_request" });
            return;
        }
        const snap = jobSnapshotFromRuntimeJson(obj);
        res.status(201).json({ job: snap });
    });

    router.post("/factory-intel/run", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        const out = await executeFactoryRecipe({
            tenantId: tenantOf(res),
            product: product as Product,
            utterance: typeof req.body?.utterance === "string" ? req.body.utterance : null,
            recipe_id: typeof req.body?.recipe_id === "string" ? req.body.recipe_id : null,
            case_id: typeof req.body?.case_id === "string" ? req.body.case_id : null,
            job_id: typeof req.body?.job_id === "string" ? req.body.job_id : null,
            query: typeof req.body?.query === "string" ? req.body.query : null,
            report_kind:
                typeof req.body?.report_kind === "string"
                    ? (req.body.report_kind as FactoryReport["kind"])
                    : null,
            accept_low_confidence: req.body?.accept_low_confidence === true,
        });
        res.status(out.ok ? 200 : 409).json(out);
    });

    return router;
}
