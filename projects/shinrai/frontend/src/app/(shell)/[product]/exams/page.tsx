"use client";

import { useEffect, useState } from "react";
import { AssistantDock } from "@/components/dock/AssistantDock";
import { EducationCockpitBar } from "@/components/education/EducationCockpitBar";
import { EducationKeyboardStrip } from "@/components/education/EducationKeyboardStrip";
import {
    EducationMobilePaneSwitcher,
    type EducationMobilePane,
} from "@/components/education/EducationMobilePaneSwitcher";
import { ExamRecords, ExamSourceList } from "@/components/education/ExamRecords";
import { useEducationPulse } from "@/components/education/useEducationPulse";
import { FileViewer } from "@/components/files/FileViewer";
import { PageHeader } from "@/components/ui/PageHeader";
import { FeatureUnavailablePage } from "@/components/ui/FeatureUnavailablePage";
import { useApp } from "@/lib/app-context";
import { useProductSegmentGuard } from "@/lib/useProductSegmentGuard";
import { type FileRow } from "@/lib/coreClient";

export default function ExamsPage() {
    const blocked = useProductSegmentGuard("education");
    const { messages, session, product, locale } = useApp();
    const [selected, setSelected] = useState<FileRow | null>(null);
    const [mobilePane, setMobilePane] = useState<EducationMobilePane>("list");
    const { sources, exams, pendingExams, loading } = useEducationPulse();

    useEffect(() => {
        if (selected) setMobilePane("preview");
    }, [selected?.file_id]);

    if (blocked) {
        return <FeatureUnavailablePage />;
    }

    return (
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
                        value: sources,
                    },
                    {
                        label: locale === "ja" ? "公開済み" : "published",
                        value: exams,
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
            <EducationMobilePaneSwitcher
                pane={mobilePane}
                onPaneChange={setMobilePane}
                locale={locale}
                hasPreview={Boolean(selected)}
            />
            <div className="edu-workspace edu-workspace--exams flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-4 md:px-5 lg:flex-row lg:gap-4 lg:overflow-hidden">
                <section
                    className={`edu-pane exams-page-sources min-h-0 lg:flex lg:min-w-0 lg:flex-col lg:overflow-y-auto ${
                        mobilePane === "list" ? "flex" : "hidden lg:flex"
                    } ${selected ? "lg:w-[30%]" : "lg:w-[34%]"}`}
                >
                    <ExamSourceList selectedId={selected?.file_id ?? null} onSelect={setSelected} />
                </section>
                {selected && (
                    <section
                        className={`edu-pane exams-page-viewer flex min-h-0 min-w-0 flex-1 flex-col lg:w-[34%] ${
                            mobilePane === "preview" ? "flex" : "hidden lg:flex"
                        }`}
                    >
                        <FileViewer row={selected} onClose={() => setSelected(null)} />
                    </section>
                )}
                <section
                    className={`edu-pane exams-page-records min-h-0 min-w-0 flex-1 overflow-y-auto ${
                        mobilePane === "review" ? "block" : "hidden lg:block"
                    }`}
                >
                    <ExamRecords selected={selected} />
                </section>
            </div>
            <EducationKeyboardStrip locale={locale} variant="seal" />
            <AssistantDock
                page="exams"
                documentId={selected?.file_id ?? null}
                context={
                    selected
                        ? `Selected exam source: ${selected.name} (file_id ${selected.file_id}); its content is in the knowledge base.`
                        : sources > 0
                          ? `${sources} exam sources uploaded; ${exams} published exams; ${pendingExams} drafts awaiting approval.`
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
