"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { AssistantDock } from "@/components/dock/AssistantDock";
import { EducationCockpitBar } from "@/components/education/EducationCockpitBar";
import { EducationKeyboardStrip } from "@/components/education/EducationKeyboardStrip";
import {
    EducationMobilePaneSwitcher,
    type EducationMobilePane,
} from "@/components/education/EducationMobilePaneSwitcher";
import { GradingCockpit, SubmissionList } from "@/components/education/GradingCockpit";
import { useEducationPulse } from "@/components/education/useEducationPulse";
import { FileViewer } from "@/components/files/FileViewer";
import { PageHeader } from "@/components/ui/PageHeader";
import { FeatureUnavailablePage } from "@/components/ui/FeatureUnavailablePage";
import { useApp } from "@/lib/app-context";
import { useProductSegmentGuard } from "@/lib/useProductSegmentGuard";
import { type FileRow } from "@/lib/coreClient";

export default function GradingPage() {
    const blocked = useProductSegmentGuard("education");
    const { messages, session, product, locale } = useApp();
    const [selected, setSelected] = useState<FileRow | null>(null);
    const [mobilePane, setMobilePane] = useState<EducationMobilePane>("list");
    const { submissions, graded, pendingGrades, loading } = useEducationPulse();

    useEffect(() => {
        if (selected) setMobilePane("preview");
    }, [selected?.file_id]);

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
                        value: submissions,
                    },
                    {
                        label: locale === "ja" ? "確定済み" : "graded",
                        value: graded,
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
            <EducationMobilePaneSwitcher
                pane={mobilePane}
                onPaneChange={setMobilePane}
                locale={locale}
                hasPreview={Boolean(selected)}
            />
            <div className="edu-workspace edu-workspace--grading flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-4 md:px-5 lg:flex-row lg:gap-4 lg:overflow-hidden">
                <section
                    className={`edu-pane min-h-0 lg:flex lg:min-w-0 lg:flex-col lg:overflow-y-auto ${
                        mobilePane === "list" ? "flex" : "hidden lg:flex"
                    } ${selected ? "lg:w-[30%]" : "lg:w-[34%]"}`}
                >
                    <SubmissionList selectedId={selected?.file_id ?? null} onSelect={setSelected} />
                </section>
                {selected && (
                    <section
                        className={`edu-pane flex min-h-0 min-w-0 flex-1 flex-col lg:w-[34%] ${
                            mobilePane === "preview" ? "flex" : "hidden lg:flex"
                        }`}
                    >
                        <FileViewer row={selected} onClose={() => setSelected(null)} />
                    </section>
                )}
                <section
                    className={`edu-pane min-h-0 min-w-0 flex-1 overflow-y-auto ${
                        mobilePane === "review" ? "block" : "hidden lg:block"
                    }`}
                >
                    <GradingCockpit selected={selected} />
                </section>
            </div>
            <EducationKeyboardStrip locale={locale} variant="seal" />
            <AssistantDock
                page="grading"
                documentId={selected?.file_id ?? null}
                context={
                    selected
                        ? `Selected submission file_id: ${selected.file_id}, name: ${selected.name} (uploaded ${selected.created_at}). Its content is in the knowledge base.`
                        : submissions > 0
                          ? `${submissions} submissions uploaded; ${pendingGrades} grade drafts awaiting approval.`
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
