"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { AgentBriefing } from "@/components/agent/AgentBriefing";
import { PageCommandCenter } from "@/components/agent/PageCommandCenter";
import { AssistantDock } from "@/components/dock/AssistantDock";
import { MeetingsView } from "@/components/meetings/MeetingsView";
import { FeatureUnavailablePage } from "@/components/ui/FeatureUnavailablePage";
import { LoadingPane } from "@/components/ui/Skeleton";
import { PageHeader } from "@/components/ui/PageHeader";
import { useApp } from "@/lib/app-context";
import { useProductSegmentGuard } from "@/lib/useProductSegmentGuard";
import {
    getGoogleStatus,
    listApprovals,
    listCalendarEvents,
    type CalendarEventSummary,
} from "@/lib/coreClient";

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
    const { session, product, messages } = useApp();
    const [connected, setConnected] = useState<boolean | null>(null);
    const [selected, setSelected] = useState<CalendarEventSummary | null>(null);
    const [events, setEvents] = useState<CalendarEventSummary[]>([]);
    const [pendingMinutes, setPendingMinutes] = useState(0);
    const [loadingEvents, setLoadingEvents] = useState(false);

    const loadEvents = useCallback(async () => {
        if (!session || blocked) return;
        setLoadingEvents(true);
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
        } finally {
            setLoadingEvents(false);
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
    const upcomingCount = useMemo(
        () => events.filter((e) => groupOf(e, now) === "upcoming").length,
        [events],
    );

    if (blocked) {
        return <FeatureUnavailablePage />;
    }

    // Meetings is record → transcribe → approve minutes — it does NOT require Google.
    // Calendar sync is an ENHANCEMENT (shows scheduled meetings when connected); the
    // audio/transcript/minutes core works fully without it. Connect Google lives in
    // Settings; here we just render and let the calendar list fill in if present.
    if (connected === null) {
        return <LoadingPane label={messages.meetings} />;
    }

    const statusLine = messages.agentMeetingsStatus
        .replace("{today}", String(todayCount))
        .replace("{upcoming}", String(upcomingCount));

    return (
        <div className="flex h-full min-h-0 flex-col">
            <PageHeader title={messages.meetings} subtitle={messages.meetingsSubtitle} />
            <div className="page-cockpit-rail shrink-0">
                <AgentBriefing
                    page="meetings"
                    status={statusLine}
                    loading={loadingEvents}
                    signals={
                        todayCount > 0
                            ? [{ count: todayCount, label: messages.todayMeetings }]
                            : []
                    }
                    actions={[
                        {
                            label: messages.agentMeetingsPrepToday,
                            prompt: messages.agentMeetingsPrepTodayPrompt,
                        },
                        {
                            label: messages.agentMeetingsDraftMissing,
                            prompt: messages.agentMeetingsDraftMissingPrompt,
                        },
                        { label: messages.dockDraftMinutes, prompt: messages.dockDraftMinutesPrompt },
                    ]}
                />
                <PageCommandCenter
                    title={messages.meetingsCommandCenter}
                    items={[
                        {
                            label: messages.meetingsCommandWorkflow,
                            value: messages.meetingsCommandWorkflowValue,
                            detail: messages.meetingsCommandWorkflowDetail,
                            state: "ready",
                        },
                        {
                            label: messages.meetingsCommandCoverage,
                            value: messages.meetingsCommandCoverageValue
                                .replace("{today}", String(todayCount))
                                .replace("{upcoming}", String(upcomingCount)),
                            detail: connected
                                ? messages.meetingsCommandCoverageConnected
                                : messages.meetingsCommandCoverageOptional,
                            state: connected ? "ready" : "waiting",
                        },
                        {
                            label: messages.meetingsCommandTrust,
                            value: messages.meetingsCommandTrustValue.replace(
                                "{pending}",
                                String(pendingMinutes),
                            ),
                            detail: messages.meetingsCommandTrustDetail,
                            state: pendingMinutes > 0 ? "attention" : "ready",
                        },
                    ]}
                />
            </div>
            <div className="min-h-0 flex-1 px-4 pb-4 md:px-5">
                <MeetingsView onSelect={setSelected} />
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
        </div>
    );
}
