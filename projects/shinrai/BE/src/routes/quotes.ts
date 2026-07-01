/**
 * Quote matching — deck Use case ② (過去見積マッチング).
 * Uses GBrain retrieval until dedicated quote corpus schema (M3.2) lands.
 *
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { Router } from "express";
import { groundInBrain } from "../lib/brainClient.ts";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";

export type QuoteMatchRow = {
    id: string;
    score: number;
    excerpt: string;
    source_title: string;
    source_id: string;
    page: number | null;
};

export function quotesRouter(): Router {
    const router = Router();

    router.post("/quotes/match", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        if (product !== "corporate") {
            res.status(403).json({ error: "product_mismatch", message: "Quotes require product=corporate" });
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

        const query = `過去見積 類似案件: ${brief}`;
        const grounded = await groundInBrain(tenantId, product, query);
        if (!grounded?.citations?.length) {
            res.json({
                brief,
                matches: [] as QuoteMatchRow[],
                note_en: "No similar quotes indexed yet. Upload past quote PDFs/XLSX to Files + Brain.",
                note_ja: "類似見積が見つかりません。過去見積PDF/XLSXをファイルに取り込みBrainへインデックスしてください。",
            });
            return;
        }

        const matches: QuoteMatchRow[] = grounded.citations.slice(0, topK).map((c, i) => ({
            id: `match-${i + 1}`,
            score: Math.max(0, 1 - i * 0.08),
            excerpt: (c.quote ?? "").slice(0, 480),
            source_title: c.title ?? c.document_id ?? "document",
            source_id: c.document_id ?? "",
            page: c.page_start ?? null,
        }));

        res.json({
            brief,
            matches,
            note_en: null,
            note_ja: null,
        });
    });

    return router;
}
