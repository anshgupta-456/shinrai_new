/**
 * Factory RFQ case routes — exhibition workflow API.
 */
import { Router } from "express";
import { openNs } from "../lib/nsDb.ts";
import { DRAWING_THREAD_LABEL } from "../lib/drawingEmailHook.ts";
import {
    createFactoryCase,
    factoryWorkflowStats,
    getFactoryCase,
    linkFactoryCaseFile,
    listFactoryCases,
    patchFactoryCase,
    seedDemoCasesIfEmpty,
} from "../lib/factoryCases.ts";
import {
    attachVerifiedCadContext,
    createEvidenceQuoteDraft,
    isCadQuoteReady,
    type FactoryCadQuoteState,
} from "../lib/quoteDraft.ts";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";

const FACTORY_JOB_ID = /^[0-9a-f]{32}$/;

function factoryUrl(): string {
    // Host-side default (:8420). Compose overrides to http://factory:8420 on shinrai-net.
    return (process.env.SHINRAI_FACTORY_URL || "http://127.0.0.1:8420").replace(/\/+$/, "");
}

async function caseCadJob(tenantId: string, jobId: string): Promise<FactoryCadQuoteState | null> {
    if (!FACTORY_JOB_ID.test(jobId)) return null;
    const upstream = await fetch(`${factoryUrl()}/jobs/${jobId}`, {
        headers: { "X-Shinrai-Tenant": tenantId, "X-Shinrai-Product": "factory" },
        signal: AbortSignal.timeout(30_000),
    });
    if (!upstream.ok) return null;
    return (await upstream.json()) as FactoryCadQuoteState;
}

function requireFactory(req: Parameters<typeof productOf>[0], res: Parameters<typeof tenantOf>[0]): boolean {
    const product = productOf(req, res);
    if (!product) return false;
    if (product !== "factory") {
        res.status(403).json({ error: "product_mismatch", message: "Factory cases require product=factory" });
        return false;
    }
    return true;
}

export function factoryCasesRouter(): Router {
    const router = Router();

    router.get("/factory/cases/stats", requireAuth, (req, res) => {
        if (!requireFactory(req, res)) return;
        const tenantId = tenantOf(res);
        const h = openNs(tenantId, "factory");
        const threads = h.listInboxThreadsByLabel(DRAWING_THREAD_LABEL, 50);
        const cases = listFactoryCases(tenantId, "factory", 200);
        const linkedThreadIds = cases.map((c) => c.thread_id).filter(Boolean) as string[];
        const pending = h.listDrafts("pending");
        res.json({
            stats: factoryWorkflowStats(tenantId, "factory", {
                drawingThreads: threads.length,
                linkedThreadIds,
                pendingApprovals: pending.length,
            }),
        });
    });

    router.get("/factory/cases", requireAuth, (req, res) => {
        if (!requireFactory(req, res)) return;
        const tenantId = tenantOf(res);
        seedDemoCasesIfEmpty(tenantId, "factory");
        const limit = Math.min(Math.max(Number(req.query.limit) || 50, 1), 100);
        res.json({ cases: listFactoryCases(tenantId, "factory", limit) });
    });

    router.post("/factory/cases", requireAuth, (req, res) => {
        if (!requireFactory(req, res)) return;
        const tenantId = tenantOf(res);
        const body = req.body ?? {};
        const customerEn = typeof body.customer_en === "string" ? body.customer_en.trim() : "";
        const customerJa = typeof body.customer_ja === "string" ? body.customer_ja.trim() : customerEn;
        const titleEn = typeof body.title_en === "string" ? body.title_en.trim() : "";
        const titleJa = typeof body.title_ja === "string" ? body.title_ja.trim() : titleEn;
        if (!customerEn || !titleEn) {
            res.status(400).json({ error: "bad_request", message: "customer_en and title_en required" });
            return;
        }

        const created = createFactoryCase(tenantId, "factory", {
            customer_en: customerEn,
            customer_ja: customerJa || customerEn,
            title_en: titleEn,
            title_ja: titleJa || titleEn,
            tier: body.tier === "easy" || body.tier === "complex" ? body.tier : "standard",
            priority: body.priority === "high" || body.priority === "low" ? body.priority : "normal",
            due: typeof body.due === "string" ? body.due : undefined,
            thread_id: typeof body.thread_id === "string" ? body.thread_id : null,
            progress_en: typeof body.progress_en === "string" ? body.progress_en : undefined,
            progress_ja: typeof body.progress_ja === "string" ? body.progress_ja : undefined,
        });
        res.status(201).json({ case: created });
    });

    router.post("/factory/cases/from-thread", requireAuth, (req, res) => {
        if (!requireFactory(req, res)) return;
        const tenantId = tenantOf(res);
        const threadId = typeof req.body?.thread_id === "string" ? req.body.thread_id.trim() : "";
        const subject = typeof req.body?.subject === "string" ? req.body.subject.trim() : "Drawing RFQ";
        if (!threadId) {
            res.status(400).json({ error: "bad_request", message: "thread_id required" });
            return;
        }

        const created = createFactoryCase(tenantId, "factory", {
            customer_en: subject.slice(0, 80),
            customer_ja: subject.slice(0, 80),
            title_en: "Drawing RFQ from email",
            title_ja: "メールからの図面RFQ",
            thread_id: threadId,
            tier: "standard",
            progress_en: "Email intake linked — confirm case folder.",
            progress_ja: "メール受付を紐付けました — 案件フォルダを確認してください。",
        });
        res.status(201).json({ case: created });
    });

    router.get("/factory/cases/:caseId", requireAuth, (req, res) => {
        if (!requireFactory(req, res)) return;
        const tenantId = tenantOf(res);
        const caseId = String(req.params.caseId ?? "").trim();
        const detail = getFactoryCase(tenantId, "factory", caseId);
        if (!detail) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        res.json({ case: detail });
    });

    router.patch("/factory/cases/:caseId", requireAuth, (req, res) => {
        if (!requireFactory(req, res)) return;
        const tenantId = tenantOf(res);
        const caseId = String(req.params.caseId ?? "").trim();
        const body = req.body ?? {};
        const patch: Parameters<typeof patchFactoryCase>[3] = {};
        if (typeof body.stage === "string") patch.stage = body.stage as typeof patch.stage;
        if (typeof body.progress_en === "string") patch.progress_en = body.progress_en;
        if (typeof body.progress_ja === "string") patch.progress_ja = body.progress_ja;
        if (body.job_id === null || typeof body.job_id === "string") patch.job_id = body.job_id;
        if (body.quote_brief === null || typeof body.quote_brief === "string") patch.quote_brief = body.quote_brief;
        if (body.quote_draft_md === null || typeof body.quote_draft_md === "string") {
            patch.quote_draft_md = body.quote_draft_md;
        }
        const updated = patchFactoryCase(tenantId, "factory", caseId, patch);
        if (!updated) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        res.json({ case: updated });
    });

    router.post("/factory/cases/:caseId/files", requireAuth, (req, res) => {
        if (!requireFactory(req, res)) return;
        const tenantId = tenantOf(res);
        const caseId = String(req.params.caseId ?? "").trim();
        const fileId = typeof req.body?.file_id === "string" ? req.body.file_id.trim() : "";
        const name = typeof req.body?.name === "string" ? req.body.name.trim() : fileId;
        const kind = typeof req.body?.kind === "string" ? req.body.kind.trim() : "doc";
        const folderSlot = typeof req.body?.folder_slot === "string" ? req.body.folder_slot.trim() : "02_drawings";
        if (!fileId) {
            res.status(400).json({ error: "bad_request", message: "file_id required" });
            return;
        }
        const updated = linkFactoryCaseFile(tenantId, "factory", caseId, {
            file_id: fileId,
            name,
            kind,
            folder_slot: folderSlot,
        });
        if (!updated) {
            res.status(404).json({ error: "not_found" });
            return;
        }
        res.json({ case: updated });
    });

    router.post("/factory/cases/:caseId/quote/draft", requireAuth, async (req, res) => {
        if (!requireFactory(req, res)) return;
        const tenantId = tenantOf(res);
        const caseId = String(req.params.caseId ?? "").trim();
        const existing = getFactoryCase(tenantId, "factory", caseId);
        if (!existing) {
            res.status(404).json({ error: "not_found" });
            return;
        }

        const requestedBrief =
            typeof req.body?.brief === "string" && req.body.brief.trim()
                ? req.body.brief.trim()
                : existing.quote_brief?.trim() ||
                  `${existing.title_en} / ${existing.customer_en}`;
        if (requestedBrief.length > 12_000) {
            res.status(400).json({ error: "bad_request", message: "brief too long" });
            return;
        }

        const locale = req.body?.locale === "ja" ? "ja" : "en";
        let cadJob: FactoryCadQuoteState | null = null;
        if (existing.job_id) {
            try {
                cadJob = await caseCadJob(tenantId, existing.job_id);
            } catch {
                res.status(502).json({ error: "cad_review_unavailable" });
                return;
            }
            if (!cadJob) {
                res.status(422).json({ error: "cad_review_required" });
                return;
            }
            if (!isCadQuoteReady(cadJob)) {
                res.status(422).json({ error: "cad_review_required" });
                return;
            }
        }

        const quote = await createEvidenceQuoteDraft(
            tenantId,
            "factory",
            attachVerifiedCadContext(requestedBrief, cadJob),
            locale,
        );

        const updated = patchFactoryCase(tenantId, "factory", caseId, {
            stage: "quotes",
            quote_brief: requestedBrief,
            quote_draft_md: quote.draft_md,
            progress_en:
                quote.matches.length > 0
                    ? "Mitsumori draft is ready with similar-quote evidence."
                    : "Mitsumori draft is ready; commercial assumptions need operator input.",
            progress_ja:
                quote.matches.length > 0
                    ? "類似見積の根拠を含む見積ドラフトを作成しました。"
                    : "見積ドラフトを作成しました。商業条件は担当者が入力してください。",
        });

        res.json({ case: updated, ...quote });
    });

    return router;
}
