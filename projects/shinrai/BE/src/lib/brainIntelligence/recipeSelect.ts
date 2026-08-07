/**
 * Deterministic recipe selection for Brain Intelligence.
 * Optionally defers developer-scoped utterances to Developer Intelligence.
 */

import { isBrainRecipeId, listBrainRecipes, resolveBrainRecipe } from "./recipes.ts";
import type { BrainRecipeId } from "./types.ts";
import { isDevIntelligenceEnabled } from "../devIntelligence/flag.ts";
import { classifyUtterance } from "../devIntelligence/classify.ts";

export type RecipeSelection = {
    recipe_id: BrainRecipeId | null;
    confidence: "high" | "medium" | "low" | "none";
    matched: string[];
    defer_to_developer_intelligence: boolean;
    developer_intent_id?: string | null;
};

const PATTERNS: Array<{ recipe_id: BrainRecipeId; patterns: string[]; weight: number }> = [
    {
        recipe_id: "brain.search_v1",
        patterns: ["search knowledge", "find document", "brain search", "知識検索", "文書検索"],
        weight: 4,
    },
    {
        recipe_id: "brain.related_v1",
        patterns: ["related", "similar docs", "関連", "関連文書"],
        weight: 3,
    },
    {
        recipe_id: "brain.summary_v1",
        patterns: ["summarize knowledge", "knowledge summary", "要約", "知識サマリ"],
        weight: 3,
    },
    {
        recipe_id: "brain.workspace_context_v1",
        patterns: ["workspace context", "what do i know", "ワークスペース文脈", "記憶"],
        weight: 3,
    },
    {
        recipe_id: "brain.references_v1",
        patterns: ["citations", "references", "graph", "引用", "参照グラフ"],
        weight: 4,
    },
];

export function selectBrainRecipe(input: {
    utterance?: string | null;
    recipe_id?: string | null;
}): RecipeSelection {
    if (input.recipe_id && isBrainRecipeId(input.recipe_id)) {
        return {
            recipe_id: input.recipe_id,
            confidence: "high",
            matched: ["forced"],
            defer_to_developer_intelligence: false,
        };
    }

    const text = String(input.utterance || "").trim();
    const lower = text.toLowerCase();
    if (!text) {
        return {
            recipe_id: null,
            confidence: "none",
            matched: [],
            defer_to_developer_intelligence: false,
        };
    }

    if (isDevIntelligenceEnabled()) {
        const dev = classifyUtterance(text);
        const looksDev =
            /\b(git|build|lint|patch|npm|pytest|checkout|commit)\b/i.test(text) ||
            (dev.primary?.intent_id.startsWith("intent.dev.") &&
                !/\b(brain|knowledge|document|citation|知識|文書)\b/i.test(text));
        if (looksDev && dev.confidence !== "none" && dev.primary) {
            return {
                recipe_id: null,
                confidence: "low",
                matched: ["defer_dev"],
                defer_to_developer_intelligence: true,
                developer_intent_id: dev.primary.intent_id,
            };
        }
    }

    const scores = new Map<BrainRecipeId, { score: number; matched: string[] }>();
    for (const row of PATTERNS) {
        for (const p of row.patterns) {
            if (lower.includes(p.toLowerCase())) {
                const cur = scores.get(row.recipe_id) || { score: 0, matched: [] };
                cur.score += row.weight;
                cur.matched.push(p);
                scores.set(row.recipe_id, cur);
            }
        }
    }

    if (scores.size === 0 && /\b(doc|knowledge|brain|cite|知識|文書)\b/i.test(text)) {
        scores.set("brain.search_v1", { score: 1, matched: ["default_search"] });
    }

    const ranked = [...scores.entries()].sort((a, b) => b[1].score - a[1].score);
    if (!ranked.length) {
        return {
            recipe_id: null,
            confidence: "none",
            matched: [],
            defer_to_developer_intelligence: false,
        };
    }
    const [id, info] = ranked[0];
    const second = ranked[1];
    const ambiguous = !!second && second[1].score === info.score;
    return {
        recipe_id: resolveBrainRecipe(id) ? id : null,
        confidence: ambiguous ? "low" : info.score >= 6 ? "high" : info.score >= 3 ? "medium" : "low",
        matched: info.matched,
        defer_to_developer_intelligence: false,
    };
}

export function brainRecipeCatalogue() {
    return listBrainRecipes();
}
