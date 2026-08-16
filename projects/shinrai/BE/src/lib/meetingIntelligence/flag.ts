/**
 * Programme B — Meeting Intelligence feature flag.
 * Default OFF. Meetings Runtime routes remain always-on regardless.
 */
export const MEETING_INTELLIGENCE_ENV = "SHINRAI_MEETING_INTELLIGENCE";

/** True only when `SHINRAI_MEETING_INTELLIGENCE=1` (exact). */
export function isMeetingIntelligenceEnabled(env: NodeJS.ProcessEnv = process.env): boolean {
    return env.SHINRAI_MEETING_INTELLIGENCE === "1";
}
