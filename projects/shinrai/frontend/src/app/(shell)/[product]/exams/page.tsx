"use client";

import { useCallback, useEffect, useState } from "react";
import { AssistantDock } from "@/components/dock/AssistantDock";
import { EducationCockpitBar } from "@/components/education/EducationCockpitBar";
import { ExamRecords, ExamSourceList } from "@/components/education/ExamRecords";
import { FileViewer } from "@/components/files/FileViewer";
import { PageHeader } from "@/components/ui/PageHeader";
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

    if (blocked) {
        return <FeatureUnavailablePage />;
    }

    return (
        // §5b: the frame owns the height; each pane scrolls itself. See the note
        // on the grading page — the page-level scroller and the ~660px of
        // briefing/command-centre/workflow-rail preamble that forced it are both
        // gone, and the paper a teacher must read to the bottom before sealing
        // now scrolls in its OWN pane instead of dragging the whole page.
        <div className="flex h-full min-h-0 flex-col">
            <PageHeader
                title={messages.educationExamsTitle}
                subtitle={messages.examsSubtitle}
                variant="compact"
            />
            <EducationCockpitBar
                page="exams"
                loading={loading}
                stats={[
                    {
                        label: locale === "ja" ? "教材" : "sources",
                        value: sourceCount,
                    },
                    {
                        label: locale === "ja" ? "公開済み" : "published",
                        value: examCount,
                    },
                ]}
                attention={{
                    count: pendingExams,
                    label: locale === "ja" ? "印鑑をお待ちしています" : "awaiting your seal",
                    targetId: "exams-pending-approvals",
                }}
                actions={[
                    {
                        label: messages.agentExamsDraftBatch,
                        prompt: messages.agentExamsDraftBatchPrompt,
                    },
                    { label: messages.dockDraftQuestions, prompt: messages.dockDraftQuestionsPrompt },
                    { label: messages.dockPublishExam, prompt: messages.dockPublishExamPrompt },
                ]}
            />
            <div className="exams-page-layout cockpit-content-row flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-4 md:px-5 lg:flex-row lg:gap-4 lg:overflow-hidden">
                <section
                    className={`exams-page-sources min-h-0 lg:flex lg:min-w-0 lg:flex-col lg:overflow-y-auto ${
                        // 44% for a list of filenames, while the seal cards and the
                        // published papers beside it wrapped in the remainder. Same
                        // trade as the grading list: the list needs a filename and a
                        // chip, the reading has no upper bound.
                        selected ? "hidden lg:flex lg:w-[30%]" : "lg:w-[34%]"
                    }`}
                >
                    <ExamSourceList selectedId={selected?.file_id ?? null} onSelect={setSelected} />
                </section>
                {selected && (
                    <section className="exams-page-viewer flex min-h-0 min-w-0 flex-1 flex-col lg:w-[34%]">
                        <FileViewer row={selected} onClose={() => setSelected(null)} />
                    </section>
                )}
                <section className="exams-page-records min-h-0 min-w-0 flex-1 overflow-y-auto">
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
                    {
                        label: messages.agentExamsDraftBatch,
                        prompt: messages.agentExamsDraftBatchPrompt,
                    },
                    { label: messages.dockDraftQuestions, prompt: messages.dockDraftQuestionsPrompt },
                    { label: messages.dockPublishExam, prompt: messages.dockPublishExamPrompt },
                ]}
            />
        </div>
    );
}
