/**
 * Evidence-backed Factory quote drafting.
 *
 * Pricing and lead time are intentionally left for an operator when the
 * tenant has no verified historical quote evidence. A generated document must
 * never turn a deterministic placeholder into an apparent commercial offer.
 */
import { groundInBrain } from "./brainClient.ts";
import type { Product } from "./product.ts";

export type QuoteMatchRow = {
    id: string;
    score: number;
    excerpt: string;
    source_title: string;
    source_id: string;
    page: number | null;
};

export type QuoteDraft = {
    brief: string;
    draft_md: string;
    matches: QuoteMatchRow[];
    note_en: string | null;
    note_ja: string | null;
};

export type FactoryCadQuoteState = {
    quote_ready?: boolean;
    readiness?: string;
    spec_text?: { text?: string; en?: string; ja?: string } | null;
};

export function isCadQuoteReady(job: FactoryCadQuoteState): boolean {
    return job.quote_ready === true || job.readiness === "quote_ready";
}

export function attachVerifiedCadContext(brief: string, job: FactoryCadQuoteState | null): string {
    const spec = job?.spec_text;
    const text = typeof spec?.text === "string" ? spec.text : spec?.en ?? spec?.ja ?? "";
    if (!text.trim()) return brief;
    return `${brief}\n\nVerified CAD specification:\n${text.trim().slice(0, 4_000)}`;
}

export async function createEvidenceQuoteDraft(
    tenantId: string,
    product: Product,
    brief: string,
    locale: "en" | "ja",
    topK = 5,
): Promise<QuoteDraft> {
    const grounded = await groundInBrain(tenantId, product, `過去見積 類似案件: ${brief}`);
    const matches: QuoteMatchRow[] = (grounded?.citations ?? []).slice(0, topK).map((citation, index) => ({
        id: `match-${index + 1}`,
        score: Math.max(0, 1 - index * 0.08),
        excerpt: (citation.quote ?? "").slice(0, 700),
        source_title: citation.title ?? citation.document_id ?? "document",
        source_id: citation.document_id ?? "",
        page: citation.page_start ?? null,
    }));

    return {
        brief,
        draft_md: locale === "ja" ? draftJa(brief, matches) : draftEn(brief, matches),
        matches,
        note_en:
            matches.length > 0
                ? null
                : "No similar quote evidence is indexed. Confirm pricing, lead time, tax, and freight before approval.",
        note_ja:
            matches.length > 0
                ? null
                : "類似見積の根拠がありません。承認前に価格・納期・税・送料を確認してください。",
    };
}

function evidenceLines(matches: QuoteMatchRow[], locale: "en" | "ja"): string {
    if (!matches.length) return locale === "ja" ? "- [TBD] 類似見積なし" : "- [TBD] No similar quote found";
    return matches
        .map((match, index) => {
            const page = match.page !== null ? ` p.${match.page}` : "";
            return `- [${index + 1}] ${match.source_title}${page}: ${match.excerpt.replace(/\s+/g, " ").slice(0, 180)}`;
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
