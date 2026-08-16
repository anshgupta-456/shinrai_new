/**
 * Deterministic intent classification — keyword + regex scoring.
 * Never calls an LLM / Spark / SIL.
 */

import { listIntents } from "./intentRegistry.ts";
import type { ClassificationCandidate, ClassificationResult, IntentId } from "./types.ts";

const HIGH = 8;
const MEDIUM = 4;
const LOW = 2;

export function classifyUtterance(utterance: string): ClassificationResult {
    const text = String(utterance || "").trim();
    const lower = text.toLowerCase();
    /** @type {Map<IntentId, ClassificationCandidate>} */
    const scores = new Map<IntentId, ClassificationCandidate>();

    if (!text) {
        return {
            utterance: text,
            primary: null,
            candidates: [],
            ambiguous: false,
            confidence: "none",
        };
    }

    for (const def of listIntents()) {
        let score = 0;
        const matched: string[] = [];
        for (const p of def.patterns) {
            const pat = p.toLowerCase();
            if (lower.includes(pat)) {
                // Longer phrase matches weigh more.
                const bump = pat.length >= 8 ? 3 : pat.length >= 4 ? 2 : 1;
                score += bump;
                matched.push(pat);
            }
        }
        for (const src of def.regexes || []) {
            try {
                const re = new RegExp(src, "i");
                if (re.test(text)) {
                    score += 4;
                    matched.push(`re:${src}`);
                }
            } catch {
                /* ignore bad regex in closed registry */
            }
        }
        // Prefer more specific git intents when "git X" present.
        if (def.category === "git" && /\bgit\b/i.test(text) && matched.length) {
            score += 2;
        }
        if (score > 0) {
            scores.set(def.intent_id, { intent_id: def.intent_id, score, matched });
        }
    }

    const candidates = [...scores.values()].sort((a, b) => b.score - a.score);
    const primary = candidates[0] || null;
    const second = candidates[1] || null;
    const ambiguous =
        !!primary &&
        !!second &&
        primary.score === second.score &&
        primary.score >= LOW;

    let confidence: ClassificationResult["confidence"] = "none";
    if (primary) {
        if (ambiguous) confidence = "low";
        else if (primary.score >= HIGH) confidence = "high";
        else if (primary.score >= MEDIUM) confidence = "medium";
        else confidence = "low";
    }

    return {
        utterance: text,
        primary,
        candidates: candidates.slice(0, 8),
        ambiguous,
        confidence,
    };
}
