/**
 * Phase 7 — Versioning strategy (semver + compatibility).
 */

import { SDK_CONTRACT_VERSION, SDK_API_VERSION } from "./flag.ts";

export type CompatibilityPolicy = {
    contract_version: string;
    api_version: string;
    semver: {
        major: string;
        minor: string;
        patch: string;
    };
    compatibility: string[];
    deprecation: string[];
    append_only: string[];
};

export function versioningPolicy(): CompatibilityPolicy {
    return {
        contract_version: SDK_CONTRACT_VERSION,
        api_version: SDK_API_VERSION,
        semver: {
            major: "Breaking wire/auth/capability removals or meaning changes",
            minor: "Additive endpoints, capabilities, event types (append-only preferred)",
            patch: "Docs, non-semantic clarifications, bugfix classifications",
        },
        compatibility: [
            "Clients must send Authorization Bearer JWT + X-Shinrai-Product on /agent/*",
            "Unknown SSE event types must be ignored (forward-compatible)",
            "Flag-gated prefixes may 404 when flag off — not a contract break",
            "Recipe IDs are closed catalogues; unknown recipe_id → error, never invent",
        ],
        deprecation: [
            "Announce in SDK CHANGELOG + docs with ≥1 minor version notice",
            "Prefer additive aliases before removal",
            "WR preferred path remains POST /agent/task/:id/pipeline (api-rationalization)",
            "Never deprecate moat byte-parity or Edu⟂Corp separation",
        ],
        append_only: [
            "SHINRAI_EVENT_TYPES in events/protocol.ts",
            "Frozen ApprovalActionKind union (10 members)",
            "Capability catalogue (Phase 7) — add only with Founder review",
        ],
    };
}
