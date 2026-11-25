"use client";

/**
 * ContextMeter — how full the model's context window is, as a ring beside the send button with a click-open panel.
 *
 * The design is the Shinrai Harness composer meter (ring + breakdown panel) in SHINRAI's own colours. The numbers
 * are what the agent runtime reported on the last finished run (`run_finished.context`); until a runtime reports
 * them, nothing is rendered. The ring turns amber from 70 % and red from 90 %, so a filling window is seen coming
 * before answers start losing the early conversation.
 */
import { useApp } from "@/lib/app-context";
import {
    contextLevel,
    contextOccupancy,
    formatTokens,
    type RunContextView,
    type RunUsageView,
} from "@/lib/runStats";
import { useEffect, useRef, useState } from "react";

/** Ring geometry: 16 px viewBox, 2 px stroke. */
const RADIUS = 6;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;

function fill(template: string, values: Record<string, string>): string {
    return template.replace(/\{(\w+)\}/g, (whole, key: string) => values[key] ?? whole);
}

export interface ContextMeterProps {
    context: RunContextView | null | undefined;
    /** Tokens of the newest answer, shown in the panel when known. */
    usage?: RunUsageView | null;
}

export function ContextMeter({ context, usage }: ContextMeterProps) {
    const { messages } = useApp();
    const [open, setOpen] = useState(false);
    const rootRef = useRef<HTMLSpanElement | null>(null);
    const occupancy = contextOccupancy(context);
    const available = occupancy !== null;

    // Outside click / Escape close, one document listener while open.
    useEffect(() => {
        if (!open || !available) return;
        const onPointerDown = (e: PointerEvent): void => {
            if (e.target instanceof Node && rootRef.current?.contains(e.target) === true) return;
            setOpen(false);
        };
        const onKeyDown = (e: KeyboardEvent): void => {
            if (e.key === "Escape") setOpen(false);
        };
        document.addEventListener("pointerdown", onPointerDown);
        document.addEventListener("keydown", onKeyDown);
        return () => {
            document.removeEventListener("pointerdown", onPointerDown);
            document.removeEventListener("keydown", onKeyDown);
        };
    }, [available, open]);

    if (occupancy === null || !context) return null;
    const level = contextLevel(occupancy.percent);
    const label = fill(messages.contextMeterLabel, { p: String(occupancy.percent) });
    const rows: Array<[string, string]> = [];
    if (usage) {
        rows.push([
            messages.contextMeterAnswer,
            fill(messages.runTokens, { in: formatTokens(usage.inputTokens), out: formatTokens(usage.outputTokens) }),
        ]);
    }
    if (typeof context.steps === "number" && context.steps > 0) rows.push([messages.contextMeterSteps, String(context.steps)]);
    if (typeof context.historyDropped === "number" && context.historyDropped > 0) {
        rows.push([messages.contextMeterDropped, String(context.historyDropped)]);
    }
    if (typeof context.resultsPruned === "number" && context.resultsPruned > 0) {
        rows.push([messages.contextMeterPruned, String(context.resultsPruned)]);
    }

    return (
        <span ref={rootRef} className="shinrai-context-meter" data-level={level}>
            <button
                type="button"
                className="shinrai-composer-icon-btn"
                aria-label={label}
                aria-haspopup="dialog"
                aria-expanded={open}
                title={open ? undefined : label}
                onClick={() => setOpen((v) => !v)}
            >
                <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden>
                    <circle className="shinrai-context-meter__track" cx="8" cy="8" r={RADIUS} />
                    <circle
                        className="shinrai-context-meter__fill"
                        cx="8"
                        cy="8"
                        r={RADIUS}
                        strokeDasharray={`${(CIRCUMFERENCE * occupancy.percent) / 100} ${CIRCUMFERENCE}`}
                        transform="rotate(-90 8 8)"
                    />
                </svg>
            </button>
            {open && (
                <div className="shinrai-context-meter__panel" role="dialog" aria-label={label}>
                    <div className="shinrai-context-meter__header">
                        <span className="shinrai-context-meter__percent tabular">{occupancy.percent}%</span>
                        <span className="shinrai-context-meter__figures tabular">
                            {fill(messages.contextMeterFigures, {
                                used: formatTokens(occupancy.usedTokens),
                                window: formatTokens(occupancy.windowTokens),
                            })}
                        </span>
                    </div>
                    <div className="shinrai-context-meter__bar" aria-hidden>
                        <div className="shinrai-context-meter__bar-fill" style={{ width: `${occupancy.percent}%` }} />
                    </div>
                    {rows.length > 0 && (
                        <dl className="shinrai-context-meter__rows">
                            {rows.map(([name, value]) => (
                                <div key={name} className="shinrai-context-meter__row">
                                    <dt>{name}</dt>
                                    <dd className="tabular">{value}</dd>
                                </div>
                            ))}
                        </dl>
                    )}
                    <p className="shinrai-context-meter__hint">{messages.contextMeterHint}</p>
                </div>
            )}
        </span>
    );
}
