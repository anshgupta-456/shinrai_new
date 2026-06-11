"use client";

import { AssistantDock } from "@/components/dock/AssistantDock";
import { GradingCockpit } from "@/components/education/GradingCockpit";
import { FilesView } from "@/components/files/FilesView";
import { useApp } from "@/lib/app-context";
import type { FileRow } from "@/lib/coreClient";
import { useMemo, useState } from "react";

const SUBMISSION_KINDS = ["submission"];

export default function GradingPage() {
    const { messages } = useApp();
    const [selected, setSelected] = useState<FileRow | null>(null);

    const gradePrompt = useMemo(
        () =>
            selected
                ? messages.dockGradePrompt
                      .replace("{id}", selected.file_id)
                      .replace("{name}", selected.name)
                : messages.dockGradePromptGeneric,
        [selected, messages],
    );

    return (
        <div className="flex h-full min-h-0 flex-col gap-6 overflow-y-auto p-4 md:p-6 lg:flex-row lg:overflow-hidden">
            <section className="lg:flex lg:min-h-0 lg:w-[44%] lg:min-w-0 lg:flex-col lg:overflow-y-auto">
                <h1 className="font-display mb-1 text-2xl font-semibold">
                    {messages.educationGradingTitle}
                </h1>
                <p className="mb-4 text-sm text-[var(--color-muted)]">{messages.submissionsHint}</p>
                <FilesView onSelect={setSelected} kindFilter={SUBMISSION_KINDS} />
            </section>
            <section className="lg:min-h-0 lg:min-w-0 lg:flex-1 lg:overflow-y-auto">
                <GradingCockpit selected={selected} />
            </section>
            <AssistantDock
                page="grading"
                context={
                    selected
                        ? `Selected submission file_id: ${selected.file_id}, name: ${selected.name} (uploaded ${selected.created_at}). Its content is in the knowledge base.`
                        : null
                }
                suggestions={[
                    { label: messages.dockGrade, prompt: gradePrompt },
                    { label: messages.dockRubricHelp, prompt: messages.dockRubricHelpPrompt },
                ]}
            />
        </div>
    );
}
