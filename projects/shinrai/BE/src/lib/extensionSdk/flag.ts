/**
 * Phase 7 — Extension SDK feature flag.
 * Read-only manifest surface. NEVER loads or executes plugins.
 * Default OFF.
 */
export const EXTENSION_SDK_ENV = "SHINRAI_EXTENSION_SDK";

/** True only when `SHINRAI_EXTENSION_SDK=1` (exact). */
export function isExtensionSdkEnabled(env: NodeJS.ProcessEnv = process.env): boolean {
    return env.SHINRAI_EXTENSION_SDK === "1";
}

/** SDK contract version (semver of the freeze document set). */
export const SDK_CONTRACT_VERSION = "1.0.0";

export const SDK_API_VERSION = "v1";
