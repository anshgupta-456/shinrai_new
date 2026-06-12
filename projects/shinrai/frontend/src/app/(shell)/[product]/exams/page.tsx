"use client";

import { useCallback, useEffect, useState } from "react";
import { AgentBriefing } from "@/components/agent/AgentBriefing";
import { AssistantDock } from "@/components/dock/AssistantDock";
import { ExamRecords } from "@/components/education/ExamRecords";
import { FilesView } from "@/components/files/FilesView";
import { PageHeader } from "@/components/ui/PageHeader";
import { useApp } from "@/lib/app-context";
import { useProductSegmentGuard } from "@/lib/useProductSegmentGuard";
import { listApprovals, listFiles, type FileRow } from "@/lib/coreClient";

const SOURCE_KINDS = ["exam_source"];

export default function ExamsPage() {
    useProductSegmentGuard("education");
    const { messages, session, product } = useApp();
    const [selected, setSelected] = useState<FileRow | null>(null);
    const [sourceCount, setSourceCount] = useState(0);
    const [examCount, setExamCount] = useState(0);
    const [pendingExams, setPendingExams] = useState(0);
    const [loading, setLoading] = useState(true);

    const refreshPulse = useCallback(async () => {
        if (!session) return;
        setLoading(true);
        const opts = { token: session.token, product };
        try {
            const [files, approvals] = await Promise.all([
                listFiles(opts),
                listApprovals(opts, "pending"),
            ]);
            setSourceCount(files.filter((f) => SOURCE_KINDS.includes(f.kind)).length);
            setExamCount(files.filter((f) => f.kind === "exam").length);
            setPendingExams(approvals.filter((a) => a.action_kind === "exam_publish").length);
        } catch {
            setSourceCount(0);
            setExamCount(0);
            setPendingExams(0);
        } finally {
            setLoading(false);
        }
    }, [session, product]);

    useEffect(() => {
        void refreshPulse();
        const t = setInterval(() => void refreshPulse(), 8000);
        return () => clearInterval(t);
    }, [refreshPulse]);

    const statusLine = messages.agentExamsStatus
        .replace("{sources}", String(sourceCount))
        .replace("{records}", String(examCount));

    return (
        <div className="flex h-full min-h-0 flex-col">
            <PageHeader title={messages.educationExamsTitle} subtitle={messages.examsSubtitle} />
            <div className="shrink-0 px-4 pt-3 md:px-5">
                <AgentBriefing
                    page="exams"
                    status={statusLine}
                    loading={loading}
                    signals={
                        pendingExams > 0
                            ? [{ count: pendingExams, label: messages.pendingApproval }]
                            : []
                    }
                    actions={[
                        { label: messages.agentExamsDraftBatch, prompt: messages.agentExamsDraftBatchPrompt },
                        { label: messages.dockDraftQuestions, prompt: messages.dockDraftQuestionsPrompt },
                        { label: messages.dockPublishExam, prompt: messages.dockPublishExamPrompt },
                    ]}
                />
            </div>
            <div className="flex min-h-0 flex-1 flex-col gap-6 overflow-y-auto p-4 md:px-5 lg:flex-row lg:overflow-hidden">
                <section className="lg:flex lg:min-h-0 lg:w-[44%] lg:min-w-0 lg:flex-col lg:overflow-y-auto">
                    <p className="mb-4 text-sm text-[var(--color-muted)]">{messages.examSourcesHint}</p>
                    <FilesView onSelect={setSelected} kindFilter={SOURCE_KINDS} />
                </section>
                <section className="lg:min-h-0 lg:min-w-0 lg:flex-1 lg:overflow-y-auto">
                    <ExamRecords />
                </section>
            </div>
            <AssistantDock
                page="exams"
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
