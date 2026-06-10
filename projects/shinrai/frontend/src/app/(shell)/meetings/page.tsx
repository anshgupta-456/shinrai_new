"use client";

import { useApp } from "@/lib/app-context";

export default function MeetingsPage() {
    const { messages } = useApp();
    return (
        <div className="p-6">
            <h1 className="font-display mb-2 text-2xl font-semibold">{messages.meetings}</h1>
            <p className="text-sm text-[var(--color-muted)]">{messages.stubPage}</p>
        </div>
    );
}
