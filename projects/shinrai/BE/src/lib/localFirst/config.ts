/**
 * localFirst/config.ts — SHINRAI_LOCAL_FIRST gate for Core BE.
 * When enabled, document blobs + index + chat transcripts + durable runs live under SHINRAI_DATA_ROOT.
 * OCR/embed remain remote compute. Moat / full Hermes SessionDB disable unchanged (B6/B4 later).
 */
export const LOCAL_FIRST_ENV = "SHINRAI_LOCAL_FIRST";
export const DATA_ROOT_ENV = "SHINRAI_DATA_ROOT";

export function isLocalFirst(env: NodeJS.ProcessEnv = process.env): boolean {
    const v = (env[LOCAL_FIRST_ENV] || "").trim().toLowerCase();
    return v === "1" || v === "true" || v === "yes";
}

export function dataRoot(env: NodeJS.ProcessEnv = process.env): string {
    return (env[DATA_ROOT_ENV] || "").trim();
}

export class LocalFirstConfigError extends Error {
    readonly code = "local_first_misconfigured";
    constructor(message: string) {
        super(message);
        this.name = "LocalFirstConfigError";
    }
}

/** Call when entering a local-first code path — fail closed if root missing. */
export function assertLocalFirstReady(env: NodeJS.ProcessEnv = process.env): string {
    if (!isLocalFirst(env)) {
        throw new LocalFirstConfigError("SHINRAI_LOCAL_FIRST is not enabled");
    }
    const root = dataRoot(env);
    if (!root) {
        throw new LocalFirstConfigError(
            "SHINRAI_LOCAL_FIRST=1 requires SHINRAI_DATA_ROOT (laptop workspace root)",
        );
    }
    return root;
}
