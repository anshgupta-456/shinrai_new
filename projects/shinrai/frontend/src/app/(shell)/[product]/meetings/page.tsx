"use client";

/**
 * Meetings — record → transcribe → approve minutes cockpit (Corporate).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Single-page scroll: the page root owns overflow-y-auto (see email page pattern).
 * No nested scroll containers inside the meetings workspace.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { AssistantDock } from "@/components/dock/AssistantDock";
import { MeetingsView } from "@/components/meetings/MeetingsView";
import { FeatureUnavailablePage } from "@/components/ui/FeatureUnavailablePage";
import { LoadingPane } from "@/components/ui/Skeleton";
import { useApp } from "@/lib/app-context";
import { useProductSegmentGuard } from "@/lib/useProductSegmentGuard";
import { getGoogleStatus, listApprovals, listCalendarEvents, type CalendarEventSummary } from "@/lib/coreClient";

function groupOf(ev: CalendarEventSummary, now: Date): "today" | "upcoming" | "past" {
    const start = new Date(ev.starts_at);
    const dayStart = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const dayEnd = new Date(dayStart);
    dayEnd.setDate(dayEnd.getDate() + 1);
    if (start >= dayStart && start < dayEnd) return "today";
    return start >= dayEnd ? "upcoming" : "past";
}

export default function MeetingsPage() {
    const blocked = useProductSegmentGuard("corporate");
    const { session, product, messages, locale } = useApp();
    const [connected, setConnected] = useState<boolean | null>(null);
    const [selected, setSelected] = useState<CalendarEventSummary | null>(null);
    const [events, setEvents] = useState<CalendarEventSummary[]>([]);
    const [pendingMinutes, setPendingMinutes] = useState(0);

    const loadEvents = useCallback(async () => {
        if (!session || blocked) return;
        try {
            const from = new Date();
            from.setDate(from.getDate() - 14);
            const to = new Date();
            to.setDate(to.getDate() + 14);
            setEvents(
                await listCalendarEvents(
                    { token: session.token, product },
                    from.toISOString(),
                    to.toISOString(),
                ),
            );
        } catch {
            setEvents([]);
        }
    }, [session, product, blocked]);

    useEffect(() => {
        if (!session || blocked) return;
        void getGoogleStatus({ token: session.token, product })
            .then((s) => {
                setConnected(s.connected);
                if (s.connected) void loadEvents();
            })
            .catch(() => setConnected(false));
    }, [session, product, blocked, loadEvents]);

    useEffect(() => {
        if (!session || blocked) return;
        void listApprovals({ token: session.token, product }, "pending")
            .then((rows) =>
                setPendingMinutes(
                    rows.filter((a) => a.action_kind === "meeting_minutes_writeback").length,
                ),
            )
            .catch(() => setPendingMinutes(0));
    }, [session, product, blocked]);

    const now = new Date();
    const todayCount = useMemo(
        () => events.filter((e) => groupOf(e, now) === "today").length,
        [events],
    );

    if (blocked) return <FeatureUnavailablePage />;
    if (connected === null) return <LoadingPane label={messages.meetings} />;

    return (
        <div className="relative h-full overflow-y-auto overflow-x-hidden bg-[#f6f8fc] text-slate-800">
            <div
                className="pointer-events-none fixed inset-0 bg-cover bg-center bg-no-repeat opacity-[0.14]"
                style={{ backgroundImage: "url(/bg-japan.jpg)" }}
                aria-hidden
            />
            <div
                className="pointer-events-none fixed inset-0 bg-gradient-to-b from-white/50 via-white/30 to-[#f6f8fc]/90"
                aria-hidden
            />

            <div className="relative mx-auto w-full max-w-[1440px] px-4 pb-12 pt-4 md:px-6 md:pt-5">
                <MeetingsView
                    calendarConnected={connected}
                    pendingMinutesCount={pendingMinutes}
                    onSelect={setSelected}
                />
            </div>

            <AssistantDock
                page="meetings"
                context={
                    selected
                        ? `Selected meeting: "${selected.title}" (meeting_id/event_id: ${selected.event_id}), ${selected.starts_at} – ${selected.ends_at}, attendees: ${selected.attendees.join(", ") || "none"}. Description: ${selected.description || "none"}`
                        : todayCount > 0
                          ? `Today's meetings (${todayCount}): ${events
                                .filter((e) => groupOf(e, now) === "today")
                                .map((e) => `"${e.title}" at ${e.starts_at}`)
                                .join("; ")}`
                          : null
                }
                suggestions={[
                    { label: messages.agentMeetingsPrepToday, prompt: messages.agentMeetingsPrepTodayPrompt },
                    { label: messages.dockDraftMinutes, prompt: messages.dockDraftMinutesPrompt },
                    { label: messages.dockPrepMeeting, prompt: messages.dockPrepMeetingPrompt },
                ]}
            />

            <footer className="relative border-t border-slate-200/60 bg-white/40 py-6 text-center text-xs text-slate-400">
                {locale === "ja"
                    ? "スリスティバース合同会社 · SHINRAI Corporate Meetings"
                    : "SHRISTYVERSE G.K · SHINRAI Corporate Meetings"}
            </footer>
        </div>
    );
}
