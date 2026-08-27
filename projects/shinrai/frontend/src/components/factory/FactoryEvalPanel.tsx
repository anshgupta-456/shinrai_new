"use client";

/**
 * FactoryEvalPanel — run Sketch pipeline on PDFs in the Factory Files library,
 * with bounded parallel jobs (default 8) and persisted status (localStorage).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import {
    createFactoryJobFromFile,
    listFiles,
    type ApiOptions,
    type FactoryJob,
    type FileRow,
} from "@/lib/coreClient";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

const STORAGE_KEY = "shinrai.factory.eval.v1";
/** Matches Core SHINRAI_AGENT_PARALLEL default. Factory VLM is still one slot. */
const EVAL_CONCURRENCY = 8;

type ManifestSample = {
    id: string;
    tier: string;
    filename: string;
    pages?: number;
};

type EvalRecord = {
    fileId: string;
    filename: string;
    tier: string;
    jobId?: string;
    status: "pending" | "running" | "ready" | "needs_clarify" | "failed";
    clarifyCodes?: string[];
    error?: string;
    updatedAt: string;
};

type Props = {
    opts: ApiOptions;
    locale: "en" | "ja";
    busy: boolean;
    labels: {
        title: string;
        hint: string;
        emptyFiles: string;
        openFiles: string;
        tier: string;
        name: string;
        status: string;
        run: string;
        runNext: string;
        runAll: string;
        running: string;
        summary: string;
        openSketch: string;
        pending: string;
        ready: string;
        clarify: string;
        failed: string;
    };
    onJobComplete: (job: FactoryJob, meta: { filename: string; fileId: string }) => void;
    setBusy: (v: boolean) => void;
};

function isPdfRow(row: FileRow): boolean {
    const name = row.name.trim();
    if (!name || name.startsWith(".")) return false;
    const lower = name.toLowerCase();
    if (!lower.endsWith(".pdf")) return false;
    return row.kind === "pdf" || lower.endsWith(".pdf");
}

function tierOf(filename: string, manifest: Map<string, string>): string {
    return manifest.get(filename) ?? manifest.get(filename.normalize("NFC")) ?? "—";
}

function loadEvalMap(): Record<string, EvalRecord> {
    if (typeof window === "undefined") return {};
    try {
        const raw = localStorage.getItem(STORAGE_KEY);
        return raw ? (JSON.parse(raw) as Record<string, EvalRecord>) : {};
    } catch {
        return {};
    }
}

function saveEvalMap(map: Record<string, EvalRecord>) {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(map));
}

function statusFromJob(job: FactoryJob): EvalRecord["status"] {
    if (job.status === "ready") return "ready";
    if (job.status === "needs_clarify") return "needs_clarify";
    return "failed";
}

export function FactoryEvalPanel({ opts, locale, busy, labels, onJobComplete, setBusy }: Props) {
    const [open, setOpen] = useState(false);
    const [pdfRows, setPdfRows] = useState<FileRow[]>([]);
    const [manifest, setManifest] = useState<Map<string, string>>(new Map());
    const [evalMap, setEvalMap] = useState<Record<string, EvalRecord>>({});
    const evalMapRef = useRef<Record<string, EvalRecord>>({});
    const [runningIdx, setRunningIdx] = useState<Set<number>>(new Set());
    const cancelRef = useRef(false);

    useEffect(() => {
        const loaded = loadEvalMap();
        evalMapRef.current = loaded;
        setEvalMap(loaded);
    }, []);

    useEffect(() => {
        void fetch("/factory/ai-test-manifest.json")
            .then((r) => (r.ok ? r.json() : null))
            .then((data: { samples?: ManifestSample[] } | null) => {
                if (!data?.samples) return;
                const m = new Map<string, string>();
                for (const s of data.samples) {
                    m.set(s.filename, s.tier);
                }
                setManifest(m);
            })
            .catch(() => {});
    }, []);

    const refreshFiles = useCallback(async () => {
        const all = await listFiles(opts);
        const pdfs = all.filter(isPdfRow);
        const byName = new Map<string, FileRow>();
        for (const row of pdfs) {
            byName.set(row.name, row);
        }
        let rows = [...byName.values()];
        if (manifest.size > 0) {
            rows = rows.filter((r) => manifest.has(r.name) || manifest.has(r.name.normalize("NFC")));
        }
        rows.sort((a, b) => a.name.localeCompare(b.name));
        setPdfRows(rows);
    }, [opts, manifest]);

    useEffect(() => {
        void refreshFiles().catch(() => setPdfRows([]));
    }, [refreshFiles]);

    useEffect(() => {
        if (manifest.size > 0) {
            void refreshFiles().catch(() => {});
        }
    }, [manifest, refreshFiles]);

    const rows = useMemo(() => {
        return pdfRows.map((row) => {
            const existing = evalMap[row.file_id];
            const tier = tierOf(row.name, manifest);
            return (
                existing ?? {
                    fileId: row.file_id,
                    filename: row.name,
                    tier,
                    status: "pending" as const,
                    updatedAt: "",
                }
            );
        });
    }, [pdfRows, evalMap, manifest]);

    const summary = useMemo(() => {
        const s = { pending: 0, ready: 0, needs_clarify: 0, failed: 0, running: 0 };
        for (const r of rows) {
            s[r.status] += 1;
        }
        return s;
    }, [rows]);

    const persist = useCallback((fileId: string, record: EvalRecord) => {
        const next = { ...evalMapRef.current, [fileId]: record };
        evalMapRef.current = next;
        setEvalMap(next);
        saveEvalMap(next);
    }, []);

    const runOne = useCallback(
        async (row: FileRow): Promise<FactoryJob | null> => {
            const tier = tierOf(row.name, manifest);
            const running: EvalRecord = {
                fileId: row.file_id,
                filename: row.name,
                tier,
                status: "running",
                updatedAt: new Date().toISOString(),
            };
            persist(row.file_id, running);
            try {
                const job = await createFactoryJobFromFile(opts, row.file_id, row.name);
                const record: EvalRecord = {
                    fileId: row.file_id,
                    filename: row.name,
                    tier,
                    jobId: job.id,
                    status: statusFromJob(job),
                    clarifyCodes: job.clarify?.map((c) => c.code),
                    error: job.errors?.join("; "),
                    updatedAt: new Date().toISOString(),
                };
                persist(row.file_id, record);
                onJobComplete(job, { filename: row.name, fileId: row.file_id });
                return job;
            } catch (err) {
                const body = err as FactoryJob;
                if (body?.id && body.status) {
                    const record: EvalRecord = {
                        fileId: row.file_id,
                        filename: row.name,
                        tier,
                        jobId: body.id,
                        status: statusFromJob(body),
                        clarifyCodes: body.clarify?.map((c) => c.code),
                        error: body.errors?.join("; "),
                        updatedAt: new Date().toISOString(),
                    };
                    persist(row.file_id, record);
                    onJobComplete(body, { filename: row.name, fileId: row.file_id });
                    return body;
                }
                const record: EvalRecord = {
                    fileId: row.file_id,
                    filename: row.name,
                    tier,
                    status: "failed",
                    error: err instanceof Error ? err.message : labels.failed,
                    updatedAt: new Date().toISOString(),
                };
                persist(row.file_id, record);
                return null;
            }
        },
        [labels.failed, manifest, onJobComplete, opts, persist],
    );

    const runQueue = useCallback(
        async (indices: number[]) => {
            if (!indices.length || busy) return;
            cancelRef.current = false;
            setBusy(true);
            let cursor = 0;
            const width = Math.min(EVAL_CONCURRENCY, indices.length);
            const workers = Array.from({ length: width }, async () => {
                for (;;) {
                    if (cancelRef.current) return;
                    const i = cursor;
                    cursor += 1;
                    if (i >= indices.length) return;
                    const idx = indices[i]!;
                    setRunningIdx((prev) => {
                        const next = new Set(prev);
                        next.add(idx);
                        return next;
                    });
                    const row = pdfRows[idx];
                    if (row) await runOne(row);
                    setRunningIdx((prev) => {
                        const next = new Set(prev);
                        next.delete(idx);
                        return next;
                    });
                }
            });
            await Promise.all(workers);
            setRunningIdx(new Set());
            setBusy(false);
        },
        [busy, pdfRows, runOne, setBusy],
    );

    const runNextPending = () => {
        const idx = rows.findIndex((r) => r.status === "pending" || r.status === "failed");
        if (idx >= 0) void runQueue([idx]);
    };

    const runAllPending = () => {
        const indices = rows
            .map((r, i) => ({ r, i }))
            .filter(({ r }) => r.status === "pending" || r.status === "failed")
            .map(({ i }) => i);
        void runQueue(indices);
    };

    const statusLabel = (st: EvalRecord["status"]) => {
        switch (st) {
            case "ready":
                return labels.ready;
            case "needs_clarify":
                return labels.clarify;
            case "failed":
                return labels.failed;
            case "running":
                return labels.running;
            default:
                return labels.pending;
        }
    };

    const statusClass = (st: EvalRecord["status"]) => {
        switch (st) {
            case "ready":
                return "factory-eval-status-ready";
            case "needs_clarify":
                return "factory-eval-status-clarify";
            case "failed":
                return "factory-eval-status-failed";
            case "running":
                return "factory-eval-status-running";
            default:
                return "factory-eval-status-pending";
        }
    };

    return (
        <div className="factory-eval-wrap">
            <button
                type="button"
                className="shinrai-btn shinrai-btn-ghost text-sm"
                onClick={() => setOpen((v) => !v)}
                aria-expanded={open}
            >
                {labels.title}
                {pdfRows.length > 0 && (
                    <span className="factory-eval-count">
                        {summary.ready}/{pdfRows.length} {labels.ready.toLowerCase()}
                    </span>
                )}
            </button>

            {open && (
                <section className="factory-eval-panel" aria-label={labels.title}>
                    <p className="factory-eval-hint">{labels.hint}</p>
                    {pdfRows.length === 0 ? (
                        <div className="factory-eval-empty">
                            <p>{labels.emptyFiles}</p>
                            <Link className="shinrai-btn shinrai-btn-primary text-sm" href="/factory/files">
                                {labels.openFiles}
                            </Link>
                        </div>
                    ) : (
                        <>
                            <div className="factory-eval-toolbar">
                                <span className="factory-eval-summary">
                                    {labels.summary}: {summary.ready} {labels.ready} · {summary.needs_clarify}{" "}
                                    {labels.clarify} · {summary.failed} {labels.failed} · {summary.pending}{" "}
                                    {labels.pending}
                                </span>
                                <button
                                    type="button"
                                    className="shinrai-btn shinrai-btn-ghost text-xs"
                                    disabled={busy}
                                    onClick={() => void refreshFiles()}
                                >
                                    ↻
                                </button>
                                <button
                                    type="button"
                                    className="shinrai-btn shinrai-btn-ghost text-xs"
                                    disabled={busy || summary.pending + summary.failed === 0}
                                    onClick={runNextPending}
                                >
                                    {labels.runNext}
                                </button>
                                <button
                                    type="button"
                                    className="shinrai-btn shinrai-btn-primary text-xs"
                                    disabled={busy || summary.pending + summary.failed === 0}
                                    onClick={runAllPending}
                                >
                                    {labels.runAll}
                                </button>
                                {busy && (
                                    <button
                                        type="button"
                                        className="shinrai-btn shinrai-btn-ghost text-xs"
                                        onClick={() => {
                                            cancelRef.current = true;
                                        }}
                                    >
                                        Stop
                                    </button>
                                )}
                            </div>
                            <div className="factory-eval-table-wrap">
                                <table className="factory-eval-table">
                                    <thead>
                                        <tr>
                                            <th>{labels.tier}</th>
                                            <th>{labels.name}</th>
                                            <th>{labels.status}</th>
                                            <th />
                                        </tr>
                                    </thead>
                                    <tbody>
                                        {rows.map((r, idx) => (
                                            <tr
                                                key={r.fileId}
                                                className={runningIdx.has(idx) ? "factory-eval-row-active" : ""}
                                            >
                                                <td>
                                                    <span className={`factory-eval-tier factory-eval-tier-${r.tier}`}>
                                                        {r.tier}
                                                    </span>
                                                </td>
                                                <td className="factory-eval-name" title={r.filename}>
                                                    {r.filename}
                                                </td>
                                                <td>
                                                    <span className={`factory-eval-status ${statusClass(r.status)}`}>
                                                        {statusLabel(r.status)}
                                                    </span>
                                                    {r.clarifyCodes?.length ? (
                                                        <span className="factory-eval-clarify-codes">
                                                            {r.clarifyCodes.slice(0, 2).join(", ")}
                                                        </span>
                                                    ) : null}
                                                </td>
                                                <td>
                                                    <button
                                                        type="button"
                                                        className="shinrai-btn shinrai-btn-ghost text-xs"
                                                        disabled={busy}
                                                        onClick={() => void runQueue([idx])}
                                                    >
                                                        {labels.run}
                                                    </button>
                                                </td>
                                            </tr>
                                        ))}
                                    </tbody>
                                </table>
                            </div>
                        </>
                    )}
                </section>
            )}
        </div>
    );
}
