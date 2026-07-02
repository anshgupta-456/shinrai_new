/**
 * conductor.ts — the SHINRAI Conductor (Fugu-Ultra-style role orchestration).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Sakana Fugu Ultra coordinates a model POOL by assigning roles (Thinker /
 * Worker / Verifier) instead of one monolithic call. On our on-prem stack the
 * roles map to the models we already serve:
 *
 *   WORKER  = E4B fast lane (SHINRAI_FASTLANE_URL). Cheap, ~sub-second. It runs
 *             the PER-TURN PLAN here: one classification deciding whether the
 *             turn needs the web, whether to pre-ground in the brain, and how
 *             hard it is (simple | deep). This replaces the brittle keyword
 *             regexes with a real (tiny) classifier.
 *   THINKER = the 26B agentic runtime (agentRuntime.runChatTurn). UNCHANGED — it
 *             still owns tools, the moat mint, and the streamed answer. The plan
 *             only shapes its inputs (web gate + grounding), never its authority.
 *   VERIFIER= reserved for the eval-gated next slice (a grounded-faithfulness
 *             check emitting an ADDITIVE trust signal — never a blocking rewrite,
 *             because post-answer reflexion measured net-negative on this stack).
 *
 * SAFETY: fail-SOFT by construction. Any error / timeout / malformed reply →
 * fall back to the deterministic heuristics the caller passes in. Gated by
 * SHINRAI_CONDUCTOR (default ON); set =0 to force pure-heuristic routing.
 */
import { llmComplete } from "./llm.ts";

export type TurnComplexity = "simple" | "deep";

export interface TurnPlan {
    /** Should this turn be allowed to use web tools? */
    web: boolean;
    /** Should the BE pre-ground the turn in the product's GBrain? */
    ground: boolean;
    /** Routing signal for downstream depth (advisory; the 26B stays the brain). */
    complexity: TurnComplexity;
    /** Where the plan came from — for observability. */
    source: "conductor" | "heuristic";
}

export interface PlanHeuristics {
    /** Deterministic web-intent guess (the caller's regex fallback). */
    web: boolean;
    /** Deterministic ground-intent guess (the caller's regex fallback). */
    ground: boolean;
}

function conductorEnabled(): boolean {
    return (process.env.SHINRAI_CONDUCTOR ?? "1") !== "0";
}

const PLAN_SYSTEM =
    "You are the SHINRAI Conductor's fast router. Classify ONE user turn for an " +
    "on-prem enterprise assistant. Reply with ONLY a compact JSON object, no prose:\n" +
    '{"web": <bool>, "ground": <bool>, "complexity": "simple"|"deep"}\n' +
    "- web=true iff answering well needs CURRENT or EXTERNAL info the private " +
    "knowledge base cannot hold (news, prices, weather, latest releases, live " +
    "facts, anything time-sensitive or public-web). Casual chat / rewriting / " +
    "reasoning about provided text = false.\n" +
    "- ground=true iff the turn refers to the user's OWN documents, emails, " +
    "files, meetings, contracts, or asks to summarize/search/cite internal " +
    "knowledge. Generic world-knowledge Q&A = false.\n" +
    "- complexity=\"deep\" for multi-step reasoning, nuanced JA keigo drafting, " +
    "grading/quote/spec analysis, legal/financial nuance; else \"simple\".\n" +
    "Judge THIS message only. Output JSON only.";

/**
 * Plan a turn with the E4B Worker. Fail-soft: returns the heuristic plan on any
 * failure (disabled, timeout, non-JSON, missing fields). Bounded ~8s.
 */
export async function planTurn(
    message: string,
    heuristics: PlanHeuristics,
): Promise<TurnPlan> {
    const fallback: TurnPlan = {
        web: heuristics.web,
        ground: heuristics.ground,
        complexity: "simple",
        source: "heuristic",
    };
    if (!conductorEnabled()) return fallback;
    const text = message.trim();
    if (!text) return fallback;
    try {
        const raw = await llmComplete(
            [
                { role: "system", content: PLAN_SYSTEM },
                { role: "user", content: text.slice(0, 4000) },
            ],
            { fast: true, json: true, maxTokens: 120, temperature: 0, timeoutMs: 8000 },
        );
        const parsed = JSON.parse(raw) as Partial<{
            web: unknown;
            ground: unknown;
            complexity: unknown;
        }>;
        const web = typeof parsed.web === "boolean" ? parsed.web : heuristics.web;
        const ground = typeof parsed.ground === "boolean" ? parsed.ground : heuristics.ground;
        const complexity: TurnComplexity = parsed.complexity === "deep" ? "deep" : "simple";
        // Union with the heuristics for the two SAFETY-biased signals: if EITHER
        // the classifier OR the keyword heuristic says "web/ground needed", honour
        // it (a missed web-enable dead-ends the user; a spurious one is harmless —
        // the model only uses the tool if it helps). This keeps the founder's
        // "always/auto web" intent even if the tiny router is unsure.
        return {
            web: web || heuristics.web,
            ground: ground || heuristics.ground,
            complexity,
            source: "conductor",
        };
    } catch {
        return fallback;
    }
}
