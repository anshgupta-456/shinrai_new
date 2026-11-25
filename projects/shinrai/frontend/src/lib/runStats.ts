/**
 * runStats.ts — what the runtime measured about a finished run, as the page uses it.
 *
 * `run_finished` may carry `usage` (tokens in and out) and `context` (how full the model's window is, and what was
 * trimmed to keep the conversation inside it). The answer's token line and the composer's context meter both read
 * from here. Pure and import-free, so it loads under node --experimental-strip-types for the unit tests.
 *
 * Everything is optional: an older runtime reports nothing, and then nothing is shown.
 */

export interface RunUsageView {
    inputTokens: number;
    outputTokens: number;
}

export interface RunContextView {
    usedTokens: number;
    windowTokens: number;
    steps?: number;
    historyDropped?: number;
    resultsPruned?: number;
}

export interface RunStats {
    usage?: RunUsageView;
    context?: RunContextView;
}

function count(v: unknown): number | undefined {
    return typeof v === "number" && Number.isFinite(v) && v >= 0 ? Math.round(v) : undefined;
}

function obj(v: unknown): Record<string, unknown> | null {
    return v !== null && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : null;
}

/** The stats on a `run_finished` frame, or undefined when it carries none that are usable. */
export function parseRunStats(ev: Record<string, unknown>): RunStats | undefined {
    const stats: RunStats = {};
    const u = obj(ev.usage);
    const input = u ? count(u.input_tokens) : undefined;
    const output = u ? count(u.output_tokens) : undefined;
    if (input !== undefined && output !== undefined) stats.usage = { inputTokens: input, outputTokens: output };

    const c = obj(ev.context);
    const used = c ? count(c.used_tokens) : undefined;
    const window = c ? count(c.window_tokens) : undefined;
    if (c && used !== undefined && window !== undefined && window > 0) {
        stats.context = { usedTokens: used, windowTokens: window };
        const steps = count(c.steps);
        const dropped = count(c.history_dropped);
        const pruned = count(c.results_pruned);
        if (steps !== undefined) stats.context.steps = steps;
        if (dropped !== undefined) stats.context.historyDropped = dropped;
        if (pruned !== undefined) stats.context.resultsPruned = pruned;
    }
    return stats.usage || stats.context ? stats : undefined;
}

/**
 * A stored turn's stats, as the field a reloaded turn carries. Core returns the stored report on
 * `GET /agent/chats/:id/turns` as `run_stats` (an object, or null); anything else gives no field at all,
 * so an older Core or a turn without stats simply shows nothing.
 */
export function hydrateRunStats(row: { run_stats?: unknown }): { runStats?: RunStats } {
    const stored = obj(row.run_stats);
    const stats = stored ? parseRunStats(stored) : undefined;
    return stats ? { runStats: stats } : {};
}

export interface ContextOccupancy {
    /** 0–100, whole. A conversation over the window reads 100, never more. */
    percent: number;
    usedTokens: number;
    windowTokens: number;
}

/** How full the window is, or null until a runtime has reported both numbers. */
export function contextOccupancy(context: RunContextView | null | undefined): ContextOccupancy | null {
    if (!context || !(context.windowTokens > 0) || !(context.usedTokens >= 0)) return null;
    return {
        percent: Math.min(100, Math.round((context.usedTokens / context.windowTokens) * 100)),
        usedTokens: context.usedTokens,
        windowTokens: context.windowTokens,
    };
}

/** 812 → "812", 6312 → "6.3K", 32768 → "32.8K", 131072 → "131K", 2_400_000 → "2.4M". */
export function formatTokens(n: number): string {
    const scaled = (value: number): string => (value >= 100 ? String(Math.round(value)) : String(Math.round(value * 10) / 10));
    if (!Number.isFinite(n) || n < 0) return "0";
    if (n < 1_000) return String(Math.round(n));
    if (n < 1_000_000) return `${scaled(n / 1_000)}K`;
    return `${scaled(n / 1_000_000)}M`;
}

/** The newest context reading in a conversation: the last turn that has one. */
export function latestContext(turns: ReadonlyArray<{ runStats?: RunStats }>): RunContextView | null {
    for (let i = turns.length - 1; i >= 0; i -= 1) {
        const context = turns[i]?.runStats?.context;
        if (context) return context;
    }
    return null;
}

/** The newest answer's token usage in a conversation, for the meter's panel. */
export function latestUsage(turns: ReadonlyArray<{ runStats?: RunStats }>): RunUsageView | null {
    for (let i = turns.length - 1; i >= 0; i -= 1) {
        const usage = turns[i]?.runStats?.usage;
        if (usage) return usage;
    }
    return null;
}

/** "ok" under 70 %, "high" from 70 %, "full" from 90 %: the ring changes colour so a filling window is seen coming. */
export function contextLevel(percent: number): "ok" | "high" | "full" {
    return percent >= 90 ? "full" : percent >= 70 ? "high" : "ok";
}
