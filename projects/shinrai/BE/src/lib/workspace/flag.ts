/**
 * Workspace Runtime feature flag (WR-1).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Default OFF — Era B / SIL-X.0 behaviour unchanged until explicitly enabled.
 */
export const WORKSPACE_RUNTIME_ENV = "SHINRAI_WORKSPACE_RUNTIME";

/** True only when `SHINRAI_WORKSPACE_RUNTIME=1` (exact). */
export function isWorkspaceRuntimeEnabled(): boolean {
    return process.env[WORKSPACE_RUNTIME_ENV] === "1";
}
