/**
 * consistency.ts — grading self-consistency (P9·3, the MoA pattern
 * re-implemented Core-side; never re-vendored).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * When a grading_commit draft lands, re-grade the same material with N
 * temperature-varied passes of the SAME genius. Disagreement → an advisory
 * 「要確認」flag on the approval row (display only — never blocks, never
 * auto-resolves; the human gate stays the authority). Motivated by the
 * 2026-06-12 live finding: delegate children graded leniently.
 */
import { getDb } from "../db/shinraiDb.ts";
import type { Product } from "./product.ts";

const GENIUS_TIMEOUT_MS = 120_000;
const PASS_TEMPS = [0.3, 0.9];

function geniusUrl(): string {
    return (process.env.SHINRAI_GENIUS_URL || "http://llm-genius:8080/v1").replace(/\/+$/, "");
}

async function regrade(material: string, student: string, temperature: number): Promise<number | null> {
    try {
        const res = await fetch(`${geniusUrl()}/chat/completions`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            signal: AbortSignal.timeout(GENIUS_TIMEOUT_MS),
            body: JSON.stringify({
                model: "shinrai-genius",
                max_tokens: 4096,
                temperature,
                response_format: { type: "json_object" },
                messages: [
                    {
                        role: "user",
                        content:
                            `Grade the submission of student "${student}" STRICTLY against the ` +
                            `answer key in the material below. Award points ONLY for exactly ` +
                            `correct answers. Respond ONLY {"student":"…","score":<int>,"max":<int>}.` +
                            `\n\n----- MATERIAL -----\n${material.slice(0, 8000)}`,
                    },
                ],
            }),
        });
        if (!res.ok) return null;
        const body = (await res.json()) as { choices?: { message?: { content?: string } }[] };
        const m = /\{[\s\S]*\}/.exec(body.choices?.[0]?.message?.content ?? "");
        if (!m) return null;
        const parsed = JSON.parse(m[0]) as { score?: unknown };
        return typeof parsed.score === "number" ? parsed.score : null;
    } catch {
        return null;
    }
}

/** Fire-and-forget: attach a consistency verdict to a grading draft. */
export function checkGradingConsistency(opts: {
    tenant: string;
    product: Product;
    draftId: string;
    title: string;
    /** The turn's user message — carries the submissions + answer key. */
    material: string;
}): void {
    const { tenant, product, draftId, title, material } = opts;
    // the mint title convention: "Grade <score> for <student>"
    const m = /Grade\s+(\d+)\s+for\s+(\S+)/i.exec(title);
    if (!m || !material.trim()) return;
    const draftScore = Number(m[1]);
    const student = m[2];
    void (async () => {
        const scores = (
            await Promise.all(PASS_TEMPS.map((t) => regrade(material, student, t)))
        ).filter((s): s is number => s !== null);
        if (scores.length === 0) return;
        const agree = scores.every((s) => s === draftScore);
        try {
            getDb()
                .open(tenant, product)
                .setApprovalMeta(
                    draftId,
                    JSON.stringify({
                        consistency: agree ? "agree" : "disagree",
                        draft_score: draftScore,
                        recheck_scores: scores,
                    }),
                );
        } catch (err) {
            // eslint-disable-next-line no-console
            console.warn("[consistency] meta write failed:", err);
        }
    })();
}
