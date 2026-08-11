"use client";

/**
 * SketchPipelineDock — live CAD pipeline progress (OCR → vision → SCAD → 3D).
 * Opens automatically on upload/sample; auto-closes when Ready.
 * Portaled to document.body so scroll containers cannot jitter fixed positioning.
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
import { createPortal } from "react-dom";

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

/** Keep the dock above the fixed PageAgentBar as that panel grows/shrinks. */
function usePageAgentStackOffset(): void {
    useEffect(() => {
        const bar = document.querySelector<HTMLElement>(".page-agent-bar");
        if (!bar) return;

        const sync = () => {
            const h = bar.getBoundingClientRect().height;
            document.documentElement.style.setProperty("--sketch-page-agent-stack-h", `${Math.ceil(h + 16)}px`);
        };

        sync();
        const ro = new ResizeObserver(sync);
        ro.observe(bar);
        window.addEventListener("resize", sync);
        return () => {
            ro.disconnect();
            window.removeEventListener("resize", sync);
            document.documentElement.style.removeProperty("--sketch-page-agent-stack-h");
        };
    }, []);
}

export function SketchPipelineDock({ messages }: { messages: Messages; locale?: string }) {
    const [mounted, setMounted] = useState(false);
    const [open, setOpen] = useState(false);
    const [snap, setSnap] = useState<SketchPipelineSnapshot | null>(() => getSketchPipelineSnapshot());

    usePageAgentStackOffset();

    useEffect(() => {
        setMounted(true);
    }, []);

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

    const showDocLane = Boolean(snap?.docLane && snap.stage === "extracting");
    const showExtractNote =
        snap?.active &&
        snap.stage === "extracting" &&
        currentIdx === STEPS.indexOf("extracting");
    const showError = snap?.stage === "failed" && Boolean(snap.errors?.length);
    const canDismiss = snap?.stage === "ready" || snap?.stage === "failed" || snap?.stage === "clarify";

    if (!mounted || !open || !snap) return null;

    const dock = (
        <aside
            className="sketch-pipeline-dock shinrai-card"
            data-theme="dark"
            role="status"
            aria-live="polite"
            aria-label={title}
        >
            <header className="sketch-pipeline-dock-header">
                <div className="sketch-pipeline-dock-heading">
                    <h2 className="sketch-pipeline-dock-title">{title}</h2>
                    <p
                        className="sketch-pipeline-dock-source"
                        title={snap.sourceName ?? undefined}
                        aria-hidden={!snap.sourceName}
                    >
                        {snap.sourceName || "\u00a0"}
                    </p>
                </div>
                <div className="sketch-pipeline-dock-meta">
                    <span className="sketch-pipeline-dock-elapsed tabular">{formatPipelineElapsed(snap.elapsedMs)}</span>
                    <button
                        type="button"
                        className={`sketch-pipeline-dock-close shinrai-btn shinrai-btn-ghost px-2 py-1 text-xs ${canDismiss ? "" : "sketch-pipeline-dock-close-hidden"}`}
                        aria-label={messages.close}
                        aria-hidden={!canDismiss}
                        tabIndex={canDismiss ? 0 : -1}
                        onClick={() => setOpen(false)}
                    >
                        ×
                    </button>
                </div>
            </header>

            <p className="sketch-pipeline-dock-subtitle">{subtitle}</p>

            <p
                className={`sketch-pipeline-dock-doclane text-xs ${showDocLane ? "" : "sketch-pipeline-dock-slot-hidden"}`}
                aria-hidden={!showDocLane}
            >
                {showDocLane ? (
                    <>
                        {messages.factoryPipelineDocLane}: <span className="font-medium">{snap.docLane}</span>
                        {snap.docPages != null && snap.docPages > 0 ? ` · ${snap.docPages}p` : ""}
                    </>
                ) : (
                    "\u00a0"
                )}
            </p>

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
                        </li>
                    );
                })}
            </ol>

            <p
                className={`sketch-pipeline-extract-note ${showExtractNote ? "" : "sketch-pipeline-dock-slot-hidden"}`}
                aria-hidden={!showExtractNote}
            >
                {showExtractNote ? messages.factoryPipelineExtractNote : "\u00a0"}
            </p>

            <p
                className={`sketch-pipeline-error ${showError ? "" : "sketch-pipeline-dock-slot-hidden"}`}
                aria-hidden={!showError}
            >
                {showError ? snap.errors!.join("; ") : "\u00a0"}
            </p>
        </aside>
    );

    return createPortal(dock, document.body);
}
