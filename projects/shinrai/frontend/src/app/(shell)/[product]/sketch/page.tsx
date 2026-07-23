"use client";

import { FactoryClarifyPanel } from "@/components/factory/FactoryClarifyPanel";
import { FactoryReviewPanels } from "@/components/factory/FactoryReviewPanels";
import { FactoryEvalPanel } from "@/components/factory/FactoryEvalPanel";
import { FactoryProvenancePanel } from "@/components/factory/FactoryProvenancePanel";
import { FactorySketchToolbar } from "@/components/factory/FactorySketchToolbar";
import { SketchPipelineDock } from "@/components/factory/SketchPipelineDock";
import { FactoryCadViewport } from "@/components/factory/FactoryCadViewport";
import { FactorySpecPanel } from "@/components/factory/FactorySpecPanel";
import { FactoryToleranceTable } from "@/components/factory/FactoryToleranceTable";
import { factoryPageText, factoryText } from "@/lib/factoryWorkflow";
import { PageHeader } from "@/components/ui/PageHeader";
import { useApp } from "@/lib/app-context";

function showFactoryEvalPanel(): boolean {
    return process.env.NEXT_PUBLIC_SHINRAI_FACTORY_EVAL_PANEL === "1";
}

/** HITL v2 review layer (hitl-v2-design §7) — strangler flag, default off. */
function factoryHitlEnabled(): boolean {
    return process.env.NEXT_PUBLIC_SHINRAI_FACTORY_HITL === "1";
}
import {
    createFactoryJob,
    createFactoryJobFromFile,
    createFactoryJobFromSample,
    createFactoryJobFromCorpus,
    listFactoryCorpus,
    type FactoryCorpusDrawing,
    fetchFactoryEngineeringIr,
    fetchFactoryJob,
    patchFactoryElement,
    validateFactoryJob,
    type FactoryEngineeringIr,
    fetchFactoryJobSource,
    fetchFactorySampleImage,
    fetchFactoryScad,
    factoryMeshUrl,
    factoryStlUrl,
    factoryStepUrl,
    factoryDxfUrl,
    factoryCadqueryUrl,
    getFactoryCase,
    getFileContent,
    listFactorySamples,
    patchFactoryCase,
    renderFactorySourcePages,
    selectFactoryJobPart,
    splitFactoryJobParts,
    updateFactoryJobIr,
    waitForFactoryJob,
    type FactoryJob,
    type FactoryJobPollCallbacks,
    type FactorySample,
    type FactorySourcePage,
} from "@/lib/coreClient";
import {
    publishSketchPipelineEnd,
    publishSketchPipelineProgress,
    publishSketchPipelineStart,
    pipelineStageFromStatus,
} from "@/lib/factoryPipeline";
import {
    publishSketchCopilotContext,
    SKETCH_JOB_UPDATED_EVENT,
    type SketchProvenanceNote,
} from "@/lib/sketchCopilot";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";

type OutputTab = "viewport" | "mesh" | "script";

function modelWarning(errors: string[] | undefined, previewUnavailable: string): string | null {
    const hit = errors?.find((e) => e.startsWith("preview_unavailable:"));
    if (!hit) return null;
    return previewUnavailable;
}

function factoryUserError(err: unknown, fallback: string, serviceUnavailable: string): string {
    if (err instanceof Error) {
        if (
            err.message === "factory_service_unavailable" ||
            /failed to fetch|load failed|networkerror|network request failed/i.test(err.message)
        ) {
            return serviceUnavailable;
        }
        return err.message || fallback;
    }
    if (err && typeof err === "object") {
        const body = err as { error?: unknown; message?: unknown; detail?: unknown };
        const code = typeof body.error === "string" ? body.error : "";
        if (code === "factory_failed" || code === "source_preview_failed") return serviceUnavailable;
        if (typeof body.message === "string" && body.message.trim()) return body.message;
        if (typeof body.detail === "string" && body.detail.trim()) return body.detail;
        if (code) return `${fallback}: ${code}`;
    }
    return fallback;
}

function hasHardClarifyBlockers(job: FactoryJob | null): boolean {
    return Boolean(job?.blocking_clarify_codes?.length);
}

function isVisionDegraded(job: FactoryJob | null): boolean {
    if (!job?.ir || typeof job.ir !== "object") return false;
    const meta = (job.ir as Record<string, unknown>).metadata;
    return Boolean(meta && typeof meta === "object" && (meta as Record<string, unknown>).vision_degraded);
}

function isClarifyJob(job: FactoryJob | null): boolean {
    if (!job?.ir) return false;
    if (job.status === "needs_clarify") return true;
    return hasHardClarifyBlockers(job) || isVisionDegraded(job);
}

function shouldShow3dPreview(job: FactoryJob | null): boolean {
    if (!job) return false;
    if (job.status === "ready") return true;
    if (isClarifyJob(job) && !hasHardClarifyBlockers(job) && !isVisionDegraded(job)) return true;
    return false;
}

function isQuoteReady(job: FactoryJob | null): boolean {
    return Boolean(job?.quote_ready || job?.readiness === "quote_ready");
}

function verifyNotesFromJob(job: FactoryJob | null, locale: string) {
    return (job?.verify_report?.issues ?? []).map((issue) => ({
        code: issue.code,
        message: locale === "ja" && issue.message_ja ? issue.message_ja : issue.message_en,
    }));
}

function visionFailureNote(job: FactoryJob | null, fallback: string): string | null {
    if (!job?.ir || typeof job.ir !== "object") return null;
    const meta = (job.ir as Record<string, unknown>).metadata;
    if (!meta || typeof meta !== "object") return null;
    const errors = (meta as Record<string, unknown>).vision_errors;
    if (Array.isArray(errors) && errors.some((e) => String(e).trim())) {
        return errors.map(String).join("; ");
    }
    if ((meta as Record<string, unknown>).vision_degraded) return fallback;
    return null;
}

function revokeIfBlob(url: string | null) {
    if (url?.startsWith("blob:")) URL.revokeObjectURL(url);
}

function provenanceFromIr(ir: Record<string, unknown> | null | undefined): SketchProvenanceNote[] {
    if (!ir || typeof ir.metadata !== "object" || !ir.metadata) return [];
    const meta = ir.metadata as Record<string, unknown>;
    const raw = meta.provenance;
    if (!Array.isArray(raw)) return [];
    return raw.filter((n): n is SketchProvenanceNote => Boolean(n && typeof n === "object" && "kind" in n));
}

function specLineFromJob(job: FactoryJob | null, locale: string): string {
    if (!job?.spec_text) return "";
    const st = job.spec_text;
    if (locale === "ja" && st.ja) return st.ja;
    if (st.en) return st.en;
    return st.text ?? "";
}

export default function FactorySketchPage() {
    const { session, messages, product, locale } = useApp();
    const searchParams = useSearchParams();
    const linkedCaseId = searchParams.get("case");
    const [job, setJob] = useState<FactoryJob | null>(null);
    const [scad, setScad] = useState("");
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [modelNote, setModelNote] = useState<string | null>(null);
    const [copied, setCopied] = useState(false);
    const [stlData, setStlData] = useState<ArrayBuffer | null>(null);
    const [meshBlob, setMeshBlob] = useState<string | null>(null);
    const [sourceBlob, setSourceBlob] = useState<string | null>(null);
    const [sourcePages, setSourcePages] = useState<FactorySourcePage[]>([]);
    const [sourcePageCount, setSourcePageCount] = useState(0);
    const [sourcePagesTruncated, setSourcePagesTruncated] = useState(false);
    const [sourceName, setSourceName] = useState<string | null>(null);
    const [sourceKind, setSourceKind] = useState<"image" | "pdf" | null>(null);
    const [sourceSample, setSourceSample] = useState(false);
    const [sampleCatalog, setSampleCatalog] = useState<FactorySample[]>([]);
    const [selectedSampleId, setSelectedSampleId] = useState<string>("");
    const [corpusCatalog, setCorpusCatalog] = useState<FactoryCorpusDrawing[]>([]);
    const [selectedCorpusSlug, setSelectedCorpusSlug] = useState<string>("");
    const [outputTab, setOutputTab] = useState<OutputTab>("viewport");
    const [showClarify, setShowClarify] = useState(false);
    const [sourceCollapsed, setSourceCollapsed] = useState(false);
    const [pipelineStage, setPipelineStage] = useState<string | null>(null);
    const [envelope, setEnvelope] = useState<FactoryEngineeringIr | null>(null);
    const stlRef = useRef<ArrayBuffer | null>(null);
    const meshRef = useRef<string | null>(null);
    const sourceRef = useRef<string | null>(null);

    const opts = useMemo(
        () => (session ? { token: session.token, product } : null),
        [session, product],
    );

    useEffect(() => {
        stlRef.current = stlData;
        meshRef.current = meshBlob;
        sourceRef.current = sourceBlob;
    }, [stlData, meshBlob, sourceBlob]);

    useEffect(() => {
        return () => {
            revokeIfBlob(meshRef.current);
            revokeIfBlob(sourceRef.current);
        };
    }, []);

    useEffect(() => {
        if (!opts || product !== "factory") return;
        let cancelled = false;
        void listFactorySamples(opts)
            .then((catalog) => {
                if (cancelled) return;
                setSampleCatalog(catalog.samples);
                setSelectedSampleId((prev) => prev || catalog.default_id || catalog.samples[0]?.id || "");
            })
            .catch(() => {
                if (!cancelled) setSampleCatalog([]);
            });
        return () => {
            cancelled = true;
        };
    }, [opts, product]);

    // Customer corpus (69 real drawings) — fail-soft: absent corpus dir → empty.
    useEffect(() => {
        if (!opts || product !== "factory") return;
        let cancelled = false;
        void listFactoryCorpus(opts)
            .then((payload) => {
                if (cancelled) return;
                setCorpusCatalog(payload.drawings);
                setSelectedCorpusSlug((prev) => prev || payload.drawings[0]?.slug || "");
            })
            .catch(() => {
                if (!cancelled) setCorpusCatalog([]);
            });
        return () => {
            cancelled = true;
        };
    }, [opts, product]);

    const provenanceNotes = useMemo(() => provenanceFromIr(job?.ir ?? null), [job?.ir]);

    useEffect(() => {
        if (product !== "factory") {
            publishSketchCopilotContext(null);
            return;
        }
        if (!job?.id) {
            publishSketchCopilotContext(null);
            return;
        }
        publishSketchCopilotContext({
            jobId: job.id,
            status: job.status,
            sourceName,
            specLine: specLineFromJob(job, locale),
            provenance: provenanceNotes,
        });
        return () => publishSketchCopilotContext(null);
    }, [job?.id, job?.status, job?.spec_text, sourceName, locale, product, provenanceNotes]);

    useEffect(() => {
        if (isClarifyJob(job) && hasHardClarifyBlockers(job)) {
            setShowClarify(true);
        }
    }, [job]);

    const setStlDataFromBuffer = useCallback((buf: ArrayBuffer | null) => {
        setStlData(buf);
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

    const loadStl = useCallback(
        async (jobId: string) => {
            if (!opts) return false;
            const res = await fetch(factoryStlUrl(opts, jobId), {
                headers: {
                    Authorization: `Bearer ${opts.token}`,
                    "x-shinrai-product": opts.product,
                },
            });
            if (!res.ok) return false;
            const buf = await res.arrayBuffer();
            if (buf.byteLength < 84) return false;
            setStlDataFromBuffer(buf);
            return true;
        },
        [opts, setStlDataFromBuffer],
    );

    const loadMesh = useCallback(
        async (jobId: string) => {
            if (!opts) return false;
            const res = await fetch(factoryMeshUrl(opts, jobId), {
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
            const previewNote = modelWarning(result.errors, messages.factoryPreviewUnavailable);
            setModelNote(previewNote);

            if (isClarifyJob(result)) {
                setError(visionFailureNote(result, messages.factoryVisionFailed));
                setShowClarify(true);
                setScad(result.scad ?? "");
                setOutputTab("viewport");
                if (result.id && shouldShow3dPreview(result) && !previewNote) {
                    await loadStl(result.id);
                    if (result.mesh_available) await loadMesh(result.id);
                } else {
                    setStlDataFromBuffer(null);
                    setMeshUrl(null);
                }
                return;
            }

            setError(null);
            setShowClarify(false);
            if (result.scad) setScad(result.scad);
            else if (result.id && opts && result.status === "ready") {
                setScad(await fetchFactoryScad(opts, result.id));
            }

            if (result.status === "ready" && result.id && !previewNote) {
                const ok = await loadStl(result.id);
                if (result.mesh_available) await loadMesh(result.id);
                if (!ok) {
                    setModelNote(messages.factoryModelUnavailable);
                }
                setOutputTab("viewport");
            } else if (previewNote) {
                setStlDataFromBuffer(null);
                setMeshUrl(null);
                setOutputTab("viewport");
            }

            if (linkedCaseId && result.id && opts?.product === "factory") {
                const quoteReady = isQuoteReady(result);
                void patchFactoryCase(opts, linkedCaseId, {
                    job_id: result.id,
                    stage: "sketch",
                    progress_en:
                        quoteReady ? "CAD verified — quote ready." : "CAD draft — engineering review required.",
                    progress_ja:
                        quoteReady ? "CAD検証済み・見積可能。" : "CAD下書き・技術確認が必要。",
                });
            }
        },
        [
            linkedCaseId,
            loadMesh,
            loadStl,
            messages.factoryModelUnavailable,
            messages.factoryPreviewUnavailable,
            messages.factoryVisionFailed,
            opts,
            setMeshUrl,
            setStlDataFromBuffer,
        ],
    );

    const hydrateJob = useCallback(
        async (jobId: string, meta?: { sourceName?: string | null }) => {
            if (!opts) return;
            setBusy(true);
            setError(null);
            try {
                let result = await fetchFactoryJob(opts, jobId);
                if (!["ready", "failed", "needs_clarify"].includes(result.status)) {
                    result = await waitForFactoryJob(opts, jobId, {
                        onProgress: (progress) => setPipelineStage(pipelineStageFromStatus(progress.status)),
                    });
                }
                if (meta?.sourceName) setSourceName(meta.sourceName);
                try {
                    const blob = await fetchFactoryJobSource(opts, jobId);
                    const isPdf = blob.type === "application/pdf";
                    setSourceKind(isPdf ? "pdf" : "image");
                    setSourceUrl(URL.createObjectURL(blob));
                } catch {
                    /* source preview optional */
                }
                await applyJobResult(result);
            } catch (err) {
                setError(factoryUserError(err, messages.factoryUploadFailed, messages.factoryServiceUnavailable));
            } finally {
                setBusy(false);
            }
        },
        [applyJobResult, messages.factoryServiceUnavailable, messages.factoryUploadFailed, opts, setSourceUrl],
    );

    useEffect(() => {
        if (!opts || !linkedCaseId) return;
        let cancelled = false;
        void getFactoryCase(opts, linkedCaseId)
            .then(({ case: detail }) => {
                if (cancelled || !detail.job_id || job?.id === detail.job_id) return;
                return hydrateJob(detail.job_id, { sourceName: detail.case_id });
            })
            .catch(() => undefined);
        return () => {
            cancelled = true;
        };
    }, [opts, linkedCaseId, hydrateJob]); // eslint-disable-line react-hooks/exhaustive-deps

    useEffect(() => {
        if (product !== "factory" || linkedCaseId || !opts) return;
        const saved = window.localStorage.getItem("shinrai.factory.last_job");
        if (saved && !job?.id) void hydrateJob(saved);
    }, [hydrateJob, job?.id, linkedCaseId, opts, product]);

    useEffect(() => {
        if (product !== "factory" || !job?.id) return;
        window.localStorage.setItem("shinrai.factory.last_job", job.id);
    }, [job?.id, product]);

    useEffect(() => {
        const onUpdated = () => {
            if (job?.id && opts) void hydrateJob(job.id);
        };
        window.addEventListener(SKETCH_JOB_UPDATED_EVENT, onUpdated);
        return () => window.removeEventListener(SKETCH_JOB_UPDATED_EVENT, onUpdated);
    }, [job?.id, opts, hydrateJob]);

    const pipelineCallbacks = useCallback(
        (source: string | null, startedRef: { t: number }): FactoryJobPollCallbacks => ({
            onAccepted: (j) => {
                startedRef.t = Date.now();
                publishSketchPipelineStart(j.id, source);
                setPipelineStage("accepted");
            },
            onProgress: (j, elapsedMs) => {
                publishSketchPipelineProgress(j, elapsedMs, source);
                setPipelineStage(pipelineStageFromStatus(j.status));
            },
        }),
        [],
    );

    const handleJobError = useCallback(
        async (body: FactoryJob) => {
            setJob(body);
            if (isClarifyJob(body)) {
                setError(null);
                setShowClarify(true);
                setScad(body.scad ?? "");
                setOutputTab("viewport");
                if (body.id && shouldShow3dPreview(body)) {
                    await loadStl(body.id);
                } else {
                    setStlDataFromBuffer(null);
                    setMeshUrl(null);
                }
                return;
            }
            setShowClarify(false);
            setError(
                body.errors?.join("; ") ||
                    body.clarify?.map((c) => (locale === "ja" && c.message_ja ? c.message_ja : c.message_en)).join("; ") ||
                    factoryUserError(body, messages.factoryUploadFailed, messages.factoryServiceUnavailable) ||
                    messages.factoryUploadFailed,
            );
            if (body.scad) {
                setScad(body.scad);
                setOutputTab("script");
            }
        },
        [
            loadStl,
            locale,
            messages.factoryServiceUnavailable,
            messages.factoryUploadFailed,
            setMeshUrl,
            setStlDataFromBuffer,
        ],
    );

    const resetOutput = useCallback(() => {
        setError(null);
        setModelNote(null);
        setCopied(false);
        setStlDataFromBuffer(null);
        setMeshUrl(null);
        setJob(null);
        setScad("");
        setOutputTab("viewport");
        setShowClarify(false);
    }, [setMeshUrl, setStlDataFromBuffer]);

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
            const startedRef = { t: Date.now() };
            const pipelineCb = pipelineCallbacks(file.name, startedRef);
            publishSketchPipelineStart("…", file.name);
            setPipelineStage("accepted");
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
                const result = await createFactoryJob(opts, file, pipelineCb);
                publishSketchPipelineEnd(result, Date.now() - startedRef.t, file.name);
                setPipelineStage(result.status);
                await applyJobResult(result);
            } catch (err) {
                if (err && typeof err === "object" && "id" in err) {
                    const body = err as FactoryJob;
                    publishSketchPipelineEnd(body, Date.now() - startedRef.t, file.name);
                    setPipelineStage(body.status);
                    await handleJobError(body);
                } else {
                    publishSketchPipelineEnd(
                        {
                            id: "…",
                            status: "failed",
                            errors: [factoryUserError(err, messages.factoryUploadFailed, messages.factoryServiceUnavailable)],
                        } as FactoryJob,
                        Date.now() - startedRef.t,
                        file.name,
                    );
                    setPipelineStage("failed");
                    setError(factoryUserError(err, messages.factoryUploadFailed, messages.factoryServiceUnavailable));
                }
            } finally {
                setBusy(false);
            }
        },
        [
            applyJobResult,
            handleJobError,
            messages.factoryServiceUnavailable,
            messages.factoryUploadFailed,
            opts,
            pipelineCallbacks,
            resetOutput,
            setSourceUrl,
        ],
    );

    const runSample = useCallback(async () => {
        if (!opts || !selectedSampleId) return;
        resetOutput();
        setSourcePages([]);
        setSourcePageCount(0);
        setSourcePagesTruncated(false);
        setSourceKind("image");
        setSourceSample(true);
        const sampleMeta = sampleCatalog.find((s) => s.id === selectedSampleId);
        setSourceName(sampleMeta?.id ?? selectedSampleId);
        setBusy(true);
        const startedRef = { t: Date.now() };
        const src = sampleMeta?.id ?? selectedSampleId;
        const pipelineCb = pipelineCallbacks(src, startedRef);
        publishSketchPipelineStart("…", src);
        setPipelineStage("accepted");
        try {
            const imageBlob = await fetchFactorySampleImage(opts, selectedSampleId);
            setSourceUrl(URL.createObjectURL(imageBlob));
            const result = await createFactoryJobFromSample(opts, selectedSampleId, pipelineCb);
            publishSketchPipelineEnd(result, Date.now() - startedRef.t, src);
            setPipelineStage(result.status);
            await applyJobResult(result);
        } catch (err) {
            const body = err as FactoryJob;
            if (body?.id) {
                publishSketchPipelineEnd(body, Date.now() - startedRef.t, src);
                setPipelineStage(body.status);
            }
            if (isClarifyJob(body)) {
                await handleJobError(body);
            } else {
                setJob(body?.id ? body : null);
                setError(body?.errors?.join("; ") || factoryUserError(err, messages.factorySampleFailed, messages.factoryServiceUnavailable));
                if (body.scad) {
                    setScad(body.scad);
                    setOutputTab("script");
                }
            }
        } finally {
            setBusy(false);
        }
    }, [
        applyJobResult,
        handleJobError,
        messages.factoryServiceUnavailable,
        messages.factorySampleFailed,
        opts,
        pipelineCallbacks,
        resetOutput,
        sampleCatalog,
        selectedSampleId,
        setSourceUrl,
    ]);

    // Run a real customer drawing through the full pipeline (no golden IR).
    const runCorpus = useCallback(async () => {
        if (!opts || !selectedCorpusSlug) return;
        resetOutput();
        setSourcePages([]);
        setSourcePageCount(0);
        setSourcePagesTruncated(false);
        setSourceKind("pdf");
        setSourceSample(false);
        const meta = corpusCatalog.find((d) => d.slug === selectedCorpusSlug);
        setSourceName(meta?.filename ?? selectedCorpusSlug);
        setBusy(true);
        const startedRef = { t: Date.now() };
        const src = meta?.filename ?? selectedCorpusSlug;
        const pipelineCb = pipelineCallbacks(src, startedRef);
        publishSketchPipelineStart("…", src);
        setPipelineStage("accepted");
        try {
            const result = await createFactoryJobFromCorpus(opts, selectedCorpusSlug);
            publishSketchPipelineEnd(result, Date.now() - startedRef.t, src);
            setPipelineStage(result.status);
            await applyJobResult(result);
        } catch (err) {
            const body = err as FactoryJob;
            if (body?.id) {
                publishSketchPipelineEnd(body, Date.now() - startedRef.t, src);
                setPipelineStage(body.status);
            }
            if (isClarifyJob(body)) {
                await handleJobError(body);
            } else {
                setJob(body?.id ? body : null);
                setError(body?.errors?.join("; ") || factoryUserError(err, messages.factorySampleFailed, messages.factoryServiceUnavailable));
            }
        } finally {
            setBusy(false);
        }
    }, [
        applyJobResult,
        corpusCatalog,
        handleJobError,
        messages.factoryServiceUnavailable,
        messages.factorySampleFailed,
        opts,
        pipelineCallbacks,
        resetOutput,
        selectedCorpusSlug,
    ]);

    const submitClarify = useCallback(
        async (ir: Record<string, unknown>) => {
            if (!opts || !job?.id) return;
            setBusy(true);
            setError(null);
            const started = Date.now();
            const src = sourceName;
            try {
                // Advance pipeline dock through emit/render (Generate used to leave
                // the dock stuck on "Needs your review" forever).
                setPipelineStage("emitting");
                publishSketchPipelineProgress(
                    { id: job.id, status: "emitting" } as FactoryJob,
                    0,
                    src,
                );
                const result = await updateFactoryJobIr(opts, job.id, ir);
                publishSketchPipelineEnd(result, Date.now() - started, src);
                await applyJobResult(result);
            } catch (err) {
                const body = err as FactoryJob;
                if (body?.id) {
                    publishSketchPipelineEnd(body, Date.now() - started, src);
                }
                await handleJobError(body);
            } finally {
                setBusy(false);
            }
        },
        [applyJobResult, handleJobError, job?.id, opts, sourceName],
    );

    const selectPart = useCallback(
        async (partId: string) => {
            if (!opts || !job?.id) return;
            setBusy(true);
            setError(null);
            const startedRef = { t: Date.now() };
            try {
                const result = await selectFactoryJobPart(
                    opts,
                    job.id,
                    partId,
                    pipelineCallbacks(sourceName, startedRef),
                );
                await applyJobResult(result);
            } catch (err) {
                await handleJobError(err as FactoryJob);
            } finally {
                setBusy(false);
            }
        },
        [applyJobResult, handleJobError, job?.id, opts, pipelineCallbacks, sourceName],
    );

    const splitParts = useCallback(async () => {
        if (!opts || !job?.id) return;
        setBusy(true);
        setError(null);
        try {
            const split = await splitFactoryJobParts(opts, job.id);
            const first = split.jobs[0];
            if (!first) throw new Error("factory_split_empty");
            setModelNote(
                locale === "ja"
                    ? `${split.jobs.length}件の部品ジョブを作成しました。`
                    : `Created ${split.jobs.length} per-part jobs.`,
            );
            const result = await waitForFactoryJob(opts, first.id);
            await applyJobResult(result);
        } catch (err) {
            await handleJobError(err as FactoryJob);
        } finally {
            setBusy(false);
        }
    }, [applyJobResult, handleJobError, job?.id, locale, opts]);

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

    const downloadExport = useCallback(
        async (url: string, filename: string) => {
            if (!opts) return;
            const res = await fetch(url, {
                headers: {
                    Authorization: `Bearer ${opts.token}`,
                    "x-shinrai-product": opts.product,
                },
            });
            if (!res.ok) return;
            const blob = await res.blob();
            const href = URL.createObjectURL(blob);
            const a = document.createElement("a");
            a.href = href;
            a.download = filename;
            a.click();
            URL.revokeObjectURL(href);
        },
        [opts],
    );

    // HITL v2: load the EngineeringIR envelope whenever the job's IR changes.
    useEffect(() => {
        if (!factoryHitlEnabled() || !opts || !job?.id || !job.ir) {
            setEnvelope(null);
            return;
        }
        let cancelled = false;
        fetchFactoryEngineeringIr(opts, job.id)
            .then((env) => {
                if (!cancelled) setEnvelope(env);
            })
            .catch(() => {
                if (!cancelled) setEnvelope(null);
            });
        return () => {
            cancelled = true;
        };
    }, [opts, job?.id, job?.updated_at, job?.ir]);

    const handleElementAction = useCallback(
        async (elementId: string, action: "verify" | "reject") => {
            if (!opts || !job?.id) return;
            try {
                const result = await patchFactoryElement(opts, job.id, elementId, action);
                setEnvelope((prev) =>
                    prev
                        ? {
                              ...prev,
                              elements: { ...prev.elements, [elementId]: result.element },
                              validation: result.validation,
                          }
                        : prev,
                );
            } catch (err) {
                setError(err instanceof Error ? err.message : String((err as { detail?: string })?.detail ?? err));
            }
        },
        [opts, job?.id],
    );

    const handleElementModify = useCallback(
        async (elementId: string, value: Record<string, unknown>) => {
            if (!opts || !job?.id) return;
            try {
                const result = await patchFactoryElement(opts, job.id, elementId, "modify", value);
                setEnvelope((prev) =>
                    prev
                        ? {
                              ...prev,
                              elements: { ...prev.elements, [elementId]: result.element },
                              validation: result.validation,
                          }
                        : prev,
                );
                // geometry changed server-side (legacy ir.json synced) — refresh the job
                const refreshed = await fetchFactoryJob(opts, job.id);
                setJob(refreshed);
            } catch (err) {
                setError(err instanceof Error ? err.message : String((err as { detail?: string })?.detail ?? err));
            }
        },
        [opts, job?.id],
    );

    const validationWarnings = useMemo(() => {
        if (!envelope) return [];
        const items: Array<{ key: string; text: string; elementId?: string; tone?: "rose" | "amber" }> = [];
        for (const issue of job?.verify_report?.issues ?? []) {
            const text = locale === "ja" ? issue.message_ja || issue.message_en : issue.message_en;
            if (text) items.push({ key: `verify:${issue.code}:${items.length}`, text, tone: "rose" });
        }
        for (const el of Object.values(envelope.elements)) {
            if (el.status !== "proposed") continue;
            if (el.source === "merge") {
                items.push({
                    key: `fab:${el.id}`,
                    elementId: el.id,
                    tone: "amber",
                    text: `${factoryText(locale, { en: "Estimated placement — confirm", ja: "推定配置 — 要確認" })}: ${el.id}`,
                });
            } else if (el.confidence < 0.6) {
                items.push({
                    key: `low:${el.id}`,
                    elementId: el.id,
                    tone: "amber",
                    text: `${factoryText(locale, { en: "Low confidence", ja: "低信頼度" })}: ${el.id}`,
                });
            }
        }
        return items;
    }, [envelope, job?.verify_report, locale]);

    const handleValidateJob = useCallback(async () => {
        if (!opts || !job?.id) return;
        try {
            const result = await validateFactoryJob(opts, job.id);
            setEnvelope((prev) => (prev ? { ...prev, validation: result.validation } : prev));
        } catch (err) {
            setError(err instanceof Error ? err.message : String((err as { detail?: string })?.detail ?? err));
        }
    }, [opts, job?.id]);

    const reviewLabels = useMemo(
        () => ({
            geometry: factoryText(locale, { en: "Geometry", ja: "形状" }),
            dimensions: factoryText(locale, { en: "Dimensions", ja: "寸法" }),
            document: factoryText(locale, { en: "Document / OCR", ja: "図面情報" }),
            manufacturing: factoryText(locale, { en: "Manufacturing", ja: "製造仕様" }),
            warnings: factoryText(locale, { en: "Warnings", ja: "警告" }),
            verify: factoryText(locale, { en: "Verify", ja: "確認" }),
            edit: factoryText(locale, { en: "Edit", ja: "編集" }),
            reject: factoryText(locale, { en: "Reject", ja: "却下" }),
            save: factoryText(locale, { en: "Save", ja: "保存" }),
            cancel: factoryText(locale, { en: "Cancel", ja: "取消" }),
            addElement: factoryText(locale, { en: "add element", ja: "要素を追加" }),
            verifyAllConfident: factoryText(locale, { en: "Verify all ≥90%", ja: "高信頼を一括確認" }),
            validateJob: factoryText(locale, { en: "Validate drawing", ja: "図面を検証確定" }),
            validated: factoryText(locale, { en: "Validated", ja: "検証済み" }),
            validatedPct: factoryText(locale, { en: "validated", ja: "検証済み" }),
            missing: factoryText(locale, { en: "— missing —", ja: "— 未記入 —" }),
            jumpTo: factoryText(locale, { en: "jump to →", ja: "移動 →" }),
            groupedBy: factoryText(locale, { en: "view:", ja: "ビュー:" }),
            conflictPick: factoryText(locale, { en: "pick the source of truth", ja: "正とする値を選択" }),
        }),
        [locale],
    );

    const toleranceReviewRows = useMemo(
        () =>
            (job?.tolerance ?? []).map((r) => ({
                feature: r.target || r.id,
                nominal: r.requested != null ? String(r.requested) : undefined,
                tolerance: r.resolved != null ? String(r.resolved) : undefined,
                source: r.note || undefined,
            })),
        [job?.tolerance],
    );

    const hitlValidated = !factoryHitlEnabled() || !envelope || envelope.validation.state === "validated";
    const showManufacturingExports =
        isQuoteReady(job) && Boolean(job?.id) && !isClarifyJob(job) && hitlValidated;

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
    const showTolerance =
        job?.status === "ready" &&
        !isVisionDegraded(job) &&
        job.tolerance &&
        job.tolerance.length > 0;
    const showMesh = Boolean(job?.mesh_available && meshBlob);

    useEffect(() => {
        if (outputTab === "mesh" && !showMesh) {
            setOutputTab("viewport");
        }
    }, [outputTab, showMesh]);

    const statusText = busy
        ? pipelineStage === "extracting"
            ? messages.factoryPipelineExtracting
            : pipelineStage === "emitting"
              ? messages.factoryPipelineEmitting
              : pipelineStage === "rendering"
                ? messages.factoryPipelineRendering
                : messages.factoryProcessing
        : isClarifyJob(job)
          ? messages.factoryJobClarify
          : error
            ? messages.factoryJobFailed
            : isQuoteReady(job)
              ? messages.factoryJobReady
              : job?.status === "ready" || job?.readiness === "review_required"
                ? locale === "ja"
                    ? "技術確認が必要"
                    : "Engineering review required"
              : null;

    const statusClass = busy
        ? "factory-status-pill-busy"
        : isClarifyJob(job)
          ? "factory-status-pill-clarify"
          : error
            ? "factory-status-pill-failed"
            : isQuoteReady(job)
              ? "factory-status-pill-ready"
              : job?.status === "ready" || job?.readiness === "review_required"
                ? "factory-status-pill-clarify"
              : "";

    const sampleOptions = useMemo(
        () =>
            sampleCatalog.map((sample) => ({
                id: sample.id,
                label: locale === "ja" ? sample.title_ja : sample.title_en,
            })),
        [locale, sampleCatalog],
    );

    const corpusOptions = useMemo(
        () =>
            corpusCatalog.map((d) => ({
                slug: d.slug,
                tier: d.tier,
                label: d.filename.replace(/\.pdf$/i, ""),
            })),
        [corpusCatalog],
    );

    if (product !== "factory") {
        return (
            <div className="p-6 text-[var(--fg)]">
                <p>{messages.featureUnavailableDesc}</p>
            </div>
        );
    }

    return (
        <div className="factory-cockpit flex h-full min-h-0 flex-col">
            <PageHeader title={messages.sketch} variant="compact" />

            <FactorySketchToolbar
                linkedCaseId={linkedCaseId}
                sourcePageCount={sourcePageCount}
                sourceName={sourceName}
                uploadLabel={messages.factoryUploadSketch}
                sampleLabel={messages.factorySampleIr}
                sampleSelectLabel={messages.factorySampleSelect}
                sampleOptions={sampleOptions}
                selectedSampleId={selectedSampleId}
                onSampleChange={setSelectedSampleId}
                corpusLabel={factoryText(locale, { en: "Run drawing", ja: "図面を実行" })}
                corpusSelectLabel={factoryText(locale, { en: "Customer drawing", ja: "顧客図面" })}
                corpusOptions={corpusOptions}
                selectedCorpusSlug={selectedCorpusSlug}
                onCorpusChange={setSelectedCorpusSlug}
                onRunCorpus={() => void runCorpus()}
                editLabel={messages.factoryEditDimensions}
                uploadDisabled={busy || !opts}
                sampleDisabled={busy || !opts || !selectedSampleId}
                showEdit={Boolean(job?.status === "ready" && job.ir)}
                editDisabled={busy}
                onUpload={(file) => void handleFile(file)}
                onRunSample={() => void runSample()}
                onToggleEdit={() => setShowClarify((v) => !v)}
                statusText={statusText}
                statusClass={statusClass}
                error={error && !isClarifyJob(job) ? error : null}
                previewNote={modelNote && !error ? modelNote : null}
                clarifyNotes={
                    !showClarifyPanel
                        ? [
                              ...(job?.clarify ?? []).map((c) => ({
                              code: c.code,
                              message: locale === "ja" && c.message_ja ? c.message_ja : c.message_en,
                              })),
                              ...verifyNotesFromJob(job, locale),
                          ]
                        : []
                }
                evalSlot={
                    opts && showFactoryEvalPanel() ? (
                        <div className="factory-sketch-bar-eval">
                            <FactoryEvalPanel
                                opts={opts}
                                locale={locale}
                                busy={busy}
                                labels={evalLabels}
                                onJobComplete={(job, meta) => void onEvalJobComplete(job, meta)}
                                setBusy={setBusy}
                            />
                        </div>
                    ) : undefined
                }
            />

            <div className={`factory-workspace min-h-0 flex-1 ${sourceCollapsed ? "factory-workspace-source-collapsed" : ""}`}>
                <aside className="factory-source-rail">
                    <header className="factory-pane-header">
                        <span className="factory-pane-title">{messages.factorySourceSketch}</span>
                        <div className="factory-source-rail-actions">
                            {sourceName && <span className="factory-pane-meta">{sourceName}</span>}
                            <button
                                type="button"
                                className="factory-source-collapse-btn shinrai-btn shinrai-btn-ghost text-xs"
                                onClick={() => setSourceCollapsed(true)}
                                aria-label={messages.factoryHideSource}
                            >
                                {messages.factoryHideSource}
                            </button>
                        </div>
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
                        ) : sourceSample && !sourceBlob ? (
                            <div className="factory-source-empty">
                                <span className="factory-source-empty-icon" aria-hidden>
                                    ◫
                                </span>
                                <p className="text-sm">{messages.factorySampleCorpusHint}</p>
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
                        <FactoryProvenancePanel
                            notes={provenanceNotes}
                            locale={locale}
                            title={messages.factoryProvenanceTitle}
                            sourceLabel={messages.factoryProvenanceSource}
                            additionLabel={messages.factoryProvenanceAddition}
                            empty={messages.factoryProvenanceEmpty}
                        />
                    </div>
                </aside>

                <section className="factory-playground">
                    {sourceCollapsed ? (
                        <button
                            type="button"
                            className="factory-source-expand-btn shinrai-btn shinrai-btn-ghost text-xs"
                            onClick={() => setSourceCollapsed(false)}
                        >
                            {messages.factoryShowSource}
                        </button>
                    ) : null}
                    <header className="factory-viewport-header">
                        <div
                            role="tablist"
                            aria-label={messages.factoryDesignOutput}
                            className="factory-viewport-tabs"
                        >
                            <button
                                type="button"
                                role="tab"
                                aria-selected={outputTab === "viewport"}
                                className={`factory-viewport-tab ${outputTab === "viewport" ? "factory-viewport-tab-active" : ""}`}
                                onClick={() => setOutputTab("viewport")}
                            >
                                {messages.factoryTabViewport}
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
                        {showManufacturingExports && job?.id && opts ? (
                            <div className="factory-viewport-export-actions flex gap-1">
                                {job.step_available ? (
                                    <button
                                        type="button"
                                        className="shinrai-btn shinrai-btn-ghost text-xs"
                                        onClick={() =>
                                            void downloadExport(factoryStepUrl(opts, job.id), "model.step")
                                        }
                                    >
                                        {messages.factoryExportStep}
                                    </button>
                                ) : null}
                                {job.dxf_available ? (
                                    <button
                                        type="button"
                                        className="shinrai-btn shinrai-btn-ghost text-xs"
                                        onClick={() =>
                                            void downloadExport(factoryDxfUrl(opts, job.id), "profile.dxf")
                                        }
                                    >
                                        {messages.factoryExportDxf}
                                    </button>
                                ) : null}
                                <button
                                    type="button"
                                    className="shinrai-btn shinrai-btn-ghost text-xs"
                                    onClick={() =>
                                        void downloadExport(factoryCadqueryUrl(opts, job.id), "build.py")
                                    }
                                >
                                    {messages.factoryExportCadquery}
                                </button>
                            </div>
                        ) : null}
                    </header>

                    <div className="factory-viewport-body factory-playground-body">
                        {outputTab === "viewport" && envelope ? (
                            <FactoryReviewPanels
                                envelope={envelope}
                                labels={reviewLabels}
                                busy={busy}
                                warnings={validationWarnings}
                                toleranceRows={toleranceReviewRows}
                                onElementAction={handleElementAction}
                                onElementModify={handleElementModify}
                                onValidate={handleValidateJob}
                            />
                        ) : null}
                        {outputTab === "viewport" ? (
                            showClarifyPanel ? (
                                <div
                                    className={[
                                        "factory-viewport-clarify-stack",
                                        Array.isArray((job?.ir as { features?: unknown[] } | null)?.features) &&
                                        ((job?.ir as { features?: unknown[] }).features?.length ?? 0) > 2
                                            ? "has-many-holes"
                                            : "",
                                    ]
                                        .filter(Boolean)
                                        .join(" ")}
                                >
                                    <FactoryCadViewport
                                        modelData={stlData}
                                        format="stl"
                                        empty={busy ? messages.factoryProcessing : messages.factoryEmptyViewport}
                                        draft={job?.status !== "ready"}
                                        draftLabel={messages.factoryPreviewDraft}
                                        controlsHint={messages.factoryCadControls}
                                        viewLabels={{
                                            iso: messages.factoryViewIso,
                                            top: messages.factoryViewTop,
                                            front: messages.factoryViewFront,
                                            right: messages.factoryViewRight,
                                        }}
                                    />
                                    <FactoryClarifyPanel
                                        ir={job.ir!}
                                        clarify={job.clarify ?? []}
                                        locale={locale}
                                        busy={busy}
                                        parts={job.part_catalog}
                                        selectedPartId={job.selected_part_id}
                                        labels={clarifyLabels}
                                        onSubmit={(ir) => void submitClarify(ir)}
                                        onSelectPart={(partId) => void selectPart(partId)}
                                        onSplitParts={() => void splitParts()}
                                    />
                                </div>
                            ) : (
                                <div className="factory-viewport-render-stack">
                                    <FactoryCadViewport
                                        modelData={stlData}
                                        format="stl"
                                        empty={busy ? messages.factoryProcessing : messages.factoryEmptyViewport}
                                        controlsHint={messages.factoryCadControls}
                                        viewLabels={{
                                            iso: messages.factoryViewIso,
                                            top: messages.factoryViewTop,
                                            front: messages.factoryViewFront,
                                            right: messages.factoryViewRight,
                                        }}
                                    />
                                    {showTolerance && job?.tolerance ? (
                                        <FactoryToleranceTable rows={job.tolerance} labels={toleranceLabels} />
                                    ) : null}
                                </div>
                            )
                        ) : outputTab === "mesh" && showMesh ? (
                            <FactoryCadViewport
                                modelUrl={meshBlob}
                                format="glb"
                                empty={messages.factoryMeshEmpty}
                                controlsHint={messages.factoryMeshHint}
                                viewLabels={{
                                    iso: messages.factoryViewIso,
                                    top: messages.factoryViewTop,
                                    front: messages.factoryViewFront,
                                    right: messages.factoryViewRight,
                                }}
                            />
                        ) : (
                            <div className="factory-viewport-script">
                                <pre>{scad || messages.factoryScadPlaceholder}</pre>
                            </div>
                        )}
                    </div>
                </section>
            </div>
            <SketchPipelineDock messages={messages} locale={locale} />
        </div>
    );
}
