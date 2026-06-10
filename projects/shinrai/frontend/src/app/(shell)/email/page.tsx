"use client";

import { useApp } from "@/lib/app-context";

function StubPage({ title }: { title: string }) {
    const { messages } = useApp();
    return (
        <div className="p-6">
            <h1 className="font-display mb-2 text-2xl font-semibold">{title}</h1>
            <p className="text-sm text-[var(--color-muted)]">{messages.stubPage}</p>
        </div>
    );
}

export default function EmailPage() {
    const { messages } = useApp();
    return <StubPage title={messages.email} />;
}
