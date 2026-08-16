/**
 * Factory Intelligence executor — deterministic recipes over Factory Runtime.
 * NEVER calls Spark/SIL/CAD/OCR kernels directly.
 */

import type { Product } from "../product.ts";
import { selectFactoryRecipe } from "./recipeSelect.ts";
import { resolveFactoryRecipe } from "./recipes.ts";
import { beginPipeline, pushStage } from "./pipeline.ts";
import { planFactoryRecovery } from "./recovery.ts";
import { getCase, getJobSnapshot } from "./factoryRuntime.ts";
import { buildDrawingView, cadWorkflowStatus } from "./drawing.ts";
import { runFactoryQa } from "./qa.ts";
import { buildFactoryReport, compareRevisions } from "./reports.ts";
import { searchFactoryIntelligence } from "./search.ts";
import { buildFactoryMemory } from "./memory.ts";
import type { FactoryRecipeId, FactoryReport, PipelineTrace } from "./types.ts";

export type ExecuteInput = {
    tenantId: string;
    product: Product;
    utterance?: string | null;
    recipe_id?: string | null;
    case_id?: string | null;
    job_id?: string | null;
    query?: string | null;
    report_kind?: FactoryReport["kind"] | null;
    accept_low_confidence?: boolean;
};

export type ExecuteResult = {
    ok: boolean;
    recipe_id: FactoryRecipeId | null;
    case_id: string | null;
    job_id: string | null;
    pipeline: PipelineTrace | null;
    result: Record<string, unknown> | null;
    recovery?: ReturnType<typeof planFactoryRecovery> | null;
    defer_to_developer_intelligence?: boolean;
    developer_intent_id?: string | null;
};

export async function executeFactoryRecipe(input: ExecuteInput): Promise<ExecuteResult> {
    const selection = selectFactoryRecipe({
        utterance: input.utterance,
        recipe_id: input.recipe_id,
    });

    if (selection.defer_to_developer_intelligence) {
        return {
            ok: false,
            recipe_id: null,
            case_id: input.case_id || null,
            job_id: input.job_id || null,
            pipeline: null,
            result: null,
            recovery: planFactoryRecovery("defer_developer"),
            defer_to_developer_intelligence: true,
            developer_intent_id: selection.developer_intent_id || null,
        };
    }

    if (
        !selection.recipe_id ||
        (selection.confidence === "low" && !input.accept_low_confidence && !input.recipe_id)
    ) {
        const recovery = planFactoryRecovery("no_recipe");
        const fallback = recovery.fallback_recipe_id;
        if (!fallback || !input.accept_low_confidence) {
            return {
                ok: false,
                recipe_id: selection.recipe_id,
                case_id: input.case_id || null,
                job_id: input.job_id || null,
                pipeline: null,
                result: null,
                recovery,
            };
        }
    }

    const recipeId = (selection.recipe_id || "factory.search_v1") as FactoryRecipeId;
    const def = resolveFactoryRecipe(recipeId);
    if (!def) {
        return {
            ok: false,
            recipe_id: null,
            case_id: input.case_id || null,
            job_id: input.job_id || null,
            pipeline: null,
            result: null,
            recovery: planFactoryRecovery("no_recipe"),
        };
    }

    let caseId = input.case_id || null;
    let jobId = input.job_id || null;
    if (caseId && !jobId) {
        const c = getCase(input.tenantId, input.product, caseId);
        jobId = c?.job_id || null;
    }

    const trace = beginPipeline(recipeId, caseId, jobId);
    pushStage(trace, "load_factory_runtime", jobId || caseId || "none");

    try {
        pushStage(trace, "run_recipe", recipeId);
        const result = await runRecipe(recipeId, input, caseId, jobId);
        pushStage(trace, "persist_view", "ok");
        pushStage(trace, "complete");
        return {
            ok: true,
            recipe_id: recipeId,
            case_id: caseId,
            job_id: jobId,
            pipeline: trace,
            result,
        };
    } catch (err) {
        const msg = String((err as Error)?.message || err);
        pushStage(trace, "failed", msg.slice(0, 200));
        const recovery =
            msg === "job_not_found"
                ? planFactoryRecovery("job_missing")
                : msg === "case_not_found"
                  ? planFactoryRecovery("case_missing")
                  : planFactoryRecovery("execution_failed", msg);
        pushStage(trace, "recovered", recovery.reason);
        return {
            ok: false,
            recipe_id: recipeId,
            case_id: caseId,
            job_id: jobId,
            pipeline: trace,
            result: null,
            recovery,
        };
    }
}

async function runRecipe(
    recipeId: FactoryRecipeId,
    input: ExecuteInput,
    caseId: string | null,
    jobId: string | null,
): Promise<Record<string, unknown>> {
    const { tenantId: tenant, product } = input;

    if (recipeId === "factory.search_v1") {
        const query = input.query || input.utterance || "";
        return {
            hits: searchFactoryIntelligence(tenant, product, query, {
                case_id: caseId,
                job_id: jobId,
            }),
        };
    }

    if (!jobId) throw new Error("job_not_found");
    if (!getJobSnapshot(jobId)) throw new Error("job_not_found");

    if (recipeId === "factory.qa_v1") {
        const qa = runFactoryQa(jobId);
        return { findings: qa.findings, job_id: jobId };
    }

    if (recipeId === "factory.review_v1") {
        const drawing = buildDrawingView(jobId);
        const workflow = cadWorkflowStatus(jobId);
        const memory = caseId ? buildFactoryMemory(tenant, product, caseId) : null;
        return {
            drawing: drawing.drawing,
            annotations: drawing.annotations,
            revisions: drawing.revisions,
            workflow,
            memory_context: memory?.workspace_context || null,
        };
    }

    if (recipeId === "factory.report_v1") {
        const kind = input.report_kind || "qa";
        const out = buildFactoryReport({ kind, job_id: jobId, case_id: caseId });
        if (!out.ok || !out.report) throw new Error(out.error || "report_failed");
        return { report: out.report };
    }

    if (recipeId === "factory.compare_revision_v1") {
        const cmp = compareRevisions(jobId);
        if (!cmp.ok) throw new Error(cmp.error || "compare_failed");
        return {
            current: cmp.current,
            revisions: cmp.revisions,
            delta: cmp.delta,
        };
    }

    throw new Error(`unknown_recipe:${recipeId}`);
}
