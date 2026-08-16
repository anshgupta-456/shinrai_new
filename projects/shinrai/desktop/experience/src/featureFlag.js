/**
 * Phase 6 Wave 3 — Desktop Experience feature flag.
 * Presentation-only; does not enable WR or Dev Runtime.
 */

export const DESKTOP_EXPERIENCE_ENV = "SHINRAI_DESKTOP_EXPERIENCE";

/**
 * @param {NodeJS.ProcessEnv | Record<string, string | undefined>} [env]
 * @returns {boolean}
 */
export function isDesktopExperienceEnabled(env = process.env) {
  const v = env[DESKTOP_EXPERIENCE_ENV];
  return v === "1" || v === "true" || v === "yes" || v === "on";
}
