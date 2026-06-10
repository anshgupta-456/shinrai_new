"use client";

import { useApp } from "@/lib/app-context";

export default function ExamsPage() {
    const { messages } = useApp();
    return (
        <div className="mx-auto max-w-3xl p-6">
            <h1 className="font-display mb-2 text-2xl font-semibold">
                {messages.educationExamsTitle}
            </h1>
            <p className="mb-6 text-sm text-[var(--color-muted)]">{messages.educationExamsDesc}</p>
            <div className="shinrai-card border-dashed p-8 text-center text-sm text-[var(--color-muted)]">
                Sources → ingest → exam-maker agent → teacher approval
            </div>
        </div>
    );
}
