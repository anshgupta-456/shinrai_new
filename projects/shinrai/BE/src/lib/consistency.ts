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
import { llmComplete } from "./llm.ts";
import { isLocalFirst } from "./localFirst/config.ts";
import { openLocalChatStore } from "./localFirst/chats.ts";

const GENIUS_TIMEOUT_MS = 120_000;
const PASS_TEMPS = [0.3, 0.9];

async function regrade(material: string, student: string, temperature: number): Promise<number | null> {
    try {
        // Grading is correctness-critical → the GENIUS lane (fast:false), not the fast-lane.
        // Routes through the shared LLM client so the transport/policy lives in one place.
        const content = await llmComplete(
            [
                {
                    role: "user",
                    content:
                        `Grade the submission of student "${student}" STRICTLY against the ` +
                        `answer key in the material below. Award points ONLY for exactly ` +
                        `correct answers. Respond ONLY {"student":"…","score":<int>,"max":<int>}.` +
                        `\n\n----- MATERIAL -----\n${material.slice(0, 8000)}`,
                },
            ],
            { fast: false, json: true, maxTokens: 4096, temperature, timeoutMs: GENIUS_TIMEOUT_MS },
        );
        const m = /\{[\s\S]*\}/.exec(content);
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
            // Static imports (not dynamic) — fire-and-forget must not race a
            // cold module load against observers (tests / sequential drafts).
            const h = isLocalFirst()
                ? openLocalChatStore(tenant, product)
                : getDb().open(tenant, product);
            h.setApprovalMeta(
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
