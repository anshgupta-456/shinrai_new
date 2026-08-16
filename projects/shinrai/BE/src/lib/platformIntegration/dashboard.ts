/**
 * Workspace / platform dashboards — aggregate status cards from flags + health.
 */

import type { Product } from "../product.ts";
import { buildNavigation } from "./navigation.ts";
import { listPlatformFlags } from "./flags.ts";
import { resolvePermissions } from "./permissions.ts";
import { listNotifications } from "./notifications.ts";
import { listActivity } from "./activity.ts";
import { listCrossProductRefs } from "./references.ts";
import type { DashboardCard } from "./types.ts";

export function buildPlatformDashboard(
    tenant: string,
    product: Product,
    env: NodeJS.ProcessEnv = process.env,
): {
    cards: DashboardCard[];
    navigation: ReturnType<typeof buildNavigation>;
    permissions: ReturnType<typeof resolvePermissions>;
} {
    const flags = listPlatformFlags(env);
    const nav = buildNavigation(env);
    const permissions = resolvePermissions(product, env);
    const unread = listNotifications(tenant, product, { unread_only: true, limit: 20 }).length;
    const recent = listActivity(tenant, product, { limit: 20 }).length;
    const xrefs = listCrossProductRefs(tenant, product, { limit: 50 }).length;

    const cards: DashboardCard[] = [
        {
            id: "platform",
            module: "platform",
            title: "Platform Integration",
            status: env.SHINRAI_PLATFORM_INTEGRATION === "1" ? "on" : "off",
            metrics: {
                flags_on: flags.filter((f) => f.enabled).length,
                unread_notifications: unread,
                recent_activity: recent,
                cross_refs: xrefs,
            },
            href: null,
        },
    ];

    for (const m of nav.chain) {
        cards.push({
            id: m.id,
            module: m.id,
            title: m.label,
            status: m.enabled ? "enabled" : "disabled",
            metrics: {
                enabled: m.enabled,
                api_prefix: m.api_prefix,
            },
            href: m.path,
        });
    }

    cards.push({
        id: "workspace_runtime",
        module: "workspace_runtime",
        title: "Workspace Runtime",
        status: flags.find((f) => f.env === "SHINRAI_WORKSPACE_RUNTIME")?.enabled
            ? "enabled"
            : "frozen_off",
        metrics: { default: "OFF until Founder soak" },
        href: null,
    });

    return { cards, navigation: nav, permissions };
}
