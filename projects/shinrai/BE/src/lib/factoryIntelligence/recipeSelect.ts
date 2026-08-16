/**
 * Deterministic recipe selection for Factory Intelligence.
 * Optionally defers developer-scoped utterances to Developer Intelligence.
 */

import { isFactoryRecipeId, listFactoryRecipes, resolveFactoryRecipe } from "./recipes.ts";
import type { FactoryRecipeId } from "./types.ts";
import { isDevIntelligenceEnabled } from "../devIntelligence/flag.ts";
import { classifyUtterance } from "../devIntelligence/classify.ts";

export type RecipeSelection = {
    recipe_id: FactoryRecipeId | null;
    confidence: "high" | "medium" | "low" | "none";
    matched: string[];
    defer_to_developer_intelligence: boolean;
    developer_intent_id?: string | null;
};

const PATTERNS: Array<{ recipe_id: FactoryRecipeId; patterns: string[]; weight: number }> = [
    {
        recipe_id: "factory.qa_v1",
        patterns: ["qa", "quality", "tolerance", "dimension check", "検査", "公差", "品質"],
        weight: 3,
    },
    {
        recipe_id: "factory.review_v1",
        patterns: ["review", "annotate", "drawing review", "レビュー", "図面確認"],
        weight: 3,
    },
    {
        recipe_id: "factory.search_v1",
        patterns: ["search drawing", "find drawing", "search job", "図面検索", "部品検索"],
        weight: 4,
    },
    {
        recipe_id: "factory.report_v1",
        patterns: ["report", "summary report", "inspection report", "レポート", "報告書"],
        weight: 3,
    },
    {
        recipe_id: "factory.compare_revision_v1",
        patterns: ["compare revision", "revision diff", "rev compare", "リビジョン比較", "改訂"],
        weight: 4,
    },
];

export function selectFactoryRecipe(input: {
    utterance?: string | null;
    recipe_id?: string | null;
}): RecipeSelection {
    if (input.recipe_id && isFactoryRecipeId(input.recipe_id)) {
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
                !/\b(drawing|factory|qa|sketch|cad|図面)\b/i.test(text));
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

    const scores = new Map<FactoryRecipeId, { score: number; matched: string[] }>();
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

    if (scores.size === 0 && /\b(drawing|job|case|rfq|図面|案件)\b/i.test(text)) {
        scores.set("factory.search_v1", { score: 1, matched: ["default_search"] });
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
        recipe_id: resolveFactoryRecipe(id) ? id : null,
        confidence: ambiguous ? "low" : info.score >= 6 ? "high" : info.score >= 3 ? "medium" : "low",
        matched: info.matched,
        defer_to_developer_intelligence: false,
    };
}

export function factoryRecipeCatalogue() {
    return listFactoryRecipes();
}
