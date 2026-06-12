"use client";

/**
 * GradingCockpit — submissions → AI grade draft (via the dock) → moat commit →
 * grade records (P8·7 slice 3).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The agent grades CONVERSATIONALLY (dock chip → grading_commit mint); this
 * cockpit is the review surface: pending grading_commit approvals land here as
 * ApprovalCards (hanko stamp on approve) and committed grades read back from
 * the ns-gated files store (kind:"grade").
 */
import { ApprovalCard } from "@/components/approvals/ApprovalCard";
import { Markdown } from "@/components/trace/Markdown";
import { useApp } from "@/lib/app-context";
import { listApprovals, listFiles, type ApprovalRow, type FileRow } from "@/lib/coreClient";
import { useCallback, useEffect, useState } from "react";

function gradeMeta(row: FileRow): { score?: string; feedback?: string; submission?: string } {
    try {
        const m = JSON.parse(row.meta) as Record<string, string>;
        return {
            score: m.grades_json,
            feedback: m.feedback_md,
            submission: m.submission_id,
        };
    } catch {
        return {};
    }
}

export function GradingCockpit({ selected }: { selected: FileRow | null }) {
    const { session, product, messages } = useApp();
    const [pending, setPending] = useState<ApprovalRow[]>([]);
    const [grades, setGrades] = useState<FileRow[]>([]);

    const refresh = useCallback(async () => {
        if (!session) return;
        const opts = { token: session.token, product };
        try {
            const [approvals, files] = await Promise.all([
                listApprovals(opts, "pending"),
                listFiles(opts),
            ]);
            setPending(approvals.filter((a) => a.action_kind === "grading_commit"));
            setGrades(files.filter((f) => f.kind === "grade"));
        } catch {
            /* refresh again on next action */
        }
    }, [session, product]);

    useEffect(() => {
        void refresh();
        const t = setInterval(() => void refresh(), 8000);
        return () => clearInterval(t);
    }, [refresh]);

    return (
        <div className="space-y-6">
            <section id="grading-pending-approvals">
                <h2 className="font-display mb-2 text-lg font-semibold">
                    {messages.pendingGrades}
                </h2>
                {pending.length === 0 ? (
                    <p className="text-sm text-[var(--color-muted)]">{messages.noPendingGrades}</p>
                ) : (
                    <div className="stagger-in space-y-3">
                        {pending.map((d) => (
                            <ApprovalCard
                                key={d.draft_id}
                                draft={{
                                    draft_id: d.draft_id,
                                    action_kind: d.action_kind as never,
                                    title: d.title,
                                    summary: d.summary,
                                    expires_at: d.expires_at,
                                }}
                                onResolved={() => void refresh()}
                            />
                        ))}
                    </div>
                )}
            </section>
            <section>
                <h2 className="font-display mb-2 text-lg font-semibold">
                    {messages.committedGrades}
                </h2>
                {grades.length === 0 ? (
                    <p className="text-sm text-[var(--color-muted)]">{messages.noGrades}</p>
                ) : (
                    <ul className="stagger-in space-y-2">
                        {grades
                            .filter(
                                (g) =>
                                    !selected ||
                                    gradeMeta(g).submission === selected.file_id ||
                                    g.name.includes(selected.name) ||
                                    true,
                            )
                            .map((g) => {
                                const m = gradeMeta(g);
                                return (
                                    <li key={g.file_id} className="shinrai-card p-3 text-sm">
                                        <details>
                                            <summary className="flex cursor-pointer items-center justify-between gap-2">
                                                <span className="font-medium">{g.name}</span>
                                                <span className="tabular shrink-0 text-xs text-[var(--color-muted)]">
                                                    {new Date(g.created_at).toLocaleString()}
                                                </span>
                                            </summary>
                                            <div className="mt-2 border-t border-[var(--line)] pt-2">
                                                {m.score && (
                                                    <p className="text-xs">
                                                        <span className="text-[var(--color-muted)]">
                                                            {messages.score}:
                                                        </span>{" "}
                                                        <span className="tabular">{m.score}</span>
                                                    </p>
                                                )}
                                                {m.feedback && (
                                                    <div className="mt-1 text-xs text-[var(--color-muted)]">
                                                        <Markdown
                                                            content={m.feedback.slice(0, 800)}
                                                            citations={[]}
                                                            activeRef={null}
                                                            onCitationClick={() => undefined}
                                                        />
                                                    </div>
                                                )}
                                            </div>
                                        </details>
                                    </li>
                                );
                            })}
                    </ul>
                )}
            </section>
        </div>
    );
}
