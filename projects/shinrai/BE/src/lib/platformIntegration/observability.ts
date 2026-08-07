/**
 * Observability — in-process metrics + structured log helper (no new telemetry stack).
 */

import type { MetricSnapshot } from "./types.ts";

const counters = new Map<string, number>();
const timings: Array<{ name: string; ms: number; at: string }> = [];

export function incMetric(name: string, by = 1): void {
    counters.set(name, (counters.get(name) || 0) + by);
}

export function observeLatency(name: string, ms: number): void {
    timings.push({ name, ms, at: new Date().toISOString() });
    if (timings.length > 500) timings.shift();
    incMetric(`${name}.count`);
}

export function snapshotMetrics(): MetricSnapshot[] {
    const out: MetricSnapshot[] = [];
    for (const [name, value] of counters) {
        out.push({ name, value, unit: "count", at: new Date().toISOString() });
    }
    const byName = new Map<string, number[]>();
    for (const t of timings) {
        const arr = byName.get(t.name) || [];
        arr.push(t.ms);
        byName.set(t.name, arr);
    }
    for (const [name, arr] of byName) {
        const avg = arr.reduce((a, b) => a + b, 0) / arr.length;
        out.push({
            name: `${name}.latency_avg_ms`,
            value: Math.round(avg * 100) / 100,
            unit: "ms",
            at: new Date().toISOString(),
        });
    }
    return out;
}

export function structuredLog(
    level: "info" | "warn" | "error",
    event: string,
    fields: Record<string, unknown> = {},
): void {
    const line = JSON.stringify({
        ts: new Date().toISOString(),
        level,
        service: "shinrai-platform-integration",
        event,
        ...fields,
    });
    // eslint-disable-next-line no-console
    if (level === "error") console.error(line);
    else if (level === "warn") console.warn(line);
    else console.log(line);
}

export function _resetObservabilityForTests(): void {
    counters.clear();
    timings.length = 0;
}
