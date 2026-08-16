/**
 * Brain Intelligence executor — deterministic recipes over GBrain.
 * NEVER calls Spark/SIL directly. NEVER owns embeddings.
 */

import type { Product } from "../product.ts";
import { selectBrainRecipe } from "./recipeSelect.ts";
import { resolveBrainRecipe } from "./recipes.ts";
import { beginPipeline, pushStage } from "./pipeline.ts";
import { planBrainRecovery } from "./recovery.ts";
import {
    citationsFromGrounding,
    getKnowledge,
    gbrainGround,
    isGbrainAvailable,
} from "./gbrainRuntime.ts";
import { searchBrainIntelligence } from "./search.ts";
import { buildBrainMemory } from "./memory.ts";
import { buildKnowledgeGraph } from "./graph.ts";
import { buildBrainReport } from "./reports.ts";
import { ensureSeedWorkspaceRefs, listKnowledgeWorkspace } from "./workspace.ts";
import type { BrainRecipeId, BrainReport, PipelineTrace } from "./types.ts";

export type ExecuteInput = {
    tenantId: string;
    product: Product;
    utterance?: string | null;
    recipe_id?: string | null;
    query?: string | null;
    knowledge_id?: string | null;
    report_kind?: BrainReport["kind"] | null;
    accept_low_confidence?: boolean;
};

export type ExecuteResult = {
    ok: boolean;
    recipe_id: BrainRecipeId | null;
    query: string | null;
    knowledge_id: string | null;
    pipeline: PipelineTrace | null;
    result: Record<string, unknown> | null;
    recovery?: ReturnType<typeof planBrainRecovery> | null;
    defer_to_developer_intelligence?: boolean;
    developer_intent_id?: string | null;
};

export async function executeBrainRecipe(input: ExecuteInput): Promise<ExecuteResult> {
    const selection = selectBrainRecipe({
        utterance: input.utterance,
        recipe_id: input.recipe_id,
    });

    if (selection.defer_to_developer_intelligence) {
        return {
            ok: false,
            recipe_id: null,
            query: input.query || null,
            knowledge_id: input.knowledge_id || null,
            pipeline: null,
            result: null,
            recovery: planBrainRecovery("defer_developer"),
            defer_to_developer_intelligence: true,
            developer_intent_id: selection.developer_intent_id || null,
        };
    }

    if (
        !selection.recipe_id ||
        (selection.confidence === "low" && !input.accept_low_confidence && !input.recipe_id)
    ) {
        const recovery = planBrainRecovery("no_recipe");
        if (!recovery.fallback_recipe_id || !input.accept_low_confidence) {
            return {
                ok: false,
                recipe_id: selection.recipe_id,
                query: input.query || null,
                knowledge_id: input.knowledge_id || null,
                pipeline: null,
                result: null,
                recovery,
            };
        }
    }

    const recipeId = (selection.recipe_id || "brain.search_v1") as BrainRecipeId;
    if (!resolveBrainRecipe(recipeId)) {
        return {
            ok: false,
            recipe_id: null,
            query: input.query || null,
            knowledge_id: input.knowledge_id || null,
            pipeline: null,
            result: null,
            recovery: planBrainRecovery("no_recipe"),
        };
    }

    const query = input.query || input.utterance || null;
    const knowledgeId = input.knowledge_id || null;
    const trace = beginPipeline(recipeId, query, knowledgeId);
    pushStage(trace, "load_gbrain", isGbrainAvailable(input.product) ? "available" : "unavailable");

    try {
        pushStage(trace, "run_recipe", recipeId);
        const result = await runRecipe(recipeId, input, query, knowledgeId);
        pushStage(trace, "persist_view", "ok");
        pushStage(trace, "complete");
        return {
            ok: true,
            recipe_id: recipeId,
            query,
            knowledge_id: knowledgeId,
            pipeline: trace,
            result,
        };
    } catch (err) {
        const msg = String((err as Error)?.message || err);
        pushStage(trace, "failed", msg.slice(0, 200));
        const recovery =
            msg === "brain_unavailable"
                ? planBrainRecovery("brain_unavailable")
                : msg === "knowledge_missing"
                  ? planBrainRecovery("knowledge_missing")
                  : planBrainRecovery("execution_failed", msg);
        pushStage(trace, "recovered", recovery.reason);
        return {
            ok: false,
            recipe_id: recipeId,
            query,
            knowledge_id: knowledgeId,
            pipeline: trace,
            result: null,
            recovery,
        };
    }
}

async function runRecipe(
    recipeId: BrainRecipeId,
    input: ExecuteInput,
    query: string | null,
    knowledgeId: string | null,
): Promise<Record<string, unknown>> {
    const { tenantId: tenant, product } = input;
    ensureSeedWorkspaceRefs(product);

    if (recipeId === "brain.search_v1") {
        if (!query) throw new Error("query_required");
        const out = await searchBrainIntelligence(tenant, product, query, {
            knowledge_id: knowledgeId,
        });
        return { hits: out.hits, citations: out.citations };
    }

    if (recipeId === "brain.related_v1") {
        if (knowledgeId && !getKnowledge(knowledgeId)) throw new Error("knowledge_missing");
        const memory = await buildBrainMemory(tenant, product, knowledgeId, query);
        return { memory };
    }

    if (recipeId === "brain.summary_v1") {
        const out = await buildBrainReport({
            tenant,
            product,
            kind: input.report_kind || "knowledge",
            query,
            knowledge_id: knowledgeId,
        });
        if (!out.ok || !out.report) throw new Error(out.error || "report_failed");
        return { report: out.report };
    }

    if (recipeId === "brain.workspace_context_v1") {
        const workspace = listKnowledgeWorkspace(tenant, product, { limit: 100 });
        const memory = await buildBrainMemory(tenant, product, knowledgeId, query);
        return {
            workspace,
            workspace_context: memory.workspace_context,
            memory_counts: {
                documents: memory.related_documents.length,
                meetings: memory.related_meetings.length,
                factory: memory.related_engineering_reports.length,
                conversations: memory.related_conversations.length,
            },
        };
    }

    if (recipeId === "brain.references_v1") {
        let citations: import("./types.ts").BrainCitation[] = [];
        if (query) {
            const g = await gbrainGround(tenant, product, query);
            citations = citationsFromGrounding(g);
        }
        const graph = buildKnowledgeGraph({ seed_id: knowledgeId, citations });
        return { graph, citations };
    }

    throw new Error(`unknown_recipe:${recipeId}`);
}
