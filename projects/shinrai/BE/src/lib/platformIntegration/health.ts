/**
 * Health dashboard — aggregate Core / Spark / SIL / WR / products (fail-soft).
 */

import { sparkHealthReport } from "../sparkClient.ts";
import { productSidecarHealth, type SidecarId, type SidecarProbe } from "../sidecarHealth.ts";
import { brainAvailable } from "../gbrainClient.ts";
import { listPlatformFlags } from "./flags.ts";
import { validatePlatformConfig } from "./config.ts";
import type { HealthComponent } from "./types.ts";
import type { Product } from "../product.ts";

export async function buildHealthDashboard(
    product: Product = "corporate",
    env: NodeJS.ProcessEnv = process.env,
): Promise<{
    overall: "ok" | "degraded" | "error";
    components: HealthComponent[];
    config: ReturnType<typeof validatePlatformConfig>;
    flags: ReturnType<typeof listPlatformFlags>;
}> {
    const flags = listPlatformFlags(env);
    const config = validatePlatformConfig(env);
    const components: HealthComponent[] = [];

    components.push({
        id: "core",
        status: "ok",
        detail: "shinrai-core-be responding",
    });

    try {
        const spark = await sparkHealthReport();
        const live = spark.live === true;
        const configured = !!env.SHINRAI_SPARK_URL;
        components.push({
            id: "spark",
            status: !configured ? "off" : live ? "ok" : "degraded",
            detail: !configured
                ? "SHINRAI_SPARK_URL unset"
                : live
                  ? "Spark gateway ready"
                  : "Spark configured but not ready",
            meta: configured ? { report_keys: Object.keys(spark || {}) } : undefined,
        });
    } catch (err) {
        components.push({
            id: "spark",
            status: env.SHINRAI_SPARK_URL ? "error" : "off",
            detail: String((err as Error)?.message || err).slice(0, 200),
        });
    }

    const sidecars = await productSidecarHealth(env);
    const sidecarRow = (id: SidecarId, probe: SidecarProbe): void => {
        components.push({
            id,
            status: !probe.configured ? "off" : probe.reachable ? "ok" : "degraded",
            detail: !probe.configured
                ? `${id} URL unset`
                : probe.reachable
                  ? `${probe.engine} reachable`
                  : `${probe.engine} configured but unreachable`,
        });
    };
    (Object.entries(sidecars) as [SidecarId, SidecarProbe][]).forEach(([id, probe]) => {
        sidecarRow(id, probe);
    });

    components.push({
        id: "sil",
        status: env.SIL_BASE_URL
            ? env.SHINRAI_WORKSPACE_RUNTIME === "1"
                ? "unknown"
                : "off"
            : "off",
        detail: env.SIL_BASE_URL
            ? "SIL_BASE_URL set (probe deferred — no WR redesign)"
            : "SIL_BASE_URL unset",
    });

    const flagHealth = (id: string, envName: string, detailOn: string): void => {
        const f = flags.find((x) => x.env === envName);
        components.push({
            id,
            status: f?.enabled ? "ok" : "off",
            detail: f?.enabled ? detailOn : `${envName} off`,
        });
    };

    flagHealth("workspace_runtime", "SHINRAI_WORKSPACE_RUNTIME", "WR mounted");
    flagHealth("developer_runtime", "SHINRAI_DEV_RUNTIME", "Dev Runtime mounted");
    flagHealth("meetings", "SHINRAI_MEETING_INTELLIGENCE", "Meeting Intelligence mounted");
    flagHealth("factory", "SHINRAI_FACTORY_INTELLIGENCE", "Factory Intelligence mounted");
    flagHealth("brain", "SHINRAI_BRAIN_INTELLIGENCE", "Brain Intelligence mounted");

    components.push({
        id: "gbrain",
        status: brainAvailable(product) ? "ok" : "off",
        detail: brainAvailable(product)
            ? "GBrain / local-first available"
            : "Brain plane unavailable",
    });

    const hasError = components.some((c) => c.status === "error") || !config.ok;
    const hasDegraded = components.some((c) => c.status === "degraded");
    const overall = hasError ? "error" : hasDegraded ? "degraded" : "ok";

    return { overall, components, config, flags };
}
