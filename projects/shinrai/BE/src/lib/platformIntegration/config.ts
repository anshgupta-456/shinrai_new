/**
 * Configuration validation — fail-soft readiness checks (no redesign).
 */

import { validateFlagDependencies } from "./flags.ts";
import type { ConfigIssue } from "./types.ts";

export function validatePlatformConfig(env: NodeJS.ProcessEnv = process.env): {
    ok: boolean;
    issues: ConfigIssue[];
} {
    const issues: ConfigIssue[] = [];

    if (!env.SUPABASE_JWT_SECRET || String(env.SUPABASE_JWT_SECRET).length < 32) {
        issues.push({
            severity: "error",
            code: "jwt_secret",
            message: "SUPABASE_JWT_SECRET missing or shorter than 32 chars",
        });
    }
    if (!env.SHINRAI_MOAT_SECRET || String(env.SHINRAI_MOAT_SECRET).length < 32) {
        issues.push({
            severity: "warn",
            code: "moat_secret",
            message: "SHINRAI_MOAT_SECRET missing or shorter than 32 chars",
        });
    }

    if (env.SHINRAI_LOCAL_FIRST === "1" && !env.SHINRAI_DATA_ROOT) {
        issues.push({
            severity: "error",
            code: "local_first_root",
            message: "SHINRAI_LOCAL_FIRST=1 requires SHINRAI_DATA_ROOT",
        });
    }

    if (env.SHINRAI_WORKSPACE_RUNTIME === "1" && !env.SIL_BASE_URL && env.SHINRAI_WORKSPACE_RUNTIME_DEGRADED !== "1") {
        issues.push({
            severity: "warn",
            code: "sil_url",
            message: "WR enabled without SIL_BASE_URL (expect degraded / fail-soft path)",
        });
    }

    if (env.SHINRAI_BRAIN_INTELLIGENCE === "1") {
        const brainOn =
            env.SHINRAI_LOCAL_FIRST === "1" ||
            !!env.SHINRAI_BRAIN_URL ||
            !!env.SHINRAI_FACTORY_BRAIN_URL;
        if (!brainOn) {
            issues.push({
                severity: "warn",
                code: "brain_plane",
                message: "Brain Intelligence on without LOCAL_FIRST or SHINRAI_BRAIN_URL",
            });
        }
    }

    const deps = validateFlagDependencies(env);
    for (const i of deps.issues) {
        issues.push({ severity: "error", code: "flag_dependency", message: i.message });
    }

    // Forbidden programmes must stay off through Phase 7 (API Freeze — no Plugin Runtime).
    for (const banned of [
        "SHINRAI_PLUGIN_RUNTIME",
        "SHINRAI_MARKETPLACE",
        "SHINRAI_PLANNER",
        "SHINRAI_EXECUTION_GRAPH",
        "SHINRAI_ENTERPRISE_EXTENSIONS",
    ]) {
        if (env[banned] === "1") {
            issues.push({
                severity: "error",
                code: "forbidden_programme",
                message: `${banned}=1 is forbidden in Phase 7 (API Freeze)`,
            });
        }
    }

    const hasError = issues.some((i) => i.severity === "error");
    return { ok: !hasError, issues };
}
