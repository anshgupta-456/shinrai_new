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
import { mergeApprovalMeta } from "./approvalMeta.ts";
import { documentText } from "./gbrainClient.ts";
import { llmComplete } from "./llm.ts";
import { isLocalFirst } from "./localFirst/config.ts";
import { openLocalChatStore } from "./localFirst/chats.ts";

const GENIUS_TIMEOUT_MS = 120_000;
const PASS_TEMPS = [0.3, 0.9];
// One DISTINCT seed per pass (W0.2). This check works by sampling the same grade
// twice and looking for disagreement, so the passes must stay independent. With a
// process-wide SHINRAI_LLM_SEED pinned, both passes would otherwise inherit the
// same seed — correlating them, and degrading to a silent no-op if the two
// temperatures were ever equalised. Explicit per-pass seeds make the check both
// reproducible AND genuinely independent; it is currently neither.
const PASS_SEEDS = [10_007, 20_011];

/**
 * E1.6 / F10 — re-grade the stored submission (and rubric, when bound), not
 * the chat turn. The user message used to be the material, so this check
 * inherited F1's blindness: it scored whatever the teacher typed, not the
 * sheet. Chat text is only a fallback when GBrain/local extract is empty.
 */
async function retrievedMaterial(
    tenant: string,
    product: Product,
    body: Record<string, string> | undefined,
): Promise<string> {
    if (!body) return "";
    const submissionId = (body.submission_id ?? "").trim();
    const rubricId = (body.rubric_file_id ?? "").trim();
    const parts: string[] = [];
    if (submissionId) {
        const text = (await documentText(tenant, product, submissionId)).trim();
        if (text) parts.push(`----- SUBMISSION -----\n${text}`);
    }
    if (rubricId) {
        const text = (await documentText(tenant, product, rubricId)).trim();
        if (text) parts.push(`----- RUBRIC -----\n${text}`);
    }
    return parts.join("\n\n");
}

async function regrade(
    material: string,
    student: string,
    temperature: number,
    seed: number,
): Promise<number | null> {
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
            { fast: false, json: true, maxTokens: 4096, temperature, seed, timeoutMs: GENIUS_TIMEOUT_MS },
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
    /** Chat-turn fallback. Prefer the retrieved submission/rubric when present. */
    material: string;
    /**
     * The draft's VERIFIED body (E1.6). The score and subject are read from here
     * when available; the title regex below is only a fallback. Deriving facts by
     * scraping a display string meant this check silently no-opped the moment
     * `title_of` changed — a check that can disappear without failing is worse
     * than no check.
     */
    body?: Record<string, string>;
}): void {
    const { tenant, product, draftId, title, material, body } = opts;
    const bodyScore = body?.score !== undefined ? Number(body.score) : Number.NaN;
    const bodySubject = (body?.submission_id ?? "").trim();
    // Fallback only: the mint title convention "Grade <score> for <student>".
    const m = /Grade\s+(\d+)\s+for\s+(\S+)/i.exec(title);
    const draftScore = Number.isFinite(bodyScore) ? bodyScore : m ? Number(m[1]) : Number.NaN;
    const student = bodySubject || (m ? m[2] : "");
    if (!Number.isFinite(draftScore) || !student) return;
    if (!material.trim() && !(body?.submission_id ?? "").trim()) return;
    void (async () => {
        const retrieved = await retrievedMaterial(tenant, product, body);
        const used = retrieved.trim() ? retrieved : material;
        if (!used.trim()) return;
        const scores = (
            await Promise.all(
                PASS_TEMPS.map((t, i) => regrade(used, student, t, PASS_SEEDS[i])),
            )
        ).filter((s): s is number => s !== null);
        if (scores.length === 0) return;
        const agree = scores.every((s) => s === draftScore);
        try {
            // Static imports (not dynamic) — fire-and-forget must not race a
            // cold module load against observers (tests / sequential drafts).
            const h = isLocalFirst()
                ? openLocalChatStore(tenant, product)
                : getDb().open(tenant, product);
            // MERGE, never set: the evidence check (gradeEvidence.ts) writes the
            // same meta column on the same draft, and a bare set would erase
            // whichever verdict finished first.
            mergeApprovalMeta(h, draftId, {
                consistency: agree ? "agree" : "disagree",
                draft_score: draftScore,
                recheck_scores: scores,
            });
        } catch (err) {
            // eslint-disable-next-line no-console
            console.warn("[consistency] meta write failed:", err);
        }
    })();
}
