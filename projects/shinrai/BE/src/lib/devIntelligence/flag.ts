/**
 * Phase 6 Wave 4 — Developer Intelligence feature flag.
 * Default OFF. Route layer also requires Workspace Runtime + Developer Runtime.
 */
export const DEV_INTELLIGENCE_ENV = "SHINRAI_DEV_INTELLIGENCE";

/** True only when `SHINRAI_DEV_INTELLIGENCE=1` (exact). */
export function isDevIntelligenceEnabled(env: NodeJS.ProcessEnv = process.env): boolean {
    return env.SHINRAI_DEV_INTELLIGENCE === "1";
}
