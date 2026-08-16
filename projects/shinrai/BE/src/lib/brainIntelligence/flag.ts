/**
 * Programme D — Brain Intelligence feature flag.
 * Default OFF. GBrain / /agent/brain/* remain always-on regardless.
 */
export const BRAIN_INTELLIGENCE_ENV = "SHINRAI_BRAIN_INTELLIGENCE";

/** True only when `SHINRAI_BRAIN_INTELLIGENCE=1` (exact). */
export function isBrainIntelligenceEnabled(env: NodeJS.ProcessEnv = process.env): boolean {
    return env.SHINRAI_BRAIN_INTELLIGENCE === "1";
}
