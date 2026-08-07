/**
 * Phase 7 — Permission model (capability-based; no unrestricted plugins).
 */

import type { CapabilityId } from "./capabilities.ts";

export type PermissionGrantSpec = {
    /** Who may request the capability in a future Plugin Runtime. */
    principal: "user" | "workspace_agent" | "extension" | "system";
    capability_id: CapabilityId;
    /** Phase 7: extensions cannot execute — grants are documentary. */
    allowed_in_phase7: boolean;
    requires_human_moat?: boolean;
    notes: string;
};

export const PERMISSION_MATRIX: readonly PermissionGrantSpec[] = [
    {
        principal: "user",
        capability_id: "brain.search",
        allowed_in_phase7: true,
        notes: "User JWT + product header via Core routes",
    },
    {
        principal: "user",
        capability_id: "chat.stream",
        allowed_in_phase7: true,
        notes: "User owns chat SSE",
    },
    {
        principal: "user",
        capability_id: "approvals.read",
        allowed_in_phase7: true,
        notes: "List only; approve requires moat CAS",
    },
    {
        principal: "user",
        capability_id: "filesystem.write",
        allowed_in_phase7: true,
        requires_human_moat: false,
        notes: "Only via Dev Runtime sandbox when flags on — not via extensions",
    },
    {
        principal: "extension",
        capability_id: "brain.search",
        allowed_in_phase7: false,
        notes: "FORBIDDEN until Plugin Runtime + Founder approval",
    },
    {
        principal: "extension",
        capability_id: "terminal.exec",
        allowed_in_phase7: false,
        notes: "FORBIDDEN — critical risk; no unrestricted plugins",
    },
    {
        principal: "extension",
        capability_id: "git.write",
        allowed_in_phase7: false,
        notes: "FORBIDDEN in Phase 7",
    },
    {
        principal: "workspace_agent",
        capability_id: "workspace.pipeline",
        allowed_in_phase7: true,
        notes: "WR agents via Core when WR flag on — not third-party code",
    },
    {
        principal: "system",
        capability_id: "brain.memory.read",
        allowed_in_phase7: true,
        notes: "Core BE / runtime service key paths only",
    },
];

export function listPermissionMatrix(): PermissionGrantSpec[] {
    return [...PERMISSION_MATRIX];
}

/** Hard rule: no principal=extension may execute in Phase 7. */
export function assertNoExtensionExecution(): { ok: boolean; violations: string[] } {
    const violations = PERMISSION_MATRIX.filter(
        (p) => p.principal === "extension" && p.allowed_in_phase7,
    ).map((p) => p.capability_id);
    return { ok: violations.length === 0, violations };
}
