"use client";

/**
 * SketchPipelineDock — live CAD pipeline progress (OCR → vision → SCAD → 3D).
 * Opens automatically on upload/sample; auto-closes when Ready.
 */
import type { Messages } from "@/lib/i18n";
import {
    formatPipelineElapsed,
    getSketchPipelineSnapshot,
    SKETCH_PIPELINE_END,
    SKETCH_PIPELINE_PROGRESS,
    SKETCH_PIPELINE_START,
    stageIndex,
    type SketchPipelineSnapshot,
    type SketchPipelineStage,
} from "@/lib/factoryPipeline";
import { useEffect, useMemo, useState } from "react";

const STEPS: SketchPipelineStage[] = ["accepted", "extracting", "emitting", "rendering", "ready"];

function stepLabel(stage: SketchPipelineStage, messages: Messages): string {
    switch (stage) {
        case "accepted":
            return messages.factoryPipelineAccepted;
        case "extracting":
            return messages.factoryPipelineExtracting;
        case "emitting":
            return messages.factoryPipelineEmitting;
        case "rendering":
            return messages.factoryPipelineRendering;
        case "ready":
            return messages.factoryPipelineReady;
        default:
            return stage;
    }
}

export function SketchPipelineDock({ messages, locale }: { messages: Messages; locale: string }) {
    const [open, setOpen] = useState(false);
    const [snap, setSnap] = useState<SketchPipelineSnapshot | null>(() => getSketchPipelineSnapshot());

    useEffect(() => {
        const onStart = (e: Event) => {
            setSnap((e as CustomEvent<SketchPipelineSnapshot>).detail);
            setOpen(true);
        };
        const onProgress = (e: Event) => {
            setSnap((e as CustomEvent<SketchPipelineSnapshot>).detail);
            setOpen(true);
        };
        const onEnd = (e: Event) => {
            const detail = (e as CustomEvent<SketchPipelineSnapshot>).detail;
            setSnap(detail);
            setOpen(true);
            if (detail.stage === "ready") {
                window.setTimeout(() => setOpen(false), 2800);
            }
        };
        window.addEventListener(SKETCH_PIPELINE_START, onStart);
        window.addEventListener(SKETCH_PIPELINE_PROGRESS, onProgress);
        window.addEventListener(SKETCH_PIPELINE_END, onEnd);
        return () => {
            window.removeEventListener(SKETCH_PIPELINE_START, onStart);
            window.removeEventListener(SKETCH_PIPELINE_PROGRESS, onProgress);
            window.removeEventListener(SKETCH_PIPELINE_END, onEnd);
        };
    }, []);

    const currentIdx = snap ? stageIndex(snap.stage) : -1;
    const title = messages.factoryPipelineTitle;
    const subtitle = useMemo(() => {
        if (!snap) return "";
        if (snap.stage === "failed") {
            return snap.errors?.join("; ") || messages.factoryJobFailed;
        }
        if (snap.stage === "clarify") {
            return messages.factoryPipelineClarify;
        }
        if (snap.stage === "ready") {
            return messages.factoryPipelineDone;
        }
        return messages.factoryPipelineWorking;
    }, [messages, snap]);

    if (!open || !snap) return null;

    return (
        <aside
            className="sketch-pipeline-dock shinrai-card"
            role="status"
            aria-live="polite"
            aria-label={title}
        >
            <header className="sketch-pipeline-dock-header">
                <div>
                    <h2 className="sketch-pipeline-dock-title">{title}</h2>
                    {snap.sourceName && (
                        <p className="sketch-pipeline-dock-source" title={snap.sourceName}>
                            {snap.sourceName}
                        </p>
                    )}
                </div>
                <div className="sketch-pipeline-dock-meta">
                    <span className="sketch-pipeline-dock-elapsed tabular">{formatPipelineElapsed(snap.elapsedMs)}</span>
                    {(snap.stage === "ready" || snap.stage === "failed" || snap.stage === "clarify") && (
                        <button
                            type="button"
                            className="shinrai-btn shinrai-btn-ghost px-2 py-1 text-xs"
                            aria-label={messages.close}
                            onClick={() => setOpen(false)}
                        >
                            ×
                        </button>
                    )}
                </div>
            </header>

            <p className="sketch-pipeline-dock-subtitle">{subtitle}</p>
            {snap.docLane && snap.stage === "extracting" && (
                <p className="sketch-pipeline-dock-doclane text-xs opacity-80">
                    {messages.factoryPipelineDocLane}: <span className="font-medium">{snap.docLane}</span>
                    {snap.docPages != null && snap.docPages > 0 ? ` · ${snap.docPages}p` : ""}
                </p>
            )}

            <ol className="sketch-pipeline-steps">
                {STEPS.map((step, i) => {
                    const done =
                        currentIdx > i ||
                        snap.stage === "ready" ||
                        (snap.stage === "clarify" && i <= currentIdx) ||
                        (snap.stage === "failed" && i <= currentIdx);
                    const active =
                        currentIdx === i &&
                        snap.active &&
                        snap.stage !== "ready" &&
                        snap.stage !== "failed" &&
                        snap.stage !== "clarify";
                    return (
                        <li
                            key={step}
                            className={`sketch-pipeline-step ${done ? "sketch-pipeline-step-done" : ""} ${active ? "sketch-pipeline-step-active" : ""}`}
                        >
                            <span className="sketch-pipeline-step-icon" aria-hidden>
                                {done ? "✓" : active ? "◉" : "○"}
                            </span>
                            <span className="sketch-pipeline-step-label">{stepLabel(step, messages)}</span>
                            {active && step === "extracting" && (
                                <span className="sketch-pipeline-step-note">{messages.factoryPipelineExtractNote}</span>
                            )}
                        </li>
                    );
                })}
            </ol>

            {snap.stage === "failed" && snap.errors && snap.errors.length > 0 && (
                <p className="sketch-pipeline-error">{snap.errors.join("; ")}</p>
            )}
        </aside>
    );
}
