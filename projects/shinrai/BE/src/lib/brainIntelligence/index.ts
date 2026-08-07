/**
 * Programme D — Brain Intelligence barrel.
 */
export { isBrainIntelligenceEnabled, BRAIN_INTELLIGENCE_ENV } from "./flag.ts";
export { listBrainRecipes, resolveBrainRecipe, isBrainRecipeId } from "./recipes.ts";
export { selectBrainRecipe, brainRecipeCatalogue } from "./recipeSelect.ts";
export {
    registerKnowledgeRef,
    getKnowledge,
    listKnowledge,
    createCollection,
    listCollections,
    knowledgeStatusSummary,
    upsertFromBrainResult,
    gbrainSearch,
    gbrainGround,
    gbrainListMemory,
    gbrainRecall,
    citationsFromGrounding,
    isGbrainAvailable,
    _resetBrainRuntimeForTests,
} from "./gbrainRuntime.ts";
export {
    listKnowledgeWorkspace,
    getKnowledgeDetail,
    ensureSeedWorkspaceRefs,
    addKnowledgeCollection,
} from "./workspace.ts";
export { searchBrainIntelligence } from "./search.ts";
export { buildBrainMemory } from "./memory.ts";
export { buildKnowledgeGraph } from "./graph.ts";
export {
    buildBrainReport,
    listBrainReports,
    _resetBrainReportsForTests,
} from "./reports.ts";
export { executeBrainRecipe } from "./executor.ts";
export { planBrainRecovery } from "./recovery.ts";
export type * from "./types.ts";
