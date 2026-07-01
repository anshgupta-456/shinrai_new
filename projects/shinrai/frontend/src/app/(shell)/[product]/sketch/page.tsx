"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { PageHeader } from "@/components/ui/PageHeader";
import { useApp } from "@/lib/app-context";
import {
    agentApiBase,
    createFactoryJob,
    createFactoryJobFromIr,
    fetchFactoryScad,
    type FactoryJob,
} from "@/lib/coreClient";

const SAMPLE_IR = {
    units: "mm",
    view: "front",
    entities: [{ kind: "rect", id: "plate", corner: [0, 0], width: 100, height: 60 }],
    features: [{ kind: "hole", id: "h1", center: [50, 30], diameter: 8 }],
    ops: [{ kind: "extrude", profile: "plate", height: 12 }],
};

type OutputTab = "render" | "script";

function previewWarning(errors: string[] | undefined): string | null {
    const hit = errors?.find((e) => e.startsWith("preview_unavailable:"));
    if (!hit) return null;
    return hit.replace(/^preview_unavailable:\s*/, "").trim() || null;
}

function revokeIfBlob(url: string | null) {
    if (url?.startsWith("blob:")) URL.revokeObjectURL(url);
}

export default function FactorySketchPage() {
    const { session, messages, product } = useApp();
    const [job, setJob] = useState<FactoryJob | null>(null);
    const [scad, setScad] = useState("");
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [previewNote, setPreviewNote] = useState<string | null>(null);
    const [copied, setCopied] = useState(false);
    const [previewBlob, setPreviewBlob] = useState<string | null>(null);
    const [sourceBlob, setSourceBlob] = useState<string | null>(null);
    const [sourceName, setSourceName] = useState<string | null>(null);
    const [sourceSample, setSourceSample] = useState(false);
    const [outputTab, setOutputTab] = useState<OutputTab>("render");
    const previewRef = useRef<string | null>(null);
    const sourceRef = useRef<string | null>(null);

    const opts = useMemo(
        () => (session ? { token: session.token, product } : null),
        [session, product],
    );

    useEffect(() => {
        previewRef.current = previewBlob;
        sourceRef.current = sourceBlob;
        return () => {
            revokeIfBlob(previewRef.current);
            revokeIfBlob(sourceRef.current);
        };
    }, [previewBlob, sourceBlob]);

    const setPreviewUrl = useCallback((next: string | null) => {
        setPreviewBlob((prev) => {
            if (prev && prev !== next) revokeIfBlob(prev);
            return next;
        });
    }, []);

    const setSourceUrl = useCallback((next: string | null) => {
        setSourceBlob((prev) => {
            if (prev && prev !== next) revokeIfBlob(prev);
            return next;
        });
    }, []);

    const loadPreview = useCallback(
        async (jobId: string) => {
            if (!opts) return false;
            const res = await fetch(`${agentApiBase()}/agent/factory/jobs/${jobId}/preview`, {
                headers: {
                    Authorization: `Bearer ${opts.token}`,
                    "x-shinrai-product": opts.product,
                },
            });
            if (!res.ok) return false;
            const blob = await res.blob();
            setPreviewUrl(URL.createObjectURL(blob));
            return true;
        },
        [opts, setPreviewUrl],
    );

    const applyJobResult = useCallback(
        async (result: FactoryJob) => {
            setJob(result);
            setPreviewNote(previewWarning(result.errors));
            if (result.scad) setScad(result.scad);
            else if (result.id && opts) setScad(await fetchFactoryScad(opts, result.id));
            if (result.status === "ready" && result.id) {
                const ok = await loadPreview(result.id);
                if (!ok && !previewWarning(result.errors)) {
                    setPreviewNote(messages.factoryPreviewUnavailable);
                }
                setOutputTab("render");
            }
        },
        [loadPreview, messages.factoryPreviewUnavailable, opts],
    );

    const resetOutput = useCallback(() => {
        setError(null);
        setPreviewNote(null);
        setCopied(false);
        setPreviewUrl(null);
        setJob(null);
        setScad("");
        setOutputTab("render");
    }, [setPreviewUrl]);

    const handleFile = useCallback(
        async (file: File | null) => {
            if (!file || !opts) return;
            resetOutput();
            setSourceSample(false);
            setSourceName(file.name);
            setSourceUrl(URL.createObjectURL(file));
            setBusy(true);
            try {
                await applyJobResult(await createFactoryJob(opts, file));
            } catch (err) {
                const body = err as FactoryJob;
                setJob(body);
                setError(
                    body.errors?.join("; ") ||
                        body.clarify?.map((c) => c.message_en).join("; ") ||
                        messages.factoryUploadFailed,
                );
                if (body.scad) {
                    setScad(body.scad);
                    setOutputTab("script");
                }
            } finally {
                setBusy(false);
            }
        },
        [applyJobResult, messages.factoryUploadFailed, opts, resetOutput, setSourceUrl],
    );

    const runSample = useCallback(async () => {
        if (!opts) return;
        resetOutput();
        setSourceUrl(null);
        setSourceName(null);
        setSourceSample(true);
        setBusy(true);
        try {
            await applyJobResult(await createFactoryJobFromIr(opts, SAMPLE_IR));
        } catch (err) {
            const body = err as FactoryJob;
            setJob(body);
            setError(body.errors?.join("; ") || messages.factorySampleFailed);
            if (body.scad) {
                setScad(body.scad);
                setOutputTab("script");
            }
        } finally {
            setBusy(false);
        }
    }, [applyJobResult, messages.factorySampleFailed, opts, resetOutput, setSourceUrl]);

    const copyScad = useCallback(async () => {
        const text = scad || (job?.id && opts ? await fetchFactoryScad(opts, job.id) : "");
        if (!text) return;
        await navigator.clipboard.writeText(text);
        setCopied(true);
    }, [job, opts, scad]);

    const statusLabel = busy
        ? messages.factoryJobProcessing
        : error
          ? messages.factoryJobFailed
          : job?.status === "ready"
            ? messages.factoryJobReady
            : null;

    const statusClass = busy
        ? "factory-status-pill-busy"
        : error
          ? "factory-status-pill-failed"
          : job?.status === "ready"
            ? "factory-status-pill-ready"
            : "";

    if (product !== "factory") {
        return (
            <div className="p-6 text-[var(--fg)]">
                <p>{messages.featureUnavailableDesc}</p>
            </div>
        );
    }

    return (
        <div className="factory-cockpit flex h-full min-h-0 flex-col">
            <PageHeader title={messages.sketch} subtitle={messages.assistantFactorySubtitle} />

            <div className="factory-toolbar shrink-0">
                <label className="shinrai-btn shinrai-btn-primary cursor-pointer">
                    {messages.factoryUploadSketch}
                    <input
                        type="file"
                        accept="image/png,image/jpeg,image/webp"
                        hidden
                        disabled={busy || !opts}
                        onChange={(e) => void handleFile(e.target.files?.[0] ?? null)}
                    />
                </label>
                <button
                    type="button"
                    className="shinrai-btn shinrai-btn-ghost"
                    disabled={busy || !opts}
                    onClick={() => void runSample()}
                >
                    {messages.factorySampleIr}
                </button>
                {statusLabel && (
                    <span className={`factory-status-pill ${statusClass}`}>
                        <span className="factory-status-dot" aria-hidden />
                        {statusLabel}
                    </span>
                )}
                {busy && (
                    <span className="text-sm text-[var(--color-muted)]">{messages.factoryProcessing}</span>
                )}
                {error && (
                    <p className="w-full text-sm font-medium text-[var(--color-danger)]">{error}</p>
                )}
                {previewNote && !error && (
                    <p className="w-full text-sm text-[var(--color-gold)]">{previewNote}</p>
                )}
                {job?.clarify?.length ? (
                    <ul className="w-full list-disc pl-5 text-sm text-[var(--color-warning)]">
                        {job.clarify.map((c) => (
                            <li key={c.code}>{c.message_en}</li>
                        ))}
                    </ul>
                ) : null}
            </div>

            <div className="factory-split min-h-0 flex-1">
                <section className="factory-pane">
                    <header className="factory-pane-header">
                        <span className="factory-pane-title">{messages.factorySourceSketch}</span>
                        {sourceName && <span className="factory-pane-meta">{sourceName}</span>}
                    </header>
                    <div className="factory-source-body">
                        {sourceBlob ? (
                            <>
                                {/* eslint-disable-next-line @next/next/no-img-element */}
                                <img
                                    src={sourceBlob}
                                    alt={messages.factorySourceSketch}
                                    className="factory-source-image"
                                />
                                {busy && (
                                    <div className="factory-source-overlay">{messages.factoryProcessing}</div>
                                )}
                            </>
                        ) : sourceSample ? (
                            <div className="factory-source-empty">
                                <span className="factory-source-empty-icon" aria-hidden>
                                    ◫
                                </span>
                                <p className="text-sm">{messages.factorySampleNoSketch}</p>
                            </div>
                        ) : (
                            <div className="factory-source-empty">
                                <span className="factory-source-empty-icon" aria-hidden>
                                    ✎
                                </span>
                                <p className="text-sm">{messages.factoryDropHint}</p>
                            </div>
                        )}
                    </div>
                </section>

                <section className="factory-pane">
                    <header className="factory-viewport-header">
                        <div
                            role="tablist"
                            aria-label={messages.factoryDesignOutput}
                            className="factory-viewport-tabs"
                        >
                            <button
                                type="button"
                                role="tab"
                                aria-selected={outputTab === "render"}
                                className={`factory-viewport-tab ${outputTab === "render" ? "factory-viewport-tab-active" : ""}`}
                                onClick={() => setOutputTab("render")}
                            >
                                {messages.factoryTabRender}
                            </button>
                            <button
                                type="button"
                                role="tab"
                                aria-selected={outputTab === "script"}
                                className={`factory-viewport-tab ${outputTab === "script" ? "factory-viewport-tab-active" : ""}`}
                                onClick={() => setOutputTab("script")}
                            >
                                {messages.factoryTabScript}
                            </button>
                        </div>
                        {outputTab === "script" && (
                            <button
                                type="button"
                                className="shinrai-btn shinrai-btn-ghost text-xs"
                                disabled={!scad && !job?.id}
                                onClick={() => void copyScad()}
                            >
                                {copied ? messages.factoryCopied : messages.factoryCopyScad}
                            </button>
                        )}
                    </header>

                    <div className="factory-viewport-body">
                        {outputTab === "render" ? (
                            previewBlob && job?.status === "ready" ? (
                                <div className="factory-viewport-render">
                                    {/* eslint-disable-next-line @next/next/no-img-element */}
                                    <img src={previewBlob} alt={messages.factoryPreview} />
                                </div>
                            ) : (
                                <div className="factory-viewport-empty">
                                    {busy ? messages.factoryProcessing : messages.factoryEmptyViewport}
                                </div>
                            )
                        ) : (
                            <div className="factory-viewport-script">
                                <pre>{scad || messages.factoryScadPlaceholder}</pre>
                            </div>
                        )}
                    </div>
                </section>
            </div>
        </div>
    );
}
