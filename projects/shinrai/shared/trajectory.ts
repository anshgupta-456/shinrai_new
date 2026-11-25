/**
 * trajectory.ts — what one assistant run did, step by step, in the order and at the times it happened.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The Assistant page's Trajectory view (the harness's view of the same name, on SHINRAI's own runs): every model
 * step and what it wrote, every tool call and how long it took, the context the run was given, the drafts it
 * minted, the questions it asked — on one timeline.
 *
 * It is built from the events Core ALREADY emits for a run (`events/protocol.ts`), so it needs nothing new from a
 * runtime and works for every product and both runtimes. ONE builder, used twice:
 *
 *   - the page feeds it each frame as it arrives, so the view fills in live;
 *   - Core feeds it the same frames and stores the result with the answer's turn, so it is still there after a
 *     reload (the run journal is pruned after a day; a turn is kept).
 *
 * Following the `educationContract.ts` precedent: a contract shared by BE and FE, reached relatively from the
 * server and by tsconfig path (`@core-trajectory`) from the client. PURE by construction: no I/O, no clock, no
 * framework — the caller passes the time of each frame.
 *
 * What it keeps is small on purpose: a clipped copy of what the model wrote in a step, a tool's name and the
 * runtime's one-line preview of its arguments, counts. Reasoning text and tool results are NOT kept here.
 */

/** The kinds of row a trajectory has. */
export type TrajectoryKind = "context" | "model" | "tool" | "approval" | "question" | "handover" | "notice" | "error";

const KINDS: readonly TrajectoryKind[] = ["context", "model", "tool", "approval", "question", "handover", "notice", "error"];

/** One row. Times are milliseconds from the run's first frame. */
export interface TrajectoryStep {
    kind: TrajectoryKind;
    /** When it started. */
    at: number;
    /** How long it took; 0 for a point in time. */
    ms: number;
    /** model: of `ms`, the time before the model's first token (it was reading its prompt). */
    wait?: number;
    /** tool: its name. context, notice, approval, error: which one. handover: "from → to". */
    label?: string;
    /** model: what it wrote. tool: the runtime's preview of the call. Others: the detail. Clipped. */
    text?: string;
    /** context: how many (memories, sources, plan steps, citations checked). */
    n?: number;
    /** model: characters of reasoning it produced (the reasoning itself is not kept). */
    thinking?: number;
    /** tool: false when it failed. context `citations`: false when any citation was not supported. */
    ok?: boolean;
    /** Still running. Live only; never stored. */
    open?: boolean;
}

/** A run's rows. This is what is stored with a turn and sent to the page. */
export interface Trajectory {
    v: 1;
    /** Epoch milliseconds of the run's first frame. */
    started: number;
    /** Run time so far; the total once `done`. */
    ms: number;
    steps: TrajectoryStep[];
    /** Rows past the cap were not recorded. */
    clipped?: boolean;
    /** The run ended (finished or failed). */
    done?: boolean;
}

/** A trajectory being built: the rows plus what is still open. */
export interface TrajectoryState {
    t: Trajectory;
    /** Index of the model step being written, or -1. */
    model: number;
    /** Tool id → row index, for tools still running. */
    tools: Record<string, number>;
    /** When the model was last handed the turn (run start, context ready, last tool back); -1 while it is not waiting. */
    idle: number;
    /** Index of the citation-check row, or -1. */
    cites: number;
    /** Citation statuses seen so far. */
    tally: Record<string, number>;
}

/** Rows kept for one run. A run that does more is marked `clipped`. */
export const MAX_STEPS = 120;
/** Characters kept of what the model wrote in one step. */
export const MAX_TEXT = 360;
/** Characters kept of any other detail. */
export const MAX_NOTE = 200;
/** A gap this long before a tool call, with nothing written, was a model step that only called the tool. */
export const SILENT_MS = 250;
/** No run is longer than this; a stored value past it is not a trajectory. */
const MAX_RUN_MS = 6 * 60 * 60 * 1000;

/** An empty trajectory, ready for its first frame. */
export function newTrajectory(): TrajectoryState {
    return { t: { v: 1, started: 0, ms: 0, steps: [] }, model: -1, tools: {}, idle: -1, cites: -1, tally: {} };
}

/** A stored trajectory as a (finished) builder state, so the page holds live and reloaded turns the same way. */
export function stateOfTrajectory(t: Trajectory): TrajectoryState {
    return { t, model: -1, tools: {}, idle: -1, cites: -1, tally: {} };
}

function clip(value: unknown, max: number): string | undefined {
    if (typeof value !== "string") return undefined;
    const text = value.replace(/\s+/g, " ").trim();
    if (text === "") return undefined;
    return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}

function withStep(s: TrajectoryState, index: number, patch: Partial<TrajectoryStep>): TrajectoryState {
    const steps = s.t.steps.slice();
    steps[index] = { ...steps[index], ...patch };
    return { ...s, t: { ...s.t, steps } };
}

/** Add a row. Past the cap nothing is added and the trajectory says so. Returns the state and the row's index. */
function push(s: TrajectoryState, step: TrajectoryStep): [TrajectoryState, number] {
    if (s.t.steps.length >= MAX_STEPS) {
        return [s.t.clipped ? s : { ...s, t: { ...s.t, clipped: true } }, -1];
    }
    return [{ ...s, t: { ...s.t, steps: [...s.t.steps, step] } }, s.t.steps.length];
}

const toolsRunning = (s: TrajectoryState): boolean => Object.keys(s.tools).length > 0;

/** A row that marks a moment. The model cannot have started on the turn before it, so the wait restarts here. */
function point(s: TrajectoryState, now: number, step: Omit<TrajectoryStep, "at" | "ms">): TrajectoryState {
    const [next] = push(s, { ...step, at: now, ms: 0 });
    return next.idle >= 0 ? { ...next, idle: now } : next;
}

/** The model step being written, opened if there is none: it began when the model was handed the turn. */
function openModel(s: TrajectoryState, now: number): TrajectoryState {
    if (s.model >= 0) return s;
    const at = s.idle >= 0 ? Math.min(s.idle, now) : now;
    const [next, index] = push(s, { kind: "model", at, ms: now - at, wait: now - at, open: true });
    return { ...next, model: index, idle: -1 };
}

function closeModel(s: TrajectoryState, now: number): TrajectoryState {
    if (s.model < 0) return s;
    const step = s.t.steps[s.model];
    const closed = withStep(s, s.model, { ms: Math.max(0, now - step.at), open: undefined });
    return { ...closed, model: -1 };
}

/** End the run at `now`: nothing stays open, and the total is fixed. */
function end(s: TrajectoryState, now: number): TrajectoryState {
    let next = closeModel(s, now);
    for (const index of Object.values(next.tools)) {
        const step = next.t.steps[index];
        next = withStep(next, index, { ms: Math.max(0, now - step.at), open: undefined });
    }
    return { ...next, tools: {}, idle: -1, t: { ...next.t, ms: Math.max(next.t.ms, now), done: true } };
}

/**
 * Apply one frame.
 * @param state - the trajectory so far.
 * @param ev - a SHINRAI event (`events/protocol.ts`); anything else is ignored.
 * @param at - when the frame was emitted, epoch milliseconds.
 * @returns the new state (the same object when the frame changes nothing).
 */
export function trajectoryReduce(state: TrajectoryState, ev: Record<string, unknown>, at: number): TrajectoryState {
    const type = ev.type;
    if (typeof type !== "string" || !Number.isFinite(at) || state.t.done) return state;
    let s = state;
    if (s.t.started === 0) s = { ...s, t: { ...s.t, started: at }, idle: 0 };
    // Frames are in order; a clock that steps back must not move a row before the one above it.
    const now = Math.max(s.t.ms, Math.round(at - s.t.started));

    switch (type) {
        case "thinking_delta":
        case "text_delta": {
            const delta = typeof ev.delta === "string" ? ev.delta : "";
            if (delta === "") break;
            s = openModel(s, now);
            if (s.model < 0) break; // past the cap
            const step = s.t.steps[s.model];
            if (type === "thinking_delta") {
                s = withStep(s, s.model, { thinking: (step.thinking ?? 0) + delta.length, ms: now - step.at });
            } else {
                const text = step.text ?? "";
                const full = text.length === MAX_TEXT && text.endsWith("…");
                const more = full ? text : (text + delta).length > MAX_TEXT ? `${(text + delta).slice(0, MAX_TEXT - 1)}…` : text + delta;
                s = withStep(s, s.model, { text: more, ms: now - step.at });
            }
            break;
        }
        case "message": {
            // A runtime that streams nothing still answers: its final message is the model step.
            const content = clip(ev.content, MAX_TEXT);
            if (content === undefined) break;
            const last = s.model >= 0 ? s.t.steps[s.model] : undefined;
            if (last !== undefined) {
                if ((last.text ?? "") === "") s = withStep(s, s.model, { text: content });
            } else if (!s.t.steps.some((step) => step.kind === "model" && (step.text ?? "") !== "")) {
                s = openModel(s, now);
                if (s.model >= 0) s = withStep(s, s.model, { text: content });
            }
            break;
        }
        case "tool_call_start": {
            if (typeof ev.tool_id !== "string") break;
            s = closeModel(s, now);
            // `idle` is set only while nothing is running (no model step open, no tool out). So here it means:
            // nothing was written since the model was handed the turn, and that long ago — it spent the time
            // deciding on this call.
            if (s.idle >= 0 && now - s.idle >= SILENT_MS) {
                [s] = push(s, { kind: "model", at: s.idle, ms: now - s.idle, wait: now - s.idle });
            }
            const [next, index] = push(s, {
                kind: "tool",
                at: now,
                ms: 0,
                label: clip(ev.name, 80) ?? "tool",
                text: clip(ev.why, MAX_NOTE),
                open: true,
            });
            s = { ...next, idle: -1, tools: index >= 0 ? { ...next.tools, [ev.tool_id]: index } : next.tools };
            break;
        }
        case "tool_call_done": {
            if (typeof ev.tool_id !== "string") break;
            const index = s.tools[ev.tool_id];
            if (index === undefined) break;
            const tools = { ...s.tools };
            delete tools[ev.tool_id];
            s = withStep({ ...s, tools }, index, { ms: Math.max(0, now - s.t.steps[index].at), ok: ev.ok !== false, open: undefined });
            if (!toolsRunning(s) && s.model < 0) s = { ...s, idle: now };
            break;
        }
        case "memories_used":
            if (typeof ev.count === "number" && ev.count > 0) s = point(s, now, { kind: "context", label: "memory", n: ev.count });
            break;
        case "agent_sources":
            if (Array.isArray(ev.citations) && ev.citations.length > 0) {
                const titles = [...new Set(ev.citations.map((c) => (c as { title?: unknown }).title).filter((t): t is string => typeof t === "string"))];
                s = point(s, now, { kind: "context", label: "sources", n: ev.citations.length, text: clip(titles.join(" · "), MAX_NOTE) });
            }
            break;
        case "agent_plan":
            if (Array.isArray(ev.steps) && ev.steps.length > 0) s = point(s, now, { kind: "context", label: "plan", n: ev.steps.length });
            break;
        case "citation_verification": {
            if (typeof ev.status !== "string") break;
            const tally = { ...s.tally, [ev.status]: (s.tally[ev.status] ?? 0) + 1 };
            const n = Object.values(tally).reduce((sum, count) => sum + count, 0);
            const row = {
                n,
                ok: Object.keys(tally).every((status) => status === "supported"),
                text: clip(Object.entries(tally).map(([status, count]) => `${status} ${count}`).join(" · "), MAX_NOTE),
            };
            if (s.cites >= 0) {
                s = { ...withStep(s, s.cites, row), tally };
            } else {
                const [next, index] = push(s, { kind: "context", label: "citations", at: now, ms: 0, ...row });
                s = { ...next, cites: index, tally };
            }
            break;
        }
        case "approval_draft":
            s = point(s, now, { kind: "approval", label: clip(ev.action_kind, 80), text: clip(ev.title, MAX_NOTE) });
            break;
        case "clarify_request":
            s = point(s, now, { kind: "question", text: clip(ev.question, MAX_NOTE) });
            break;
        case "agent_handover":
            s = point(s, now, {
                kind: "handover",
                label: clip(`${String(ev.from_persona ?? "")} → ${String(ev.to_persona ?? "")}`, 80),
                text: clip(ev.reason, MAX_NOTE),
            });
            break;
        case "model_fallback":
        case "compacted":
        case "budget_exceeded":
            s = point(s, now, { kind: "notice", label: type });
            break;
        case "run_error":
            s = closeModel(s, now);
            [s] = push(s, { kind: "error", at: now, ms: 0, label: clip(ev.code, 80), text: clip(ev.message, MAX_NOTE) });
            return end(s, now);
        case "run_finished":
            return end(s, now);
        default:
            break;
    }
    return s.t.ms >= now ? s : { ...s, t: { ...s.t, ms: now } };
}

/**
 * The trajectory as it stands at `at`, closed: what Core stores when the answer is final (the closing frame has not
 * been emitted yet at that point).
 * @returns the finished trajectory, or `null` when the run produced no row.
 */
export function finishTrajectory(state: TrajectoryState, at: number): Trajectory | null {
    if (state.t.started === 0 || state.t.steps.length === 0) return null;
    const closed = state.t.done ? state : end(state, Math.max(state.t.ms, Math.round(at - state.t.started)));
    return closed.t;
}

/** The text stored with a turn (`chat_turns.trajectory`): the trajectory as JSON, or '' when there is none. */
export function trajectoryJson(t: Trajectory | null | undefined): string {
    const checked = parseTrajectory(t);
    return checked === null ? "" : JSON.stringify(checked);
}

/** What was stored with a turn, read back. Anything that is not a trajectory reads as none. */
export function storedTrajectory(text: unknown): Trajectory | null {
    if (typeof text !== "string" || text === "") return null;
    try {
        return parseTrajectory(JSON.parse(text));
    } catch {
        return null;
    }
}

const time = (value: unknown): number | null =>
    typeof value === "number" && Number.isFinite(value) && value >= 0 && value <= MAX_RUN_MS ? Math.round(value) : null;

/**
 * Read a trajectory from an untrusted value (a database column, a response body). Strict about substance: a wrong
 * shape anywhere reads as no trajectory, never as a partly valid one. Unknown fields are dropped, long text is
 * clipped again, and `open` is never carried over.
 */
export function parseTrajectory(raw: unknown): Trajectory | null {
    if (raw === null || typeof raw !== "object" || Array.isArray(raw)) return null;
    const o = raw as Record<string, unknown>;
    const total = time(o.ms);
    if (o.v !== 1 || typeof o.started !== "number" || !Number.isFinite(o.started) || o.started <= 0 || total === null) return null;
    if (!Array.isArray(o.steps) || o.steps.length === 0 || o.steps.length > MAX_STEPS) return null;
    const steps: TrajectoryStep[] = [];
    for (const item of o.steps) {
        if (item === null || typeof item !== "object" || Array.isArray(item)) return null;
        const r = item as Record<string, unknown>;
        const at = time(r.at);
        const ms = time(r.ms);
        if (typeof r.kind !== "string" || !KINDS.includes(r.kind as TrajectoryKind) || at === null || ms === null) return null;
        const step: TrajectoryStep = { kind: r.kind as TrajectoryKind, at, ms };
        const wait = Math.min(time(r.wait) ?? 0, ms);
        if (wait > 0) step.wait = wait;
        const label = clip(r.label, 80);
        if (label !== undefined) step.label = label;
        const text = clip(r.text, r.kind === "model" ? MAX_TEXT : MAX_NOTE);
        if (text !== undefined) step.text = text;
        for (const key of ["n", "thinking"] as const) {
            const count = r[key];
            if (typeof count === "number" && Number.isInteger(count) && count >= 0 && count <= 1e9) step[key] = count;
        }
        if (typeof r.ok === "boolean") step.ok = r.ok;
        steps.push(step);
    }
    const t: Trajectory = { v: 1, started: Math.round(o.started), ms: total, steps };
    if (o.clipped === true) t.clipped = true;
    if (o.done === true) t.done = true;
    return t;
}
