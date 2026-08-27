"use client";

import { useCallback, useEffect, useState } from "react";
import { AgentBriefing } from "@/components/agent/AgentBriefing";
import { PageCommandCenter } from "@/components/agent/PageCommandCenter";
import { AssistantDock } from "@/components/dock/AssistantDock";
import { ExamRecords, ExamSourceList } from "@/components/education/ExamRecords";
import { FileViewer } from "@/components/files/FileViewer";
import { PageHeader } from "@/components/ui/PageHeader";
import { WorkflowRail } from "@/components/ui/WorkflowRail";
import { FeatureUnavailablePage } from "@/components/ui/FeatureUnavailablePage";
import { useApp } from "@/lib/app-context";
import { useProductSegmentGuard } from "@/lib/useProductSegmentGuard";
import { listApprovals, listFiles, type FileRow } from "@/lib/coreClient";

export default function ExamsPage() {
    const blocked = useProductSegmentGuard("education");
    const { messages, session, product, locale } = useApp();
    const [selected, setSelected] = useState<FileRow | null>(null);
    const [sourceCount, setSourceCount] = useState(0);
    const [examCount, setExamCount] = useState(0);
    const [pendingExams, setPendingExams] = useState(0);
    const [loading, setLoading] = useState(true);

    const refreshPulse = useCallback(async () => {
        if (!session || blocked) return;
        // NO setLoading(true) on (re)fetch: the useState(true) initial shows the skeleton once;
        // the 8s poll must refetch SILENTLY or it re-shows the skeleton every cycle = flicker.
        const opts = { token: session.token, product };
        try {
            const [files, approvals] = await Promise.all([
                listFiles(opts),
                listApprovals(opts, "pending"),
            ]);
            setSourceCount(files.filter((f) => f.kind === "exam_source").length);
            setExamCount(files.filter((f) => f.kind === "exam").length);
            setPendingExams(approvals.filter((a) => a.action_kind === "exam_publish").length);
        } catch {
            setSourceCount(0);
            setExamCount(0);
            setPendingExams(0);
        } finally {
            setLoading(false);
        }
    }, [session?.token, product, blocked]); // eslint-disable-line react-hooks/exhaustive-deps -- primitive deps: stable refresh identity

    useEffect(() => {
        void refreshPulse();
        const t = setInterval(() => void refreshPulse(), 8000);
        return () => clearInterval(t);
    }, [refreshPulse]);

    const statusLine = messages.agentExamsStatus
        .replace("{sources}", String(sourceCount))
        .replace("{records}", String(examCount));

    if (blocked) {
        return <FeatureUnavailablePage />;
    }

    return (
        // Page scroller — same fix as the grading cockpit, and for the same
        // reason: the shell is `h-screen overflow-hidden`, so a page that does
        // not scroll strands everything below the fold. Exams matters as much
        // as grading here, because the paper itself is what a teacher has to
        // read all the way down before sealing it.
        <div className="flex h-full min-h-0 flex-col overflow-y-auto">
            <PageHeader title={messages.educationExamsTitle} subtitle={messages.examsSubtitle} />
            <div className="page-cockpit-rail shrink-0">
                <AgentBriefing
                    page="exams"
                    status={statusLine}
                    loading={loading}
                    signals={
                        pendingExams > 0
                            ? [
                                  {
                                      count: pendingExams,
                                      label: messages.pendingApproval,
                                      onClick: () =>
                                          document
                                              .getElementById("exams-pending-approvals")
                                              ?.scrollIntoView({ behavior: "smooth" }),
                                  },
                              ]
                            : []
                    }
                    actions={[
                        { label: messages.agentExamsDraftBatch, prompt: messages.agentExamsDraftBatchPrompt },
                        { label: messages.dockDraftQuestions, prompt: messages.dockDraftQuestionsPrompt },
                        { label: messages.dockPublishExam, prompt: messages.dockPublishExamPrompt },
                    ]}
                />
                <PageCommandCenter
                    title={messages.examsCommandCenter}
                    items={[
                        {
                            label: messages.examsCommandSources,
                            value: messages.examsCommandSourcesValue.replace(
                                "{sources}",
                                String(sourceCount),
                            ),
                            detail: messages.examsCommandSourcesDetail,
                            state: sourceCount > 0 ? "ready" : "waiting",
                        },
                        {
                            label: messages.examsCommandBlueprint,
                            value: messages.examsCommandBlueprintValue.replace(
                                "{records}",
                                String(examCount),
                            ),
                            detail: selected
                                ? messages.examsCommandBlueprintSelectedDetail
                                : messages.examsCommandBlueprintDetail,
                            state: selected || examCount > 0 ? "ready" : "waiting",
                        },
                        {
                            label: messages.examsCommandTrust,
                            value: messages.examsCommandTrustValue.replace(
                                "{pending}",
                                String(pendingExams),
                            ),
                            detail: messages.examsCommandTrustDetail,
                            state: pendingExams > 0 ? "attention" : "ready",
                        },
                    ]}
                />
                <WorkflowRail
                    title={locale === "ja" ? "試験作成ワークフロー" : "Exam workflow"}
                    steps={[
                        {
                            label: locale === "ja" ? "章/教材アップロード" : "Upload chapters",
                            detail: messages.examSourcesHint,
                            state: sourceCount > 0 ? "ready" : "waiting",
                        },
                        {
                            label: locale === "ja" ? "自動索引" : "Index (automatic)",
                            detail: messages.examsCommandSourcesDetail,
                            state: sourceCount > 0 ? "ready" : "waiting",
                        },
                        {
                            label: locale === "ja" ? "設問ドラフト" : "Question draft",
                            detail:
                                locale === "ja"
                                    ? "アップロード後に自動作成。教師は印鑑だけ。"
                                    : "Drafted automatically after upload. You only seal.",
                            state: pendingExams > 0 || examCount > 0 ? "ready" : sourceCount > 0 ? "waiting" : "waiting",
                        },
                        {
                            label: locale === "ja" ? "公開承認" : "Publish approval",
                            detail: messages.examsCommandTrustDetail,
                            state: pendingExams > 0 ? "attention" : "waiting",
                        },
                        {
                            label: locale === "ja" ? "試験記録" : "Exam record",
                            detail: messages.publishedExams,
                            state: examCount > 0 ? "ready" : "waiting",
                        },
                    ]}
                />
            </div>
            <div className="exams-page-layout cockpit-content-row flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-4 md:px-5 lg:flex-row lg:gap-4">
                <section
                    className={`exams-page-sources min-h-0 lg:flex lg:min-w-0 lg:flex-col lg:overflow-y-auto ${
                        selected ? "hidden lg:flex lg:w-[30%]" : "lg:w-[44%]"
                    }`}
                >
                    <ExamSourceList
                        selectedId={selected?.file_id ?? null}
                        onSelect={setSelected}
                    />
                </section>
                {selected && (
                    <section className="exams-page-viewer flex min-h-0 min-w-0 flex-1 flex-col lg:w-[34%]">
                        <FileViewer row={selected} onClose={() => setSelected(null)} />
                    </section>
                )}
                <section className="exams-page-records min-h-0 min-w-0 flex-1 overflow-y-auto lg:overflow-y-auto">
                    <ExamRecords selected={selected} />
                </section>
            </div>
            <AssistantDock
                page="exams"
                documentId={selected?.file_id ?? null}
                context={
                    selected
                        ? `Selected exam source: ${selected.name} (file_id ${selected.file_id}); its content is in the knowledge base.`
                        : sourceCount > 0
                          ? `${sourceCount} exam sources uploaded; ${examCount} published exams; ${pendingExams} drafts awaiting approval.`
                          : null
                }
                suggestions={[
                    { label: messages.agentExamsDraftBatch, prompt: messages.agentExamsDraftBatchPrompt },
                    { label: messages.dockDraftQuestions, prompt: messages.dockDraftQuestionsPrompt },
                    { label: messages.dockPublishExam, prompt: messages.dockPublishExamPrompt },
                ]}
            />
        </div>
    );
}
