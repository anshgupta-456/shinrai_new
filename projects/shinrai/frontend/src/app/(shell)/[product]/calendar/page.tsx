"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { AgentBriefing } from "@/components/agent/AgentBriefing";
import { ApprovalCard } from "@/components/approvals/ApprovalCard";
import { AssistantDock } from "@/components/dock/AssistantDock";
import { EventModal } from "@/components/calendar/EventModal";
import { GoogleConnectPanel } from "@/components/google/GoogleConnectPanel";
import { PageHeader } from "@/components/ui/PageHeader";
import { useApp } from "@/lib/app-context";
import { useProductSegmentGuard } from "@/lib/useProductSegmentGuard";
import { LoadingPane } from "@/components/ui/Skeleton";
import {
    EventDrawer,
    startOfWeek,
    WeekGrid,
    addDays,
} from "@/components/calendar/WeekGrid";
import {
    getGoogleStatus,
    listApprovals,
    listCalendarEvents,
    type CalendarEventSummary,
} from "@/lib/coreClient";

const CALENDAR_ACTIONS = new Set(["calendar_create_event", "calendar_update_event"]);

export default function CalendarPage() {
    return (
        <Suspense>
            <CalendarPageInner />
        </Suspense>
    );
}

function CalendarPageInner() {
    useProductSegmentGuard("corporate");
    const params = useSearchParams();
    const { messages, session, locale } = useApp();
    const [connected, setConnected] = useState(false);
    const [statusChecked, setStatusChecked] = useState(false);
    const [weekStart, setWeekStart] = useState(() => startOfWeek(new Date()));
    const [events, setEvents] = useState<CalendarEventSummary[]>([]);
    const [selected, setSelected] = useState<CalendarEventSummary | null>(null);
    const [loading, setLoading] = useState(false);
    const [fetchError, setFetchError] = useState<string | null>(null);
    const [eventModalOpen, setEventModalOpen] = useState(false);
    const [pending, setPending] = useState<Awaited<ReturnType<typeof listApprovals>>>([]);

    // render-loop CLASS guard (2026-06-11/12 gotcha): apiOpts must be
    // referentially stable or every effect depending on it refetches forever
    const apiOpts = useMemo(
        () => (session ? { token: session.token, product: session.product } : null),
        [session?.token, session?.product],
    );

    const weekEvents = useMemo(
        () =>
            events.filter((ev) => {
                const s = new Date(ev.starts_at);
                return s >= weekStart && s < addDays(weekStart, 7);
            }),
        [events, weekStart],
    );

    const refreshPending = useCallback(async () => {
        if (!apiOpts) return;
        try {
            const rows = await listApprovals(apiOpts, "pending");
            setPending(rows.filter((a) => CALENDAR_ACTIONS.has(a.action_kind)));
        } catch {
            setPending([]);
        }
    }, [apiOpts]);

    const load = useCallback(async () => {
        if (!apiOpts) return;
        setLoading(true);
        setFetchError(null);
        try {
            const status = await getGoogleStatus(apiOpts);
            setConnected(status.connected);
            if (!status.connected) {
                setEvents([]);
                return;
            }
            const from = weekStart.toISOString();
            const to = addDays(weekStart, 28).toISOString();
            setEvents(await listCalendarEvents(apiOpts, from, to));
            await refreshPending();
        } catch {
            setConnected(false);
            setEvents([]);
            setFetchError(messages.googleOAuthError);
        } finally {
            setLoading(false);
            setStatusChecked(true);
        }
    }, [apiOpts, weekStart, messages.googleOAuthError, refreshPending]);

    useEffect(() => {
        void load();
    }, [load]);

    useEffect(() => {
        const eventId = params.get("event");
        if (!eventId || events.length === 0) return;
        const ev = events.find((e) => e.event_id === eventId);
        if (ev) setSelected(ev);
    }, [params, events]);

    useEffect(() => {
        const t = setInterval(() => void refreshPending(), 8000);
        return () => clearInterval(t);
    }, [refreshPending]);

    const monthLabel = weekStart.toLocaleDateString(locale === "ja" ? "ja-JP" : "en-US", {
        month: "long",
        year: "numeric",
    });

    if (!apiOpts || !statusChecked) {
        return <LoadingPane label={messages.calendar} />;
    }

    if (!connected) {
        return (
            <div className="flex h-full min-h-0 flex-col">
                <PageHeader title={messages.calendar} subtitle={messages.calendarSubtitle} />
                <GoogleConnectPanel
                    description={messages.connectGoogleCalendarCta}
                    variant="page"
                />
            </div>
        );
    }

    const statusLine = messages.agentCalendarStatus.replace("{n}", String(weekEvents.length));

    return (
        <div className="calendar-google-shell">
            {/* Left Sidebar */}
            <aside className="calendar-google-sidebar">
                <button
                    type="button"
                    className="calendar-google-create-btn"
                    onClick={() => setEventModalOpen(true)}
                >
                    <svg className="h-5 w-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                        <line x1="12" y1="5" x2="12" y2="19" />
                        <line x1="5" y1="12" x2="19" y2="12" />
                    </svg>
                    <span>Create</span>
                </button>

                {/* Simplified Mini Calendar Picker */}
                <div className="rounded-xl border border-[var(--line)] bg-white/40 p-3 text-xs">
                    <p className="font-semibold text-center mb-2">{monthLabel}</p>
                    <div className="grid grid-cols-7 gap-1 text-center font-medium opacity-80 mb-1">
                        <span>M</span><span>T</span><span>W</span><span>T</span><span>F</span><span>S</span><span>S</span>
                    </div>
                    <div className="grid grid-cols-7 gap-1 text-center">
                        {Array.from({ length: 28 }, (_, i) => {
                            const d = i + 1;
                            const isToday = d === new Date().getDate() && weekStart.getMonth() === new Date().getMonth();
                            return (
                                <span
                                    key={i}
                                    className={`p-1 rounded-full ${isToday ? "bg-[var(--accent)] text-white font-semibold" : ""}`}
                                >
                                    {d}
                                </span>
                            );
                        })}
                    </div>
                </div>

                {/* My Calendars list */}
                <div className="space-y-2">
                    <p className="text-[10px] font-semibold uppercase tracking-wider text-[var(--color-muted)]">My Calendars</p>
                    <label className="flex items-center gap-2 text-xs text-[var(--fg)] cursor-pointer">
                        <input type="checkbox" defaultChecked className="rounded border-[var(--glass-border)] text-[var(--accent)] focus:ring-[var(--accent)]" />
                        <span>{messages.calendar}</span>
                    </label>
                    <label className="flex items-center gap-2 text-xs text-[var(--fg)] cursor-pointer">
                        <input type="checkbox" defaultChecked className="rounded border-[var(--glass-border)] text-[var(--accent)] focus:ring-[var(--accent)]" />
                        <span>Holidays</span>
                    </label>
                </div>
            </aside>

            {/* Main Calendar Area */}
            <main className="calendar-google-main">
                {/* Top Action Bar */}
                <div className="calendar-google-topbar">
                    <div className="calendar-google-nav">
                        <button
                            type="button"
                            className="shinrai-btn shinrai-btn-ghost px-3 py-1.5 text-xs"
                            onClick={() => setWeekStart(startOfWeek(new Date()))}
                        >
                            Today
                        </button>
                        <button
                            type="button"
                            className="email-gmail-action-btn"
                            onClick={() => setWeekStart((w) => addDays(w, -7))}
                            aria-label="Previous week"
                        >
                            <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                <polyline points="15 18 9 12 15 6" />
                            </svg>
                        </button>
                        <button
                            type="button"
                            className="email-gmail-action-btn"
                            onClick={() => setWeekStart((w) => addDays(w, 7))}
                            aria-label="Next week"
                        >
                            <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                <polyline points="9 18 15 12 9 6" />
                            </svg>
                        </button>
                        <h2 className="calendar-google-title">{monthLabel}</h2>
                    </div>
                    <div className="flex items-center gap-3">
                        <span className="shinrai-badge shinrai-badge-muted">{messages.weekView}</span>
                    </div>
                </div>

                {/* Agent Briefing */}
                {pending.length > 0 && (
                    <div className="stagger-in mb-4 space-y-2 rounded-xl border border-[var(--line)] bg-white/40 p-3">
                        {pending.map((d) => (
                            <ApprovalCard
                                key={d.draft_id}
                                draft={{
                                    draft_id: d.draft_id,
                                    action_kind: d.action_kind as never,
                                    title: d.title,
                                    summary: d.summary,
                                    expires_at: d.expires_at,
                                }}
                                onResolved={() => void refreshPending()}
                            />
                        ))}
                    </div>
                )}

                {/* Week Grid */}
                <div className="flex min-h-0 flex-1 gap-0">
                    {loading ? (
                        <LoadingPane label={messages.weekView} />
                    ) : fetchError ? (
                        <div className="flex flex-1 flex-col items-center justify-center gap-2 p-6 text-sm text-[var(--color-danger)]">
                            <p>{fetchError}</p>
                            <button type="button" className="shinrai-btn shinrai-btn-ghost" onClick={() => void load()}>
                                {messages.refresh}
                            </button>
                        </div>
                    ) : (
                        <WeekGrid weekStart={weekStart} events={events} onSelect={setSelected} />
                    )}
                    <EventDrawer event={selected} onClose={() => setSelected(null)} />
                </div>
            </main>

            <EventModal open={eventModalOpen} onClose={() => setEventModalOpen(false)} />
            <AssistantDock
                page="calendar"
                context={
                    selected
                        ? `Selected event: "${selected.title}" (event_id: ${selected.event_id}), ${selected.starts_at} – ${selected.ends_at}, attendees: ${selected.attendees?.join(", ") || "none"}. ${selected.description || ""}`
                        : `Visible week starting ${weekStart.toISOString().slice(0, 10)}: ${
                              weekEvents.map((ev) => `"${ev.title}" at ${ev.starts_at}`).join("; ") ||
                              "no events"
                          }`
                }
                suggestions={[
                    { label: messages.agentCalendarPrepWeek, prompt: messages.agentCalendarPrepWeekPrompt },
                    { label: messages.dockFindSlot, prompt: messages.dockFindSlotPrompt },
                    { label: messages.dockWeekSummary, prompt: messages.dockWeekSummaryPrompt },
                ]}
            />
        </div>
    );
}
