/**
 * Phase 6 Wave 4 — Developer Intelligence barrel.
 */
export { isDevIntelligenceEnabled, DEV_INTELLIGENCE_ENV } from "./flag.ts";
export { listIntents, resolveIntentDef, isRegisteredIntentId } from "./intentRegistry.ts";
export { classifyUtterance } from "./classify.ts";
export { mapIntentToRecipe } from "./recipeMap.ts";
export { discoverCapabilities } from "./capabilities.ts";
export { validateMapping } from "./validate.ts";
export { buildWorkspaceContext, extractArgs } from "./context.ts";
export { buildExecutionRequest } from "./requestBuilder.ts";
export { suggestFromHistory } from "./suggestions.ts";
export { planRecovery } from "./recovery.ts";
export {
    emitIntentEvent,
    listIntentEvents,
    _resetIntentEventsForTests,
} from "./events.ts";
export { resolveDeveloperIntent } from "./resolver.ts";
export type * from "./types.ts";
