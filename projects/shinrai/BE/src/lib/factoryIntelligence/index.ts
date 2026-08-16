/**
 * Programme C — Factory Intelligence barrel.
 */
export { isFactoryIntelligenceEnabled, FACTORY_INTELLIGENCE_ENV } from "./flag.ts";
export { listFactoryRecipes, resolveFactoryRecipe, isFactoryRecipeId } from "./recipes.ts";
export { selectFactoryRecipe, factoryRecipeCatalogue } from "./recipeSelect.ts";
export {
    upsertJobSnapshot,
    getJobSnapshot,
    jobSnapshotFromRuntimeJson,
    listCases,
    getCase,
    addAnnotation,
    listAnnotations,
    recordRevision,
    _resetFactoryRuntimeBridgeForTests,
} from "./factoryRuntime.ts";
export { listFactoryWorkspace, getFactoryMetadata } from "./workspace.ts";
export {
    buildDrawingView,
    annotateDrawing,
    bookmarkDrawing,
    highlightDrawing,
    trackRevision,
    cadWorkflowStatus,
} from "./drawing.ts";
export { runFactoryQa } from "./qa.ts";
export {
    buildFactoryReport,
    listFactoryReports,
    compareRevisions,
    _resetFactoryReportsForTests,
} from "./reports.ts";
export { searchFactoryIntelligence } from "./search.ts";
export { buildFactoryMemory } from "./memory.ts";
export { executeFactoryRecipe } from "./executor.ts";
export { planFactoryRecovery } from "./recovery.ts";
export type * from "./types.ts";
