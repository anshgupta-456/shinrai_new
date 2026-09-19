"use client";

import Link from "next/link";
import { FileDocViewer } from "@/components/files/FileDocViewer";
import { useCallback, useEffect, useState } from "react";
import {
    FactoryStageRail,
} from "@/components/factory/FactoryWorkflow";
import {
    agentApiBase,
    draftFactoryCaseQuote,
    fetchFactoryCaseStats,
    fetchFactoryJob,
    fetchFactoryJobSource,
    getFactoryCase,
    type FactoryCaseDetail,
    type FactoryCaseSummary,
    type FactoryJob,
    type FactoryWorkflowStats,
} from "@/lib/coreClient";
import {
    FACTORY_CASE_FOLDERS,
    FACTORY_WORKFLOW_STAGES,
    factoryPageText,
    factoryText,
    type FactoryWorkflowStageId,
} from "@/lib/factoryWorkflow";
import { productPath } from "@/lib/product-routes";
import type { Product } from "@/lib/i18n";

export function FactoryRfqCockpit({
    caseId,
    locale,
    product,
    token,
}: {
    caseId: string;
    locale: string;
    product: Product;
    token: string;
}) {
    const [detail, setDetail] = useState<FactoryCaseDetail | null>(null);
    const [stats, setStats] = useState<FactoryWorkflowStats | null>(null);
    const [folderId, setFolderId] = useState("02_documents");
    const [loading, setLoading] = useState(true);
    const [busy, setBusy] = useState(false);
    const [previewBlob, setPreviewBlob] = useState<string | null>(null);
    const [sourceBlob, setSourceBlob] = useState<string | null>(null);
    const [cadJob, setCadJob] = useState<FactoryJob | null>(null);
    const [error, setError] = useState<string | null>(null);
    const [quoteError, setQuoteError] = useState<string | null>(null);

    const reload = useCallback(async () => {
        setLoading(true);
        setError(null);
        try {
            const [caseRes, statsRes] = await Promise.all([
                getFactoryCase({ token, product }, caseId),
                fetchFactoryCaseStats({ token, product }),
            ]);
            setDetail(caseRes.case);
            setStats(statsRes.stats);
            if (caseRes.case.job_id) {
                try {
                    setCadJob(await fetchFactoryJob({ token, product }, caseRes.case.job_id));
                } catch {
                    setCadJob(null);
                }
            } else {
                setCadJob(null);
            }
        } catch {
            setError(locale === "ja" ? "案件を読み込めませんでした。" : "Could not load case.");
            setDetail(null);
        } finally {
            setLoading(false);
        }
    }, [caseId, locale, product, token]);

    useEffect(() => {
        void reload();
    }, [reload]);

    useEffect(() => {
        if (!detail?.job_id) {
            setPreviewBlob(null);
            return;
        }
        let cancelled = false;
        void (async () => {
            try {
                const res = await fetch(`${agentApiBase()}/agent/factory/jobs/${detail.job_id}/preview`, {
                    headers: {
                        Authorization: `Bearer ${token}`,
                        "X-Shinrai-Product": product,
                    },
                });
                if (!res.ok) return;
                const blob = await res.blob();
                if (cancelled) return;
                setPreviewBlob(URL.createObjectURL(blob));
            } catch {
                if (!cancelled) setPreviewBlob(null);
            }
        })();
        return () => {
            cancelled = true;
        };
    }, [detail?.job_id, product, token]);

    useEffect(() => {
        if (!detail?.job_id) {
            setSourceBlob(null);
            return;
        }
        setSourceBlob(null);
        let cancelled = false;
        void (async () => {
            try {
                const blob = await fetchFactoryJobSource({ token, product }, detail.job_id!);
                const next = URL.createObjectURL(blob);
                if (cancelled) {
                    URL.revokeObjectURL(next);
                    return;
                }
                setSourceBlob(next);
            } catch {
                if (!cancelled) setSourceBlob(null);
            }
        })();
        return () => {
            cancelled = true;
        };
    }, [detail?.job_id, product, token]);

    useEffect(() => {
        return () => {
            if (previewBlob?.startsWith("blob:")) URL.revokeObjectURL(previewBlob);
        };
    }, [previewBlob]);

    useEffect(() => {
        return () => {
            if (sourceBlob?.startsWith("blob:")) URL.revokeObjectURL(sourceBlob);
        };
    }, [sourceBlob]);

    async function onDraftQuote() {
        if (!detail) return;
        setBusy(true);
        setQuoteError(null);
        try {
            const res = await draftFactoryCaseQuote({ token, product }, caseId, locale === "ja" ? "ja" : "en");
            setDetail(res.case);
        } catch {
            setQuoteError(
                locale === "ja"
                    ? "見積を作成する前に、CAD確認を完了してください。"
                    : "Complete CAD review before drafting the quote.",
            );
        } finally {
            setBusy(false);
        }
    }

    function prepareQuoteApproval() {
        if (!detail?.quote_draft_md || typeof window === "undefined") return;
        const intro =
            locale === "ja"
                ? "このFactory見積を送付するためのメールドラフトを作成してください。送信せず、必ずHMAC承認待ちにしてください。宛先が不明な場合は質問してください。"
                : "Create an email draft to send this Factory quote. Do not send it; leave it pending HMAC approval. Ask for the recipient if it is unknown.";
        window.sessionStorage.setItem(
            "shinrai.composer.prefill",
            `${intro}\n\nCase: ${detail.case_id}\n\n${detail.quote_draft_md.slice(0, 6_000)}`,
        );
    }

    if (loading) {
        return (
            <div className="factory-rfq-cockpit" aria-busy="true">
                <div className="factory-rfq-rail p-4">
                    <div className="shinrai-skeleton h-24 w-full rounded-lg" />
                </div>
                <div className="factory-rfq-main p-6">
                    <div className="shinrai-skeleton mb-4 h-8 w-2/3 max-w-md rounded" />
                    <div className="shinrai-skeleton h-4 w-full max-w-lg rounded" />
                </div>
            </div>
        );
    }
    if (!detail || error) {
        return <p className="factory-command-muted p-6">{error ?? "Not found"}</p>;
    }

    const activeStage = detail.stage as FactoryWorkflowStageId;
    const folderFiles = detail.files.filter((f) => f.folder_slot.startsWith(folderId.slice(0, 2)));
    const cadQuoteReady = Boolean(cadJob?.quote_ready || cadJob?.readiness === "quote_ready");
    const cadReviewRequired = Boolean(detail.job_id && !cadQuoteReady);
    const sourceIsPdf = Boolean(cadJob?.source_filename?.toLowerCase().endsWith(".pdf"));

    return (
        <div className="factory-rfq-cockpit">
            <aside className="factory-rfq-rail" aria-label={factoryPageText(locale, "cockpit", "folderTree")}>
                <FactoryStageRail active={activeStage} locale={locale} compact caseId={caseId} />
                <div className="factory-rfq-rail-counts">
                    {FACTORY_WORKFLOW_STAGES.map((stage) => {
                        const count =
                            stage.id === "email"
                                ? stats?.drawing_threads_unlinked ?? 0
                                : stats?.stages[stage.id] ?? 0;
                        return (
                            <div key={stage.id} className="factory-rfq-rail-count">
                                <span>{factoryText(locale, stage.shortLabel)}</span>
                                <strong className="tabular">{count}</strong>
                            </div>
                        );
                    })}
                </div>
            </aside>

            <div className="factory-rfq-main">
                <header className="factory-rfq-header">
                    <div>
                        <h1 className="factory-rfq-title">
                            <span className="tabular">{detail.case_id}</span>{" "}
                            {factoryText(locale, { en: detail.customer_en, ja: detail.customer_ja })}
                        </h1>
                        <p className="factory-rfq-subtitle">
                            {factoryText(locale, { en: detail.title_en, ja: detail.title_ja })}
                        </p>
                    </div>
                    <div className="factory-rfq-badges">
                        <span className={`factory-tier factory-tier-${detail.tier}`}>{detail.tier}</span>
                        <span className="factory-rfq-badge">
                            {factoryPageText(locale, "cockpit", "priorityHigh")}: {detail.priority}
                        </span>
                        <span className="factory-rfq-badge tabular">
                            {factoryPageText(locale, "workflow", "dueLabel")}: {detail.due}
                        </span>
                        <span className="factory-rfq-badge">
                            {factoryPageText(locale, "cockpit", "owner")}:{" "}
                            {factoryText(locale, { en: detail.owner_en, ja: detail.owner_ja })}
                        </span>
                        <span className="factory-rfq-badge">
                            {factoryPageText(locale, "cockpit", "progress")}:{" "}
                            {factoryText(locale, { en: detail.progress_en, ja: detail.progress_ja })}
                        </span>
                    </div>
                    <div className="factory-workflow-actions">
                        <Link className="shinrai-btn shinrai-btn-ghost" href={productPath("factory", "email")}>
                            {factoryPageText(locale, "cockpit", "openEmail")}
                        </Link>
                        <Link
                            className="shinrai-btn shinrai-btn-ghost"
                            href={`${productPath("factory", "files")}?case=${encodeURIComponent(caseId)}`}
                        >
                            {factoryPageText(locale, "cockpit", "openFiles")}
                        </Link>
                        <Link
                            className="shinrai-btn shinrai-btn-primary"
                            href={`${productPath("factory", "sketch")}?case=${encodeURIComponent(caseId)}`}
                        >
                            {factoryPageText(locale, "cockpit", "openSketch")}
                        </Link>
                        <Link
                            className="shinrai-btn shinrai-btn-ghost"
                            href={`${productPath("factory", "quotes")}?case=${encodeURIComponent(caseId)}`}
                        >
                            {factoryPageText(locale, "cockpit", "previewQuote")}
                        </Link>
                    </div>
                </header>

                <div className="factory-rfq-body">
                    <section className="factory-rfq-folder-panel">
                        <h2 className="factory-pane-title">{factoryPageText(locale, "cockpit", "folderTree")}</h2>
                        <ul className="factory-rfq-folder-tree">
                            {FACTORY_CASE_FOLDERS.map((folder) => (
                                <li key={folder.id}>
                                    <button
                                        type="button"
                                        className={`factory-rfq-folder-btn ${folderId === folder.id ? "factory-rfq-folder-btn-active" : ""}`}
                                        onClick={() => setFolderId(folder.id)}
                                    >
                                        {factoryText(locale, folder.label)}
                                    </button>
                                </li>
                            ))}
                        </ul>
                        <h3 className="factory-pane-title">{factoryPageText(locale, "cockpit", "filesTitle")}</h3>
                        <ul className="factory-rfq-file-grid">
                            {folderFiles.length > 0 ? (
                                folderFiles.map((f) => (
                                    <li key={f.file_id} className="factory-rfq-file-card">
                                        <span className="factory-rfq-file-icon" aria-hidden>
                                            ◫
                                        </span>
                                        <span className="factory-rfq-file-name">{f.name}</span>
                                    </li>
                                ))
                            ) : (
                                <li className="factory-command-muted">
                                    {locale === "ja" ? "このフォルダにファイルはありません。" : "No files in this folder yet."}
                                </li>
                            )}
                        </ul>
                    </section>

                    <aside className="factory-rfq-side">
                        <h2 className="factory-pane-title">{factoryPageText(locale, "cockpit", "timeline")}</h2>
                        <ul className="factory-rfq-event-list">
                            {detail.events.slice(0, 8).map((ev) => (
                                <li key={ev.event_id}>
                                    <time className="tabular">{ev.created_at.slice(0, 16).replace("T", " ")}</time>
                                    <p>{factoryText(locale, { en: ev.detail_en, ja: ev.detail_ja })}</p>
                                </li>
                            ))}
                        </ul>
                    </aside>
                </div>

                <div className="factory-rfq-tri-pane">
                    <section className="factory-rfq-preview-pane">
                        <header className="factory-pane-header">
                            <span className="factory-pane-title">{factoryPageText(locale, "cockpit", "sketchPane")}</span>
                        </header>
                        <div className="factory-rfq-preview-body">
                            {sourceBlob ? (
                                sourceIsPdf ? (
                                    /* pdf.js, not the browser's PDF plugin — this app
                                       renders every document itself. */
                                    <div className="factory-rfq-source-pdf">
                                        <FileDocViewer
                                            url={sourceBlob}
                                            name={factoryPageText(locale, "cockpit", "sketchPane")}
                                        />
                                    </div>
                                ) : (
                                    // eslint-disable-next-line @next/next/no-img-element
                                    <img src={sourceBlob} alt="" className="factory-rfq-preview-img" />
                                )
                            ) : (
                                <p className="factory-command-muted">{factoryPageText(locale, "cockpit", "noSketch")}</p>
                            )}
                        </div>
                    </section>

                    <section className="factory-rfq-preview-pane">
                        <header className="factory-pane-header">
                            <span className="factory-pane-title">{factoryPageText(locale, "cockpit", "cadPane")}</span>
                            {cadQuoteReady ? (
                                <span className="factory-status-pill factory-status-pill-ready">
                                    {factoryPageText(locale, "cockpit", "cadValid")}
                                </span>
                            ) : cadReviewRequired ? (
                                <span className="factory-status-pill factory-status-pill-clarify">
                                    {locale === "ja" ? "技術確認が必要" : "Review required"}
                                </span>
                            ) : null}
                        </header>
                        <div className="factory-rfq-preview-body factory-rfq-cad-body">
                            {previewBlob ? (
                                // eslint-disable-next-line @next/next/no-img-element
                                <img src={previewBlob} alt="" className="factory-rfq-preview-img factory-rfq-cad-img" />
                            ) : (
                                <p className="factory-command-muted">{factoryPageText(locale, "cockpit", "noCad")}</p>
                            )}
                            {detail.job_id && (
                                <p className="factory-pane-meta tabular">job: {detail.job_id.slice(0, 12)}…</p>
                            )}
                        </div>
                    </section>

                    <section className="factory-rfq-preview-pane">
                        <header className="factory-pane-header">
                            <span className="factory-pane-title">{factoryPageText(locale, "cockpit", "quotePane")}</span>
                            {detail.quote_draft_md && (
                                <span className="factory-status-pill">{factoryPageText(locale, "cockpit", "quoteDraft")}</span>
                            )}
                        </header>
                        <div className="factory-rfq-quote-body">
                            {detail.quote_draft_md ? (
                                <p className="factory-command-muted">
                                    {factoryPageText(locale, "cockpit", "quoteDraft")}
                                </p>
                            ) : (
                                <p className="factory-command-muted">{factoryPageText(locale, "cockpit", "noQuote")}</p>
                            )}
                            {quoteError && <p className="factory-rfq-quote-error">{quoteError}</p>}
                            <div className="factory-workflow-actions">
                                <button
                                    type="button"
                                    className="shinrai-btn shinrai-btn-primary"
                                    disabled={busy || Boolean(detail.job_id && !cadQuoteReady)}
                                    title={
                                        detail.job_id && !cadQuoteReady
                                            ? locale === "ja"
                                                ? "CADの技術確認を完了してください。"
                                                : "Complete engineering CAD review first."
                                            : undefined
                                    }
                                    onClick={() => void onDraftQuote()}
                                >
                                    {busy
                                        ? factoryPageText(locale, "quotes", "drafting")
                                        : factoryPageText(locale, "cockpit", "draftQuote")}
                                </button>
                                {detail.quote_draft_md && (
                                    <Link
                                        className="shinrai-btn shinrai-btn-ghost"
                                        href={`${productPath("factory", "quotes")}?case=${encodeURIComponent(caseId)}`}
                                    >
                                        {factoryPageText(locale, "cockpit", "previewQuote")}
                                    </Link>
                                )}
                                {detail.quote_draft_md && (
                                    <Link
                                        className="shinrai-btn shinrai-btn-ghost"
                                        href={productPath("factory", "assistant")}
                                        onClick={prepareQuoteApproval}
                                    >
                                        {factoryPageText(locale, "cockpit", "prepareApproval")}
                                    </Link>
                                )}
                            </div>
                        </div>
                    </section>
                </div>
            </div>
        </div>
    );
}

export function FactoryRfqCaseList({
    locale,
    product,
    token,
}: {
    locale: string;
    product: Product;
    token: string;
}) {
    const [cases, setCases] = useState<FactoryCaseSummary[]>([]);
    const [threads, setThreads] = useState<Array<{ thread_id: string; subject: string }>>([]);
    const [loading, setLoading] = useState(true);

    useEffect(() => {
        let cancelled = false;
        void (async () => {
            try {
                const { listFactoryCases, listDrawingThreads, createFactoryCaseFromThread } = await import(
                    "@/lib/coreClient"
                );
                const res = await listFactoryCases({ token, product });
                if (!cancelled) setCases(res.cases);
                const threadsRes = await listDrawingThreads({ token, product }).catch(() => ({ threads: [] }));
                if (!cancelled) setThreads(threadsRes.threads);
            } finally {
                if (!cancelled) setLoading(false);
            }
        })();
        return () => {
            cancelled = true;
        };
    }, [product, token]);

    async function createFromThread(thread: { thread_id: string; subject: string }) {
        const { createFactoryCaseFromThread, listFactoryCases } = await import("@/lib/coreClient");
        await createFactoryCaseFromThread({ token, product }, thread);
        const res = await listFactoryCases({ token, product });
        setCases(res.cases);
    }

    if (loading) {
        return (
            <div className="factory-case-grid" aria-busy="true" aria-label={locale === "ja" ? "読み込み中" : "Loading"}>
                {[0, 1, 2].map((i) => (
                    <div key={i} className="factory-case-card">
                        <div className="shinrai-skeleton mb-3 h-3 w-24 rounded" />
                        <div className="shinrai-skeleton mb-2 h-5 w-full max-w-[16rem] rounded" />
                        <div className="shinrai-skeleton h-3 w-32 rounded" />
                    </div>
                ))}
            </div>
        );
    }

    return (
        <div className="factory-rfq-list">
            {threads.length > 0 && (
                <section className="factory-command-section">
                    <h2>{factoryPageText(locale, "cockpit", "intakeTitle")}</h2>
                    <ul className="factory-intake-list">
                        {threads.map((t) => (
                            <li key={t.thread_id} className="factory-intake-row">
                                <span>{t.subject}</span>
                                <button
                                    type="button"
                                    className="shinrai-btn shinrai-btn-ghost"
                                    onClick={() => void createFromThread(t)}
                                >
                                    {factoryPageText(locale, "cockpit", "createFromThread")}
                                </button>
                            </li>
                        ))}
                    </ul>
                </section>
            )}
            <div className="factory-case-grid">
                {cases.map((item) => (
                    <Link
                        key={item.case_id}
                        href={productPath("factory", `cases/${encodeURIComponent(item.case_id)}`)}
                        className="factory-case-card factory-case-card-link"
                    >
                        <div className="factory-case-card-top">
                            <span className={`factory-tier factory-tier-${item.tier}`}>{item.tier}</span>
                            <span className="tabular">{item.case_id}</span>
                        </div>
                        <h3>{factoryText(locale, { en: item.title_en, ja: item.title_ja })}</h3>
                        <p className="factory-case-customer">
                            {factoryText(locale, { en: item.customer_en, ja: item.customer_ja })}
                        </p>
                        <span className="shinrai-btn shinrai-btn-primary factory-rfq-open-btn">
                            {factoryPageText(locale, "cockpit", "openCase")}
                        </span>
                    </Link>
                ))}
            </div>
        </div>
    );
}
