/**
 * trajectoryView.ts — the arithmetic behind the Assistant page's Trajectory view.
 *
 * The rows themselves come from `@core-trajectory` (shared with Core, which stores them with each answer). This
 * file only turns them into what the view draws: lane segments, totals, durations as text, and the search match.
 * Pure, so it is tested without a browser.
 */
import { parseTrajectory, stateOfTrajectory, type Trajectory, type TrajectoryState, type TrajectoryStep } from "@core-trajectory";

/**
 * The trajectory stored with a turn, re-checked. `row` is one element of `GET /agent/chats/:id/turns`; anything
 * that is not a trajectory gives no field at all, so an older Core or an older turn simply has no rows.
 */
export function hydrateTrajectory(row: { trajectory?: unknown }): { trajectory?: TrajectoryState } {
    const t = parseTrajectory(row.trajectory);
    return t ? { trajectory: stateOfTrajectory(t) } : {};
}

/** A length of time as people say it: "0.4 s", "12 s", "1 m 05 s". */
export function formatDuration(ms: number): string {
    if (!Number.isFinite(ms) || ms <= 0) return "0 s";
    if (ms < 950) return `${Math.max(0.1, Math.round(ms / 100) / 10)} s`;
    if (ms < 9_950) return `${Math.round(ms / 100) / 10} s`;
    const seconds = Math.round(ms / 1000);
    if (seconds < 60) return `${seconds} s`;
    return `${Math.floor(seconds / 60)} m ${String(seconds % 60).padStart(2, "0")} s`;
}

/** The three lanes of the overview: the model reading its prompt, the model writing, tools running. */
export type Lane = "input" | "model" | "tools";

export interface LaneSegment {
    lane: Lane;
    /** Milliseconds from the run's start. */
    from: number;
    to: number;
    /** Index of the row it belongs to. */
    step: number;
    /** A tool that failed. */
    failed?: boolean;
    /** Still running. */
    open?: boolean;
}

/**
 * Where a run's time went. A model step is two segments: the wait before its first token on the input lane, the
 * rest on the model lane. A tool call is one segment on the tools lane. A row that is still running reaches to the
 * run's latest moment.
 */
export function laneSegments(t: Trajectory): LaneSegment[] {
    const out: LaneSegment[] = [];
    t.steps.forEach((step, index) => {
        const end = step.open ? Math.max(step.at + step.ms, t.ms) : step.at + step.ms;
        if (step.kind === "model") {
            const wait = Math.min(step.wait ?? 0, end - step.at);
            if (wait > 0) out.push({ lane: "input", from: step.at, to: step.at + wait, step: index });
            if (end - step.at - wait > 0) {
                out.push({ lane: "model", from: step.at + wait, to: end, step: index, ...(step.open ? { open: true } : {}) });
            }
        } else if (step.kind === "tool") {
            out.push({
                lane: "tools",
                from: step.at,
                to: end,
                step: index,
                ...(step.ok === false ? { failed: true } : {}),
                ...(step.open ? { open: true } : {}),
            });
        }
    });
    return out;
}

export interface RunTotals {
    /** Model steps. */
    modelSteps: number;
    /** Tool calls. */
    toolCalls: number;
    /** Time the model spent reading its prompt, summed. */
    waitMs: number;
    /** Time the model spent writing, summed. */
    modelMs: number;
    /** Time tools ran, summed (tools that overlap are each counted). */
    toolMs: number;
}

/** What the statistics line shows for a run, or for several added together. */
export function runTotals(runs: readonly Trajectory[]): RunTotals {
    const total: RunTotals = { modelSteps: 0, toolCalls: 0, waitMs: 0, modelMs: 0, toolMs: 0 };
    for (const t of runs) {
        for (const segment of laneSegments(t)) {
            const ms = segment.to - segment.from;
            if (segment.lane === "input") total.waitMs += ms;
            else if (segment.lane === "model") total.modelMs += ms;
            else total.toolMs += ms;
        }
        total.modelSteps += t.steps.filter((step) => step.kind === "model").length;
        total.toolCalls += t.steps.filter((step) => step.kind === "tool").length;
    }
    return total;
}

/** Whether a row matches what was typed in the search box (any of its words, case-insensitive). */
export function stepMatches(step: Pick<TrajectoryStep, "kind" | "label" | "text">, query: string): boolean {
    const needle = query.trim().toLowerCase();
    if (needle === "") return true;
    return [step.kind, step.label ?? "", step.text ?? ""].some((part) => part.toLowerCase().includes(needle));
}
