/**
 * runStats.ts — what a runtime says about a finished run, made safe for the wire.
 *
 * A runtime may report token usage and how full the model's context window is on `run.completed`. The page shows
 * it (the context meter by the send button, the token line under an answer). The emitter rejects a malformed frame
 * (fail-closed), and a rejected `run_finished` would turn a good answer into an error — so nothing reaches the
 * frame unless it is a well-formed, bounded count. A runtime that reports nothing changes nothing.
 */
import type { RunContext, RunUsage } from "../../../events/protocol.ts";

/** Larger than any real token count; a value above it is a bug or an attack, not a measurement. */
const MAX_COUNT = 1_000_000_000;

/** A non-negative whole number, or undefined for anything else (strings, NaN, negatives, absurd sizes). */
function count(v: unknown): number | undefined {
    if (typeof v !== "number" || !Number.isFinite(v) || v < 0 || v > MAX_COUNT) return undefined;
    return Math.round(v);
}

function obj(v: unknown): Record<string, unknown> | null {
    return v !== null && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : null;
}

/**
 * The usage and context parts of a `run.completed` event, each present only when complete and valid.
 * Spread it into the `run_finished` frame.
 */
export function runStatsOf(ev: { usage?: unknown; context?: unknown }): { usage?: RunUsage; context?: RunContext } {
    const out: { usage?: RunUsage; context?: RunContext } = {};

    const u = obj(ev.usage);
    const input = u ? count(u.input_tokens) : undefined;
    const output = u ? count(u.output_tokens) : undefined;
    if (input !== undefined && output !== undefined) out.usage = { input_tokens: input, output_tokens: output };

    const c = obj(ev.context);
    const used = c ? count(c.used_tokens) : undefined;
    const window = c ? count(c.window_tokens) : undefined;
    // A meter needs both numbers and a real window; "0 of 0" is not a reading.
    if (c && used !== undefined && window !== undefined && window > 0) {
        const context: RunContext = { used_tokens: used, window_tokens: window };
        const steps = count(c.steps);
        const dropped = count(c.history_dropped);
        const pruned = count(c.results_pruned);
        if (steps !== undefined) context.steps = steps;
        if (dropped !== undefined) context.history_dropped = dropped;
        if (pruned !== undefined) context.results_pruned = pruned;
        out.context = context;
    }
    return out;
}

/**
 * The text stored with an answer's turn (`chat_turns.run_stats`): the sanitised report as JSON, or '' when the
 * runtime reported nothing. Stored so a reloaded chat still shows the meter and the token line.
 */
export function runStatsJson(stats: { usage?: RunUsage; context?: RunContext } | undefined): string {
    return stats && (stats.usage || stats.context) ? JSON.stringify(stats) : "";
}

/**
 * A turn's stored report, read back. It goes through the same checks as a live one (a row is data, and data can
 * be edited or corrupt), and anything unusable is null — "no stats" — never an error on a chat's history.
 */
export function storedRunStats(raw: string): { usage?: RunUsage; context?: RunContext } | null {
    if (!raw) return null;
    try {
        const parsed: unknown = JSON.parse(raw);
        const o = obj(parsed);
        if (!o) return null;
        const stats = runStatsOf(o);
        return stats.usage || stats.context ? stats : null;
    } catch {
        return null;
    }
}
