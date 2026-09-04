"use client";

/**
 * GradingCockpit — upload auto-drafts a grade → teacher seals → grade records.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { ApprovalCard } from "@/components/approvals/ApprovalCard";
import { partitionBatch, scoreFromDraftBody } from "@/lib/approvalAttention";
import { displayName } from "@/components/files/FileViewer";
import { Markdown } from "@/components/trace/Markdown";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorState } from "@/components/ui/ErrorState";
import { SkeletonSubmissionList } from "@/components/ui/Skeleton";
import { NavIconGrading } from "@/components/ui/NavIcons";
import { useApp } from "@/lib/app-context";
import {
    approveDraft,
    bindGradeStudent,
    bindGradeRubric,
    correctGradingDraft,
    autogradeSubmissions,
    ingestFile,
    listApprovals,
    listDomainGrades,
    listFiles,
    listRoster,
    listRubrics,
    proposeRosterFromFile,
    type ApprovalRow,
    type DomainGrade,
    type FileRow,
    type GradeCorrectionItem,
    type RosterStudent,
    type RubricRecord,
    type ApiOptions,
} from "@/lib/coreClient";
import { submissionStatus, type SubmissionStatus } from "@/lib/gradingStatus";
import { rankRosterByHint } from "@/lib/rosterSuggest";
import { EducationSetupPanels } from "@/components/education/EducationSetupPanels";
import { EducationUploadZone } from "@/components/education/EducationUploadZone";
import { useCallback, useEffect, useRef, useState } from "react";

type GradeMeta = {
    submission_id?: string;
    score?: string;
    grade?: string;
    grades_json?: string;
    feedback_md?: string;
    rubric_notes?: string;
    rubric?: Record<string, string>;
};

const COPY = {
    awaitingSeal: { en: "Awaiting your seal", ja: "印鑑をお待ちしています" },
    noSubmissions: { en: "No submissions yet", ja: "提出物はまだありません" },
    noSubmissionsHint: {
        en: "Drop answer sheets here. Grading starts automatically; you seal every grade.",
        ja: "答案をドロップすると自動で採点します。成績の確定は印鑑です。",
    },
    uploadHint: {
        en: "Drop answer sheets here — grading starts as soon as each file is in.",
        ja: "答案をドロップすると、取り込み完了後に自動で採点ドラフトが始まります。",
    },
    loadError: { en: "Could not load submissions", ja: "提出物を読み込めませんでした" },
    loadErrorHint: { en: "Retry, or check that you are signed in.", ja: "再試行するか、ログインを確認してください。" },
    retry: { en: "Retry", ja: "再試行" },
    statusUngraded: { en: "Ungraded", ja: "未採点" },
    statusGrading: { en: "Grading…", ja: "採点中" },
    statusPending: { en: "Pending approval", ja: "承認待ち" },
    statusGraded: { en: "Graded", ja: "採点済み" },
    feedback: { en: "Feedback", ja: "フィードバック" },
    rubric: { en: "Rubric breakdown", ja: "ルーブリック" },
    submissions: { en: "Submissions", ja: "提出物" },
    review: { en: "Review", ja: "確認" },
    hide: { en: "Hide", ja: "閉じる" },
    nothingFlagged: { en: "Nothing flagged", ja: "指摘なし" },
    bindStudent: { en: "Bind student", ja: "生徒を紐付け" },
    unbound: { en: "Not on the roster", ja: "名簿未紐付け" },
    chooseStudent: { en: "Choose a student…", ja: "生徒を選ぶ…" },
    bindRubric: { en: "Bind rubric", ja: "ルーブリックを紐付け" },
    noRubric: { en: "No rubric bound", ja: "ルーブリック未紐付け" },
    chooseRubric: { en: "Choose a rubric…", ja: "ルーブリックを選ぶ…" },
    fromNameBlock: { en: "From the name block", ja: "氏名欄から" },
} as const;

function t<K extends keyof typeof COPY>(key: K, locale: string): string {
    return locale === "ja" ? COPY[key].ja : COPY[key].en;
}

function parseGradeMeta(row: FileRow): GradeMeta {
    if (!row.meta) return {};
    try {
        return JSON.parse(row.meta) as GradeMeta;
    } catch {
        return {};
    }
}

function parseRubricCriteria(meta: GradeMeta): { criterion: string; points: string }[] {
    if (meta.rubric && typeof meta.rubric === "object") {
        return Object.entries(meta.rubric)
            .filter(([k]) => k !== "comment")
            .map(([criterion, points]) => ({ criterion, points: String(points) }));
    }
    if (meta.grades_json) {
        try {
            const parsed = JSON.parse(meta.grades_json) as unknown;
            if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
                return Object.entries(parsed as Record<string, unknown>).map(([criterion, points]) => ({
                    criterion,
                    points: String(points),
                }));
            }
        } catch {
            return [{ criterion: "score", points: meta.grades_json }];
        }
    }
    if (meta.rubric_notes) {
        return [{ criterion: "notes", points: meta.rubric_notes }];
    }
    return [];
}

function displayScore(meta: GradeMeta): string | null {
    if (meta.score) return meta.score;
    if (meta.grade) return meta.grade;
    const rubric = parseRubricCriteria(meta);
    if (rubric.length === 1 && rubric[0].criterion === "score") return rubric[0].points;
    return null;
}

function GradeRecordCard({
    row,
    locale,
    messages,
    domain,
    students,
    rubrics,
    api,
    onBind,
    onBindRubric,
}: {
    row: FileRow;
    locale: string;
    messages: { score: string };
    domain: DomainGrade | null;
    students: RosterStudent[];
    rubrics: RubricRecord[];
    api: ApiOptions | null;
    onBind: (gradeId: string, studentId: string) => void;
    onBindRubric: (gradeId: string, rubricId: string) => void;
}) {
    const loc = locale === "ja" ? "ja-JP" : "en-US";
    const meta = parseGradeMeta(row);
    const score = displayScore(meta);
    const rubric = parseRubricCriteria(meta);
    const bound = domain?.student_id
        ? students.find((s) => s.student_id === domain.student_id)
        : undefined;
    const boundRubric = domain?.rubric_id
        ? rubrics.find((r) => r.rubric_id === domain.rubric_id)
        : undefined;
    const [pick, setPick] = useState(domain?.student_id || "");
    const [pickRubric, setPickRubric] = useState(domain?.rubric_id || "");
    const [nameHint, setNameHint] = useState<string | null>(null);
    const [suggestedIds, setSuggestedIds] = useState<string[]>([]);
    const submissionId = domain?.submission_id || meta.submission_id || "";

    useEffect(() => {
        if (!api || !domain || domain.student_id || !submissionId) return;
        let cancelled = false;
        void proposeRosterFromFile(api, submissionId)
            .then((out) => {
                if (cancelled) return;
                setNameHint(out.name_hint);
                setSuggestedIds(out.students.map((s) => s.student_id));
                if (!pick && out.students[0]?.student_id) {
                    setPick(out.students[0].student_id);
                }
            })
            .catch(() => {
                if (cancelled) return;
                setNameHint(null);
                setSuggestedIds([]);
            });
        return () => {
            cancelled = true;
        };
        // pick is intentionally omitted: a later teacher choice must not re-fetch and overwrite.
    }, [api?.token, api?.product, domain?.grade_id, domain?.student_id, submissionId]); // eslint-disable-line react-hooks/exhaustive-deps

    const ranked = rankRosterByHint(students, suggestedIds);

    return (
        <article className="grading-grade-record shinrai-card">
            <header className="grading-grade-record-header">
                <div className="min-w-0 flex-1">
                    <h3 className="grading-grade-record-title">{row.name}</h3>
                    {meta.submission_id && (
                        <p className="grading-grade-record-id tabular">{meta.submission_id}</p>
                    )}
                </div>
                {score && (
                    <p className="grading-grade-score tabular" aria-label={messages.score}>
                        {score}
                    </p>
                )}
            </header>
            {rubric.length > 0 && (
                <div className="grading-rubric-block">
                    <h4 className="grading-rubric-heading">{t("rubric", locale)}</h4>
                    <ul className="grading-rubric-list">
                        {rubric.map((item) => (
                            <li key={item.criterion} className="grading-rubric-row">
                                <span className="grading-rubric-criterion">{item.criterion}</span>
                                <span className="grading-rubric-points tabular">{item.points}</span>
                            </li>
                        ))}
                    </ul>
                </div>
            )}
            {meta.feedback_md && (
                <div className="grading-grade-feedback">
                    <h4 className="grading-feedback-heading">{t("feedback", locale)}</h4>
                    <Markdown
                        content={meta.feedback_md}
                        citations={[]}
                        activeRef={null}
                        onCitationClick={() => undefined}
                    />
                </div>
            )}
            {domain && (
                <div className="roster-bind">
                    {bound ? (
                        <p className="roster-bound-name">{bound.roster_name}</p>
                    ) : (
                        <p className="roster-unbound">
                            {t("unbound", locale)}
                            {nameHint ? ` · ${t("fromNameBlock", locale)}: ${nameHint}` : ""}
                        </p>
                    )}
                    {ranked.length > 0 && (
                        <div className="roster-bind-row">
                            <select
                                className="roster-bind-select"
                                value={pick}
                                aria-label={t("chooseStudent", locale)}
                                onChange={(e) => setPick(e.target.value)}
                            >
                                <option value="">{t("chooseStudent", locale)}</option>
                                {ranked.map((s) => (
                                    <option key={s.student_id} value={s.student_id}>
                                        {s.roster_name}
                                        {s.class_name ? ` · ${s.class_name}` : ""}
                                        {suggestedIds.includes(s.student_id)
                                            ? ` · ${t("fromNameBlock", locale)}`
                                            : ""}
                                    </option>
                                ))}
                            </select>
                            <button
                                type="button"
                                className="shinrai-btn"
                                disabled={!pick || pick === domain.student_id}
                                onClick={() => onBind(domain.grade_id, pick)}
                            >
                                {t("bindStudent", locale)}
                            </button>
                        </div>
                    )}
                    {rubrics.length > 0 && (
                        <>
                            {boundRubric ? (
                                <p className="roster-bound-name">{boundRubric.title}</p>
                            ) : (
                                <p className="roster-unbound">{t("noRubric", locale)}</p>
                            )}
                            <div className="roster-bind-row">
                                <select
                                    className="roster-bind-select"
                                    value={pickRubric}
                                    aria-label={t("chooseRubric", locale)}
                                    onChange={(e) => setPickRubric(e.target.value)}
                                >
                                    <option value="">{t("chooseRubric", locale)}</option>
                                    {rubrics.map((r) => (
                                        <option key={r.rubric_id} value={r.rubric_id}>
                                            {r.title}
                                        </option>
                                    ))}
                                </select>
                                <button
                                    type="button"
                                    className="shinrai-btn"
                                    disabled={!pickRubric || pickRubric === domain.rubric_id}
                                    onClick={() => onBindRubric(domain.grade_id, pickRubric)}
                                >
                                    {t("bindRubric", locale)}
                                </button>
                            </div>
                        </>
                    )}
                </div>
            )}
            <footer className="grading-grade-record-date tabular">
                {new Date(row.created_at).toLocaleString(loc, {
                    dateStyle: "medium",
                    timeStyle: "short",
                })}
            </footer>
        </article>
    );
}

export function SubmissionList({
    selectedId,
    onSelect,
}: {
    selectedId: string | null;
    onSelect: (row: FileRow | null) => void;
}) {
    const { session, product, locale, messages } = useApp();
    const [rows, setRows] = useState<FileRow[]>([]);
    const [grades, setGrades] = useState<FileRow[]>([]);
    const [pending, setPending] = useState<ApprovalRow[]>([]);
    const [loading, setLoading] = useState(true);
    const [loadError, setLoadError] = useState(false);
    const [uploading, setUploading] = useState<string | null>(null);
    const [dragOver, setDragOver] = useState(false);
    const fileInput = useRef<HTMLInputElement>(null);
    const listRef = useRef<HTMLUListElement>(null);
    const selectedIdRef = useRef(selectedId);
    const onSelectRef = useRef(onSelect);
    const selectedSyncRef = useRef<{ id: string; fingerprint: string } | null>(null);

    selectedIdRef.current = selectedId;
    onSelectRef.current = onSelect;

    const rowFingerprint = (row: FileRow) => `${row.created_at}|${row.meta}|${row.size_bytes}`;

    const refresh = useCallback(async () => {
        if (!session) return;
        const opts = { token: session.token, product };
        // no setLoading(true) on (re)fetch — the poll must refetch SILENTLY; useState(true)
        // covers first paint. (re-showing the skeleton every poll cycle = flicker.)
        try {
            const [files, approvals] = await Promise.all([
                listFiles(opts),
                listApprovals(opts, "pending"),
            ]);
            const submissions = files.filter((f) => f.kind === "submission");
            const gradeRows = files.filter((f) => f.kind === "grade");
            const pendingGrades = approvals.filter((a) => a.action_kind === "grading_commit");
            setRows(submissions);
            setGrades(gradeRows);
            setPending(pendingGrades);
            setLoadError(false);
            const sid = selectedIdRef.current;
            if (sid) {
                const fresh = submissions.find((s) => s.file_id === sid);
                if (fresh) {
                    const prev = selectedSyncRef.current;
                    const fingerprint = rowFingerprint(fresh);
                    if (!prev || prev.id !== fresh.file_id || prev.fingerprint !== fingerprint) {
                        selectedSyncRef.current = { id: fresh.file_id, fingerprint };
                        onSelectRef.current(fresh);
                    }
                }
            }
        } catch {
            setRows([]);
            setGrades([]);
            setPending([]);
            setLoadError(true);
        } finally {
            setLoading(false);
        }
    }, [session?.token, product]); // eslint-disable-line react-hooks/exhaustive-deps -- stable poll identity

    useEffect(() => {
        void refresh();
        const intervalMs = 8000;
        const t = setInterval(() => {
            if (typeof document !== "undefined" && document.hidden) return;
            void refresh();
        }, intervalMs);
        return () => clearInterval(t);
    }, [refresh]);

    useEffect(() => {
        if (!session || product !== "education") return;
        let cancelled = false;
        void autogradeSubmissions({ token: session.token, product })
            .then(() => {
                if (!cancelled) void refresh();
            })
            .catch(() => {
                /* ingest-hook still drafts; poll will surface them */
            });
        return () => {
            cancelled = true;
        };
    }, [session?.token, product]); // eslint-disable-line react-hooks/exhaustive-deps -- mount-once autograde sweep

    useEffect(() => {
        const onKeyDown = (e: KeyboardEvent) => {
            if (e.key !== "ArrowUp" && e.key !== "ArrowDown") return;
            const tag = document.activeElement?.tagName;
            if (tag === "INPUT" || tag === "TEXTAREA") return;
            const items = listRef.current?.querySelectorAll<HTMLButtonElement>(".grading-submission-row");
            if (!items?.length) return;
            const idx = Array.from(items).findIndex((el) => el === document.activeElement);
            if (idx < 0) return;
            e.preventDefault();
            const next = e.key === "ArrowDown" ? Math.min(items.length - 1, idx + 1) : Math.max(0, idx - 1);
            items[next]?.focus();
            items[next]?.scrollIntoView({ block: "nearest" });
        };
        window.addEventListener("keydown", onKeyDown);
        return () => window.removeEventListener("keydown", onKeyDown);
    }, [rows.length]);

    const upload = async (files: FileList | File[]) => {
        if (!session) return;
        const opts = { token: session.token, product };
        for (const f of Array.from(files)) {
            setUploading(f.name);
            try {
                await ingestFile(opts, f, "submission");
            } catch {
                /* upload row stays; user can retry */
            }
        }
        setUploading(null);
        void refresh();
    };

    const statusLabel = (status: SubmissionStatus) => {
        if (status === "graded") return t("statusGraded", locale);
        if (status === "pending") return t("statusPending", locale);
        if (status === "grading") return t("statusGrading", locale);
        return t("statusUngraded", locale);
    };

    return (
        <div className="grading-submissions-pane space-y-4">
            <h2 className="grading-section-title font-display">{t("submissions", locale)}</h2>
            <EducationUploadZone
                dragOver={dragOver}
                uploading={uploading}
                hint={t("uploadHint", locale)}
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
                <SkeletonSubmissionList />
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
                    icon={<NavIconGrading className="h-7 w-7" />}
                    title={t("noSubmissions", locale)}
                    description={t("noSubmissionsHint", locale)}
                />
            ) : (
                <ul ref={listRef} className="grading-submission-list shinrai-card divide-y divide-[var(--line)]" role="list">
                    {rows.map((r) => {
                        const status = submissionStatus(r, grades, pending);
                        const selected = selectedId === r.file_id;
                        return (
                            <li key={r.file_id} role="listitem">
                                <button
                                    type="button"
                                    aria-selected={selected}
                                    className={`grading-submission-row w-full text-left ${selected ? "grading-submission-row-selected" : ""}`}
                                    onClick={() => onSelect(selected ? null : r)}
                                >
                                    <div className="min-w-0 flex-1">
                                        <p className="grading-submission-name truncate">{displayName(r)}</p>
                                        {/* The id alone filled this line with 40 hex characters that
                                            truncate to nothing useful. It stays — it is the key that
                                            matches a row to its gradebook record — but WHEN the sheet
                                            arrived is what tells a teacher which pile they are in, and
                                            the row had no time on it at all. */}
                                        <p className="grading-submission-meta">
                                            <span className="grading-submission-when">
                                                {new Date(r.created_at).toLocaleString(
                                                    locale === "ja" ? "ja-JP" : "en-US",
                                                    { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" },
                                                )}
                                            </span>
                                            <span className="grading-submission-id tabular truncate">
                                                {r.file_id}
                                            </span>
                                        </p>
                                    </div>
                                    <span
                                        className={`grading-status-chip grading-status-chip--${status}`}
                                    >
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

function toDraftView(d: ApprovalRow) {
    return {
        draft_id: d.draft_id,
        action_kind: d.action_kind as never,
        title: d.title,
        summary: d.summary,
        expires_at: d.expires_at,
        body: d.body,
        body_unavailable: d.body_unavailable,
        meta: d.meta,
    };
}

export function GradingCockpit({ selected }: { selected: FileRow | null }) {
    const { session, product, messages, locale } = useApp();
    const [pending, setPending] = useState<ApprovalRow[]>([]);
    const [grades, setGrades] = useState<FileRow[]>([]);
    const [domainGrades, setDomainGrades] = useState<DomainGrade[]>([]);
    const [students, setStudents] = useState<RosterStudent[]>([]);
    const [rubrics, setRubrics] = useState<RubricRecord[]>([]);
    const [loading, setLoading] = useState(true);

    const refresh = useCallback(async () => {
        if (!session) return;
        const opts = { token: session.token, product };
        // no setLoading(true) on (re)fetch — the 8s poll must refetch SILENTLY; useState(true)
        // covers first paint. (re-showing the skeleton every poll cycle = flicker.)
        try {
            const [approvals, files, domain, roster, rubricList] = await Promise.all([
                listApprovals(opts, "pending"),
                listFiles(opts),
                listDomainGrades(opts).catch(() => [] as DomainGrade[]),
                listRoster(opts).catch(() => [] as RosterStudent[]),
                listRubrics(opts).catch(() => [] as RubricRecord[]),
            ]);
            setPending(approvals.filter((a) => a.action_kind === "grading_commit"));
            setGrades(files.filter((f) => f.kind === "grade"));
            setDomainGrades(domain);
            setStudents(roster);
            setRubrics(rubricList);
        } catch {
            setPending([]);
            setGrades([]);
            setDomainGrades([]);
            setStudents([]);
            setRubrics([]);
        } finally {
            setLoading(false);
        }
    }, [session?.token, product]); // eslint-disable-line react-hooks/exhaustive-deps -- primitive deps: stable refresh identity

    const applyCorrections = (draftId: string) => async (items: GradeCorrectionItem[]) => {
        if (!session) return;
        await correctGradingDraft({ token: session.token, product }, draftId, items);
        await refresh();
    };

    useEffect(() => {
        void refresh();
        const t = setInterval(() => {
            if (typeof document !== "undefined" && document.hidden) return;
            void refresh();
        }, 8000);
        return () => clearInterval(t);
    }, [refresh]);

    // E2.2 batch review. `clean` means "no advisory check came back negative",
    // never "correct" — the machine cannot know that, and the copy says so.
    const { flagged, clean: cleanRows } = partitionBatch(pending);
    const needsAttention = flagged.length;
    const [sealingAll, setSealingAll] = useState(false);
    const [openCleanId, setOpenCleanId] = useState<string | null>(null);

    /** Seal every draft nothing was flagged on. NOT a moat bypass: each one is
     *  a separate POST /agent/approve with its own HMAC verification and
     *  one-shot CAS. It is one gesture standing for N decisions the teacher
     *  makes on a subset they have been shown — the flagged drafts are
     *  deliberately excluded and stay individual. Sequential, not parallel, so
     *  a mid-way failure leaves a coherent state and the rest still listed. */
    const sealClean = async () => {
        if (!session || sealingAll) return;
        setSealingAll(true);
        const opts = { token: session.token, product };
        for (const d of cleanRows) {
            try {
                await approveDraft(opts, d.draft_id);
            } catch {
                // Leave it pending and keep going: one expired or already-
                // resolved draft must not strand the rest of the class.
            }
        }
        setSealingAll(false);
        void refresh();
    };

    const filteredGrades = grades.filter((g) => {
        if (!selected) return true;
        const m = parseGradeMeta(g);
        return (
            m.submission_id === selected.file_id ||
            g.name.includes(selected.name) ||
            g.name.includes(selected.file_id)
        );
    });

    return (
        <div className="grading-cockpit space-y-8">
            {/* THE SEAL IS FIRST. It used to sit fourth, under the roster import,
                the rubric author and the webhook inbox — three panels a teacher
                touches once a term, stacked on top of the one thing only a human
                can do. `tabIndex={-1}` lets the cockpit bar's attention pill move
                FOCUS here, not just the viewport, so a keyboard user arrives
                where a mouse user is looking. */}
            <section
                id="grading-pending-approvals"
                tabIndex={-1}
                className={`grading-cockpit-section edu-seal-section${
                    pending.length > 0 ? " edu-seal-section--active" : ""
                }`}
            >
                <h2 className="grading-section-title font-display">{t("awaitingSeal", locale)}</h2>
                <p className="grading-section-subline">{messages.pendingGrades}</p>
                {loading ? (
                    <SkeletonSubmissionList count={2} />
                ) : pending.length === 0 ? (
                    <p className="grading-empty-line">{messages.noPendingGrades}</p>
                ) : (
                    <div className="stagger-in space-y-4">
                        {/* E2.2 — a class of 30 arrives as 30 drafts. Rank by what the
                            machine could not stand behind so the ones that need a human
                            are not buried among the ones that do not. */}
                        {needsAttention > 0 && (
                            <p className="grading-batch-summary" role="note">
                                ⚠ {needsAttention}
                                {locale === "ja"
                                    ? " 件は確認が必要です（先頭に表示）"
                                    : " need review — shown first"}
                                {cleanRows.length > 0 &&
                                    (locale === "ja"
                                        ? `・残り ${cleanRows.length} 件は指摘なし`
                                        : ` · ${cleanRows.length} with nothing flagged`)}
                            </p>
                        )}
                        {cleanRows.length > 1 && (
                            <div className="grading-batch-actions">
                                <button
                                    type="button"
                                    className="shinrai-btn"
                                    disabled={sealingAll}
                                    onClick={() => void sealClean()}
                                >
                                    {sealingAll
                                        ? locale === "ja"
                                            ? "承認中…"
                                            : "Sealing…"
                                        : locale === "ja"
                                          ? `指摘なしの ${cleanRows.length} 件を承認`
                                          : `Seal the ${cleanRows.length} with nothing flagged`}
                                </button>
                                <span className="grading-batch-note">
                                    {locale === "ja"
                                        ? "確認が必要な分は個別に残ります。"
                                        : "Anything needing review is left for you individually."}
                                </span>
                            </div>
                        )}
                        {flagged.map((d) => (
                            <div key={d.draft_id} className="grading-pending-wrap">
                                <ApprovalCard
                                    draft={toDraftView(d)}
                                    onResolved={() => void refresh()}
                                    onApplyGradeCorrections={applyCorrections(d.draft_id)}
                                />
                            </div>
                        ))}
                        {cleanRows.length === 1 && flagged.length === 0 ? (
                            <div className="grading-pending-wrap">
                                <ApprovalCard
                                    draft={toDraftView(cleanRows[0])}
                                    onResolved={() => void refresh()}
                                    onApplyGradeCorrections={applyCorrections(cleanRows[0].draft_id)}
                                />
                            </div>
                        ) : (
                            cleanRows.length > 0 && (
                            <div className="grading-batch-table-wrap">
                                {cleanRows.length > 1 && (
                                    <p className="grading-batch-table-caption">
                                        {t("nothingFlagged", locale)} · {cleanRows.length}
                                    </p>
                                )}
                                <ul className="grading-batch-table shinrai-card" role="list">
                                    {cleanRows.map((d) => {
                                        const open = openCleanId === d.draft_id;
                                        const score = scoreFromDraftBody(d.body);
                                        return (
                                            <li key={d.draft_id} className="grading-batch-row-block">
                                                <button
                                                    type="button"
                                                    className={`grading-batch-row${open ? " grading-batch-row-open" : ""}`}
                                                    aria-expanded={open}
                                                    onClick={() =>
                                                        setOpenCleanId(open ? null : d.draft_id)
                                                    }
                                                >
                                                    <span className="grading-batch-row-title truncate">
                                                        {d.title}
                                                    </span>
                                                    {score && (
                                                        <span className="grading-batch-row-score tabular">
                                                            {score}
                                                        </span>
                                                    )}
                                                    <span className="grading-batch-row-action">
                                                        {open ? t("hide", locale) : t("review", locale)}
                                                    </span>
                                                </button>
                                                {open && (
                                                    <div className="grading-pending-wrap">
                                                        <ApprovalCard
                                                            draft={toDraftView(d)}
                                                            onResolved={() => void refresh()}
                                                            onApplyGradeCorrections={applyCorrections(
                                                                d.draft_id,
                                                            )}
                                                        />
                                                    </div>
                                                )}
                                            </li>
                                        );
                                    })}
                                </ul>
                            </div>
                            )
                        )}
                    </div>
                )}
            </section>
            <section className="grading-cockpit-section">
                <h2 className="grading-section-title font-display">{messages.committedGrades}</h2>
                {loading ? (
                    <SkeletonSubmissionList count={2} />
                ) : filteredGrades.length === 0 ? (
                    <p className="grading-empty-line">{messages.noGrades}</p>
                ) : (
                    <ul className="stagger-in space-y-3">
                        {filteredGrades.map((g) => (
                            <li key={g.file_id}>
                                <GradeRecordCard
                                    row={g}
                                    locale={locale}
                                    messages={messages}
                                    domain={
                                        domainGrades.find((d) => d.file_record_id === g.file_id) ??
                                        domainGrades.find(
                                            (d) => d.submission_id === parseGradeMeta(g).submission_id,
                                        ) ??
                                        null
                                    }
                                    students={students}
                                    rubrics={rubrics}
                                    api={session ? { token: session.token, product } : null}
                                    onBind={(gradeId, studentId) => {
                                        if (!session) return;
                                        void bindGradeStudent(
                                            { token: session.token, product },
                                            gradeId,
                                            studentId,
                                        ).then(() => void refresh());
                                    }}
                                    onBindRubric={(gradeId, rubricId) => {
                                        if (!session) return;
                                        void bindGradeRubric(
                                            { token: session.token, product },
                                            gradeId,
                                            rubricId,
                                        ).then(() => void refresh());
                                    }}
                                />
                            </li>
                        ))}
                    </ul>
                )}
            </section>
            <EducationSetupPanels />
        </div>
    );
}
