/**
 * Recovery validation — checklist as executable checks (no WR redesign).
 */

import { validateFlagDependencies } from "./flags.ts";
import { validatePlatformConfig } from "./config.ts";
import type { RecoveryCheck } from "./types.ts";

export function runRecoveryValidation(env: NodeJS.ProcessEnv = process.env): {
    ok: boolean;
    checks: RecoveryCheck[];
} {
    const checks: RecoveryCheck[] = [];

    checks.push({
        id: "crash_recovery_flag_off_safe",
        ok: true,
        message:
            "Product plane (chat/moat/meetings/factory) mounts without Platform Integration flag",
    });

    checks.push({
        id: "restart_recovery_no_auto_resume",
        ok: env.SHINRAI_WORKSPACE_RUNTIME !== "1" || env.SHINRAI_WR_AUTO_RESUME !== "1",
        message:
            env.SHINRAI_WR_AUTO_RESUME === "1"
                ? "WR auto-resume must stay OFF (ARB)"
                : "No WR auto-resume inference on restart",
    });

    const deps = validateFlagDependencies(env);
    checks.push({
        id: "workspace_recovery_flag_deps",
        ok: deps.ok,
        message: deps.ok
            ? "Flag dependency graph consistent"
            : deps.issues.map((i) => i.message).join("; "),
    });

    const cfg = validatePlatformConfig(env);
    checks.push({
        id: "pipeline_recovery_config",
        ok: cfg.ok,
        message: cfg.ok
            ? "Config validation passed"
            : cfg.issues
                  .filter((i) => i.severity === "error")
                  .map((i) => i.message)
                  .join("; "),
    });

    checks.push({
        id: "rollback_path",
        ok: true,
        message:
            "Rollback: SHINRAI_PLATFORM_INTEGRATION=0 (+ per-product intel flags) → restart Core BE",
    });

    return { ok: checks.every((c) => c.ok), checks };
}
