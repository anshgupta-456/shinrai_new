/**
 * Phase 6 Wave 1 — Developer Runtime feature flag.
 * Default OFF. Requires Workspace Runtime to be enabled as well at the route layer.
 */
export const DEV_RUNTIME_ENV = "SHINRAI_DEV_RUNTIME";

/** True only when `SHINRAI_DEV_RUNTIME=1` (exact). */
export function isDevRuntimeEnabled(env: NodeJS.ProcessEnv = process.env): boolean {
    return env.SHINRAI_DEV_RUNTIME === "1";
}
