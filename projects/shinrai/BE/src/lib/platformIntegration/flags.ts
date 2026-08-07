/**
 * Feature flag inventory + management (read/validate only).
 */

import { isWorkspaceRuntimeEnabled } from "../workspace/flag.ts";
import { isDevRuntimeEnabled } from "../devRuntime/flag.ts";
import { isDevIntelligenceEnabled } from "../devIntelligence/flag.ts";
import { isMeetingIntelligenceEnabled } from "../meetingIntelligence/flag.ts";
import { isFactoryIntelligenceEnabled } from "../factoryIntelligence/flag.ts";
import { isBrainIntelligenceEnabled } from "../brainIntelligence/flag.ts";
import { isPlatformIntegrationEnabled } from "./flag.ts";
import { isPlatformValidationEnabled } from "../platformValidation/flag.ts";
import { isExtensionSdkEnabled } from "../extensionSdk/flag.ts";
import type { FlagStatus } from "./types.ts";

export function listPlatformFlags(env: NodeJS.ProcessEnv = process.env): FlagStatus[] {
    return [
        {
            env: "SHINRAI_WORKSPACE_RUNTIME",
            enabled: isWorkspaceRuntimeEnabled(),
            module: "workspace_runtime",
            depends_on: [],
        },
        {
            env: "SHINRAI_DEV_RUNTIME",
            enabled: isDevRuntimeEnabled(env),
            module: "developer_runtime",
            depends_on: ["SHINRAI_WORKSPACE_RUNTIME"],
        },
        {
            env: "SHINRAI_DEV_INTELLIGENCE",
            enabled: isDevIntelligenceEnabled(env),
            module: "developer_intelligence",
            depends_on: ["SHINRAI_WORKSPACE_RUNTIME", "SHINRAI_DEV_RUNTIME"],
        },
        {
            env: "SHINRAI_DESKTOP_EXPERIENCE",
            enabled: env.SHINRAI_DESKTOP_EXPERIENCE === "1",
            module: "desktop_experience",
            depends_on: [],
        },
        {
            env: "SHINRAI_MEETING_INTELLIGENCE",
            enabled: isMeetingIntelligenceEnabled(env),
            module: "meeting_intelligence",
            depends_on: [],
        },
        {
            env: "SHINRAI_FACTORY_INTELLIGENCE",
            enabled: isFactoryIntelligenceEnabled(env),
            module: "factory_intelligence",
            depends_on: [],
        },
        {
            env: "SHINRAI_BRAIN_INTELLIGENCE",
            enabled: isBrainIntelligenceEnabled(env),
            module: "brain_intelligence",
            depends_on: [],
        },
        {
            env: "SHINRAI_PLATFORM_INTEGRATION",
            enabled: isPlatformIntegrationEnabled(env),
            module: "platform_integration",
            depends_on: [],
        },
        {
            env: "SHINRAI_PLATFORM_VALIDATION",
            enabled: isPlatformValidationEnabled(env),
            module: "platform_validation",
            depends_on: [],
        },
        {
            env: "SHINRAI_EXTENSION_SDK",
            enabled: isExtensionSdkEnabled(env),
            module: "extension_sdk_phase7",
            depends_on: [],
        },
        {
            env: "SHINRAI_LOCAL_FIRST",
            enabled: env.SHINRAI_LOCAL_FIRST === "1",
            module: "local_first",
            depends_on: [],
        },
    ];
}

export function validateFlagDependencies(env: NodeJS.ProcessEnv = process.env): {
    ok: boolean;
    issues: Array<{ env: string; message: string }>;
} {
    const flags = listPlatformFlags(env);
    const byEnv = new Map(flags.map((f) => [f.env, f]));
    const issues: Array<{ env: string; message: string }> = [];
    for (const f of flags) {
        if (!f.enabled) continue;
        for (const dep of f.depends_on) {
            const parent = byEnv.get(dep);
            if (!parent?.enabled) {
                issues.push({
                    env: f.env,
                    message: `${f.env}=1 requires ${dep}=1`,
                });
            }
        }
    }
    return { ok: issues.length === 0, issues };
}

export function flagSummary(env: NodeJS.ProcessEnv = process.env): Record<string, boolean> {
    const out: Record<string, boolean> = {};
    for (const f of listPlatformFlags(env)) {
        out[f.env] = f.enabled;
    }
    return out;
}
