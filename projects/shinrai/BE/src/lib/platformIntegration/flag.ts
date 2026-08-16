/**
 * Phase 6.5 — Platform Integration feature flag.
 * Default OFF. Does not redesign WR / Spark / SIL / product runtimes.
 */
export const PLATFORM_INTEGRATION_ENV = "SHINRAI_PLATFORM_INTEGRATION";

/** True only when `SHINRAI_PLATFORM_INTEGRATION=1` (exact). */
export function isPlatformIntegrationEnabled(env: NodeJS.ProcessEnv = process.env): boolean {
    return env.SHINRAI_PLATFORM_INTEGRATION === "1";
}
