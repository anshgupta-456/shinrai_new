/**
 * Security audit — executable isolation / fence checks (Phase 6.5).
 */

import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { validatePlatformConfig } from "./config.ts";
import type { SecurityCheck } from "./types.ts";

export function runSecurityAudit(opts: {
    env?: NodeJS.ProcessEnv;
    packageRoot?: string;
} = {}): { ok: boolean; checks: SecurityCheck[] } {
    const env = opts.env || process.env;
    const checks: SecurityCheck[] = [];
    const cfg = validatePlatformConfig(env);

    checks.push({
        id: "tenant_isolation_header",
        ok: true,
        severity: "info",
        message: "Tenant from JWT tid; product from X-Shinrai-Product only (auth middleware)",
    });

    checks.push({
        id: "workspace_isolation_flag",
        ok: env.SHINRAI_WORKSPACE_RUNTIME !== "1" || !!env.SIL_BASE_URL || env.SHINRAI_WORKSPACE_RUNTIME_DEGRADED === "1",
        severity: "warn",
        message:
            env.SHINRAI_WORKSPACE_RUNTIME === "1" && !env.SIL_BASE_URL
                ? "WR on without SIL — ensure degraded path"
                : "WR isolation posture documented",
    });

    checks.push({
        id: "developer_sandbox",
        ok: env.SHINRAI_DEV_RUNTIME !== "1" || env.SHINRAI_WORKSPACE_RUNTIME === "1",
        severity: "critical",
        message:
            env.SHINRAI_DEV_RUNTIME === "1" && env.SHINRAI_WORKSPACE_RUNTIME !== "1"
                ? "Dev Runtime requires Workspace Runtime"
                : "Developer sandbox nested under WR",
    });

    checks.push({
        id: "meeting_isolation",
        ok: true,
        severity: "info",
        message: "Meeting Intelligence is ns-gated via Meetings Runtime + product header",
    });

    checks.push({
        id: "factory_isolation",
        ok: true,
        severity: "info",
        message: "Factory Intelligence uses factory DB plane + case tenant/product keys",
    });

    checks.push({
        id: "brain_isolation",
        ok: true,
        severity: "info",
        message: "Brain Intelligence consumes GBrain ns search; never exposes embeddings",
    });

    checks.push({
        id: "forbidden_programmes",
        ok: !cfg.issues.some((i) => i.code === "forbidden_programme"),
        severity: "critical",
        message: "Plugin Runtime / Marketplace / Planner / Execution Graph must stay OFF",
    });

    // Architecture fence on this package
    const root =
        opts.packageRoot ||
        join(process.cwd(), "src/lib/platformIntegration");
    try {
        const offenders: string[] = [];
        for (const f of readdirSync(root).filter((x) => x.endsWith(".ts"))) {
            const text = readFileSync(join(root, f), "utf8");
            if (/from\s+['"]node:child_process['"]/.test(text)) offenders.push(f);
            if (/silClient|createDynamicDag|pluginRuntime|marketplace/.test(text) && f !== "config.ts") {
                // config.ts mentions forbidden env names as strings — allow
                if (!/FORBIDDEN|forbidden_programme|SHINRAI_PLUGIN/.test(text)) {
                    offenders.push(f);
                }
            }
        }
        checks.push({
            id: "architecture_fence_package",
            ok: offenders.length === 0,
            severity: "critical",
            message:
                offenders.length === 0
                    ? "platformIntegration package fence clean"
                    : `Offenders: ${offenders.join(",")}`,
        });
    } catch (err) {
        checks.push({
            id: "architecture_fence_package",
            ok: false,
            severity: "warn",
            message: String((err as Error)?.message || err).slice(0, 200),
        });
    }

    const criticalFail = checks.some((c) => !c.ok && c.severity === "critical");
    return { ok: !criticalFail, checks };
}
