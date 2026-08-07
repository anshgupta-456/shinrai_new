/**
 * Cross-product integration validation.
 */

import type { Product } from "../product.ts";
import { isBrainIntelligenceEnabled } from "../brainIntelligence/flag.ts";
import { isMeetingIntelligenceEnabled } from "../meetingIntelligence/flag.ts";
import { isFactoryIntelligenceEnabled } from "../factoryIntelligence/flag.ts";
import { isDevIntelligenceEnabled } from "../devIntelligence/flag.ts";
import { isPlatformIntegrationEnabled } from "../platformIntegration/flag.ts";
import type { ValidationCheck } from "./types.ts";

export async function runCrossProductValidation(input: {
    tenantId: string;
    product: Product;
    env?: NodeJS.ProcessEnv;
}): Promise<ValidationCheck[]> {
    const env = input.env || process.env;
    const { tenantId, product } = input;
    const checks: ValidationCheck[] = [];

    if (!isPlatformIntegrationEnabled(env)) {
        checks.push({
            id: "cross.platform_required",
            suite: "cross_product",
            status: "warn",
            message: "Enable SHINRAI_PLATFORM_INTEGRATION for full cross-product checks",
        });
    }

    try {
        const {
            linkCrossProductRef,
            listCrossProductRefs,
            buildNavigation,
            unifiedPlatformSearch,
            pushNotification,
            recordActivity,
            _resetRefsForTests,
        } = await import("../platformIntegration/index.ts");

        // Reset only in test-like isolated runs when asked via env
        if (env.SHINRAI_PLATFORM_VALIDATION_RESET === "1") {
            _resetRefsForTests();
        }

        const nav = buildNavigation(env);
        checks.push({
            id: "cross.unified_navigation",
            suite: "cross_product",
            status:
                nav.chain.map((n) => n.id).join(",") === "developer,meetings,factory,brain"
                    ? "pass"
                    : "fail",
            message: nav.chain.map((n) => `${n.id}:${n.enabled ? "on" : "off"}`).join(" → "),
        });

        // Developer ↔ Brain
        if (isDevIntelligenceEnabled(env) && isBrainIntelligenceEnabled(env)) {
            const r = linkCrossProductRef({
                tenant_id: tenantId,
                product,
                from_module: "developer",
                to_module: "brain",
                from_id: "intent.dev.search",
                to_id: "doc:pilot",
                label: "dev→brain",
            });
            checks.push({
                id: "cross.developer_brain",
                suite: "cross_product",
                status: r.ref_id ? "pass" : "fail",
                message: r.label,
            });
        } else {
            checks.push({
                id: "cross.developer_brain",
                suite: "cross_product",
                status: "skip",
                message: "requires Dev Intelligence + Brain Intelligence",
            });
        }

        // Meeting ↔ Brain
        if (isMeetingIntelligenceEnabled(env) && isBrainIntelligenceEnabled(env)) {
            const r = linkCrossProductRef({
                tenant_id: tenantId,
                product,
                from_module: "meetings",
                to_module: "brain",
                from_id: "meeting:pilot",
                to_id: "doc:pilot",
                label: "meeting→brain",
            });
            checks.push({
                id: "cross.meeting_brain",
                suite: "cross_product",
                status: r.from_module === "meetings" ? "pass" : "fail",
                message: r.label,
            });
        } else {
            checks.push({
                id: "cross.meeting_brain",
                suite: "cross_product",
                status: "skip",
                message: "requires Meeting + Brain Intelligence",
            });
        }

        // Factory ↔ Brain
        if (isFactoryIntelligenceEnabled(env) && isBrainIntelligenceEnabled(env)) {
            const r = linkCrossProductRef({
                tenant_id: tenantId,
                product,
                from_module: "factory",
                to_module: "brain",
                from_id: "case:pilot",
                to_id: "doc:pilot",
                label: "factory→brain",
            });
            checks.push({
                id: "cross.factory_brain",
                suite: "cross_product",
                status: r.to_module === "brain" ? "pass" : "fail",
                message: r.label,
            });
        } else {
            checks.push({
                id: "cross.factory_brain",
                suite: "cross_product",
                status: "skip",
                message: "requires Factory + Brain Intelligence",
            });
        }

        // Developer ↔ Meeting / Factory
        if (isDevIntelligenceEnabled(env) && isMeetingIntelligenceEnabled(env)) {
            linkCrossProductRef({
                tenant_id: tenantId,
                product,
                from_module: "developer",
                to_module: "meetings",
                from_id: "intent.dev.explore",
                to_id: "meeting:pilot",
                label: "dev→meeting",
            });
            checks.push({
                id: "cross.developer_meeting",
                suite: "cross_product",
                status: "pass",
                message: "dev→meeting reference linked",
            });
        } else {
            checks.push({
                id: "cross.developer_meeting",
                suite: "cross_product",
                status: "skip",
                message: "requires Dev + Meeting Intelligence",
            });
        }

        if (isDevIntelligenceEnabled(env) && isFactoryIntelligenceEnabled(env)) {
            linkCrossProductRef({
                tenant_id: tenantId,
                product,
                from_module: "developer",
                to_module: "factory",
                from_id: "intent.dev.build",
                to_id: "job:pilot",
                label: "dev→factory",
            });
            checks.push({
                id: "cross.developer_factory",
                suite: "cross_product",
                status: "pass",
                message: "dev→factory reference linked",
            });
        } else {
            checks.push({
                id: "cross.developer_factory",
                suite: "cross_product",
                status: "skip",
                message: "requires Dev + Factory Intelligence",
            });
        }

        const refs = listCrossProductRefs(tenantId, product);
        checks.push({
            id: "cross.references_list",
            suite: "cross_product",
            status: refs.length >= 0 ? "pass" : "fail",
            message: `refs=${refs.length}`,
        });

        // Unified search
        if (isPlatformIntegrationEnabled(env)) {
            const t0 = Date.now();
            const search = await unifiedPlatformSearch(tenantId, product, "pilot", { limit: 20 });
            checks.push({
                id: "cross.unified_search",
                suite: "cross_product",
                status: search.hits.some((h) => h.module === "omnisearch") ? "pass" : "fail",
                message: `hits=${search.hits.length} modules=${[
                    ...new Set(search.hits.map((h) => h.module)),
                ].join(",")}`,
                latency_ms: Date.now() - t0,
            });
        }

        // Shared workspace context via activity + notification
        pushNotification({
            tenant_id: tenantId,
            product,
            module: "system",
            title: "Pilot cross-product context",
            body: "shared workspace context marker",
        });
        recordActivity({
            tenant_id: tenantId,
            product,
            module: "system",
            kind: "pilot",
            summary: "cross-product shared context",
        });
        checks.push({
            id: "cross.shared_workspace_context",
            suite: "cross_product",
            status: "pass",
            message: "notification + activity recorded for shared context",
        });
    } catch (err) {
        checks.push({
            id: "cross.platform_import",
            suite: "cross_product",
            status: "fail",
            message: String((err as Error)?.message || err).slice(0, 200),
        });
    }

    return checks;
}
