"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { AssistantDock } from "@/components/dock/AssistantDock";
import { EducationCockpitBar } from "@/components/education/EducationCockpitBar";
import { GradingCockpit, SubmissionList } from "@/components/education/GradingCockpit";
import { FileViewer } from "@/components/files/FileViewer";
import { PageHeader } from "@/components/ui/PageHeader";
import { FeatureUnavailablePage } from "@/components/ui/FeatureUnavailablePage";
import { useApp } from "@/lib/app-context";
import { useProductSegmentGuard } from "@/lib/useProductSegmentGuard";
import { listApprovals, listFiles, type FileRow } from "@/lib/coreClient";

export default function GradingPage() {
    const blocked = useProductSegmentGuard("education");
    const { messages, session, product, locale } = useApp();
    const [selected, setSelected] = useState<FileRow | null>(null);
    const [submissionCount, setSubmissionCount] = useState(0);
    const [gradedCount, setGradedCount] = useState(0);
    const [pendingGrades, setPendingGrades] = useState(0);
    const [loading, setLoading] = useState(true);

    const refreshPulse = useCallback(async () => {
        if (!session || blocked) return;
        // no setLoading(true) on (re)fetch — the 8s poll refetches SILENTLY (useState(true)
        // covers first paint); re-showing the skeleton every cycle = flicker.
        const opts = { token: session.token, product };
        try {
            const [files, approvals] = await Promise.all([
                listFiles(opts),
                listApprovals(opts, "pending"),
            ]);
            setSubmissionCount(files.filter((f) => f.kind === "submission").length);
            setGradedCount(files.filter((f) => f.kind === "grade").length);
            setPendingGrades(approvals.filter((a) => a.action_kind === "grading_commit").length);
        } catch {
            setSubmissionCount(0);
            setGradedCount(0);
            setPendingGrades(0);
        } finally {
            setLoading(false);
        }
    }, [session?.token, product, blocked]); // eslint-disable-line react-hooks/exhaustive-deps -- primitive deps: stable refresh identity

    useEffect(() => {
        void refreshPulse();
        const t = setInterval(() => void refreshPulse(), 8000);
        return () => clearInterval(t);
    }, [refreshPulse]);

    const gradePrompt = useMemo(
        () =>
            selected
                ? messages.dockGradePrompt
                      .replace("{id}", selected.file_id)
                      .replace("{name}", selected.name)
                : messages.dockGradePromptGeneric,
        [selected, messages],
    );

    if (blocked) {
        return <FeatureUnavailablePage />;
    }

    return (
        // §5b RESTORED: the frame owns the height and each pane scrolls itself.
        //
        // This page used to be `overflow-y-auto` — a page-level scroller added
        // because the briefing + command centre + workflow rail were ~660px of
        // preamble and the panes could not be reached past them. The preamble is
        // now ONE bar, so the panes fit again and the scroller comes off. That
        // matters beyond tidiness: with a page scroller, the submission list and
        // the seal column scrolled together, so reading a long answer sheet
        // dragged the seal card away from you.
        <div className="flex h-full min-h-0 flex-col">
            <PageHeader
                title={messages.educationGradingTitle}
                subtitle={messages.gradingSubtitle}
                variant="compact"
            />
            <EducationCockpitBar
                page="grading"
                loading={loading}
                stats={[
                    {
                        label: locale === "ja" ? "答案" : "submissions",
                        value: submissionCount,
                    },
                    {
                        label: locale === "ja" ? "確定済み" : "graded",
                        value: gradedCount,
                    },
                ]}
                attention={{
                    count: pendingGrades,
                    label: locale === "ja" ? "印鑑をお待ちしています" : "awaiting your seal",
                    targetId: "grading-pending-approvals",
                }}
                actions={[
                    { label: messages.agentGradingBatch, prompt: messages.agentGradingBatchPrompt },
                    { label: messages.dockGrade, prompt: gradePrompt },
                    { label: messages.dockRubricHelp, prompt: messages.dockRubricHelpPrompt },
                ]}
            />
            <div className="cockpit-content-row flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-4 md:px-5 lg:flex-row lg:gap-4 lg:overflow-hidden">
                {/* 44% went to a list of one-line rows while the cockpit beside it —
                    the seal card, the rubric, the feedback a teacher actually reads —
                    was squeezed into the remainder and wrapped. The list needs enough
                    width for a filename and a status chip; the reading does not have
                    an upper bound. 34% is the widest row content plus its chip. */}
                <section
                    className={`min-h-0 lg:flex lg:min-w-0 lg:flex-col lg:overflow-y-auto ${
                        selected ? "hidden lg:flex lg:w-[30%]" : "lg:w-[34%]"
                    }`}
                >
                    <SubmissionList selectedId={selected?.file_id ?? null} onSelect={setSelected} />
                </section>
                {selected && (
                    <section className="flex min-h-0 min-w-0 flex-1 flex-col lg:w-[34%]">
                        <FileViewer row={selected} onClose={() => setSelected(null)} />
                    </section>
                )}
                <section className="min-h-0 min-w-0 flex-1 overflow-y-auto">
                    <GradingCockpit selected={selected} />
                </section>
            </div>
            <AssistantDock
                page="grading"
                documentId={selected?.file_id ?? null}
                context={
                    selected
                        ? `Selected submission file_id: ${selected.file_id}, name: ${selected.name} (uploaded ${selected.created_at}). Its content is in the knowledge base.`
                        : submissionCount > 0
                          ? `${submissionCount} submissions uploaded; ${pendingGrades} grade drafts awaiting approval.`
                          : null
                }
                suggestions={[
                    { label: messages.agentGradingBatch, prompt: messages.agentGradingBatchPrompt },
                    { label: messages.dockGrade, prompt: gradePrompt },
                    { label: messages.dockRubricHelp, prompt: messages.dockRubricHelpPrompt },
                ]}
            />
        </div>
    );
}
