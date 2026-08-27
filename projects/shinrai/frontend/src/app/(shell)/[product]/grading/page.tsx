"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { AgentBriefing } from "@/components/agent/AgentBriefing";
import { PageCommandCenter } from "@/components/agent/PageCommandCenter";
import { AssistantDock } from "@/components/dock/AssistantDock";
import { GradingCockpit, SubmissionList } from "@/components/education/GradingCockpit";
import { FileViewer } from "@/components/files/FileViewer";
import { PageHeader } from "@/components/ui/PageHeader";
import { WorkflowRail } from "@/components/ui/WorkflowRail";
import { FeatureUnavailablePage } from "@/components/ui/FeatureUnavailablePage";
import { useApp } from "@/lib/app-context";
import { useProductSegmentGuard } from "@/lib/useProductSegmentGuard";
import { listApprovals, listFiles, type FileRow } from "@/lib/coreClient";

export default function GradingPage() {
    const blocked = useProductSegmentGuard("education");
    const { messages, session, product, locale } = useApp();
    const [selected, setSelected] = useState<FileRow | null>(null);
    const [submissionCount, setSubmissionCount] = useState(0);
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
            setPendingGrades(approvals.filter((a) => a.action_kind === "grading_commit").length);
        } catch {
            setSubmissionCount(0);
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

    const statusLine = messages.agentGradingStatus
        .replace("{submissions}", String(submissionCount))
        .replace("{pending}", String(pendingGrades));

    if (blocked) {
        return <FeatureUnavailablePage />;
    }

    return (
        // THE PAGE SCROLLS. The shell is `h-screen overflow-hidden` and
        // `#shinrai-main` is `overflow-hidden`, so if this page does not scroll,
        // nothing does — and the header + briefing + workflow rail are ~660px
        // before the panes even start. On a laptop viewport that pushed the
        // seal card below an edge with no way to reach it: the moat's own
        // approve surface, unreachable. `overflow-y-auto` here is the page
        // scroller; the panes below keep their independent scrolling for tall
        // viewports (see the min-height note on the content row).
        <div className="flex h-full min-h-0 flex-col overflow-y-auto">
            <PageHeader title={messages.educationGradingTitle} subtitle={messages.gradingSubtitle} />
            <div className="page-cockpit-rail shrink-0">
                <AgentBriefing
                    page="grading"
                    status={statusLine}
                    loading={loading}
                    signals={
                        pendingGrades > 0
                            ? [
                                  {
                                      count: pendingGrades,
                                      label: messages.pendingGrades,
                                      onClick: () =>
                                          document
                                              .getElementById("grading-pending-approvals")
                                              ?.scrollIntoView({ behavior: "smooth" }),
                                  },
                              ]
                            : []
                    }
                    actions={[
                        { label: messages.agentGradingBatch, prompt: messages.agentGradingBatchPrompt },
                        { label: messages.dockGrade, prompt: gradePrompt },
                        { label: messages.dockRubricHelp, prompt: messages.dockRubricHelpPrompt },
                    ]}
                />
                <PageCommandCenter
                    title={messages.gradingCommandCenter}
                    items={[
                        {
                            label: messages.gradingCommandQueue,
                            value: messages.gradingCommandQueueValue.replace(
                                "{submissions}",
                                String(submissionCount),
                            ),
                            detail: messages.gradingCommandQueueDetail,
                            state: submissionCount > 0 ? "ready" : "waiting",
                        },
                        {
                            label: messages.gradingCommandEvidence,
                            value: selected
                                ? messages.gradingCommandEvidenceSelected
                                : messages.gradingCommandEvidenceValue,
                            detail: selected
                                ? messages.gradingCommandEvidenceSelectedDetail
                                : messages.gradingCommandEvidenceDetail,
                            state: selected ? "ready" : "waiting",
                        },
                        {
                            label: messages.gradingCommandTrust,
                            value: messages.gradingCommandTrustValue.replace(
                                "{pending}",
                                String(pendingGrades),
                            ),
                            detail: messages.gradingCommandTrustDetail,
                            state: pendingGrades > 0 ? "attention" : "ready",
                        },
                    ]}
                />
                <WorkflowRail
                    title={locale === "ja" ? "採点ワークフロー" : "Grading workflow"}
                    steps={[
                        {
                            label: locale === "ja" ? "答案アップロード" : "Upload submissions",
                            detail: messages.submissionsHint,
                            state: submissionCount > 0 ? "ready" : "waiting",
                        },
                        {
                            label: locale === "ja" ? "教材/ルーブリック参照" : "Rubric evidence",
                            detail:
                                locale === "ja"
                                    ? "Files/Brainの教材と採点基準を根拠にする"
                                    : "Use uploaded materials and rubrics from Files/Brain as evidence.",
                            state: selected ? "ready" : "waiting",
                        },
                        {
                            label: locale === "ja" ? "AI採点ドラフト" : "AI grade draft",
                            detail:
                                locale === "ja"
                                    ? "アップロードごとに採点ドラフトが始まります。確定は印鑑です。"
                                    : "Each upload drafts a grade. The seal is still yours.",
                            state: pendingGrades > 0 ? "attention" : submissionCount > 0 ? "ready" : "waiting",
                        },
                        {
                            label: locale === "ja" ? "教師承認" : "Teacher seal",
                            detail: messages.gradingCommandTrustDetail,
                            state: pendingGrades > 0 ? "attention" : "waiting",
                        },
                        {
                            label: locale === "ja" ? "成績記録" : "Grade record",
                            detail: messages.committedGrades,
                            state: pendingGrades === 0 && submissionCount > 0 ? "ready" : "waiting",
                        },
                    ]}
                />
            </div>
            {/* `lg:overflow-hidden` used to live here, which is what trapped the
                content: the row refused to grow and the panes refused to hand
                scrolling back to the page, so anything past the fold was simply
                gone. The row may now grow, and `lg:min-h-[34rem]` keeps the
                two-pane workspace usable rather than letting flex crush it to a
                sliver on a short viewport — at which point the page scroller
                above takes over. `cockpit-content-row` is a real rule in
                globals.css, not a Tailwind arbitrary value: `lg:min-h-[34rem]`
                was never generated by this build and computed to nothing. */}
            <div className="cockpit-content-row flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-4 md:px-5 lg:flex-row lg:gap-4">
                <section
                    className={`min-h-0 lg:flex lg:min-w-0 lg:flex-col lg:overflow-y-auto ${
                        selected ? "hidden lg:flex lg:w-[30%]" : "lg:w-[44%]"
                    }`}
                >
                    <p className="mb-4 text-sm text-[var(--color-muted)]">{messages.submissionsHint}</p>
                    <SubmissionList
                        selectedId={selected?.file_id ?? null}
                        onSelect={setSelected}
                    />
                </section>
                {selected && (
                    <section className="flex min-h-0 min-w-0 flex-1 flex-col lg:w-[34%]">
                        <FileViewer row={selected} onClose={() => setSelected(null)} />
                    </section>
                )}
                <section className="min-h-0 min-w-0 flex-1 overflow-y-auto lg:overflow-y-auto">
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
