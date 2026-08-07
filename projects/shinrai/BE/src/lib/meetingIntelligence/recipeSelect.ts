/**
 * Deterministic recipe selection for Meeting Intelligence.
 * Optionally consults Developer Intelligence ONLY when utterance is clearly
 * developer-scoped (never executes Dev tools from here).
 */

import { isMeetingRecipeId, listMeetingRecipes, resolveMeetingRecipe } from "./recipes.ts";
import type { MeetingRecipeId } from "./types.ts";
import { isDevIntelligenceEnabled } from "../devIntelligence/flag.ts";
import { classifyUtterance } from "../devIntelligence/classify.ts";

export type RecipeSelection = {
    recipe_id: MeetingRecipeId | null;
    confidence: "high" | "medium" | "low" | "none";
    matched: string[];
    /** When Dev Intelligence would own the request instead. */
    defer_to_developer_intelligence: boolean;
    developer_intent_id?: string | null;
};

const PATTERNS: Array<{ recipe_id: MeetingRecipeId; patterns: string[]; weight: number }> = [
    {
        recipe_id: "meeting.summary_v1",
        patterns: ["summary", "summarize", "minutes", "議事録", "要約"],
        weight: 3,
    },
    {
        recipe_id: "meeting.timeline_v1",
        patterns: ["timeline", "speakers", "diarization", "who said", "タイムライン", "話者"],
        weight: 3,
    },
    {
        recipe_id: "meeting.actions_v1",
        patterns: ["action items", "actions", "todo", "タスク", "アクション", "宿題"],
        weight: 3,
    },
    {
        recipe_id: "meeting.search_v1",
        patterns: ["search meeting", "find in transcript", "search transcript", "会議検索"],
        weight: 4,
    },
    {
        recipe_id: "meeting.followup_v1",
        patterns: ["follow up", "follow-up", "agenda", "next steps", "フォロー", "議題"],
        weight: 3,
    },
];

export function selectMeetingRecipe(input: {
    utterance?: string | null;
    recipe_id?: string | null;
}): RecipeSelection {
    if (input.recipe_id && isMeetingRecipeId(input.recipe_id)) {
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

    // Developer-scoped utterances → defer (selection only; no execute).
    if (isDevIntelligenceEnabled()) {
        const dev = classifyUtterance(text);
        const looksDev =
            /\b(git|build|lint|patch|npm|pytest|checkout|commit)\b/i.test(text) ||
            (dev.primary?.intent_id.startsWith("intent.dev.") &&
                !/\b(meeting|transcript|minutes|議事録)\b/i.test(text));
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

    const scores = new Map<MeetingRecipeId, { score: number; matched: string[] }>();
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

    // Default: search if query-like without explicit recipe cues.
    if (scores.size === 0 && text.length >= 2) {
        if (/\b(meeting|transcript|speaker|議事|会議)\b/i.test(text)) {
            scores.set("meeting.search_v1", { score: 1, matched: ["default_search"] });
        }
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
        recipe_id: resolveMeetingRecipe(id) ? id : null,
        confidence: ambiguous ? "low" : info.score >= 6 ? "high" : info.score >= 3 ? "medium" : "low",
        matched: info.matched,
        defer_to_developer_intelligence: false,
    };
}

export function meetingRecipeCatalogue() {
    return listMeetingRecipes();
}
