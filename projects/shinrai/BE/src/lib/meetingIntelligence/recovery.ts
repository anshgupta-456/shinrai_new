/**
 * Recovery — deterministic fallback when recipe/transcript unavailable.
 */

import type { MeetingRecipeId } from "./types.ts";

export type MeetingRecovery = {
    reason: "no_recipe" | "transcript_missing" | "defer_developer" | "execution_failed";
    message: string;
    fallback_recipe_id: MeetingRecipeId | null;
    actions: Array<"retry" | "upload_audio" | "clarify" | "use_dev_intelligence">;
};

export function planMeetingRecovery(kind: MeetingRecovery["reason"], detail?: string): MeetingRecovery {
    switch (kind) {
        case "transcript_missing":
            return {
                reason: kind,
                message: detail || "Transcript not ready — upload audio via Meetings Runtime.",
                fallback_recipe_id: null,
                actions: ["upload_audio", "retry"],
            };
        case "no_recipe":
            return {
                reason: kind,
                message: detail || "Could not select a meeting recipe.",
                fallback_recipe_id: "meeting.search_v1",
                actions: ["clarify", "retry"],
            };
        case "defer_developer":
            return {
                reason: kind,
                message: detail || "Utterance maps to Developer Intelligence.",
                fallback_recipe_id: null,
                actions: ["use_dev_intelligence"],
            };
        default:
            return {
                reason: "execution_failed",
                message: detail || "Meeting recipe failed.",
                fallback_recipe_id: "meeting.timeline_v1",
                actions: ["retry", "clarify"],
            };
    }
}
