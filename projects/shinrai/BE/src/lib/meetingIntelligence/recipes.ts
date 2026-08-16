/**
 * Closed deterministic Meeting recipes — Programme B.
 * Never invents DAGs; never selects models; never calls Spark/SIL.
 */

import type { MeetingRecipeDef, MeetingRecipeId } from "./types.ts";

const CATALOGUE: readonly MeetingRecipeDef[] = [
    {
        recipe_id: "meeting.summary_v1",
        version: "1",
        display_name: "Meeting summary",
        description: "Orchestrate Meetings Runtime minutes generation from TranscriptIR",
        requires: ["transcript"],
    },
    {
        recipe_id: "meeting.timeline_v1",
        version: "1",
        display_name: "Meeting timeline",
        description: "Deterministic speaker timeline from TranscriptIR",
        requires: ["transcript"],
    },
    {
        recipe_id: "meeting.actions_v1",
        version: "1",
        display_name: "Meeting actions",
        description: "Extract action items from minutes/transcript heuristics",
        requires: ["transcript"],
    },
    {
        recipe_id: "meeting.search_v1",
        version: "1",
        display_name: "Meeting search",
        description: "Lexical search over meetings, transcripts, actions, speakers, dates",
        requires: ["catalog"],
    },
    {
        recipe_id: "meeting.followup_v1",
        version: "1",
        display_name: "Meeting follow-ups",
        description: "Calendar-linked agenda + follow-up suggestions from actions",
        requires: ["transcript", "calendar"],
    },
];

const BY_ID = new Map(CATALOGUE.map((r) => [r.recipe_id, r]));

export function listMeetingRecipes(): MeetingRecipeDef[] {
    return [...CATALOGUE];
}

export function resolveMeetingRecipe(id: string | null | undefined): MeetingRecipeDef | null {
    if (!id) return null;
    return BY_ID.get(id as MeetingRecipeId) ?? null;
}

export function isMeetingRecipeId(id: string): id is MeetingRecipeId {
    return BY_ID.has(id as MeetingRecipeId);
}
