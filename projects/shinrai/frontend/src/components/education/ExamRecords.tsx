"use client";

/**
 * ExamRecords — exam sources, pending exam_publish approvals, published exams
 * (P8·7 slice 4 · Slice 8 elevation).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { ApprovalCard } from "@/components/approvals/ApprovalCard";
import { dockAsk } from "@/components/dock/AssistantDock";
import { displayName } from "@/components/files/FileViewer";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorState } from "@/components/ui/ErrorState";
import { NavIconExams } from "@/components/ui/NavIcons";
import { SkeletonExamSourceList } from "@/components/ui/Skeleton";
import { useApp } from "@/lib/app-context";
import {
    ingestFile,
    listApprovals,
    listFiles,
    type ApprovalRow,
    type FileRow,
} from "@/lib/coreClient";
import { useCallback, useEffect, useRef, useState } from "react";
import { EducationUploadZone } from "@/components/education/EducationUploadZone";
import {
    answerOf,
    choicesOf,
    examPaperMixLine,
    isCorrectOption,
    parseExamQuestions,
    pointsOf,
    questionTypeClass,
    questionTypeLabel,
    questionTypeOf,
    type ExamQuestion,
} from "@/lib/examQuestions";

const SOURCE_KIND = "exam_source";

const COPY = {
    awaitingSeal: { en: "Awaiting your seal", ja: "印鑑をお待ちしています" },
    sources: { en: "Source materials", ja: "教材" },
    noSources: { en: "No sources yet", ja: "教材がありません" },
    noSourcesHint: {
        en: "Upload a chapter. A draft appears in Awaiting your seal for you to approve.",
        ja: "教材をアップロードすると、承認待ちに試験ドラフトが現れます。",
    },
    statusIndexed: { en: "Indexed", ja: "索引済み" },
    statusUploaded: { en: "Uploaded", ja: "アップロード済み" },
    statusDrafting: { en: "Drafting", ja: "作成中" },
    loadError: { en: "Could not load sources", ja: "教材を読み込めませんでした" },
    loadErrorHint: { en: "Retry, or check that you are signed in.", ja: "再試行するか、ログインを確認してください。" },
    retry: { en: "Retry", ja: "再試行" },
    noPending: { en: "No exam drafts awaiting your seal", ja: "承認待ちの試験はありません" },
    noPublished: { en: "No exams published yet", ja: "公開済みの試験はありません" },
    published: { en: "Published exams", ja: "公開済みの試験" },
    question: { en: "Question", ja: "設問" },
    correctAnswer: { en: "Correct answer", ja: "正解" },
    points: { en: "pts", ja: "点" },
    questionsHeader: { en: "questions", ja: "問" },
} as const;

function t<K extends keyof typeof COPY>(key: K, locale: string): string {
    return locale === "ja" ? COPY[key].ja : COPY[key].en;
}

function metaOf(row: FileRow): Record<string, unknown> {
    try {
        return JSON.parse(row.meta || "{}") as Record<string, unknown>;
    } catch {
        return {};
    }
}

export function questionsOf(row: FileRow): ExamQuestion[] {
    const m = metaOf(row);
    return parseExamQuestions(m.questions_json ?? m.questions);
}

function sourceStatus(row: FileRow): "indexed" | "uploaded" | "drafting" {
    const m = metaOf(row);
    if (m.auto_exam === "queued" || m.auto_exam === "running") return "drafting";
    const chunks =
        typeof m.chunks_indexed === "number"
            ? m.chunks_indexed
            : typeof m.chunks === "number"
              ? m.chunks
              : 0;
    return chunks > 0 ? "indexed" : "uploaded";
}

function examTitle(row: FileRow): string {
    const m = metaOf(row);
    if (typeof m.title === "string" && m.title) return m.title;
    return row.name;
}

function PublishedExamCard({
    row,
    locale,
    messages,
}: {
    row: FileRow;
    locale: string;
    messages: { questionsCount: string; points: string };
}) {
    const qs = questionsOf(row);
    const loc = locale === "ja" ? "ja-JP" : "en-US";
    const mixLine = examPaperMixLine(qs, locale);
    const countLabel = `${qs.length} ${messages.questionsCount}`;

    return (
        <article className="exams-record-card shinrai-card">
            <header className="exams-record-header">
                <div className="min-w-0 flex-1">
                    <h3 className="exams-record-title">{examTitle(row)}</h3>
                    <p className="exams-record-meta tabular">
                        {countLabel}
                        {mixLine ? (
                            <>
                                <span className="exams-record-meta-sep" aria-hidden="true">
                                    ·
                                </span>
                                {mixLine}
                            </>
                        ) : null}
                        <span className="exams-record-meta-sep" aria-hidden="true">
                            ·
                        </span>
                        {new Date(row.created_at).toLocaleString(loc, {
                            dateStyle: "medium",
                            timeStyle: "short",
                        })}
                    </p>
                </div>
                <span className="exams-record-count tabular" aria-label={countLabel}>
                    {qs.length}
                    <span className="exams-record-count-unit">{t("questionsHeader", locale)}</span>
                </span>
            </header>
            {qs.length === 0 ? (
                <p className="exams-empty-line">{t("noPublished", locale)}</p>
            ) : (
                <ol className="exams-question-list">
                    {qs.map((q, i) => {
                        const choices = choicesOf(q);
                        const stem = q.stem ?? q.question ?? "";
                        const qType = questionTypeOf(q);
                        const pts = pointsOf(q);

                        return (
                            <li key={i} className="exams-question-item">
                                <details className="exams-question-details" open={i < 2}>
                                    <summary className="exams-question-summary">
                                        <span className="exams-question-num tabular" aria-hidden="true">
                                            {i + 1}
                                        </span>
                                        <span className="exams-question-summary-stem">
                                            <span className="sr-only">
                                                {t("question", locale)} {i + 1}.{" "}
                                            </span>
                                            {stem}
                                        </span>
                                        <span className={`exams-q-type exams-q-type--${questionTypeClass(qType)}`}>
                                            {questionTypeLabel(qType, locale)}
                                        </span>
                                        {pts !== null && (
                                            <span className="exams-question-points tabular">
                                                {pts} {messages.points}
                                            </span>
                                        )}
                                    </summary>
                                    <div className="exams-question-body">
                                        {choices.length > 0 && (
                                            <ul className="exams-option-list" role="list">
                                                {choices.map((choice, j) => {
                                                    const letter = String.fromCharCode(65 + j);
                                                    const correct = isCorrectOption(choice, j, q);
                                                    return (
                                                        <li
                                                            key={j}
                                                            className={`exams-option-row ${
                                                                correct ? "exams-option-row-correct" : ""
                                                            }`}
                                                            aria-current={correct ? "true" : undefined}
                                                        >
                                                            <span
                                                                className="exams-option-letter tabular"
                                                                aria-hidden="true"
                                                            >
                                                                {letter}
                                                            </span>
                                                            <span className="exams-option-text">{choice}</span>
                                                            {correct && (
                                                                <span className="exams-option-correct">
                                                                    {t("correctAnswer", locale)}
                                                                </span>
                                                            )}
                                                        </li>
                                                    );
                                                })}
                                            </ul>
                                        )}
                                        {choices.length === 0 && answerOf(q) && (
                                            <p className="exams-answer-inline">
                                                <span className="exams-answer-label">
                                                    {t("correctAnswer", locale)}:
                                                </span>{" "}
                                                {answerOf(q)}
                                            </p>
                                        )}
                                    </div>
                                </details>
                            </li>
                        );
                    })}
                </ol>
            )}
        </article>
    );
}

export function ExamSourceList({
    selectedId,
    onSelect,
}: {
    selectedId: string | null;
    onSelect: (row: FileRow | null) => void;
}) {
    const { session, product, locale, messages } = useApp();
    const [rows, setRows] = useState<FileRow[]>([]);
    const [loading, setLoading] = useState(true);
    const [loadError, setLoadError] = useState(false);
    const [uploading, setUploading] = useState<string | null>(null);
    const [dragOver, setDragOver] = useState(false);
    const fileInput = useRef<HTMLInputElement>(null);
    const listRef = useRef<HTMLUListElement>(null);

    const refresh = useCallback(async () => {
        if (!session) return;
        const opts = { token: session.token, product };
        try {
            const files = await listFiles(opts);
            setRows(files.filter((f) => f.kind === SOURCE_KIND));
            setLoadError(false);
        } catch {
            setRows([]);
            setLoadError(true);
        } finally {
            setLoading(false);
        }
    }, [session?.token, product]); // eslint-disable-line react-hooks/exhaustive-deps -- primitive deps: stable refresh identity

    useEffect(() => {
        void refresh();
        const t = setInterval(() => {
            if (typeof document !== "undefined" && document.hidden) return;
            void refresh();
        }, 8000);
        return () => clearInterval(t);
    }, [refresh]);

    useEffect(() => {
        const onKeyDown = (e: KeyboardEvent) => {
            if (e.key !== "ArrowUp" && e.key !== "ArrowDown" && e.key !== "Enter") return;
            const tag = document.activeElement?.tagName;
            if (tag === "INPUT" || tag === "TEXTAREA") return;
            const items = listRef.current?.querySelectorAll<HTMLButtonElement>(".exams-source-row");
            if (!items?.length) return;
            const idx = Array.from(items).findIndex((el) => el === document.activeElement);
            if (e.key === "Enter" && idx >= 0) {
                e.preventDefault();
                const row = rows[idx];
                if (row) onSelect(selectedId === row.file_id ? null : row);
                return;
            }
            if (idx < 0) return;
            e.preventDefault();
            const next =
                e.key === "ArrowDown"
                    ? Math.min(items.length - 1, idx + 1)
                    : Math.max(0, idx - 1);
            items[next]?.focus();
            items[next]?.scrollIntoView({ block: "nearest" });
        };
        window.addEventListener("keydown", onKeyDown);
        return () => window.removeEventListener("keydown", onKeyDown);
    }, [rows, selectedId, onSelect]);

    const upload = async (files: FileList | File[]) => {
        if (!session) return;
        const opts = { token: session.token, product };
        for (const f of Array.from(files)) {
            setUploading(f.name);
            try {
                await ingestFile(opts, f, SOURCE_KIND);
            } catch {
                /* row stays; user can retry */
            }
        }
        setUploading(null);
        void refresh();
    };

    const statusLabel = (status: "indexed" | "uploaded" | "drafting") =>
        status === "indexed"
            ? t("statusIndexed", locale)
            : status === "drafting"
              ? t("statusDrafting", locale)
              : t("statusUploaded", locale);

    return (
        <div className="exams-sources-pane space-y-4">
            <h2 className="exams-section-title font-display">{t("sources", locale)}</h2>
            <p className="exams-section-subline">{messages.examSourcesHint}</p>
            <EducationUploadZone
                dragOver={dragOver}
                uploading={uploading}
                hint={messages.dropFilesHint}
                busyPrefix={messages.ingesting}
                ariaLabel={messages.uploadFiles}
                inputRef={fileInput}
                onDragOver={(e) => {
                    e.preventDefault();
                    setDragOver(true);
                }}
                onDragLeave={() => setDragOver(false)}
                onDrop={(e) => {
                    e.preventDefault();
                    setDragOver(false);
                    void upload(e.dataTransfer.files);
                }}
                onPick={() => fileInput.current?.click()}
                onFiles={(files) => void upload(files)}
            />
            {loading ? (
                <SkeletonExamSourceList />
            ) : loadError ? (
                <ErrorState
                    title={t("loadError", locale)}
                    description={t("loadErrorHint", locale)}
                    action={
                        <button type="button" className="shinrai-btn" onClick={() => void refresh()}>
                            {t("retry", locale)}
                        </button>
                    }
                />
            ) : rows.length === 0 ? (
                <EmptyState
                    icon={<NavIconExams className="h-7 w-7" />}
                    title={t("noSources", locale)}
                    description={t("noSourcesHint", locale)}
                />
            ) : (
                <ul
                    ref={listRef}
                    className="exams-source-list shinrai-card divide-y divide-[var(--line)]"
                    role="listbox"
                    aria-label={t("sources", locale)}
                >
                    {rows.map((r) => {
                        const status = sourceStatus(r);
                        const selected = selectedId === r.file_id;
                        return (
                            <li key={r.file_id} role="presentation" className="exams-source-row-block">
                                <button
                                    type="button"
                                    role="option"
                                    aria-selected={selected}
                                    className={`exams-source-row w-full text-left ${
                                        selected ? "exams-source-row-selected" : ""
                                    }`}
                                    onClick={() => onSelect(selected ? null : r)}
                                >
                                    <div className="min-w-0 flex-1">
                                        <p className="exams-source-name truncate">{displayName(r)}</p>
                                        {/* Same trade as the grading list: the id alone filled this
                                            line with characters that truncate to nothing useful.
                                            When the chapter was uploaded is what tells an author
                                            which material is current; the id stays as the key. */}
                                        <p className="grading-submission-meta">
                                            <span className="grading-submission-when">
                                                {new Date(r.created_at).toLocaleString(
                                                    locale === "ja" ? "ja-JP" : "en-US",
                                                    { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" },
                                                )}
                                            </span>
                                            <span className="exams-source-id grading-submission-id tabular truncate">
                                                {r.file_id}
                                            </span>
                                        </p>
                                    </div>
                                    <span className={`exams-status-chip exams-status-chip--${status}`}>
                                        {statusLabel(status)}
                                    </span>
                                </button>
                            </li>
                        );
                    })}
                </ul>
            )}
        </div>
    );
}

export function ExamRecords({ selected }: { selected: FileRow | null }) {
    const { session, product, messages, locale } = useApp();
    const [pending, setPending] = useState<ApprovalRow[]>([]);
    const [exams, setExams] = useState<FileRow[]>([]);
    const [loading, setLoading] = useState(true);

    const refresh = useCallback(async () => {
        if (!session) return;
        const opts = { token: session.token, product };
        // no setLoading(true) on (re)fetch — initial useState(true) covers first paint; the
        // 8s poll refetches SILENTLY (re-showing the skeleton every cycle = the flicker).
        try {
            const [approvals, files] = await Promise.all([
                listApprovals(opts, "pending"),
                listFiles(opts),
            ]);
            setPending(approvals.filter((a) => a.action_kind === "exam_publish"));
            setExams(files.filter((f) => f.kind === "exam"));
        } catch {
            setPending([]);
            setExams([]);
        } finally {
            setLoading(false);
        }
    }, [session?.token, product]); // eslint-disable-line react-hooks/exhaustive-deps -- primitive deps: stable refresh identity

    useEffect(() => {
        void refresh();
        const t = setInterval(() => {
            if (typeof document !== "undefined" && document.hidden) return;
            void refresh();
        }, 8000);
        return () => clearInterval(t);
    }, [refresh]);

    /** file_ids the exam was authored from, as the agent recorded them. */
    const sourceIdsOf = (row: FileRow): string[] => {
        const raw = metaOf(row).source_file_ids;
        return typeof raw === "string"
            ? raw.split(",").map((id) => id.trim()).filter(Boolean)
            : [];
    };

    const filteredExams = exams.filter((e) => {
        if (!selected) return true;
        // The RECORDED linkage first: exam_publish carries source_file_ids, so a
        // selected source shows the exams actually authored from it.
        const ids = sourceIdsOf(e);
        if (ids.length > 0) return ids.includes(selected.file_id);
        // Fallback for records minted before the field existed: match on text.
        // Kept deliberately — dropping it would empty the panel for every exam
        // published before E1.6 rather than degrade to the old behaviour.
        const title = examTitle(e).toLowerCase();
        const sourceName = displayName(selected).toLowerCase();
        return title.includes(sourceName) || e.name.includes(selected.file_id);
    });

    return (
        <div className="exams-cockpit space-y-8">
            {/* Focusable so the cockpit bar's attention pill moves FOCUS here,
                not only the viewport — a keyboard user must land where a mouse
                user is looking. */}
            <section
                id="exams-pending-approvals"
                tabIndex={-1}
                className={`exams-cockpit-section edu-seal-section${
                    pending.length > 0 ? " edu-seal-section--active" : ""
                }`}
            >
                <h2 className="exams-section-title font-display">{t("awaitingSeal", locale)}</h2>
                <p className="exams-section-subline">{messages.pendingExams}</p>
                {loading ? (
                    <SkeletonExamSourceList count={2} />
                ) : pending.length === 0 ? (
                    <p className="exams-empty-line">{t("noPending", locale)}</p>
                ) : (
                    <div className="stagger-in space-y-4">
                        {pending.map((d) => (
                            <div key={d.draft_id} className="exams-pending-wrap">
                                <ApprovalCard
                                    draft={{
                                        draft_id: d.draft_id,
                                        action_kind: d.action_kind as never,
                                        title: d.title,
                                        summary: d.summary,
                                        expires_at: d.expires_at,
                                        body: d.body,
                                        body_unavailable: d.body_unavailable,
                                        meta: d.meta,
                                    }}
                                    onResolved={() => void refresh()}
                                    // Corrections go to the exams page agent,
                                    // which re-issues the paper as a fresh
                                    // governed draft (mint -> ApprovalCard).
                                    onCorrections={(prompt) => dockAsk("exams", prompt)}
                                />
                            </div>
                        ))}
                    </div>
                )}
            </section>
            <section className="exams-cockpit-section">
                <h2 className="exams-section-title font-display">{t("published", locale)}</h2>
                {loading ? (
                    <div className="space-y-3" aria-hidden="true">
                        <SkeletonExamSourceList count={2} />
                    </div>
                ) : filteredExams.length === 0 ? (
                    <p className="exams-empty-line">{messages.noExams}</p>
                ) : (
                    <ul className="exams-record-list stagger-in">
                        {filteredExams.map((e) => (
                            <li key={e.file_id}>
                                <PublishedExamCard row={e} locale={locale} messages={messages} />
                            </li>
                        ))}
                    </ul>
                )}
            </section>
        </div>
    );
}
