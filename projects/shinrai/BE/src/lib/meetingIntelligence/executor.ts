/**
 * Meeting Intelligence executor — deterministic recipes over Meetings Runtime.
 * NEVER calls Spark/SIL directly. Summary delegates to Meetings Runtime minutes API path.
 */

import type { Product } from "../product.ts";
import type { Locale } from "../prompts.ts";
import { selectMeetingRecipe } from "./recipeSelect.ts";
import { resolveMeetingRecipe } from "./recipes.ts";
import { beginPipeline, pushStage } from "./pipeline.ts";
import { planMeetingRecovery } from "./recovery.ts";
import { findTranscriptForMeeting, runtimeGenerateMinutes } from "./meetingsRuntime.ts";
import { namedSegmentsForMinutes } from "../meetingSpeaker.ts";
import { buildTimeline, buildTranscriptView, searchTranscript } from "./transcript.ts";
import { extractActions, exportActions, listActions } from "./actions.ts";
import {
    bindMeetingToCalendar,
    buildFollowups,
    getCalendarBinding,
    type CalendarEventInput,
} from "./calendar.ts";
import { searchMeetingsIntelligence } from "./search.ts";
import { buildMeetingMemory } from "./memory.ts";
import type { MeetingRecipeId, PipelineTrace } from "./types.ts";

export type ExecuteInput = {
    tenantId: string;
    product: Product;
    utterance?: string | null;
    recipe_id?: string | null;
    meeting_id?: string | null;
    query?: string | null;
    locale?: Locale;
    title?: string | null;
    calendar_event?: CalendarEventInput | null;
    accept_low_confidence?: boolean;
};

export type ExecuteResult = {
    ok: boolean;
    recipe_id: MeetingRecipeId | null;
    meeting_id: string | null;
    pipeline: PipelineTrace | null;
    result: Record<string, unknown> | null;
    recovery?: ReturnType<typeof planMeetingRecovery> | null;
    defer_to_developer_intelligence?: boolean;
    developer_intent_id?: string | null;
};

export async function executeMeetingRecipe(input: ExecuteInput): Promise<ExecuteResult> {
    const selection = selectMeetingRecipe({
        utterance: input.utterance,
        recipe_id: input.recipe_id,
    });

    if (selection.defer_to_developer_intelligence) {
        return {
            ok: false,
            recipe_id: null,
            meeting_id: input.meeting_id || null,
            pipeline: null,
            result: null,
            recovery: planMeetingRecovery("defer_developer"),
            defer_to_developer_intelligence: true,
            developer_intent_id: selection.developer_intent_id || null,
        };
    }

    if (!selection.recipe_id || (selection.confidence === "low" && !input.accept_low_confidence && !input.recipe_id)) {
        const recovery = planMeetingRecovery("no_recipe");
        const fallback = recovery.fallback_recipe_id;
        if (!fallback || !input.accept_low_confidence) {
            return {
                ok: false,
                recipe_id: selection.recipe_id,
                meeting_id: input.meeting_id || null,
                pipeline: null,
                result: null,
                recovery,
            };
        }
    }

    const recipeId = (selection.recipe_id || "meeting.search_v1") as MeetingRecipeId;
    const def = resolveMeetingRecipe(recipeId);
    if (!def) {
        return {
            ok: false,
            recipe_id: null,
            meeting_id: input.meeting_id || null,
            pipeline: null,
            result: null,
            recovery: planMeetingRecovery("no_recipe"),
        };
    }

    const meetingId = input.meeting_id || null;
    const trace = beginPipeline(recipeId, meetingId);
    pushStage(trace, "load_meetings_runtime", meetingId || "none");

    try {
        pushStage(trace, "run_recipe", recipeId);
        const result = await runRecipe(recipeId, input, meetingId);
        pushStage(trace, "persist_view", "ok");
        pushStage(trace, "complete");
        return {
            ok: true,
            recipe_id: recipeId,
            meeting_id: meetingId,
            pipeline: trace,
            result,
        };
    } catch (err) {
        const msg = String((err as Error)?.message || err);
        pushStage(trace, "failed", msg.slice(0, 200));
        const recovery =
            msg === "transcript_not_ready"
                ? planMeetingRecovery("transcript_missing")
                : planMeetingRecovery("execution_failed", msg);
        pushStage(trace, "recovered", recovery.reason);
        return {
            ok: false,
            recipe_id: recipeId,
            meeting_id: meetingId,
            pipeline: trace,
            result: null,
            recovery,
        };
    }
}

async function runRecipe(
    recipeId: MeetingRecipeId,
    input: ExecuteInput,
    meetingId: string | null,
): Promise<Record<string, unknown>> {
    const { tenantId: tenant, product } = input;

    if (recipeId === "meeting.search_v1") {
        const query = input.query || input.utterance || "";
        return {
            hits: searchMeetingsIntelligence(tenant, product, query, {
                meeting_id: meetingId,
            }),
        };
    }

    if (!meetingId) throw new Error("meeting_id_required");

    if (recipeId === "meeting.timeline_v1") {
        const tl = buildTimeline(tenant, product, meetingId);
        if (!tl.ok) throw new Error("transcript_not_ready");
        const view = buildTranscriptView(tenant, product, meetingId);
        return { timeline: tl.timeline, speakers: view.speakers };
    }

    if (recipeId === "meeting.actions_v1") {
        const found = findTranscriptForMeeting(tenant, product, meetingId);
        if (!found) throw new Error("transcript_not_ready");
        const actions = extractActions(tenant, product, meetingId);
        return {
            actions,
            export_markdown: exportActions(tenant, meetingId, "markdown"),
            export_csv: exportActions(tenant, meetingId, "csv"),
        };
    }

    if (recipeId === "meeting.summary_v1") {
        const found = findTranscriptForMeeting(tenant, product, meetingId);
        if (!found) throw new Error("transcript_not_ready");
        const minutes_md = await runtimeGenerateMinutes({
            meetingTitle: String(input.title || meetingId).slice(0, 200),
            segments: namedSegmentsForMinutes(found.segments, found.ir?.speaker_overrides),
            locale: input.locale || "en",
            ns: { tenantId: tenant, product },
        });
        return { minutes_md, meeting_id: meetingId, source: "meetings_runtime" };
    }

    if (recipeId === "meeting.followup_v1") {
        const found = findTranscriptForMeeting(tenant, product, meetingId);
        if (!found) throw new Error("transcript_not_ready");
        let actions = listActions(tenant, meetingId);
        if (!actions.length) actions = extractActions(tenant, product, meetingId);
        const event = input.calendar_event || {
            event_id: meetingId,
            title: input.title || meetingId,
        };
        const binding = bindMeetingToCalendar(tenant, meetingId, event, actions);
        const memory = buildMeetingMemory(tenant, product, meetingId);
        return {
            binding,
            follow_ups: buildFollowups(actions),
            memory_context: memory.workspace_context,
            prior_binding: getCalendarBinding(tenant, meetingId),
        };
    }

    throw new Error(`unknown_recipe:${recipeId}`);
}

export function searchInMeeting(
    tenant: string,
    product: Product,
    meetingId: string,
    query: string,
) {
    return searchTranscript(tenant, product, meetingId, query);
}
