"use client";

import Link from "next/link";
import { FileDocViewer } from "@/components/files/FileDocViewer";
import {
    Upload, FileImage, FolderOpen, Link2, Pencil, Layers, Play,
    Download, Box, FileCode2, Table2, Send, Sparkles, Languages, Activity,
} from "lucide-react";
import { productPath } from "@/lib/product-routes";
import { FactoryClarifyPanel } from "@/components/factory/FactoryClarifyPanel";
import { FactoryReviewPanels } from "@/components/factory/FactoryReviewPanels";
import { FactoryProvenancePanel } from "@/components/factory/FactoryProvenancePanel";
import { SketchPipelineDock } from "@/components/factory/SketchPipelineDock";
import { FactoryCadViewport } from "@/components/factory/FactoryCadViewport";
import { FactorySpecPanel } from "@/components/factory/FactorySpecPanel";
import { FactoryToleranceTable } from "@/components/factory/FactoryToleranceTable";
import { factoryPageText, factoryText } from "@/lib/factoryWorkflow";
import { useApp } from "@/lib/app-context";

/** HITL v2 review layer (hitl-v2-design §7) — strangler flag, default off. */
function factoryHitlEnabled(): boolean {
    return process.env.NEXT_PUBLIC_SHINRAI_FACTORY_HITL === "1";
}

/** Engineering Trace debug cockpit (ADR-0007) — same strangler pattern. */
function factoryTraceEnabled(): boolean {
    return process.env.NEXT_PUBLIC_SHINRAI_FACTORY_TRACE === "1";
}

/* INSPECTOR:BEGIN — temporary developer surface, stripped by ops/remove-inspector.sh */
import { PipelineFlow } from "@/components/inspector/PipelineFlow";

function inspectorEnabled(): boolean {
    return process.env.NEXT_PUBLIC_SHINRAI_FACTORY_INSPECTOR === "1";
}
/* INSPECTOR:END */
import {
    createFactoryJob,
    createFactoryJobFromFile,
    createFactoryJobFromSample,
    createFactoryJobFromCorpus,
    listFactoryCorpus,
    instructFactoryJob,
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

type OutputTab = "viewport" | "mesh" | "script" | "tolerances";

function modelWarning(errors: string[] | undefined, previewUnavailable: string): string | null {
    const hit = errors?.find((e) => e.startsWith("preview_unavailable:"));
    if (!hit) return null;
    return previewUnavailable;
}

function factoryUserError(err: unknown, fallback: string, serviceUnavailable: string): string {
    if (err instanceof Error) {
        // Only the dedicated poll-exhausted signal means "CAD stack down".
        // Generic fetch failures often wrap verify/clarify/proxy 502 bodies.
        if (err.message === "factory_service_unavailable") {
            return serviceUnavailable;
        }
        if (/failed to fetch|load failed|networkerror|network request failed/i.test(err.message)) {
            return fallback;
        }
        return err.message || fallback;
    }
    if (err && typeof err === "object") {
        const body = err as {
            error?: unknown;
            message?: unknown;
            detail?: unknown;
            clarify?: Array<{ message_en?: string; message_ja?: string; code?: string }>;
            errors?: string[];
            status?: string;
        };
        if (Array.isArray(body.errors) && body.errors.length > 0) {
            const joined = body.errors.filter(Boolean).join("; ");
            if (/worker_restarted|unavailable|econnrefused|enotfound/i.test(joined)) {
                return serviceUnavailable;
            }
            return joined || fallback;
        }
        if (Array.isArray(body.clarify) && body.clarify.length > 0) {
            const text = body.clarify
                .map((c) => c.message_en || c.code || "")
                .filter(Boolean)
                .join("; ");
            if (text) return text;
        }
        if (typeof body.message === "string" && body.message.trim()) return body.message;
        if (typeof body.detail === "string" && body.detail.trim()) return body.detail;
        // Job JSON from poll — never call this "Upload failed"; upload already landed.
        if (body.status === "needs_clarify") {
            if (Array.isArray(body.clarify) && body.clarify.length > 0) {
                const text = body.clarify
                    .map((c) => c.message_en || c.code || "")
                    .filter(Boolean)
                    .join("; ");
                if (text) return text;
            }
            return "Needs review";
        }
        if (body.status === "failed") {
            return Array.isArray(body.errors) && body.errors.length
                ? body.errors.filter(Boolean).join("; ")
                : fallback;
        }
        if (body.status === "ready") {
            return "";
        }
        const code = typeof body.error === "string" ? body.error : "";
        // Proxy 502s used to always say "service unavailable" even when CAD was up
        // and verify/clarify rejected the IR — never use the reconnect banner here.
        if (code === "factory_failed" || code === "source_preview_failed") {
            return fallback;
        }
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
    if (!job) return false;
    // Terminal clarify must win even when IR is thin — otherwise the UI shows
    // "Failed / Upload failed" for honest needs_clarify geometry reviews.
    if (job.status === "needs_clarify" || job.status === "proposed") return true;
    if (hasHardClarifyBlockers(job)) return true;
    if (!job.ir) return false;
    return isVisionDegraded(job);
}

function irHasDrawableGeometry(job: FactoryJob | null): boolean {
    if (!job?.ir || typeof job.ir !== "object") return false;
    const ir = job.ir as Record<string, unknown>;
    const ents = Array.isArray(ir.entities) ? ir.entities : [];
    const ops = Array.isArray(ir.ops) ? ir.ops : [];
    const feats = Array.isArray(ir.features) ? ir.features : [];
    const holes = feats.filter((f) => f && typeof f === "object" && (f as { kind?: string }).kind === "hole");
    const meta = ir.metadata && typeof ir.metadata === "object" ? (ir.metadata as Record<string, unknown>) : {};
    return Boolean(ents.length && ops.length) || Boolean(meta.ocr_bolt_repair && holes.length >= 2);
}

function shouldShow3dPreview(job: FactoryJob | null): boolean {
    if (!job) return false;
    if (job.status === "ready") return true;
    // Degraded vision used to hide 3D even after OCR bolt repair landed geometry.
    if (isClarifyJob(job) && !hasHardClarifyBlockers(job) && irHasDrawableGeometry(job)) return true;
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

function clarifyFailureNote(job: FactoryJob | null, locale: string, fallback: string): string | null {
    if (!job) return null;
    const blockers = (job.blocking_clarify_codes || []).filter(Boolean);
    if (blockers.length) {
        const issues = (job.verify_report?.issues || []).filter((i) => blockers.includes(i.code));
        if (issues.length) {
            return issues
                .map((i) => (locale === "ja" && i.message_ja ? i.message_ja : i.message_en) || i.code)
                .filter(Boolean)
                .join("; ");
        }
        return blockers.join("; ");
    }
    const clarify = (job.clarify || [])
        .map((c) => (locale === "ja" && c.message_ja ? c.message_ja : c.message_en) || c.code)
        .filter(Boolean);
    if (clarify.length) return clarify.join("; ");
    if (!job.ir || typeof job.ir !== "object") return fallback;
    const meta = (job.ir as Record<string, unknown>).metadata;
    if (!meta || typeof meta !== "object") return null;
    const errors = (meta as Record<string, unknown>).vision_errors;
    if (Array.isArray(errors) && errors.some((e) => String(e).trim())) {
        return errors.map(String).join("; ");
    }
    // vision_degraded + real bolt/disk geometry ≠ "OCR could not infer geometry"
    if ((meta as Record<string, unknown>).vision_degraded) {
        if ((meta as Record<string, unknown>).ocr_bolt_repair || irHasDrawableGeometry(job)) {
            return locale === "ja"
                ? "ビジョン確信度が低めです — 外径・板厚・穴位置を確認してから Generate してください。"
                : "Vision confidence is low — confirm OD, thickness, and hole layout, then Generate.";
        }
        return fallback;
    }
    if (job.status === "needs_clarify" || job.status === "proposed") {
        return locale === "ja"
            ? "確認が必要です — Review で寸法を確認して Generate してください。"
            : "Needs review — confirm dimensions in Review, then Generate.";
    }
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
    const { session, messages, product, locale, setLocale } = useApp();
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
                setError(clarifyFailureNote(result, locale, messages.factoryVisionFailed));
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
            locale,
            messages.factoryVisionFailed,
            opts,
            setMeshUrl,
            setStlDataFromBuffer,
        ],
    );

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

    const hydrateJob = useCallback(
        async (jobId: string, meta?: { sourceName?: string | null }) => {
            if (!opts) return;
            setBusy(true);
            setError(null);
            const src = meta?.sourceName ?? null;
            const startedRef = { t: Date.now() };
            const pipelineCb = pipelineCallbacks(src, startedRef);
            try {
                let result = await fetchFactoryJob(opts, jobId);
                if (!["ready", "failed", "needs_clarify", "proposed"].includes(result.status)) {
                    publishSketchPipelineStart(result.id, src);
                    setPipelineStage(pipelineStageFromStatus(result.status));
                    result = await waitForFactoryJob(opts, jobId, pipelineCb);
                    publishSketchPipelineEnd(result, Date.now() - startedRef.t, src);
                    setPipelineStage(result.status);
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
                // Upload already created this job — never say "Upload failed" on hydrate.
                try {
                    const recovered = await fetchFactoryJob(opts, jobId);
                    if (["ready", "failed", "needs_clarify", "proposed"].includes(recovered.status)) {
                        publishSketchPipelineEnd(recovered, Date.now() - startedRef.t, src);
                        setPipelineStage(recovered.status);
                        await applyJobResult(recovered);
                        return;
                    }
                } catch {
                    /* fall through */
                }
                setError(factoryUserError(err, messages.factoryVisionFailed, messages.factoryServiceUnavailable));
            } finally {
                setBusy(false);
            }
        },
        [
            applyJobResult,
            messages.factoryServiceUnavailable,
            messages.factoryVisionFailed,
            opts,
            pipelineCallbacks,
            setSourceUrl,
        ],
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

    // Restore the last job ONCE, on mount. The `!job?.id` guard alone is not a
    // mount check: every new run calls resetOutput() -> setJob(null), which made
    // this effect re-fire and re-hydrate the PREVIOUS job (its source image, scad
    // and STL) concurrently with the run that was just started. Whichever fetch
    // settled last won, so the source rail kept showing the drawing before it.
    const restoredLastJobRef = useRef(false);
    useEffect(() => {
        if (product !== "factory" || linkedCaseId || !opts) return;
        if (restoredLastJobRef.current) return;
        restoredLastJobRef.current = true;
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

    const handleJobError = useCallback(
        async (body: FactoryJob) => {
            setJob(body);
            if (isClarifyJob(body)) {
                setError(clarifyFailureNote(body, locale, messages.factoryVisionFailed));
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
            messages.factoryVisionFailed,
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
            let acceptedJobId: string | null = null;
            const pipelineCb = pipelineCallbacks(file.name, startedRef);
            const trackedCb: FactoryJobPollCallbacks = {
                onAccepted: (j) => {
                    acceptedJobId = j.id;
                    pipelineCb.onAccepted?.(j);
                },
                onProgress: pipelineCb.onProgress,
            };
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
                const result = await createFactoryJob(opts, file, trackedCb);
                publishSketchPipelineEnd(result, Date.now() - startedRef.t, file.name);
                setPipelineStage(result.status);
                if (result.status === "failed" && !isClarifyJob(result)) {
                    await handleJobError(result);
                } else {
                    await applyJobResult(result);
                }
            } catch (err) {
                if (err && typeof err === "object" && "id" in err) {
                    const body = err as FactoryJob;
                    publishSketchPipelineEnd(body, Date.now() - startedRef.t, file.name);
                    setPipelineStage(body.status);
                    await handleJobError(body);
                } else if (acceptedJobId) {
                    // Upload already accepted — poll flakes must not say "Upload failed".
                    await hydrateJob(acceptedJobId, { sourceName: file.name });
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
            hydrateJob,
            messages.factoryServiceUnavailable,
            messages.factoryUploadFailed,
            messages.factoryVisionFailed,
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
        // Drop the previous drawing's preview up front. Every exit path below
        // reloads it for THIS job, and an empty rail under the "processing"
        // overlay is honest where the previous drawing is actively misleading.
        setSourceUrl(null);
        const meta = corpusCatalog.find((d) => d.slug === selectedCorpusSlug);
        setSourceName(meta?.filename ?? selectedCorpusSlug);
        setBusy(true);
        const startedRef = { t: Date.now() };
        const src = meta?.filename ?? selectedCorpusSlug;
        const pipelineCb = pipelineCallbacks(src, startedRef);
        publishSketchPipelineStart("…", src);
        setPipelineStage("accepted");
        // The rail must show THIS drawing on EVERY outcome — ready, needs_clarify
        // AND failed. The failed branch used to skip it, so a hard pipeline error
        // left the previously-run drawing on screen indefinitely.
        const loadSource = async (jobId: string | undefined) => {
            if (!jobId) return;
            try {
                const blob = await fetchFactoryJobSource(opts, jobId);
                setSourceKind(blob.type === "application/pdf" ? "pdf" : "image");
                setSourceUrl(URL.createObjectURL(blob));
            } catch {
                /* source preview optional */
            }
        };
        try {
            const result = await createFactoryJobFromCorpus(opts, selectedCorpusSlug, pipelineCb);
            publishSketchPipelineEnd(result, Date.now() - startedRef.t, src);
            setPipelineStage(result.status);
            await loadSource(result.id);
            await applyJobResult(result);
        } catch (err) {
            const body = err as FactoryJob;
            if (body?.id) {
                publishSketchPipelineEnd(body, Date.now() - startedRef.t, src);
                setPipelineStage(body.status);
            }
            await loadSource(body?.id);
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
        setSourceUrl,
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
        setBusy(true);
        try {
            const result = await validateFactoryJob(opts, job.id);
            setEnvelope((prev) => (prev ? { ...prev, validation: result.validation } : prev));
            // Validation generated CAD server-side — refresh the job so the viewport,
            // pipeline dock and manufacturing exports reflect the now-ready state.
            const refreshed = await fetchFactoryJob(opts, job.id);
            await applyJobResult(refreshed);
        } catch (err) {
            setError(err instanceof Error ? err.message : String((err as { detail?: string })?.detail ?? err));
        } finally {
            setBusy(false);
        }
    }, [opts, job?.id, applyJobResult]);

    const [copilotText, setCopilotText] = useState("");
    const submitCopilot = useCallback(async () => {
        if (!opts || !job?.id || !copilotText.trim() || busy) return;
        const text = copilotText.trim();
        setCopilotText("");
        setBusy(true);
        try {
            const result = await instructFactoryJob(opts, job.id, text);
            if ("id" in result) {
                await applyJobResult(result);
            } else if (result.status === "confirm_required" || result.status === "unhandled") {
                setModelNote((locale === "ja" ? result.message_ja : result.message_en) || result.message_en || null);
            } else if (result.status === "error") {
                setError(result.message_en || messages.factorySampleFailed);
            }
        } catch (err) {
            const body = err as FactoryJob & { detail?: string };
            setError(body?.errors?.join("; ") || body?.detail || factoryUserError(err, messages.factorySampleFailed, messages.factoryServiceUnavailable));
        } finally {
            setBusy(false);
        }
    }, [opts, job?.id, copilotText, busy, applyJobResult, messages.factorySampleFailed, messages.factoryServiceUnavailable]);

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
            relationships: factoryText(locale, { en: "Relationships", ja: "関係" }),
            mfgFeatures: factoryText(locale, { en: "Manufacturing features", ja: "加工フィーチャ" }),
            specification: factoryText(locale, { en: "Specification", ja: "仕様" }),
            tolerances: factoryText(locale, { en: "Tolerances", ja: "公差" }),
            ocrText: factoryText(locale, { en: "OCR text", ja: "OCRテキスト" }),
            linkedDims: factoryText(locale, { en: "linked", ja: "関連寸法" }),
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
            modeDisk: messages.factoryClarifyModeDisk,
            modeRevolve: messages.factoryClarifyModeRevolve,
            modeExtrude: messages.factoryClarifyModeExtrude,
            diameter: messages.factoryClarifyDiameter,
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

    const cockpitState: "busy" | "clarify" | "ready" | "validated" = busy
        ? "busy"
        : envelope?.validation.state === "validated"
          ? "validated"
          : isClarifyJob(job)
            ? "clarify"
            : "ready";
    const cockpitStateCfg = {
        busy: { cls: "border-sky-200 bg-sky-50 text-sky-700", label: statusText || messages.factoryProcessing },
        clarify: { cls: "border-amber-200 bg-amber-50 text-amber-800", label: statusText || (locale === "ja" ? "確認が必要" : "operator input needed") },
        ready: { cls: "border-slate-200 bg-slate-50 text-slate-700", label: statusText || (locale === "ja" ? "レビュー待ち" : "awaiting review") },
        validated: { cls: "border-emerald-200 bg-emerald-50 text-emerald-700", label: locale === "ja" ? "検証済み · 出力可" : "validated · exports unlocked" },
    }[cockpitState];

    const pipelineStages: Array<{ key: string; label: string }> = [
        { key: "extracting", label: factoryText(locale, { en: "OCR · document read", ja: "OCR · 図面読取" }) },
        { key: "extracting2", label: factoryText(locale, { en: "Vision · geometry + features", ja: "ビジョン · 形状・特徴" }) },
        { key: "review", label: factoryText(locale, { en: "Operator review", ja: "オペレーターレビュー" }) },
        { key: "validated", label: factoryText(locale, { en: "CAD synthesis · STEP + STL", ja: "CAD生成 · STEP + STL" }) },
        { key: "approvals", label: factoryText(locale, { en: "Hanko in Approvals", ja: "承認で押印" }) },
    ];
    const stageIndex = busy ? 1 : envelope?.validation.state === "validated" ? 3 : job?.ir ? 2 : 0;

    return (
        <div className="factory-cockpit flex h-full min-h-0 flex-col overflow-y-auto pb-4">
            {/* [A] TOOLBAR */}
            <div className="mb-4 flex flex-wrap items-center gap-2 rounded-2xl border border-slate-200/70 bg-white/85 px-3 py-2 shadow-sm backdrop-blur">
                <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white shadow-sm hover:bg-indigo-700">
                    <Upload className="h-3.5 w-3.5" /> {messages.factoryUploadSketch}
                    <input type="file" accept="image/png,image/jpeg,image/webp,application/pdf,.pdf" hidden disabled={busy || !opts}
                        onChange={(e) => { void handleFile(e.target.files?.[0] ?? null); e.target.value = ""; }} />
                </label>

                {sampleOptions.length > 0 && (
                    <div className="inline-flex items-center overflow-hidden rounded-lg border border-slate-200 bg-white text-xs">
                        <Sparkles className="ml-2 h-3.5 w-3.5 text-indigo-500" />
                        <select className="max-w-[9rem] bg-transparent px-1.5 py-1.5 text-slate-700 outline-none"
                            value={selectedSampleId} disabled={busy || !opts} onChange={(e) => setSelectedSampleId(e.target.value)}>
                            {sampleOptions.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
                        </select>
                        <button type="button" disabled={busy || !opts || !selectedSampleId} onClick={() => void runSample()}
                            className="border-l border-slate-200 px-2 py-1.5 font-medium text-indigo-700 hover:bg-indigo-50 disabled:opacity-50">
                            {messages.factorySampleIr}
                        </button>
                    </div>
                )}

                {corpusOptions.length > 0 && (
                    <div className="inline-flex items-center overflow-hidden rounded-lg border border-slate-200 bg-white text-xs">
                        <FolderOpen className="ml-2 h-3.5 w-3.5 text-indigo-500" />
                        <select className="max-w-[11rem] bg-transparent px-1.5 py-1.5 text-slate-700 outline-none"
                            value={selectedCorpusSlug} disabled={busy || !opts} onChange={(e) => setSelectedCorpusSlug(e.target.value)}
                            title={factoryText(locale, { en: "Customer drawing", ja: "顧客図面" })}>
                            {["easy", "standard", "complex", "guide", "unknown"].map((tier) => {
                                const group = corpusOptions.filter((o) => o.tier === tier);
                                if (!group.length) return null;
                                return <optgroup key={tier} label={`${tier} (${group.length})`}>
                                    {group.map((o) => <option key={o.slug} value={o.slug}>{o.label}</option>)}
                                </optgroup>;
                            })}
                        </select>
                        <button type="button" disabled={busy || !opts || !selectedCorpusSlug} onClick={() => void runCorpus()}
                            className="border-l border-slate-200 px-2 py-1.5 font-medium text-indigo-700 hover:bg-indigo-50 disabled:opacity-50">
                            {factoryText(locale, { en: "Run drawing", ja: "図面を実行" })}
                        </button>
                    </div>
                )}

                <div className="mx-1 h-5 w-px bg-slate-200" />
                <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium ${cockpitStateCfg.cls}`}>
                    <span className="h-1.5 w-1.5 rounded-full bg-current" /> {cockpitStateCfg.label}
                </span>

                {linkedCaseId && (
                    <Link href={productPath("factory", `cases/${linkedCaseId}`)}
                        className="inline-flex items-center gap-1.5 rounded-full border border-indigo-200 bg-white px-2.5 py-1 text-[11px] text-indigo-700 hover:bg-indigo-50">
                        <Link2 className="h-3 w-3" /> {linkedCaseId}
                    </Link>
                )}

                {Boolean(job?.status === "ready" && job.ir) && (
                    <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-slate-200 bg-white px-2.5 py-1 text-[11px] text-slate-600 hover:bg-slate-50">
                        <input type="checkbox" checked={showClarify} onChange={() => setShowClarify((v) => !v)} className="h-3 w-3 accent-indigo-600" disabled={busy} />
                        <Pencil className="h-3 w-3" /> {messages.factoryEditDimensions}
                    </label>
                )}

                <div className="ml-auto flex items-center gap-2 text-[11px] text-slate-500">
                    {sourceName && <><FileImage className="h-3.5 w-3.5 text-slate-400" /><span className="max-w-[12rem] truncate font-medium text-slate-700" title={sourceName}>{sourceName}</span></>}
                    {sourcePageCount > 0 && <><span className="text-slate-300">·</span><span>{sourcePageCount} pg</span></>}
                    <button onClick={() => setLocale(locale === "en" ? "ja" : "en")}
                        className="ml-1 inline-flex items-center gap-1 rounded-full border border-slate-200 bg-white px-2 py-0.5 hover:bg-slate-50">
                        <Languages className="h-3 w-3" /> {locale === "en" ? "EN" : "日本語"}
                    </button>
                </div>
            </div>

            {(error && isClarifyJob(job)) || (error && !isClarifyJob(job)) || (modelNote && !error) ? (
                <div className="mb-3">
                    {error && isClarifyJob(job) && (
                        <p className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">{error}</p>
                    )}
                    {error && !isClarifyJob(job) && (
                        <p className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">{error}</p>
                    )}
                    {modelNote && !error && <p className="rounded-lg border border-indigo-200 bg-indigo-50 px-3 py-2 text-xs text-indigo-700">{modelNote}</p>}
                </div>
            ) : null}

            <div className="grid grid-cols-12 gap-4">
                {/* [B] SOURCE RAIL */}
                <section className="col-span-12 space-y-3 lg:col-span-4">
                    <div className="overflow-hidden rounded-2xl border border-slate-200/70 bg-white/90 shadow-sm">
                        <div className="flex items-center justify-between border-b border-slate-100 px-3 py-2 text-[11px] font-medium uppercase tracking-wider text-slate-500">
                            <span>{messages.factorySourceSketch}</span>
                        </div>
                        <div className="relative min-h-[240px] bg-[#fafaf7]">
                            {sourceKind === "pdf" && sourcePages.length > 0 ? (
                                <div className="max-h-[60vh] space-y-2 overflow-auto p-2">
                                    {sourcePages.map((page) => (
                                        <figure key={page.page} className="overflow-hidden rounded-lg border border-slate-200 bg-white">
                                            {/* eslint-disable-next-line @next/next/no-img-element */}
                                            <img src={page.dataUrl} alt={`${messages.factorySourceSketch} ${page.page}`} className="w-full" />
                                        </figure>
                                    ))}
                                    {sourcePagesTruncated && <p className="px-1 text-[10px] text-slate-400">{factoryPageText(locale, "sketch", "pagesTruncated", { shown: String(sourcePages.length), total: String(sourcePageCount) })}</p>}
                                </div>
                            ) : sourceBlob ? (
                                sourceKind === "pdf" ? (
                                    /* Our own pdf.js viewer, not <object type="application/pdf">:
                                       that hands the file to the browser's PDF plugin, and this
                                       app renders everything itself. */
                                    <div className="h-[50vh] w-full">
                                        <FileDocViewer url={sourceBlob} name={messages.factorySourceSketch} />
                                    </div>
                                ) : (
                                    /* eslint-disable-next-line @next/next/no-img-element */
                                    <img src={sourceBlob} alt={messages.factorySourceSketch} className="max-h-[60vh] w-full object-contain" />
                                )
                            ) : (
                                <div className="grid min-h-[240px] place-items-center p-6 text-center text-sm text-slate-400">
                                    <div><div className="mb-1 text-2xl">✎</div>{sourceSample ? messages.factorySampleCorpusHint : messages.factoryDropHint}</div>
                                </div>
                            )}
                            {busy && <div className="absolute inset-0 grid place-items-center bg-white/60 text-xs font-medium text-slate-600">{messages.factoryProcessing}</div>}
                        </div>
                    </div>

                    {job?.spec_text && <FactorySpecPanel spec={job.spec_text} locale={locale} title={messages.factorySpecTitle} hint={messages.factorySpecHint} />}
                    <FactoryProvenancePanel notes={provenanceNotes} locale={locale} title={messages.factoryProvenanceTitle}
                        sourceLabel={messages.factoryProvenanceSource} additionLabel={messages.factoryProvenanceAddition} empty={messages.factoryProvenanceEmpty} />
                </section>

                {/* [D] OUTPUT + [C] REVIEW */}
                <section className="col-span-12 space-y-3 lg:col-span-8">
                    <div className="overflow-hidden rounded-2xl border border-slate-200/70 bg-white/90 shadow-sm">
                        <div className="flex items-center gap-1 border-b border-slate-100 bg-white/80 px-2 py-1.5">
                            <OutTabBtn active={outputTab === "viewport"} onClick={() => setOutputTab("viewport")} icon={<Box className="h-3.5 w-3.5" />}>{messages.factoryTabViewport}</OutTabBtn>
                            {showMesh && <OutTabBtn active={outputTab === "mesh"} onClick={() => setOutputTab("mesh")} icon={<Layers className="h-3.5 w-3.5" />}>{messages.factoryTabMesh}</OutTabBtn>}
                            <OutTabBtn active={outputTab === "script"} onClick={() => setOutputTab("script")} icon={<FileCode2 className="h-3.5 w-3.5" />}>{messages.factoryTabScript}</OutTabBtn>
                            {showTolerance && <OutTabBtn active={outputTab === "tolerances"} onClick={() => setOutputTab("tolerances")} icon={<Table2 className="h-3.5 w-3.5" />}>{factoryText(locale, { en: "Tolerances", ja: "公差" })}</OutTabBtn>}
                            <div className="ml-auto flex items-center gap-1 pr-1">
                                {outputTab === "script" && (
                                    <button type="button" className="rounded-md border border-slate-200 bg-white px-2 py-0.5 text-[11px] text-slate-600 hover:bg-slate-50 disabled:opacity-50" disabled={!scad && !job?.id} onClick={() => void copyScad()}>
                                        {copied ? messages.factoryCopied : messages.factoryCopyScad}
                                    </button>
                                )}
                            </div>
                        </div>
                        <div className="relative min-h-[220px]">
                            {outputTab === "viewport" ? (
                                <FactoryCadViewport modelData={stlData} format="stl"
                                    empty={busy ? messages.factoryProcessing : messages.factoryEmptyViewport}
                                    draft={job?.status !== "ready"} draftLabel={messages.factoryPreviewDraft} controlsHint={messages.factoryCadControls}
                                    viewLabels={{ iso: messages.factoryViewIso, top: messages.factoryViewTop, front: messages.factoryViewFront, right: messages.factoryViewRight }} />
                            ) : outputTab === "mesh" && showMesh ? (
                                <FactoryCadViewport modelUrl={meshBlob} format="glb" empty={messages.factoryMeshEmpty} controlsHint={messages.factoryMeshHint}
                                    viewLabels={{ iso: messages.factoryViewIso, top: messages.factoryViewTop, front: messages.factoryViewFront, right: messages.factoryViewRight }} />
                            ) : outputTab === "tolerances" && showTolerance && job?.tolerance ? (
                                <div className="p-3"><FactoryToleranceTable rows={job.tolerance} labels={toleranceLabels} /></div>
                            ) : (
                                <div className="max-h-[40vh] overflow-auto p-3"><pre className="font-mono text-[11px] leading-relaxed text-slate-700">{scad || messages.factoryScadPlaceholder}</pre></div>
                            )}
                        </div>
                    </div>

                    {/* [C] REVIEW — the 5-panel HITL workspace */}
                    {envelope ? (
                        <FactoryReviewPanels envelope={envelope} labels={reviewLabels} busy={busy} warnings={validationWarnings}
                            toleranceRows={toleranceReviewRows} onElementAction={handleElementAction} onElementModify={handleElementModify} onValidate={handleValidateJob} />
                    ) : showClarifyPanel ? (
                        <div className="rounded-2xl border border-slate-200/70 bg-white/90 p-3 shadow-sm">
                            <FactoryClarifyPanel ir={job.ir!} clarify={job.clarify ?? []} locale={locale} busy={busy}
                                parts={job.part_catalog} selectedPartId={job.selected_part_id} labels={clarifyLabels}
                                onSubmit={(ir) => void submitClarify(ir)} onSelectPart={(partId) => void selectPart(partId)} onSplitParts={() => void splitParts()} />
                        </div>
                    ) : (
                        <div className="rounded-2xl border border-dashed border-slate-200 bg-white/60 px-4 py-8 text-center text-sm text-slate-400">
                            {factoryText(locale, { en: "Run a drawing to begin engineering review.", ja: "図面を実行して技術レビューを開始します。" })}
                        </div>
                    )}

                    {/* [E] EXPORTS + [F] PIPELINE */}
                    <div className="grid grid-cols-12 items-start gap-3">
                        <div className={`col-span-12 rounded-2xl border p-3 shadow-sm md:col-span-7 ${showManufacturingExports ? "border-emerald-200 bg-emerald-50/40" : "border-slate-200/70 bg-white/70"}`}>
                            <div className="mb-2 flex items-center gap-2 text-[11px] font-medium uppercase tracking-wider text-slate-500">
                                <Download className="h-3.5 w-3.5" /> {factoryText(locale, { en: "Exports", ja: "出力" })}
                                {!showManufacturingExports
                                    ? <span className="rounded-full bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-500">{factoryText(locale, { en: "gated · validate first", ja: "検証後に解放" })}</span>
                                    : <span className="rounded-full bg-emerald-100 px-1.5 py-0.5 text-[10px] text-emerald-700">{factoryText(locale, { en: "validated · ready", ja: "検証済み · 準備完了" })}</span>}
                            </div>
                            <div className="flex flex-wrap gap-2">
                                {job?.step_available && (
                                    <button type="button" disabled={!showManufacturingExports || !opts || !job?.id} onClick={() => opts && job?.id && void downloadExport(factoryStepUrl(opts, job.id), "model.step")}
                                        className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium ${showManufacturingExports ? "border-slate-200 bg-white text-slate-700 hover:bg-slate-50" : "cursor-not-allowed border-slate-100 bg-slate-50 text-slate-400"}`}>
                                        <Download className="h-3 w-3" /> {messages.factoryExportStep}
                                    </button>
                                )}
                                {job?.dxf_available && (
                                    <button type="button" disabled={!showManufacturingExports || !opts || !job?.id} onClick={() => opts && job?.id && void downloadExport(factoryDxfUrl(opts, job.id), "profile.dxf")}
                                        className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium ${showManufacturingExports ? "border-slate-200 bg-white text-slate-700 hover:bg-slate-50" : "cursor-not-allowed border-slate-100 bg-slate-50 text-slate-400"}`}>
                                        <Download className="h-3 w-3" /> {messages.factoryExportDxf}
                                    </button>
                                )}
                                <button type="button" disabled={!showManufacturingExports || !opts || !job?.id} onClick={() => opts && job?.id && void downloadExport(factoryCadqueryUrl(opts, job.id), "build.py")}
                                    className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium ${showManufacturingExports ? "border-slate-200 bg-white text-slate-700 hover:bg-slate-50" : "cursor-not-allowed border-slate-100 bg-slate-50 text-slate-400"}`}>
                                    <Download className="h-3 w-3" /> {messages.factoryExportCadquery}
                                </button>
                                {/* Engineering Trace (ADR-0007) — where the first incorrect
                                    engineering assumption entered. Never gated on exports:
                                    a wrong model is exactly when you need the trace. */}
                                {factoryTraceEnabled() && job?.id && (
                                    <Link
                                        href={`${productPath(product, "sketch")}/${job.id}/trace`}
                                        className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                                    >
                                        <Activity className="h-3 w-3" />{" "}
                                        {factoryText(locale, { en: "Engineering trace", ja: "トレース" })}
                                    </Link>
                                )}
                            </div>
                        </div>

                        <div className="col-span-12 rounded-2xl border border-slate-200/70 bg-white/85 p-3 shadow-sm md:col-span-5 md:sticky md:top-2">
                            <div className="mb-2 flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wider text-slate-500">
                                <Play className="h-3.5 w-3.5" /> {factoryText(locale, { en: "Pipeline", ja: "パイプライン" })}
                            </div>
                            <ol className="space-y-1 text-[12px]">
                                {pipelineStages.map((s, i) => (
                                    <li key={s.key} className="flex items-center gap-2 text-slate-600">
                                        <span className={`h-1.5 w-1.5 rounded-full ${i < stageIndex ? "bg-emerald-500" : i === stageIndex ? "bg-indigo-500 animate-pulse" : "bg-slate-300"}`} />
                                        <span className={i <= stageIndex ? "text-slate-800" : ""}>{s.label}</span>
                                    </li>
                                ))}
                            </ol>
                        </div>
                    </div>

                    {/* [G] COPILOT */}
                    <div className="rounded-2xl border border-indigo-200 bg-gradient-to-r from-indigo-50 via-white to-sky-50 p-2 pl-3 shadow-[0_10px_40px_-20px_rgba(79,70,229,0.4)]">
                        <div className="flex items-center gap-2">
                            <Sparkles className="h-4 w-4 text-indigo-500" />
                            <input value={copilotText} onChange={(e) => setCopilotText(e.target.value)}
                                onKeyDown={(e) => { if (e.key === "Enter") void submitCopilot(); }}
                                disabled={busy || !job?.id}
                                className="flex-1 bg-transparent py-1.5 text-sm outline-none placeholder:text-slate-400 disabled:opacity-60"
                                placeholder={locale === "ja"
                                    ? "スケッチCopilot — 「板厚は3.2」「穴を全て検証」「M6タップ穴を40,20に追加」…"
                                    : "Sketch copilot — 'thickness is 3.2 not 2', 'verify all holes', 'add M6 tapped hole at 40,20'…"} />
                            <button type="button" onClick={() => void submitCopilot()} disabled={busy || !job?.id || !copilotText.trim()}
                                aria-label={locale === "ja" ? "送信" : "Send"}
                                className="grid h-8 w-8 place-items-center rounded-lg bg-indigo-600 text-white hover:bg-indigo-700 disabled:opacity-50">
                                <Send className="h-3.5 w-3.5" />
                            </button>
                        </div>
                    </div>
                </section>
            </div>
            <SketchPipelineDock messages={messages} locale={locale} />
            {/* INSPECTOR:BEGIN — temporary developer surface. This whole block is
                stripped by ops/remove-inspector.sh; nothing else in this file
                references the Inspector. Gated so it is absent unless opted in. */}
            {inspectorEnabled() && job?.id && (
                <div className="mt-4 space-y-3">
                    <PipelineFlow opts={opts} jobId={job.id} showDrawing={false} />
                </div>
            )}
            {/* INSPECTOR:END */}
        </div>
    );
}

function OutTabBtn({ active, onClick, icon, children }: { active: boolean; onClick: () => void; icon: React.ReactNode; children: React.ReactNode }) {
    return (
        <button type="button" onClick={onClick} className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-[11px] font-medium ${active ? "bg-indigo-600 text-white" : "text-slate-600 hover:bg-slate-100"}`}>
            {icon} {children}
        </button>
    );
}
