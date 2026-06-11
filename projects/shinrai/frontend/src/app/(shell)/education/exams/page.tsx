"use client";

import { AssistantDock } from "@/components/dock/AssistantDock";
import { ExamRecords } from "@/components/education/ExamRecords";
import { FilesView } from "@/components/files/FilesView";
import { useApp } from "@/lib/app-context";
import type { FileRow } from "@/lib/coreClient";
import { useState } from "react";

const SOURCE_KINDS = ["exam_source"];

export default function ExamsPage() {
    const { messages } = useApp();
    const [selected, setSelected] = useState<FileRow | null>(null);

    return (
        <div className="flex h-full min-h-0 flex-col gap-6 overflow-y-auto p-4 md:p-6 lg:flex-row lg:overflow-hidden">
            <section className="lg:flex lg:min-h-0 lg:w-[44%] lg:min-w-0 lg:flex-col lg:overflow-y-auto">
                <h1 className="font-display mb-1 text-2xl font-semibold">
                    {messages.educationExamsTitle}
                </h1>
                <p className="mb-4 text-sm text-[var(--color-muted)]">{messages.examSourcesHint}</p>
                <FilesView onSelect={setSelected} kindFilter={SOURCE_KINDS} />
            </section>
            <section className="lg:min-h-0 lg:min-w-0 lg:flex-1 lg:overflow-y-auto">
                <ExamRecords />
            </section>
            <AssistantDock
                page="exams"
                context={
                    selected
                        ? `Selected exam source: ${selected.name} (file_id ${selected.file_id}); its content is in the knowledge base.`
                        : null
                }
                suggestions={[
                    { label: messages.dockDraftQuestions, prompt: messages.dockDraftQuestionsPrompt },
                    { label: messages.dockPublishExam, prompt: messages.dockPublishExamPrompt },
                ]}
            />
        </div>
    );
}
