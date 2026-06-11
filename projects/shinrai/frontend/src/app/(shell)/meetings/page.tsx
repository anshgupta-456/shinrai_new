"use client";

import { AssistantDock } from "@/components/dock/AssistantDock";
import { GoogleConnectPanel } from "@/components/google/GoogleConnectPanel";
import { MeetingsView } from "@/components/meetings/MeetingsView";
import { useApp } from "@/lib/app-context";
import { getGoogleStatus, type CalendarEventSummary } from "@/lib/coreClient";
import { useEffect, useState } from "react";

export default function MeetingsPage() {
    const { session, product, messages } = useApp();
    const [connected, setConnected] = useState<boolean | null>(null);
    const [selected, setSelected] = useState<CalendarEventSummary | null>(null);

    useEffect(() => {
        if (!session) return;
        void getGoogleStatus({ token: session.token, product })
            .then((s) => setConnected(s.connected))
            .catch(() => setConnected(false));
    }, [session, product]);

    if (connected === null) {
        return <p className="p-6 text-sm text-[var(--color-muted)]">…</p>;
    }
    if (!connected) {
        return (
            <div className="p-4 md:p-6">
                <h1 className="font-display mb-4 text-2xl font-semibold">{messages.meetings}</h1>
                <GoogleConnectPanel description={messages.connectGoogleCta} variant="page" />
            </div>
        );
    }

    return (
        <div className="flex h-full min-h-0 flex-col p-4 md:p-6">
            <h1 className="font-display mb-4 shrink-0 text-2xl font-semibold">{messages.meetings}</h1>
            <div className="min-h-0 flex-1">
                <MeetingsView onSelect={setSelected} />
            </div>
            <AssistantDock
                page="meetings"
                context={
                    selected
                        ? `Selected meeting: "${selected.title}" (meeting_id/event_id: ${selected.event_id}), ${selected.starts_at} – ${selected.ends_at}, attendees: ${selected.attendees.join(", ") || "none"}. Description: ${selected.description || "none"}`
                        : null
                }
                suggestions={[
                    { label: messages.dockDraftMinutes, prompt: messages.dockDraftMinutesPrompt },
                    { label: messages.dockPrepMeeting, prompt: messages.dockPrepMeetingPrompt },
                ]}
            />
        </div>
    );
}
