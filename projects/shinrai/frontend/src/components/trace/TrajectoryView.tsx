"use client";

/**
 * TrajectoryView — what each answer's run did, step by step, on a timeline.
 *
 * The harness's Trajectory view, on SHINRAI's own runs: three lanes on top (the model reading its prompt, the model
 * writing, tools running) and one row per step underneath, grouped by turn. The rows are built by
 * `@core-trajectory` from the frames every run already emits, live here and again in Core, which stores them with
 * the answer — so a reloaded conversation shows the same rows.
 *
 * It only reads. Approval and question cards stay in the Chat tab; their rows here link back to it.
 */
import type { TraceTurn } from "@/components/trace/AgentThread";
import { useApp } from "@/lib/app-context";
import { personaLabel } from "@/lib/i18n";
import { formatDuration, laneSegments, runTotals, stepMatches, type Lane } from "@/lib/trajectoryView";
import type { Trajectory, TrajectoryStep } from "@core-trajectory";
import { useMemo, useState } from "react";

interface Run {
    /** 1-based, in conversation order. */
    n: number;
    turn: TraceTurn;
    /** The message this run answered. */
    asked?: string;
    t?: Trajectory;
}

const LANES: readonly Lane[] = ["input", "model", "tools"];

/** Pair every answer with the message it answered. */
function runsOf(turns: readonly TraceTurn[]): Run[] {
    const runs: Run[] = [];
    let asked: string | undefined;
    for (const turn of turns) {
        if (turn.role === "user") {
            asked = turn.content;
            continue;
        }
        runs.push({ n: runs.length + 1, turn, asked, t: turn.trajectory?.t });
        asked = undefined;
    }
    return runs;
}

/** A preview on one line: whitespace collapsed, and the two Markdown marks that only add noise here removed. */
const oneLine = (text: string): string => text.replace(/\*\*|`/g, "").replace(/\s+/g, " ").trim();

export function TrajectoryView({ turns, onShowChat }: { turns: readonly TraceTurn[]; onShowChat: () => void }) {
    const { messages, locale } = useApp();
    const [byDuration, setByDuration] = useState(true);
    const [query, setQuery] = useState("");
    const [flash, setFlash] = useState<string | null>(null);

    const runs = useMemo(() => runsOf(turns), [turns]);
    const timed = useMemo(() => runs.filter((run): run is Run & { t: Trajectory } => run.t !== undefined), [runs]);
    const totals = useMemo(() => runTotals(timed.map((run) => run.t)), [timed]);

    const rowId = (run: Run, index: number): string => `trajectory-${run.turn.id}-${index}`;
    const reveal = (id: string) => {
        setQuery("");
        setFlash(id);
        // After the search filter is cleared the row exists again; scroll once the list has been redrawn.
        requestAnimationFrame(() => document.getElementById(id)?.scrollIntoView({ block: "center", behavior: "smooth" }));
    };

    /** What a row says, apart from its chip. */
    const describe = (step: TrajectoryStep): { main: string; detail?: string; mono?: boolean; quiet?: boolean } => {
        const count = (template: string) => template.replace("{n}", String(step.n ?? 0));
        switch (step.kind) {
            case "context":
                if (step.label === "memory") return { main: count(messages.trajMemory) };
                if (step.label === "sources") return { main: count(messages.trajSources), detail: step.text };
                if (step.label === "plan") return { main: count(messages.trajPlan) };
                if (step.label === "citations") return { main: count(messages.trajCitations), detail: step.text };
                return { main: step.label ?? "", detail: step.text };
            case "model":
                return step.text ? { main: step.text } : { main: step.open ? messages.trajWriting : messages.trajToolOnly, quiet: true };
            case "tool":
                return { main: step.label ?? "tool", detail: step.text, mono: true };
            case "notice":
                if (step.label === "model_fallback") return { main: messages.answeredWithFallback };
                if (step.label === "compacted") return { main: messages.contextCompacted };
                if (step.label === "budget_exceeded") return { main: messages.budgetExceeded };
                return { main: step.label ?? "" };
            default:
                return { main: step.label ?? step.text ?? "", detail: step.label ? step.text : undefined };
        }
    };

    const chip: Record<TrajectoryStep["kind"], string> = {
        context: messages.trajContext,
        model: messages.trajAssistant,
        tool: messages.trajTool,
        approval: messages.trajApproval,
        question: messages.trajQuestion,
        handover: messages.trajHandover,
        notice: messages.trajNotice,
        error: messages.trajError,
    };
    const laneName: Record<Lane, string> = { input: messages.trajLaneInput, model: messages.trajLaneModel, tools: messages.trajLaneTools };

    return (
        <div className="trajectory">
            <div className="trajectory__bar">
                <button
                    type="button"
                    className="trajectory__toggle"
                    aria-pressed={byDuration}
                    title={messages.trajDurationHint}
                    onClick={() => setByDuration((on) => !on)}
                >
                    <ClockGlyph />
                    {messages.trajDuration}
                </button>
                <p className="trajectory__totals">
                    {messages.trajTotals
                        .replace("{turns}", String(runs.length))
                        .replace("{steps}", String(totals.modelSteps))
                        .replace("{calls}", String(totals.toolCalls))}
                    {timed.length > 0 && (
                        <>
                            <span aria-hidden> · </span>
                            {messages.trajLaneInput} {formatDuration(totals.waitMs)}
                            <span aria-hidden> · </span>
                            {messages.trajLaneModel} {formatDuration(totals.modelMs)}
                            <span aria-hidden> · </span>
                            {messages.trajLaneTools} {formatDuration(totals.toolMs)}
                        </>
                    )}
                </p>
                <input
                    type="search"
                    className="trajectory__search"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    placeholder={messages.trajSearch}
                    aria-label={messages.trajSearch}
                />
            </div>

            {timed.length > 0 && (
                <div className="trajectory__lanes" role="group" aria-label={messages.trajLanesLabel}>
                    <div className="trajectory__lane-names" aria-hidden>
                        {LANES.map((lane) => (
                            <span key={lane}>{laneName[lane]}</span>
                        ))}
                    </div>
                    <div className="trajectory__blocks">
                        {timed.map((run) => {
                            const total = Math.max(1, run.t.ms);
                            const segments = laneSegments(run.t);
                            return (
                                <div
                                    key={run.turn.id}
                                    className="trajectory__block"
                                    style={{ flexGrow: byDuration ? total : 1 }}
                                    title={`${messages.trajTurn.replace("{n}", String(run.n))} · ${formatDuration(run.t.ms)}`}
                                >
                                    {LANES.map((lane) => (
                                        <div key={lane} className="trajectory__lane">
                                            {segments
                                                .filter((segment) => segment.lane === lane)
                                                .map((segment) => (
                                                    <button
                                                        key={`${segment.step}-${segment.from}`}
                                                        type="button"
                                                        className={`trajectory__segment trajectory__segment--${lane}${segment.failed ? " trajectory__segment--failed" : ""}${segment.open ? " trajectory__segment--open" : ""}`}
                                                        style={{
                                                            left: `${(segment.from / total) * 100}%`,
                                                            width: `${Math.max(0.6, ((segment.to - segment.from) / total) * 100)}%`,
                                                        }}
                                                        title={`${laneName[lane]} · ${formatDuration(segment.to - segment.from)}`}
                                                        aria-label={`${laneName[lane]}, ${formatDuration(segment.to - segment.from)}`}
                                                        onClick={() => reveal(rowId(run, segment.step))}
                                                    />
                                                ))}
                                        </div>
                                    ))}
                                </div>
                            );
                        })}
                    </div>
                </div>
            )}

            <ol className="trajectory__turns">
                {runs.map((run) => {
                    const steps = (run.t?.steps ?? []).map((step, index) => ({ step, index })).filter(({ step }) => stepMatches(step, query));
                    const askedShown = run.asked !== undefined && stepMatches({ kind: "context", label: "user", text: run.asked }, query);
                    // An answer from before trajectories were stored: its text is all there is to show.
                    const bare = run.t === undefined && run.turn.content.trim() !== "" && stepMatches({ kind: "model", text: run.turn.content }, query);
                    if (query.trim() !== "" && steps.length === 0 && !askedShown && !bare) return null;
                    return (
                        <li key={run.turn.id} className="trajectory__turn">
                            <details open>
                                <summary className="trajectory__turn-head">
                                    <span className="trajectory__turn-name">{messages.trajTurn.replace("{n}", String(run.n))}</span>
                                    {run.turn.persona && <span className="trajectory__turn-meta">{personaLabel(locale, run.turn.persona)}</span>}
                                    {run.t && <span className="trajectory__turn-meta">{formatDuration(run.t.ms)}</span>}
                                    {run.turn.streaming && <span className="trajectory__live">{messages.toolRunning}</span>}
                                </summary>
                                <ol className="trajectory__rows">
                                    {askedShown && (
                                        <li className="trajectory__row">
                                            <span className="trajectory__chip trajectory__chip--user">{messages.trajUser}</span>
                                            <span className="trajectory__main">{oneLine(run.asked ?? "")}</span>
                                        </li>
                                    )}
                                    {steps.map(({ step, index }) => {
                                        const id = rowId(run, index);
                                        const said = describe(step);
                                        const facts: string[] = [];
                                        // A step that wrote nothing has no first word to have waited for; its time is the row's own.
                                        if (step.kind === "model" && step.text && (step.wait ?? 0) > 0) facts.push(messages.trajWaited.replace("{t}", formatDuration(step.wait ?? 0)));
                                        if (step.kind === "model" && (step.thinking ?? 0) > 0) facts.push(messages.trajThinking.replace("{n}", String(step.thinking)));
                                        return (
                                            <li
                                                key={id}
                                                id={id}
                                                className={`trajectory__row trajectory__row--${step.kind}${flash === id ? " trajectory__row--flash" : ""}`}
                                                onAnimationEnd={() => setFlash((current) => (current === id ? null : current))}
                                            >
                                                <span className={`trajectory__chip trajectory__chip--${step.kind}`}>{chip[step.kind]}</span>
                                                <span className={`trajectory__main${said.mono ? " trajectory__main--mono" : ""}${said.quiet ? " trajectory__main--quiet" : ""}`}>
                                                    {oneLine(said.main)}
                                                    {said.detail && <span className="trajectory__detail"> {oneLine(said.detail)}</span>}
                                                </span>
                                                {facts.length > 0 && <span className="trajectory__facts">{facts.join(" · ")}</span>}
                                                {(step.kind === "approval" || step.kind === "question") && (
                                                    <button type="button" className="trajectory__link" onClick={onShowChat}>
                                                        {messages.trajOpenInChat}
                                                    </button>
                                                )}
                                                {step.kind === "tool" && !step.open && (
                                                    <span
                                                        className={step.ok === false ? "trajectory__mark trajectory__mark--failed" : "trajectory__mark"}
                                                        aria-label={step.ok === false ? messages.trajFailed : messages.toolDone}
                                                    >
                                                        {step.ok === false ? "✕" : "✓"}
                                                    </span>
                                                )}
                                                {step.kind === "context" && step.label === "citations" && step.ok === false && (
                                                    <span className="trajectory__mark trajectory__mark--failed" aria-hidden>
                                                        !
                                                    </span>
                                                )}
                                                <span className="trajectory__time">
                                                    {step.open ? messages.toolRunning : step.ms > 0 ? formatDuration(step.ms) : ""}
                                                </span>
                                            </li>
                                        );
                                    })}
                                    {/* A run that is going with no row open: Core is preparing it, or the model is reading. */}
                                    {run.turn.streaming && query.trim() === "" && !(run.t?.steps ?? []).some((step) => step.open) && (
                                        <li className="trajectory__row">
                                            <span className="trajectory__chip trajectory__chip--model">{messages.trajAssistant}</span>
                                            <span className="trajectory__main trajectory__main--quiet">{messages.trajWorking}</span>
                                            <span className="trajectory__time">{messages.toolRunning}</span>
                                        </li>
                                    )}
                                    {bare && (
                                        <li className="trajectory__row">
                                            <span className="trajectory__chip trajectory__chip--model">{messages.trajAssistant}</span>
                                            <span className="trajectory__main">{oneLine(run.turn.content).slice(0, 360)}</span>
                                            <span className="trajectory__facts">{messages.trajNotRecorded}</span>
                                        </li>
                                    )}
                                    {run.t?.clipped && <li className="trajectory__note">{messages.trajClipped}</li>}
                                </ol>
                            </details>
                        </li>
                    );
                })}
            </ol>
            {runs.length === 0 && <p className="trajectory__note">{messages.trajEmpty}</p>}
        </div>
    );
}

function ClockGlyph() {
    return (
        <svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="1.4" aria-hidden>
            <circle cx="8" cy="8" r="6" />
            <path d="M8 4.6V8l2.2 1.5" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
    );
}
