"use client";

import { useApp } from "@/lib/app-context";

export default function GradingPage() {
    const { messages } = useApp();
    return (
        <div className="mx-auto max-w-3xl p-6">
            <h1 className="font-display mb-2 text-2xl font-semibold">
                {messages.educationGradingTitle}
            </h1>
            <p className="mb-6 text-sm text-[var(--color-muted)]">{messages.educationGradingDesc}</p>
            <div className="shinrai-card border-dashed p-8 text-center text-sm text-[var(--color-muted)]">
                Scan upload → PaddleOCR bbox regions → per-question grade → HITL approve
            </div>
        </div>
    );
}
