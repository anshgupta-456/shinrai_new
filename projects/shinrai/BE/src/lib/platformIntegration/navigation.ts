/**
 * Cross-product navigation — Developer → Meeting → Factory → Brain.
 */

import { listPlatformFlags } from "./flags.ts";
import type { NavNode, ProductModuleId } from "./types.ts";

const CHAIN: Array<Omit<NavNode, "enabled" | "next"> & { next: ProductModuleId | null }> = [
    {
        id: "developer",
        label: "Developer",
        path: "/corporate/assistant",
        api_prefix: "/agent/dev",
        flag_env: "SHINRAI_DEV_RUNTIME",
        next: "meetings",
    },
    {
        id: "meetings",
        label: "Meetings",
        path: "/corporate/meetings",
        api_prefix: "/agent/meeting-intel",
        flag_env: "SHINRAI_MEETING_INTELLIGENCE",
        next: "factory",
    },
    {
        id: "factory",
        label: "Factory",
        path: "/factory/cases",
        api_prefix: "/agent/factory-intel",
        flag_env: "SHINRAI_FACTORY_INTELLIGENCE",
        next: "brain",
    },
    {
        id: "brain",
        label: "Brain",
        path: "/corporate/brain",
        api_prefix: "/agent/brain-intel",
        flag_env: "SHINRAI_BRAIN_INTELLIGENCE",
        next: null,
    },
];

export function buildNavigation(env: NodeJS.ProcessEnv = process.env): {
    chain: NavNode[];
    modules: NavNode[];
} {
    const flags = listPlatformFlags(env);
    const enabled = new Map(flags.map((f) => [f.env, f.enabled]));
    // Developer also visible when Dev Intelligence alone is on (metadata)
    if (env.SHINRAI_DEV_INTELLIGENCE === "1") {
        enabled.set("SHINRAI_DEV_RUNTIME", enabled.get("SHINRAI_DEV_RUNTIME") || true);
    }

    const modules: NavNode[] = [
        ...CHAIN.map((n) => ({
            ...n,
            enabled: n.flag_env ? !!enabled.get(n.flag_env) : true,
        })),
        {
            id: "workspace_runtime",
            label: "Workspace Runtime",
            path: "/agent/workspace",
            api_prefix: "/agent/workspace",
            flag_env: "SHINRAI_WORKSPACE_RUNTIME",
            enabled: !!enabled.get("SHINRAI_WORKSPACE_RUNTIME"),
            next: null,
        },
        {
            id: "desktop",
            label: "Desktop Experience",
            path: "/",
            api_prefix: "",
            flag_env: "SHINRAI_DESKTOP_EXPERIENCE",
            enabled: env.SHINRAI_DESKTOP_EXPERIENCE === "1",
            next: null,
        },
    ];

    const chain = modules.filter((m) =>
        (["developer", "meetings", "factory", "brain"] as ProductModuleId[]).includes(m.id),
    );

    return { chain, modules };
}
