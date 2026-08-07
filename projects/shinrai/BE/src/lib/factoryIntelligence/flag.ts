/**
 * Programme C — Factory Intelligence feature flag.
 * Default OFF. Factory Runtime routes remain always-on regardless.
 */
export const FACTORY_INTELLIGENCE_ENV = "SHINRAI_FACTORY_INTELLIGENCE";

/** True only when `SHINRAI_FACTORY_INTELLIGENCE=1` (exact). */
export function isFactoryIntelligenceEnabled(env: NodeJS.ProcessEnv = process.env): boolean {
    return env.SHINRAI_FACTORY_INTELLIGENCE === "1";
}
