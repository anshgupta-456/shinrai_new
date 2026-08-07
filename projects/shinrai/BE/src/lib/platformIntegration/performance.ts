/**
 * Performance probes — hermetic self-checks (cold path / latency / throughput).
 */

import { buildNavigation } from "./navigation.ts";
import { listPlatformFlags } from "./flags.ts";
import { validatePlatformConfig } from "./config.ts";
import { observeLatency } from "./observability.ts";
import type { PerformanceProbe } from "./types.ts";

export function runPerformanceProbes(env: NodeJS.ProcessEnv = process.env): {
    ok: boolean;
    probes: PerformanceProbe[];
} {
    const probes: PerformanceProbe[] = [];

    probes.push(time("cold_flag_inventory", () => listPlatformFlags(env)));
    probes.push(time("cold_navigation", () => buildNavigation(env)));
    probes.push(time("cold_config_validate", () => validatePlatformConfig(env)));

    // Synthetic pipeline throughput: 100 flag inventory iterations
    const t0 = Date.now();
    for (let i = 0; i < 100; i++) listPlatformFlags(env);
    const elapsed = Date.now() - t0;
    probes.push({
        id: "pipeline_throughput_flags_x100",
        latency_ms: elapsed,
        ok: elapsed < 500,
        detail: `100 flag inventories in ${elapsed}ms`,
    });
    observeLatency("pipeline_throughput_flags_x100", elapsed);

    // Memory signal (RSS if available)
    const mem = process.memoryUsage();
    probes.push({
        id: "memory_rss",
        latency_ms: 0,
        ok: mem.rss < 2 * 1024 * 1024 * 1024,
        detail: `rss=${Math.round(mem.rss / 1024 / 1024)}MB heapUsed=${Math.round(mem.heapUsed / 1024 / 1024)}MB`,
    });

    return { ok: probes.every((p) => p.ok), probes };
}

function time(id: string, fn: () => unknown): PerformanceProbe {
    const t0 = Date.now();
    try {
        fn();
        const ms = Date.now() - t0;
        observeLatency(id, ms);
        return { id, latency_ms: ms, ok: ms < 200, detail: "ok" };
    } catch (err) {
        return {
            id,
            latency_ms: Date.now() - t0,
            ok: false,
            detail: String((err as Error)?.message || err).slice(0, 200),
        };
    }
}
