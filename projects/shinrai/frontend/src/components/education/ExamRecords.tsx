"use client";

/**
 * ExamRecords — pending exam_publish approvals + published exam records
 * (P8·7 slice 4). Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { ApprovalCard } from "@/components/approvals/ApprovalCard";
import { useApp } from "@/lib/app-context";
import { listApprovals, listFiles, type ApprovalRow, type FileRow } from "@/lib/coreClient";
import { useCallback, useEffect, useState } from "react";

interface ExamQuestion {
    stem?: string;
    question?: string;
    choices?: string[];
    answer?: string;
    points?: number;
}

function questionsOf(row: FileRow): ExamQuestion[] {
    try {
        const m = JSON.parse(row.meta) as Record<string, unknown>;
        let raw = m.questions_json ?? m.questions ?? "[]";
        if (typeof raw === "string") raw = JSON.parse(raw);
        // tolerate object wrappers like {questions:[...]}
        if (raw && !Array.isArray(raw) && typeof raw === "object") {
            const o = raw as Record<string, unknown>;
            raw = o.questions ?? o.items ?? [];
        }
        if (!Array.isArray(raw)) return [];
        return raw.map((q) =>
            typeof q === "string" ? { stem: q } : (q as ExamQuestion),
        );
    } catch {
        return [];
    }
}

export function ExamRecords() {
    const { session, product, messages } = useApp();
    const [pending, setPending] = useState<ApprovalRow[]>([]);
    const [exams, setExams] = useState<FileRow[]>([]);

    const refresh = useCallback(async () => {
        if (!session) return;
        const opts = { token: session.token, product };
        try {
            const [approvals, files] = await Promise.all([
                listApprovals(opts, "pending"),
                listFiles(opts),
            ]);
            setPending(approvals.filter((a) => a.action_kind === "exam_publish"));
            setExams(files.filter((f) => f.kind === "exam"));
        } catch {
            /* next poll */
        }
    }, [session, product]);

    useEffect(() => {
        void refresh();
        const t = setInterval(() => void refresh(), 8000);
        return () => clearInterval(t);
    }, [refresh]);

    return (
        <div className="space-y-6">
            <section id="exams-pending-approvals">
                <h2 className="font-display mb-2 text-lg font-semibold">{messages.pendingExams}</h2>
                {pending.length === 0 ? (
                    <p className="text-sm text-[var(--color-muted)]">{messages.noPendingExams}</p>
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
                <h2 className="font-display mb-2 text-lg font-semibold">{messages.publishedExams}</h2>
                {exams.length === 0 ? (
                    <p className="text-sm text-[var(--color-muted)]">{messages.noExams}</p>
                ) : (
                    <ul className="stagger-in space-y-2">
                        {exams.map((e) => {
                            const qs = questionsOf(e);
                            return (
                                <li key={e.file_id} className="shinrai-card p-3 text-sm">
                                    <details>
                                        <summary className="cursor-pointer">
                                            <span className="font-display font-semibold">{e.name}</span>
                                            <span className="ml-2 text-xs text-[var(--color-muted)]">
                                                {qs.length} {messages.questionsCount} ·{" "}
                                                {new Date(e.created_at).toLocaleDateString()}
                                            </span>
                                        </summary>
                                        <ol className="mt-2 list-decimal space-y-2 pl-5">
                                            {qs.map((q, i) => (
                                                <li key={i}>
                                                    <p>{q.stem ?? q.question ?? ""}</p>
                                                    {q.choices && (
                                                        <ul className="mt-1 list-disc pl-4 text-xs text-[var(--color-muted)]">
                                                            {q.choices.map((c, j) => (
                                                                <li key={j}>{c}</li>
                                                            ))}
                                                        </ul>
                                                    )}
                                                    {typeof q.points === "number" && (
                                                        <p className="tabular mt-0.5 text-xs text-[var(--color-muted)]">
                                                            {q.points} {messages.points}
                                                        </p>
                                                    )}
                                                </li>
                                            ))}
                                        </ol>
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
