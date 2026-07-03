"use client";

import { FactoryClarifyPanel } from "@/components/factory/FactoryClarifyPanel";
import { FactoryEvalPanel } from "@/components/factory/FactoryEvalPanel";
import { FactoryMeshViewer } from "@/components/factory/FactoryMeshViewer";
import { FactorySpecPanel } from "@/components/factory/FactorySpecPanel";
import { FactoryToleranceTable } from "@/components/factory/FactoryToleranceTable";
import { FactoryWorkflowBanner } from "@/components/factory/FactoryWorkflow";
import { factoryPageText } from "@/lib/factoryWorkflow";
import { PageHeader } from "@/components/ui/PageHeader";
import { useApp } from "@/lib/app-context";
import {
    agentApiBase,
    createFactoryJob,
    createFactoryJobFromIr,
    fetchFactoryScad,
    getFileContent,
    patchFactoryCase,
    renderFactorySourcePages,
    updateFactoryJobIr,
    type FactoryJob,
    type FactorySourcePage,
} from "@/lib/coreClient";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";

const SAMPLE_IR = {
    units: "mm",
    view: "front",
    entities: [{ kind: "rect", id: "plate", corner: [0, 0], width: 100, height: 60 }],
    features: [{ kind: "hole", id: "h1", center: [50, 30], diameter: 8 }],
    ops: [{ kind: "extrude", profile: "plate", height: 12 }],
};

type OutputTab = "render" | "mesh" | "script";

function previewWarning(errors: string[] | undefined): string | null {
    const hit = errors?.find((e) => e.startsWith("preview_unavailable:"));
    if (!hit) return null;
    return hit.replace(/^preview_unavailable:\s*/, "").trim() || null;
}

function isClarifyJob(job: FactoryJob | null): boolean {
    return job?.status === "needs_clarify" && Boolean(job.ir);
}

function revokeIfBlob(url: string | null) {
    if (url?.startsWith("blob:")) URL.revokeObjectURL(url);
}

export default function FactorySketchPage() {
    const { session, messages, product, locale } = useApp();
    const searchParams = useSearchParams();
    const linkedCaseId = searchParams.get("case");
    const [job, setJob] = useState<FactoryJob | null>(null);
    const [scad, setScad] = useState("");
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [previewNote, setPreviewNote] = useState<string | null>(null);
    const [copied, setCopied] = useState(false);
    const [previewBlob, setPreviewBlob] = useState<string | null>(null);
    const [meshBlob, setMeshBlob] = useState<string | null>(null);
    const [sourceBlob, setSourceBlob] = useState<string | null>(null);
    const [sourcePages, setSourcePages] = useState<FactorySourcePage[]>([]);
    const [sourcePageCount, setSourcePageCount] = useState(0);
    const [sourcePagesTruncated, setSourcePagesTruncated] = useState(false);
    const [sourceName, setSourceName] = useState<string | null>(null);
    const [sourceKind, setSourceKind] = useState<"image" | "pdf" | null>(null);
    const [sourceSample, setSourceSample] = useState(false);
    const [outputTab, setOutputTab] = useState<OutputTab>("render");
    const [showClarify, setShowClarify] = useState(false);
    const previewRef = useRef<string | null>(null);
    const meshRef = useRef<string | null>(null);
    const sourceRef = useRef<string | null>(null);

    const opts = useMemo(
        () => (session ? { token: session.token, product } : null),
        [session, product],
    );

    useEffect(() => {
        previewRef.current = previewBlob;
        meshRef.current = meshBlob;
        sourceRef.current = sourceBlob;
        return () => {
            revokeIfBlob(previewRef.current);
            revokeIfBlob(meshRef.current);
            revokeIfBlob(sourceRef.current);
        };
    }, [previewBlob, meshBlob, sourceBlob]);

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

    const setMeshUrl = useCallback((next: string | null) => {
        setMeshBlob((prev) => {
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

    const loadMesh = useCallback(
        async (jobId: string) => {
            if (!opts) return false;
            const res = await fetch(`${agentApiBase()}/agent/factory/jobs/${jobId}/mesh`, {
                headers: {
                    Authorization: `Bearer ${opts.token}`,
                    "x-shinrai-product": opts.product,
                },
            });
            if (!res.ok) return false;
            const blob = await res.blob();
            setMeshUrl(URL.createObjectURL(blob));
            return true;
        },
        [opts, setMeshUrl],
    );

    const applyJobResult = useCallback(
        async (result: FactoryJob) => {
            setJob(result);
            setPreviewNote(previewWarning(result.errors));

            if (isClarifyJob(result)) {
                setError(null);
                setShowClarify(true);
                setScad(result.scad ?? "");
                setOutputTab("render");
                if (result.id) {
                    await loadPreview(result.id);
                    if (result.mesh_available) await loadMesh(result.id);
                } else {
                    setPreviewUrl(null);
                    setMeshUrl(null);
                }
                return;
            }

            setShowClarify(false);
            if (result.scad) setScad(result.scad);
            else if (result.id && opts && result.status === "ready") {
                setScad(await fetchFactoryScad(opts, result.id));
            }

            if (result.status === "ready" && result.id) {
                const ok = await loadPreview(result.id);
                if (result.mesh_available) await loadMesh(result.id);
                if (!ok && !previewWarning(result.errors)) {
                    setPreviewNote(messages.factoryPreviewUnavailable);
                }
                setOutputTab("render");
            }

            if (linkedCaseId && result.id && opts?.product === "factory") {
                void patchFactoryCase(opts, linkedCaseId, {
                    job_id: result.id,
                    stage: "sketch",
                    progress_en:
                        result.status === "ready"
                            ? "CAD review complete — confirm before mitsumori."
                            : "CAD review in progress.",
                    progress_ja:
                        result.status === "ready"
                            ? "CAD確認完了 — 見積前に確認してください。"
                            : "CAD確認中。",
                });
            }
        },
        [linkedCaseId, loadMesh, loadPreview, messages.factoryPreviewUnavailable, opts, setMeshUrl, setPreviewUrl],
    );

    const handleJobError = useCallback(
        async (body: FactoryJob) => {
            setJob(body);
            if (isClarifyJob(body)) {
                setError(null);
                setShowClarify(true);
                setScad(body.scad ?? "");
                setOutputTab("render");
                if (body.id) {
                    await loadPreview(body.id);
                }
                return;
            }
            setShowClarify(false);
            setError(
                body.errors?.join("; ") ||
                    body.clarify?.map((c) => (locale === "ja" && c.message_ja ? c.message_ja : c.message_en)).join("; ") ||
                    messages.factoryUploadFailed,
            );
            if (body.scad) {
                setScad(body.scad);
                setOutputTab("script");
            }
        },
        [loadPreview, locale, messages.factoryUploadFailed, setPreviewUrl],
    );

    const resetOutput = useCallback(() => {
        setError(null);
        setPreviewNote(null);
        setCopied(false);
        setPreviewUrl(null);
        setMeshUrl(null);
        setJob(null);
        setScad("");
        setOutputTab("render");
        setShowClarify(false);
    }, [setMeshUrl, setPreviewUrl]);

    const handleFile = useCallback(
        async (file: File | null) => {
            if (!file || !opts) return;
            resetOutput();
            setSourceSample(false);
            setSourceName(file.name);
            const isPdf = file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf");
            setSourceKind(isPdf ? "pdf" : "image");
            setSourcePages([]);
            setSourcePageCount(0);
            setSourcePagesTruncated(false);
            setBusy(true);
            try {
                if (isPdf) {
                    try {
                        const rendered = await renderFactorySourcePages(opts, file);
                        setSourcePages(rendered.pages);
                        setSourcePageCount(rendered.pageCount);
                        setSourcePagesTruncated(rendered.truncated);
                        setSourceUrl(null);
                    } catch {
                        setSourceUrl(URL.createObjectURL(file));
                    }
                } else {
                    setSourceUrl(URL.createObjectURL(file));
                }
                await applyJobResult(await createFactoryJob(opts, file));
            } catch (err) {
                if (err && typeof err === "object" && "status" in err) {
                    await handleJobError(err as FactoryJob);
                } else {
                    setError(err instanceof Error ? err.message : messages.factoryUploadFailed);
                }
            } finally {
                setBusy(false);
            }
        },
        [applyJobResult, handleJobError, opts, resetOutput, setSourceUrl],
    );

    const runSample = useCallback(async () => {
        if (!opts) return;
        resetOutput();
        setSourceUrl(null);
        setSourcePages([]);
        setSourcePageCount(0);
        setSourcePagesTruncated(false);
        setSourceName(null);
        setSourceKind(null);
        setSourceSample(true);
        setBusy(true);
        try {
            await applyJobResult(await createFactoryJobFromIr(opts, SAMPLE_IR));
        } catch (err) {
            const body = err as FactoryJob;
            if (isClarifyJob(body)) {
                await handleJobError(body);
            } else {
                setJob(body);
                setError(body.errors?.join("; ") || messages.factorySampleFailed);
                if (body.scad) {
                    setScad(body.scad);
                    setOutputTab("script");
                }
            }
        } finally {
            setBusy(false);
        }
    }, [applyJobResult, handleJobError, messages.factorySampleFailed, opts, resetOutput, setSourceUrl]);

    const submitClarify = useCallback(
        async (ir: Record<string, unknown>) => {
            if (!opts || !job?.id) return;
            setBusy(true);
            setError(null);
            try {
                await applyJobResult(await updateFactoryJobIr(opts, job.id, ir));
            } catch (err) {
                await handleJobError(err as FactoryJob);
            } finally {
                setBusy(false);
            }
        },
        [applyJobResult, handleJobError, job?.id, opts],
    );

    const onEvalJobComplete = useCallback(
        async (result: FactoryJob, meta: { filename: string; fileId: string }) => {
            try {
                if (isClarifyJob(result)) {
                    await handleJobError(result);
                } else {
                    await applyJobResult(result);
                }
            } catch {
                await handleJobError(result);
            }
            setSourceSample(false);
            setSourceName(meta.filename);
            const isPdf = meta.filename.toLowerCase().endsWith(".pdf");
            setSourceKind(isPdf ? "pdf" : "image");
            if (!opts) return;
            const blob = await getFileContent(opts, meta.fileId);
            if (!blob) return;
            if (isPdf) {
                try {
                    const file = new File([blob], meta.filename, { type: "application/pdf" });
                    const rendered = await renderFactorySourcePages(opts, file);
                    setSourcePages(rendered.pages);
                    setSourcePageCount(rendered.pageCount);
                    setSourcePagesTruncated(rendered.truncated);
                    setSourceUrl(null);
                } catch {
                    setSourcePages([]);
                    setSourceUrl(URL.createObjectURL(blob));
                }
            } else {
                setSourcePages([]);
                setSourceUrl(URL.createObjectURL(blob));
            }
        },
        [applyJobResult, handleJobError, opts, setSourceUrl],
    );

    const evalLabels = useMemo(
        () => ({
            title: messages.factoryEvalTitle,
            hint: messages.factoryEvalHint,
            emptyFiles: messages.factoryEvalEmptyFiles,
            openFiles: messages.factoryEvalOpenFiles,
            tier: messages.factoryEvalTier,
            name: messages.factoryEvalName,
            status: messages.factoryEvalStatus,
            run: messages.factoryEvalRun,
            runNext: messages.factoryEvalRunNext,
            runAll: messages.factoryEvalRunAll,
            running: messages.factoryEvalRunning,
            summary: messages.factoryEvalSummary,
            openSketch: messages.factoryEvalOpenSketch,
            pending: messages.factoryEvalPending,
            ready: messages.factoryEvalReady,
            clarify: messages.factoryEvalClarify,
            failed: messages.factoryEvalFailed,
        }),
        [messages],
    );

    const copyScad = useCallback(async () => {
        const text = scad || (job?.id && opts ? await fetchFactoryScad(opts, job.id) : "");
        if (!text) return;
        await navigator.clipboard.writeText(text);
        setCopied(true);
    }, [job, opts, scad]);

    const clarifyLabels = useMemo(
        () => ({
            title: messages.factoryClarifyTitle,
            submit: messages.factoryClarifySubmit,
            confirmExtracted: messages.factoryClarifyConfirmExtracted,
            units: messages.factoryClarifyUnits,
            width: messages.factoryClarifyWidth,
            height: messages.factoryClarifyHeight,
            extrude: messages.factoryClarifyExtrude,
            hole: messages.factoryClarifyHole,
            holeDiameter: messages.factoryClarifyHoleDiameter,
            holeCenter: messages.factoryClarifyHoleCenter,
            modePlate: messages.factoryClarifyModePlate,
            modeRevolve: messages.factoryClarifyModeRevolve,
            modeExtrude: messages.factoryClarifyModeExtrude,
            profileId: messages.factoryClarifyProfileId,
            revolveAngle: messages.factoryClarifyRevolveAngle,
            polygonPoints: messages.factoryClarifyPolygonPoints,
            pointIndex: messages.factoryClarifyPointIndex,
            pointX: messages.factoryClarifyPointX,
            pointY: messages.factoryClarifyPointY,
            holesCount: messages.factoryClarifyHolesCount,
        }),
        [messages],
    );

    const toleranceLabels = useMemo(
        () => ({
            title: messages.factoryToleranceTitle,
            requested: messages.factoryToleranceRequested,
            resolved: messages.factoryToleranceResolved,
            ok: messages.factoryToleranceOk,
            fail: messages.factoryToleranceFail,
        }),
        [messages],
    );

    const showClarifyPanel = showClarify && job?.ir;
    const showTolerance = job?.status === "ready" && job.tolerance && job.tolerance.length > 0;
    const showMesh = Boolean(job?.mesh_available && meshBlob);

    useEffect(() => {
        if (outputTab === "mesh" && !showMesh) {
            setOutputTab("render");
        }
    }, [outputTab, showMesh]);

    const statusLabel = busy
        ? messages.factoryJobProcessing
        : isClarifyJob(job)
          ? messages.factoryJobClarify
          : error
            ? messages.factoryJobFailed
            : job?.status === "ready"
              ? messages.factoryJobReady
              : null;

    const statusClass = busy
        ? "factory-status-pill-busy"
        : isClarifyJob(job)
          ? "factory-status-pill-clarify"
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
            <div className="factory-sketch-workflow">
                <FactoryWorkflowBanner
                    active="sketch"
                    locale={locale}
                    title={factoryPageText(locale, "sketch", "bannerTitle")}
                    subtitle={factoryPageText(locale, "sketch", "bannerSubtitle")}
                    metrics={[
                        {
                            label: factoryPageText(locale, "sketch", "metricStatus"),
                            value: statusLabel ?? factoryPageText(locale, "sketch", "metricIdle"),
                            tone: error ? "attention" : job?.status === "ready" ? "ready" : "waiting",
                        },
                        {
                            label: factoryPageText(locale, "sketch", "metricSourcePages"),
                            value: sourcePageCount > 0 ? String(sourcePageCount) : "0",
                            tone: sourcePageCount > 0 ? "ready" : "waiting",
                        },
                        {
                            label: factoryPageText(locale, "sketch", "metricOutput"),
                            value: showMesh ? "CAD + mesh" : "OpenSCAD",
                            tone: "ready",
                        },
                    ]}
                />
            </div>

            <div className="factory-toolbar shrink-0">
                <label className="shinrai-btn shinrai-btn-primary cursor-pointer">
                    {messages.factoryUploadSketch}
                    <input
                        type="file"
                        accept="image/png,image/jpeg,image/webp,application/pdf,.pdf"
                        hidden
                        disabled={busy || !opts}
                        onChange={(e) => {
                            void handleFile(e.target.files?.[0] ?? null);
                            e.target.value = "";
                        }}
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
                {job?.status === "ready" && job.ir && (
                    <button
                        type="button"
                        className="shinrai-btn shinrai-btn-ghost"
                        disabled={busy}
                        onClick={() => setShowClarify((v) => !v)}
                    >
                        {messages.factoryEditDimensions}
                    </button>
                )}
                {statusLabel && (
                    <span className={`factory-status-pill ${statusClass}`}>
                        <span className="factory-status-dot" aria-hidden />
                        {statusLabel}
                    </span>
                )}
                {busy && (
                    <span className="text-sm text-[var(--color-muted)]">{messages.factoryProcessing}</span>
                )}
                {error && !isClarifyJob(job) && (
                    <p className="w-full text-sm font-medium text-[var(--color-danger)]">{error}</p>
                )}
                {previewNote && !error && (
                    <p className="w-full text-sm text-[var(--color-gold)]">{previewNote}</p>
                )}
                {job?.clarify?.length && !showClarifyPanel ? (
                    <ul className="w-full list-disc pl-5 text-sm text-[var(--color-warning)]">
                        {job.clarify.map((c) => (
                            <li key={c.code}>
                                {locale === "ja" && c.message_ja ? c.message_ja : c.message_en}
                            </li>
                        ))}
                    </ul>
                ) : null}
                {opts && (
                    <FactoryEvalPanel
                        opts={opts}
                        locale={locale}
                        busy={busy}
                        labels={evalLabels}
                        onJobComplete={(job, meta) => void onEvalJobComplete(job, meta)}
                        setBusy={setBusy}
                    />
                )}
            </div>

            <div className="factory-split min-h-0 flex-1">
                <section className="factory-pane">
                    <header className="factory-pane-header">
                        <span className="factory-pane-title">{messages.factorySourceSketch}</span>
                        {sourceName && <span className="factory-pane-meta">{sourceName}</span>}
                    </header>
                    <div className="factory-source-body">
                        {sourceKind === "pdf" && sourcePages.length > 0 ? (
                            <div className="factory-source-pages" aria-label={messages.factorySourceSketch}>
                                {sourcePages.map((page) => (
                                    <figure className="factory-source-page" key={page.page}>
                                        <figcaption>
                                            {factoryPageText(locale, "sketch", "pageCaption", { n: String(page.page) })}
                                        </figcaption>
                                        {/* eslint-disable-next-line @next/next/no-img-element */}
                                        <img src={page.dataUrl} alt={`${messages.factorySourceSketch} ${page.page}`} />
                                    </figure>
                                ))}
                                {sourcePagesTruncated && (
                                    <p className="factory-source-pages-note">
                                        {factoryPageText(locale, "sketch", "pagesTruncated", {
                                            shown: String(sourcePages.length),
                                            total: String(sourcePageCount),
                                        })}
                                    </p>
                                )}
                                {busy && (
                                    <div className="factory-source-overlay">{messages.factoryProcessing}</div>
                                )}
                            </div>
                        ) : sourceBlob ? (
                            <>
                                <div className="factory-source-image-wrap">
                                    {sourceKind === "pdf" ? (
                                        <object
                                            data={sourceBlob}
                                            type="application/pdf"
                                            aria-label={messages.factorySourceSketch}
                                            className="factory-source-pdf"
                                        />
                                    ) : (
                                        /* eslint-disable-next-line @next/next/no-img-element */
                                        <img
                                            src={sourceBlob}
                                            alt={messages.factorySourceSketch}
                                            className="factory-source-image"
                                        />
                                    )}
                                    {busy && (
                                        <div className="factory-source-overlay">{messages.factoryProcessing}</div>
                                    )}
                                </div>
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
                        {job?.spec_text && (
                            <FactorySpecPanel
                                spec={job.spec_text}
                                locale={locale}
                                title={messages.factorySpecTitle}
                                hint={messages.factorySpecHint}
                            />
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
                            {showMesh && (
                                <button
                                    type="button"
                                    role="tab"
                                    aria-selected={outputTab === "mesh"}
                                    className={`factory-viewport-tab ${outputTab === "mesh" ? "factory-viewport-tab-active" : ""}`}
                                    onClick={() => setOutputTab("mesh")}
                                >
                                    {messages.factoryTabMesh}
                                </button>
                            )}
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
                            showClarifyPanel ? (
                                <div className="factory-viewport-clarify-stack">
                                    {previewBlob ? (
                                        <div className="factory-viewport-render factory-viewport-render-draft">
                                            <div className="factory-viewport-3d-badge">{messages.factoryPreviewDraft}</div>
                                            {/* eslint-disable-next-line @next/next/no-img-element */}
                                            <img src={previewBlob} alt={messages.factoryPreview} />
                                        </div>
                                    ) : null}
                                    <FactoryClarifyPanel
                                        ir={job.ir!}
                                        clarify={job.clarify ?? []}
                                        locale={locale}
                                        busy={busy}
                                        labels={clarifyLabels}
                                        onSubmit={(ir) => void submitClarify(ir)}
                                    />
                                </div>
                            ) : previewBlob && job?.status === "ready" ? (
                                <div className="factory-viewport-render-stack">
                                    <div className="factory-viewport-render">
                                        <div className="factory-viewport-3d-badge">3D Perspective</div>
                                        {/* eslint-disable-next-line @next/next/no-img-element */}
                                        <img src={previewBlob} alt={messages.factoryPreview} />
                                        <div className="factory-axis-gizmo" aria-hidden>
                                            <span className="factory-axis factory-axis-z">Z</span>
                                            <span className="factory-axis factory-axis-y">Y</span>
                                            <span className="factory-axis factory-axis-x">X</span>
                                        </div>
                                    </div>
                                    {showTolerance && (
                                        <FactoryToleranceTable rows={job.tolerance!} labels={toleranceLabels} />
                                    )}
                                </div>
                            ) : (
                                <div className="factory-viewport-empty">
                                    {busy ? messages.factoryProcessing : messages.factoryEmptyViewport}
                                </div>
                            )
                        ) : outputTab === "mesh" && showMesh ? (
                            <FactoryMeshViewer
                                blobUrl={meshBlob}
                                alt={messages.factoryTabMesh}
                                hint={messages.factoryMeshHint}
                                empty={messages.factoryMeshEmpty}
                            />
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
