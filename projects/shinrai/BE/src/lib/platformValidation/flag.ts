/**
 * Phase 6.6 — Pilot & Production Validation flag.
 * Default OFF. Validation only — no new runtime / product / architecture.
 */
export const PLATFORM_VALIDATION_ENV = "SHINRAI_PLATFORM_VALIDATION";

/** True only when `SHINRAI_PLATFORM_VALIDATION=1` (exact). */
export function isPlatformValidationEnabled(env: NodeJS.ProcessEnv = process.env): boolean {
    return env.SHINRAI_PLATFORM_VALIDATION === "1";
}
