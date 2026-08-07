/**
 * Programme B — Meeting Intelligence types.
 * Presentation + deterministic orchestration over Meetings Runtime.
 */

export type MeetingRecipeId =
    | "meeting.summary_v1"
    | "meeting.timeline_v1"
    | "meeting.actions_v1"
    | "meeting.search_v1"
    | "meeting.followup_v1";

export type MeetingRecipeDef = {
    recipe_id: MeetingRecipeId;
    version: string;
    display_name: string;
    description: string;
    /** Meetings Runtime capabilities required (never Spark/SIL direct). */
    requires: readonly ("transcript" | "minutes" | "calendar" | "catalog")[];
};

export type MeetingStatus =
    | "draft"
    | "scheduled"
    | "recording"
    | "transcribing"
    | "transcribed"
    | "minutes_ready"
    | "failed"
    | "unknown";

export type MeetingFolder = "inbox" | "scheduled" | "recent" | "archived" | "adhoc";

export type MeetingWorkspaceItem = {
    meeting_id: string;
    title: string;
    status: MeetingStatus;
    folder: MeetingFolder;
    has_transcript: boolean;
    has_minutes: boolean;
    starts_at: string;
    updated_at: string;
    calendar_event_id: string | null;
};

export type TimelineEntry = {
    entry_id: string;
    start_s: number;
    end_s: number;
    speaker: string;
    text: string;
    kind: "speech" | "gap" | "marker";
};

export type ActionItem = {
    action_id: string;
    owner: string;
    action: string;
    due: string | null;
    priority: "low" | "normal" | "high";
    completed: boolean;
    source: "minutes_table" | "transcript_heuristic" | "manual";
    meeting_id: string;
};

export type MeetingBookmark = {
    bookmark_id: string;
    meeting_id: string;
    segment_id?: string | null;
    start_s: number;
    label: string;
    created_at: string;
};

export type MeetingHighlight = {
    highlight_id: string;
    meeting_id: string;
    start_s: number;
    end_s: number;
    text: string;
    color?: string;
    created_at: string;
};

export type CalendarBinding = {
    meeting_id: string;
    event_id: string;
    title: string;
    starts_at: string;
    ends_at: string | null;
    agenda: string[];
    follow_ups: string[];
};

export type MeetingMemory = {
    meeting_id: string;
    past_meetings: MeetingWorkspaceItem[];
    related_meetings: MeetingWorkspaceItem[];
    referenced_documents: Array<{ name: string; path_or_id: string }>;
    referenced_actions: ActionItem[];
    workspace_context: Record<string, unknown>;
};

export type MeetingSearchHit = {
    kind: "meeting" | "transcript" | "action" | "speaker" | "date";
    meeting_id: string;
    score: number;
    snippet: string;
    meta?: Record<string, unknown>;
};

export type PipelineStage =
    | "select_recipe"
    | "load_meetings_runtime"
    | "run_recipe"
    | "persist_view"
    | "complete"
    | "failed"
    | "recovered";

export type PipelineTrace = {
    run_id: string;
    recipe_id: MeetingRecipeId;
    meeting_id: string | null;
    stages: Array<{ stage: PipelineStage; at: string; detail?: string }>;
    ok: boolean;
};
