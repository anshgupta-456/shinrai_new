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

type QuoteDraftResponse = {
    brief: string;
    draft_md: string;
    matches: QuoteMatchRow[];
    note_en: string | null;
    note_ja: string | null;
};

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
        const grounded = await groundInBrain(tenantId, product, `過去見積 類似案件: ${brief}`);
        const matches: QuoteMatchRow[] = (grounded?.citations ?? []).slice(0, topK).map((c, i) => ({
            id: `match-${i + 1}`,
            score: Math.max(0, 1 - i * 0.08),
            excerpt: (c.quote ?? "").slice(0, 700),
            source_title: c.title ?? c.document_id ?? "document",
            source_id: c.document_id ?? "",
            page: c.page_start ?? null,
        }));
        const draft = locale === "ja" ? draftJa(brief, matches) : draftEn(brief, matches);
        const body: QuoteDraftResponse = {
            brief,
            draft_md: draft,
            matches,
            note_en:
                matches.length > 0
                    ? null
                    : "Draft created without similar quote evidence. Fill pricing and lead-time assumptions manually.",
            note_ja:
                matches.length > 0
                    ? null
                    : "類似見積の根拠なしでドラフトを作成しました。価格・納期の前提は手入力で確認してください。",
        };
        res.json(body);
    });

    return router;
}

function evidenceLines(matches: QuoteMatchRow[], locale: "en" | "ja"): string {
    if (!matches.length) return locale === "ja" ? "- [TBD] 類似見積なし" : "- [TBD] No similar quote found";
    return matches
        .map((m, i) => {
            const page = m.page !== null ? (locale === "ja" ? ` p.${m.page}` : ` p.${m.page}`) : "";
            return `- [${i + 1}] ${m.source_title}${page}: ${m.excerpt.replace(/\s+/g, " ").slice(0, 180)}`;
        })
        .join("\n");
}

function draftJa(brief: string, matches: QuoteMatchRow[]): string {
    return `# 見積ドラフト

## 依頼内容
${brief}

## 類似見積・根拠
${evidenceLines(matches, "ja")}

## 見積条件
| 項目 | 内容 |
| --- | --- |
| 品名 | [TBD] |
| 材質 | [TBD] |
| 数量 | [TBD] |
| 加工内容 | [TBD] |
| 表面処理 | [TBD] |
| 単価 | [TBD] |
| 金額 | [TBD] |
| 納期 | [TBD] |
| 見積有効期限 | [TBD] |

## オペレーター確認事項
- 図面寸法、材質、数量、表面処理を原本と照合してください。
- 類似見積は参考情報です。最終価格、納期、税区分、送料は担当者が確認してください。
- 送付前に承認ゲートで内容を確認してください。
`;
}

function draftEn(brief: string, matches: QuoteMatchRow[]): string {
    return `# Quote Draft

## RFQ
${brief}

## Similar Quote Evidence
${evidenceLines(matches, "en")}

## Quote Terms
| Item | Value |
| --- | --- |
| Part name | [TBD] |
| Material | [TBD] |
| Quantity | [TBD] |
| Process | [TBD] |
| Surface treatment | [TBD] |
| Unit price | [TBD] |
| Total | [TBD] |
| Lead time | [TBD] |
| Quote validity | [TBD] |

## Operator Checks
- Verify drawing dimensions, material, quantity, and surface treatment against the original source.
- Similar quotes are evidence, not final pricing. Confirm price, delivery, tax, and freight manually.
- Review through the approval gate before sending.
`;
}
