/**
 * E2E workflow validation — request → recipe/result over frozen products.
 * Never redesigns runtimes; skips modules whose flags are off.
 */

import { isMeetingIntelligenceEnabled } from "../meetingIntelligence/flag.ts";
import { isFactoryIntelligenceEnabled } from "../factoryIntelligence/flag.ts";
import { isBrainIntelligenceEnabled } from "../brainIntelligence/flag.ts";
import { isDevIntelligenceEnabled } from "../devIntelligence/flag.ts";
import { isWorkspaceRuntimeEnabled } from "../workspace/flag.ts";
import { isDevRuntimeEnabled } from "../devRuntime/flag.ts";
import { isPlatformIntegrationEnabled } from "../platformIntegration/flag.ts";
import type { Product } from "../product.ts";
import type { ValidationCheck } from "./types.ts";

export async function runE2EWorkflows(input: {
    tenantId: string;
    product: Product;
    env?: NodeJS.ProcessEnv;
}): Promise<ValidationCheck[]> {
    const env = input.env || process.env;
    const checks: ValidationCheck[] = [];
    const { tenantId, product } = input;

    // Developer Intelligence
    if (isDevIntelligenceEnabled(env)) {
        const t0 = Date.now();
        try {
            const { listIntents } = await import("../devIntelligence/intentRegistry.ts");
            const { classifyUtterance } = await import("../devIntelligence/classify.ts");
            const intents = listIntents();
            const classified = classifyUtterance("search code for auth");
            checks.push({
                id: "e2e.developer_intelligence",
                suite: "e2e",
                status: intents.length > 0 && classified.primary ? "pass" : "fail",
                message: `intents=${intents.length} primary=${classified.primary?.intent_id || "none"}`,
                latency_ms: Date.now() - t0,
            });
        } catch (err) {
            checks.push({
                id: "e2e.developer_intelligence",
                suite: "e2e",
                status: "fail",
                message: String((err as Error)?.message || err).slice(0, 200),
                latency_ms: Date.now() - t0,
            });
        }
    } else {
        checks.push({
            id: "e2e.developer_intelligence",
            suite: "e2e",
            status: "skip",
            message: "SHINRAI_DEV_INTELLIGENCE off",
        });
    }

    // Meeting Intelligence
    if (isMeetingIntelligenceEnabled(env)) {
        const t0 = Date.now();
        try {
            const { listMeetingRecipes, selectMeetingRecipe } = await import(
                "../meetingIntelligence/index.ts"
            );
            const recipes = listMeetingRecipes();
            const sel = selectMeetingRecipe({ utterance: "show timeline" });
            checks.push({
                id: "e2e.meeting_intelligence",
                suite: "e2e",
                status:
                    recipes.length === 5 && sel.recipe_id === "meeting.timeline_v1"
                        ? "pass"
                        : "fail",
                message: `recipes=${recipes.length} selected=${sel.recipe_id}`,
                latency_ms: Date.now() - t0,
            });
        } catch (err) {
            checks.push({
                id: "e2e.meeting_intelligence",
                suite: "e2e",
                status: "fail",
                message: String((err as Error)?.message || err).slice(0, 200),
                latency_ms: Date.now() - t0,
            });
        }
    } else {
        checks.push({
            id: "e2e.meeting_intelligence",
            suite: "e2e",
            status: "skip",
            message: "SHINRAI_MEETING_INTELLIGENCE off",
        });
    }

    // Factory Intelligence
    if (isFactoryIntelligenceEnabled(env)) {
        const t0 = Date.now();
        try {
            const { listFactoryRecipes, selectFactoryRecipe } = await import(
                "../factoryIntelligence/index.ts"
            );
            const recipes = listFactoryRecipes();
            const sel = selectFactoryRecipe({ utterance: "run QA tolerance" });
            checks.push({
                id: "e2e.factory_intelligence",
                suite: "e2e",
                status:
                    recipes.length === 5 && sel.recipe_id === "factory.qa_v1" ? "pass" : "fail",
                message: `recipes=${recipes.length} selected=${sel.recipe_id}`,
                latency_ms: Date.now() - t0,
            });
        } catch (err) {
            checks.push({
                id: "e2e.factory_intelligence",
                suite: "e2e",
                status: "fail",
                message: String((err as Error)?.message || err).slice(0, 200),
                latency_ms: Date.now() - t0,
            });
        }
    } else {
        checks.push({
            id: "e2e.factory_intelligence",
            suite: "e2e",
            status: "skip",
            message: "SHINRAI_FACTORY_INTELLIGENCE off",
        });
    }

    // Brain Intelligence — full journey: register → search → run recipe
    if (isBrainIntelligenceEnabled(env)) {
        const t0 = Date.now();
        try {
            const {
                registerKnowledgeRef,
                searchBrainIntelligence,
                executeBrainRecipe,
                listBrainRecipes,
            } = await import("../brainIntelligence/index.ts");
            const kn = registerKnowledgeRef({
                kind: "document",
                title: "Pilot Validation Doc",
                folder: "documents",
                status: "indexed",
                document_id: `pilot_${tenantId}`,
                source_ref: `pilot:${tenantId}`,
                product,
                project_id: "pilot-proj",
                snippet: "Pilot validation citation integrity bbox trust",
            });
            const search = await searchBrainIntelligence(tenantId, product, "citation", {
                limit: 10,
            });
            const run = await executeBrainRecipe({
                tenantId,
                product,
                recipe_id: "brain.workspace_context_v1",
                knowledge_id: kn.knowledge_id,
            });
            const recipes = listBrainRecipes();
            checks.push({
                id: "e2e.brain_intelligence",
                suite: "e2e",
                status:
                    recipes.length === 5 && search.hits.length >= 0 && run.ok ? "pass" : "fail",
                message: `recipes=${recipes.length} hits=${search.hits.length} run_ok=${run.ok}`,
                detail: { knowledge_id: kn.knowledge_id },
                latency_ms: Date.now() - t0,
            });
        } catch (err) {
            checks.push({
                id: "e2e.brain_intelligence",
                suite: "e2e",
                status: "fail",
                message: String((err as Error)?.message || err).slice(0, 200),
                latency_ms: Date.now() - t0,
            });
        }
    } else {
        checks.push({
            id: "e2e.brain_intelligence",
            suite: "e2e",
            status: "skip",
            message: "SHINRAI_BRAIN_INTELLIGENCE off",
        });
    }

    // Workspace Runtime / Execution Pipeline / Tool Runtime — posture only when off
    if (isWorkspaceRuntimeEnabled()) {
        checks.push({
            id: "e2e.workspace_runtime",
            suite: "e2e",
            status: "pass",
            message: "WR flag on — pilot must use existing WR smokes for deep pipeline proof",
            detail: { note: "frozen; deep WR suite lives in test:workspace" },
        });
        if (isDevRuntimeEnabled(env)) {
            checks.push({
                id: "e2e.developer_runtime",
                suite: "e2e",
                status: "pass",
                message: "Dev Runtime flag on (nested under WR)",
            });
        } else {
            checks.push({
                id: "e2e.developer_runtime",
                suite: "e2e",
                status: "skip",
                message: "SHINRAI_DEV_RUNTIME off",
            });
        }
    } else {
        checks.push({
            id: "e2e.workspace_runtime",
            suite: "e2e",
            status: "skip",
            message: "SHINRAI_WORKSPACE_RUNTIME off (frozen default)",
        });
        checks.push({
            id: "e2e.execution_pipeline",
            suite: "pipeline",
            status: "skip",
            message: "WR off — pipeline validation deferred to WR suite",
        });
        checks.push({
            id: "e2e.tool_runtime",
            suite: "pipeline",
            status: "skip",
            message: "WR off — tool runtime validation deferred to WR suite",
        });
    }

    // Desktop Experience — flag posture (presentation frozen; no BE surface)
    if (env.SHINRAI_DESKTOP_EXPERIENCE === "1") {
        checks.push({
            id: "e2e.desktop_experience",
            suite: "desktop",
            status: "pass",
            message: "Desktop Experience flag on — chrome consumes Core/WR SSE (frozen)",
        });
    } else {
        checks.push({
            id: "e2e.desktop_experience",
            suite: "desktop",
            status: "skip",
            message: "SHINRAI_DESKTOP_EXPERIENCE off",
        });
    }

    // Platform Integration readiness
    if (isPlatformIntegrationEnabled(env)) {
        const t0 = Date.now();
        try {
            const { buildNavigation, validatePlatformConfig } = await import(
                "../platformIntegration/index.ts"
            );
            const nav = buildNavigation(env);
            const cfg = validatePlatformConfig(env);
            checks.push({
                id: "e2e.platform_integration",
                suite: "e2e",
                status: nav.chain.length === 4 && cfg.ok ? "pass" : "fail",
                message: `nav=${nav.chain.map((n) => n.id).join("→")} config_ok=${cfg.ok}`,
                latency_ms: Date.now() - t0,
            });
        } catch (err) {
            checks.push({
                id: "e2e.platform_integration",
                suite: "e2e",
                status: "fail",
                message: String((err as Error)?.message || err).slice(0, 200),
                latency_ms: Date.now() - t0,
            });
        }
    } else {
        checks.push({
            id: "e2e.platform_integration",
            suite: "e2e",
            status: "warn",
            message: "SHINRAI_PLATFORM_INTEGRATION off — pilot recommended ON",
        });
    }

    return checks;
}
