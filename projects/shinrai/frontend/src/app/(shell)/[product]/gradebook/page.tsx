"use client";

/**
 * Gradebook — the class, after the sealing is done.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Grading is one sheet at a time; this is the view that only exists once a
 * cohort has been through it. Read-only by construction: it renders decisions
 * the teacher already sealed and offers no way to change one from here, because
 * a grade is changed by grading, not by editing a summary.
 *
 * Everything shown comes from BE/src/lib/gradebook.ts, including its two
 * honesty rules — a blank cell is NOT a zero, and a duplicate is reported
 * rather than merged.
 */
import { useCallback, useEffect, useState } from "react";
import { PageHeader } from "@/components/ui/PageHeader";
import { EmptyState } from "@/components/ui/EmptyState";
import { SkeletonSubmissionList } from "@/components/ui/Skeleton";
import { NavIconGrading } from "@/components/ui/NavIcons";
import { FeatureUnavailablePage } from "@/components/ui/FeatureUnavailablePage";
import { useApp } from "@/lib/app-context";
import { useProductSegmentGuard } from "@/lib/useProductSegmentGuard";
import { downloadGradebookCsv, getGradebook, type Gradebook } from "@/lib/coreClient";

const COPY = {
    title: { en: "Gradebook", ja: "成績一覧" },
    subtitle: {
        en: "Every grade you have sealed, as a class.",
        ja: "承認済みの採点を、クラス単位で表示します。",
    },
    empty: { en: "No grades committed yet", ja: "確定した採点がありません" },
    emptyHint: {
        en: "Grade submissions and approve them; the class appears here.",
        ja: "答案を採点して承認すると、ここにクラスが表示されます。",
    },
    students: { en: "Students", ja: "人数" },
    classMean: { en: "Class mean", ja: "平均点" },
    outOf: { en: "out of", ja: "／" },
    total: { en: "Total", ja: "合計" },
    mean: { en: "Mean", ja: "平均" },
    graded: { en: "Graded", ja: "採点数" },
    export: { en: "Export CSV", ja: "CSVを書き出す" },
    exporting: { en: "Preparing…", ja: "作成中…" },
    notGraded: { en: "not graded", ja: "未採点" },
    attention: {
        en: "More than one standard deviation below the class mean",
        ja: "クラス平均を1標準偏差以上下回っています",
    },
    duplicates: {
        en: "graded more than once — two records exist for one submission, so one of them should be rejected",
        ja: "件の提出物に採点が重複しています。1つの提出物に2つの記録があるため、いずれかを取り消してください",
    },
    blankNote: {
        en: "An empty cell means the student was not graded on that question — it is not a zero, and it is excluded from that question's mean.",
        ja: "空欄はその設問が採点されていないことを示します（0点ではなく、平均の計算からも除外されます）。",
    },
} as const;

export default function GradebookPage() {
    const blocked = useProductSegmentGuard("education");
    const { session, product, locale } = useApp();
    const [gb, setGb] = useState<Gradebook | null>(null);
    const [loading, setLoading] = useState(true);
    const [exporting, setExporting] = useState(false);

    const t = (k: keyof typeof COPY) => (locale === "ja" ? COPY[k].ja : COPY[k].en);

    const refresh = useCallback(async () => {
        if (!session || blocked) return;
        try {
            setGb(await getGradebook({ token: session.token, product }));
        } catch {
            setGb(null);
        } finally {
            setLoading(false);
        }
    }, [session?.token, product, blocked]); // eslint-disable-line react-hooks/exhaustive-deps -- primitive deps: stable refresh identity

    useEffect(() => {
        void refresh();
    }, [refresh]);

    if (blocked) return <FeatureUnavailablePage />;

    const attention = new Set(gb?.needs_attention ?? []);

    return (
        <div className="flex h-full min-h-0 flex-col">
            <PageHeader title={t("title")} subtitle={t("subtitle")} />
            <div className="edu-workspace min-h-0 flex-1 overflow-y-auto p-4 md:px-5">
                {loading ? (
                    <SkeletonSubmissionList count={3} />
                ) : !gb || gb.students.length === 0 ? (
                    <EmptyState
                        icon={<NavIconGrading className="h-7 w-7" />}
                        title={t("empty")}
                        description={t("emptyHint")}
                    />
                ) : (
                    <div className="edu-pane gradebook space-y-4">
                        <div className="gradebook-summary">
                            <span className="gradebook-stat">
                                <span className="gradebook-stat-label">{t("students")}</span>
                                <span className="gradebook-stat-value tabular">{gb.students.length}</span>
                            </span>
                            <span className="gradebook-stat">
                                <span className="gradebook-stat-label">{t("classMean")}</span>
                                <span className="gradebook-stat-value tabular">
                                    {gb.class_mean ?? "–"}{" "}
                                    <span className="gradebook-stat-of">
                                        {t("outOf")} {gb.class_max}
                                    </span>
                                </span>
                            </span>
                            <button
                                type="button"
                                className="shinrai-btn shinrai-btn-primary gradebook-export"
                                disabled={exporting}
                                onClick={() => {
                                    if (!session) return;
                                    setExporting(true);
                                    void downloadGradebookCsv({ token: session.token, product })
                                        .finally(() => setExporting(false));
                                }}
                            >
                                {exporting ? t("exporting") : t("export")}
                            </button>
                        </div>

                        {gb.duplicates.length > 0 && (
                            <p className="gradebook-duplicates" role="note">
                                ⚠ {gb.duplicates.length} {t("duplicates")}
                                <span className="gradebook-duplicate-ids">
                                    {" "}
                                    ({gb.duplicates.map((d) => d.submission_id).join(", ")})
                                </span>
                            </p>
                        )}

                        <div className="gradebook-scroll">
                            <table className="gradebook-table">
                                <thead>
                                    <tr>
                                        <th scope="col" className="gradebook-th-student">
                                            {t("students")}
                                        </th>
                                        {gb.questions.map((q) => (
                                            <th key={q.question_id} scope="col" className="tabular">
                                                {q.question_id}
                                                <span className="gradebook-th-max">/{q.max}</span>
                                            </th>
                                        ))}
                                        <th scope="col" className="tabular">{t("total")}</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    {gb.students.map((s) => (
                                        <tr
                                            key={s.submission_id}
                                            className={attention.has(s.submission_id) ? "gradebook-row--attention" : ""}
                                        >
                                            <th scope="row" className="gradebook-th-student">
                                                {s.submission_id}
                                                {attention.has(s.submission_id) && (
                                                    <span className="sr-only"> — {t("attention")}</span>
                                                )}
                                            </th>
                                            {gb.questions.map((q) => {
                                                const has = q.question_id in s.items;
                                                return (
                                                    <td
                                                        key={q.question_id}
                                                        className={`tabular${has ? "" : " gradebook-cell--blank"}`}
                                                        title={has ? undefined : t("notGraded")}
                                                    >
                                                        {has ? s.items[q.question_id] : "–"}
                                                    </td>
                                                );
                                            })}
                                            <td className="tabular gradebook-cell-total">
                                                {s.awarded}
                                                <span className="gradebook-th-max">/{s.max}</span>
                                            </td>
                                        </tr>
                                    ))}
                                </tbody>
                                <tfoot>
                                    <tr>
                                        <th scope="row" className="gradebook-th-student">{t("mean")}</th>
                                        {gb.questions.map((q) => (
                                            <td key={q.question_id} className="tabular">{q.mean}</td>
                                        ))}
                                        <td className="tabular">{gb.class_mean ?? "–"}</td>
                                    </tr>
                                    <tr>
                                        <th scope="row" className="gradebook-th-student">{t("graded")}</th>
                                        {gb.questions.map((q) => (
                                            <td key={q.question_id} className="tabular">{q.graded}</td>
                                        ))}
                                        <td className="tabular">{gb.students.length}</td>
                                    </tr>
                                </tfoot>
                            </table>
                        </div>

                        <p className="gradebook-note">{t("blankNote")}</p>
                    </div>
                )}
            </div>
        </div>
    );
}
