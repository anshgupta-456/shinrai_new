/**
 * Pilot validation runner — aggregates all Phase 6.6 suites.
 */

import type { Product } from "../product.ts";
import { runE2EWorkflows } from "./workflows.ts";
import { runCrossProductValidation } from "./crossProduct.ts";
import { runMultiUserValidation } from "./multiUser.ts";
import { runDeploymentValidation } from "./deployment.ts";
import { runFenceValidation } from "./fences.ts";
import type { PilotReport, ValidationCheck, ValidationSuiteResult } from "./types.ts";

export type RunPilotInput = {
    tenantId: string;
    product: Product;
    env?: NodeJS.ProcessEnv;
    packageRoot?: string;
};

export async function runPilotValidation(input: RunPilotInput): Promise<PilotReport> {
    const env = input.env || process.env;
    const all: ValidationCheck[] = [];

    all.push(...(await runE2EWorkflows({ tenantId: input.tenantId, product: input.product, env })));
    all.push(
        ...(await runCrossProductValidation({
            tenantId: input.tenantId,
            product: input.product,
            env,
        })),
    );
    all.push(...(await runMultiUserValidation({ env })));
    all.push(...runDeploymentValidation(env));
    all.push(...runFenceValidation(input.packageRoot));

    const suites = groupSuites(all);
    const summary = {
        passed: all.filter((c) => c.status === "pass").length,
        failed: all.filter((c) => c.status === "fail").length,
        skipped: all.filter((c) => c.status === "skip").length,
        warned: all.filter((c) => c.status === "warn").length,
        total: all.length,
    };

    return {
        phase: "6.6",
        ok: summary.failed === 0,
        at: new Date().toISOString(),
        suites,
        summary,
    };
}

function groupSuites(checks: ValidationCheck[]): ValidationSuiteResult[] {
    const order: ValidationCheck["suite"][] = [
        "e2e",
        "cross_product",
        "multi_user",
        "deployment",
        "pipeline",
        "desktop",
        "fence",
    ];
    return order
        .map((suite) => {
            const list = checks.filter((c) => c.suite === suite);
            if (!list.length) return null;
            return {
                suite,
                ok: list.every((c) => c.status !== "fail"),
                passed: list.filter((c) => c.status === "pass").length,
                failed: list.filter((c) => c.status === "fail").length,
                skipped: list.filter((c) => c.status === "skip").length,
                warned: list.filter((c) => c.status === "warn").length,
                checks: list,
            };
        })
        .filter(Boolean) as ValidationSuiteResult[];
}
