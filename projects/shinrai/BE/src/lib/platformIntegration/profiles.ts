/**
 * Deployment profiles — recommended flag sets (documentation-as-code).
 */

import type { DeployProfile, DeployProfileId } from "./types.ts";

const PROFILES: readonly DeployProfile[] = [
    {
        profile_id: "development",
        description: "Laptop / Mac thin terminal — local-first, intel modules optional",
        recommended_flags: {
            SHINRAI_LOCAL_FIRST: "1",
            SHINRAI_WORKSPACE_RUNTIME: "0",
            SHINRAI_DEV_RUNTIME: "0",
            SHINRAI_DEV_INTELLIGENCE: "0",
            SHINRAI_DESKTOP_EXPERIENCE: "0",
            SHINRAI_MEETING_INTELLIGENCE: "1",
            SHINRAI_FACTORY_INTELLIGENCE: "0",
            SHINRAI_BRAIN_INTELLIGENCE: "1",
            SHINRAI_PLATFORM_INTEGRATION: "1",
        },
        notes: [
            "Set SHINRAI_DATA_ROOT",
            "Spark optional; stub embeds OK",
            "Do not enable Plugin Runtime / Marketplace",
        ],
    },
    {
        profile_id: "single_user",
        description: "Single-operator appliance — product plane + selected intelligence",
        recommended_flags: {
            SHINRAI_LOCAL_FIRST: "0",
            SHINRAI_WORKSPACE_RUNTIME: "0",
            SHINRAI_DEV_RUNTIME: "0",
            SHINRAI_MEETING_INTELLIGENCE: "1",
            SHINRAI_FACTORY_INTELLIGENCE: "1",
            SHINRAI_BRAIN_INTELLIGENCE: "1",
            SHINRAI_PLATFORM_INTEGRATION: "1",
            SHINRAI_DESKTOP_EXPERIENCE: "1",
        },
        notes: [
            "Require SHINRAI_BRAIN_URL + ASR + factory sidecar as needed",
            "WR remains default OFF until Founder soak",
            "Backup Core + Factory DBs before flag flips",
        ],
    },
    {
        profile_id: "enterprise",
        description: "Multi-tenant on-prem — WR + Dev optional after soak; ACL still Beta",
        recommended_flags: {
            SHINRAI_LOCAL_FIRST: "0",
            SHINRAI_WORKSPACE_RUNTIME: "0",
            SHINRAI_DEV_RUNTIME: "0",
            SHINRAI_DEV_INTELLIGENCE: "0",
            SHINRAI_MEETING_INTELLIGENCE: "1",
            SHINRAI_FACTORY_INTELLIGENCE: "1",
            SHINRAI_BRAIN_INTELLIGENCE: "1",
            SHINRAI_PLATFORM_INTEGRATION: "1",
            SHINRAI_DESKTOP_EXPERIENCE: "1",
            SHINRAI_SPARK_REQUIRE_MAP: "1",
        },
        notes: [
            "WR flag-on only after production checklist Release section",
            "Enforce Spark token identity map",
            "No Plugin Runtime / Marketplace / Planner",
            "GA ACL still NO-GO — trusted-tenant posture",
        ],
    },
];

export function listDeployProfiles(): DeployProfile[] {
    return [...PROFILES];
}

export function resolveDeployProfile(id: string | null | undefined): DeployProfile | null {
    if (!id) return null;
    return PROFILES.find((p) => p.profile_id === (id as DeployProfileId)) || null;
}

export function matchDeployProfile(env: NodeJS.ProcessEnv = process.env): {
    profile_id: DeployProfileId | "custom";
    score: number;
} {
    let best: { profile_id: DeployProfileId | "custom"; score: number } = {
        profile_id: "custom",
        score: -1,
    };
    for (const p of PROFILES) {
        let score = 0;
        for (const [k, v] of Object.entries(p.recommended_flags)) {
            if ((env[k] === "1" ? "1" : "0") === v) score += 1;
        }
        if (score > best.score) best = { profile_id: p.profile_id, score };
    }
    return best;
}
