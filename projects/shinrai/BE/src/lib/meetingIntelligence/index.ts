/**
 * Programme B — Meeting Intelligence barrel.
 */
export { isMeetingIntelligenceEnabled, MEETING_INTELLIGENCE_ENV } from "./flag.ts";
export { listMeetingRecipes, resolveMeetingRecipe, isMeetingRecipeId } from "./recipes.ts";
export { selectMeetingRecipe, meetingRecipeCatalogue } from "./recipeSelect.ts";
export {
    listMeetingWorkspace,
    getMeetingMetadata,
} from "./workspace.ts";
export {
    buildTranscriptView,
    buildTimeline,
    searchTranscript,
    addBookmark,
    listBookmarks,
    addHighlight,
    listHighlights,
    _resetTranscriptChromeForTests,
} from "./transcript.ts";
export {
    extractActions,
    listActions,
    setActionCompleted,
    setActionPriority,
    exportActions,
    parseActionsFromMinutes,
    parseActionsFromTranscript,
    _resetActionsForTests,
} from "./actions.ts";
export {
    bindMeetingToCalendar,
    getCalendarBinding,
    linkMeetingId,
    extractAgenda,
    buildFollowups,
    _resetCalendarForTests,
} from "./calendar.ts";
export { buildMeetingMemory } from "./memory.ts";
export { searchMeetingsIntelligence } from "./search.ts";
export { executeMeetingRecipe } from "./executor.ts";
export { planMeetingRecovery } from "./recovery.ts";
export type * from "./types.ts";
