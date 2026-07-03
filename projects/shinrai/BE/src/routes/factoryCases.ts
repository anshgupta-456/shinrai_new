/**
 * Factory RFQ case routes — exhibition workflow API.
 */
import { Router } from "express";
import { openNs } from "../lib/nsDb.ts";
import { DRAWING_THREAD_LABEL } from "../lib/drawingEmailHook.ts";
import {
    buildQuoteEstimate,
    createFactoryCase,
    factoryWorkflowStats,
    getFactoryCase,
    linkFactoryCaseFile,
    listFactoryCases,
    patchFactoryCase,
    seedDemoCasesIfEmpty,
} from "../lib/factoryCases.ts";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";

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
        if (body.quote_estimate === null) patch.quote_estimate = null;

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

        const brief =
            typeof req.body?.brief === "string" && req.body.brief.trim()
                ? req.body.brief.trim()
                : existing.quote_brief?.trim() ||
                  `${existing.title_en} / ${existing.customer_en}`;

        const locale = req.body?.locale === "ja" ? "ja" : "en";
        const estimate = buildQuoteEstimate(brief);

        const draftMd =
            locale === "ja"
                ? `# 見積ドラフト\n\n## 依頼内容\n${brief}\n\n## 概算\n- 小計: ¥${estimate.subtotal.toLocaleString("ja-JP")}\n- 消費税: ¥${estimate.tax.toLocaleString("ja-JP")}\n- 合計: ¥${estimate.total.toLocaleString("ja-JP")}\n- 納期: ${estimate.lead_time_days}営業日\n`
                : `# Quote Draft\n\n## RFQ\n${brief}\n\n## Estimate\n- Subtotal: ¥${estimate.subtotal.toLocaleString("en-US")}\n- Tax: ¥${estimate.tax.toLocaleString("en-US")}\n- Total: ¥${estimate.total.toLocaleString("en-US")}\n- Lead time: ${estimate.lead_time_days} business days\n`;

        const updated = patchFactoryCase(tenantId, "factory", caseId, {
            stage: "quotes",
            quote_brief: brief,
            quote_draft_md: draftMd,
            quote_estimate: estimate,
            progress_en: "Mitsumori draft ready for operator review.",
            progress_ja: "見積ドラフトが確認待ちです。",
        });

        res.json({ case: updated, estimate });
    });

    return router;
}
