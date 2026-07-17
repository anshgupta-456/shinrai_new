/**
 * Quote matching — deck Use case ② (過去見積マッチング).
 * Uses GBrain retrieval until dedicated quote corpus schema (M3.2) lands.
 *
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { Router } from "express";
import { createEvidenceQuoteDraft, type QuoteMatchRow } from "../lib/quoteDraft.ts";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";

export function quotesRouter(): Router {
    const router = Router();

    router.post("/quotes/match", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        if (product !== "factory") {
            res.status(403).json({ error: "product_mismatch", message: "Quotes require product=factory" });
            return;
        }

        const brief =
            typeof req.body?.brief === "string"
                ? req.body.brief.trim()
                : typeof req.body?.query === "string"
                  ? req.body.query.trim()
                  : "";
        if (!brief) {
            res.status(400).json({ error: "bad_request", message: "brief required" });
            return;
        }

        const topK = Math.min(Math.max(Number(req.body?.top_k) || 3, 1), 10);
        const tenantId = tenantOf(res);

        const draft = await createEvidenceQuoteDraft(tenantId, product, brief, "en", topK);
        res.json({ brief, matches: draft.matches, note_en: draft.note_en, note_ja: draft.note_ja });
    });

    router.post("/quotes/draft", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        if (product !== "factory") {
            res.status(403).json({ error: "product_mismatch", message: "Quotes require product=factory" });
            return;
        }

        const brief =
            typeof req.body?.brief === "string"
                ? req.body.brief.trim()
                : typeof req.body?.query === "string"
                  ? req.body.query.trim()
                  : "";
        if (!brief) {
            res.status(400).json({ error: "bad_request", message: "brief required" });
            return;
        }

        const locale = req.body?.locale === "ja" ? "ja" : "en";
        const topK = Math.min(Math.max(Number(req.body?.top_k) || 5, 1), 10);
        const tenantId = tenantOf(res);
        res.json(await createEvidenceQuoteDraft(tenantId, product, brief, locale, topK));
    });

    return router;
}
