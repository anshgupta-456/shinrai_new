"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { ApprovalCard } from "@/components/approvals/ApprovalCard";
import { PageCommandCenter } from "@/components/agent/PageCommandCenter";
import { AssistantDock } from "@/components/dock/AssistantDock";
import { EventModal } from "@/components/calendar/EventModal";
import { DayAgendaView } from "@/components/calendar/DayAgendaView";
import { MiniMonth } from "@/components/calendar/MiniMonth";
import { MonthGrid } from "@/components/calendar/MonthGrid";
import { Tabs } from "@/components/ui";
import { GoogleConnectPanel } from "@/components/google/GoogleConnectPanel";
import { FeatureUnavailablePage } from "@/components/ui/FeatureUnavailablePage";
import { PageHeader } from "@/components/ui/PageHeader";
import {
    WorkspacePrimaryBtn,
    WorkspaceShell,
    WorkspaceTopbar,
} from "@/components/shell/WorkspaceShell";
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
    addMonths,
    startOfDay,
    startOfMonth,
    type CalendarView,
} from "@/components/calendar/calendarUtils";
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
    const blocked = useProductSegmentGuard("corporate");
    const params = useSearchParams();
    const { messages, session, locale } = useApp();
    const [connected, setConnected] = useState(false);
    const [statusChecked, setStatusChecked] = useState(false);
    const [weekStart, setWeekStart] = useState(() => startOfWeek(new Date()));
    const [view, setView] = useState<CalendarView>("week");
    const [focusDay, setFocusDay] = useState(() => startOfDay(new Date()));
    const [monthAnchor, setMonthAnchor] = useState(() => startOfMonth(new Date()));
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
        if (!apiOpts || blocked) return;
        try {
            const rows = await listApprovals(apiOpts, "pending");
            setPending(rows.filter((a) => CALENDAR_ACTIONS.has(a.action_kind)));
        } catch {
            setPending([]);
        }
    }, [apiOpts, blocked]);

    const load = useCallback(async () => {
        if (!apiOpts || blocked) return;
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
            try {
                setEvents(await listCalendarEvents(apiOpts, from, to));
            } catch {
                setEvents([]);
                setFetchError(messages.googleOAuthError);
            }
            await refreshPending();
        } catch {
            setConnected(false);
            setEvents([]);
            setFetchError(messages.googleOAuthError);
        } finally {
            setLoading(false);
            setStatusChecked(true);
        }
    }, [apiOpts, blocked, weekStart, messages.googleOAuthError, refreshPending]);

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

    useEffect(() => {
        const onCommitted = (e: Event) => {
            const kind = (e as CustomEvent<{ action_kind?: string }>).detail?.action_kind;
            if (kind === "calendar_create_event" || kind === "calendar_update_event") {
                void load();
            }
        };
        window.addEventListener("shinrai:action-committed", onCommitted);
        return () => window.removeEventListener("shinrai:action-committed", onCommitted);
    }, [load]);

    const monthLabel = (view === "month" ? monthAnchor : weekStart).toLocaleDateString(
        locale === "ja" ? "ja-JP" : "en-US",
        { month: "long", year: "numeric" },
    );
    const weekdayInitials = messages.calendarWeekdayInitials.split(",");
    void weekdayInitials;

    const viewTabs = [
        { id: "month", label: locale === "ja" ? "月" : "Month" },
        { id: "week", label: messages.weekView },
        { id: "day", label: locale === "ja" ? "日" : "Day" },
    ];

    const navigatePrev = () => {
        if (view === "month") setMonthAnchor((m) => addMonths(m, -1));
        else if (view === "day") setFocusDay((d) => addDays(d, -1));
        else setWeekStart((w) => addDays(w, -7));
    };

    const navigateNext = () => {
        if (view === "month") setMonthAnchor((m) => addMonths(m, 1));
        else if (view === "day") setFocusDay((d) => addDays(d, 1));
        else setWeekStart((w) => addDays(w, 7));
    };

    const jumpToday = () => {
        const now = new Date();
        setWeekStart(startOfWeek(now));
        setFocusDay(startOfDay(now));
        setMonthAnchor(startOfMonth(now));
    };

    const commandCenter = (
        <div className="shrink-0 border-b border-[var(--line)] px-3 py-2">
            <PageCommandCenter
                title={messages.calendarCommandCenter}
                items={[
                    {
                        label: messages.calendarCommandPlan,
                        value: connected
                            ? messages.calendarCommandPlanValue.replace(
                                  "{events}",
                                  String(weekEvents.length),
                              )
                            : messages.calendarCommandPlanDisconnected,
                        detail: connected
                            ? messages.calendarCommandPlanDetail
                            : messages.calendarCommandPlanDisconnectedDetail,
                        state: connected ? "ready" : "attention",
                    },
                    {
                        label: messages.calendarCommandCoverage,
                        value: connected ? monthLabel : messages.calendarCommandCoverageDisconnected,
                        detail: connected
                            ? messages.calendarCommandCoverageDetail
                            : messages.calendarCommandCoverageDisconnectedDetail,
                        state: connected ? "ready" : "attention",
                    },
                    {
                        label: messages.calendarCommandTrust,
                        value: messages.calendarCommandTrustValue.replace(
                            "{pending}",
                            String(pending.length),
                        ),
                        detail: messages.calendarCommandTrustDetail,
                        state: pending.length > 0 ? "waiting" : "ready",
                    },
                ]}
            />
        </div>
    );

    if (blocked) {
        return <FeatureUnavailablePage />;
    }

    if (!apiOpts || !statusChecked) {
        return <LoadingPane label={messages.calendar} />;
    }

    if (!connected) {
        return (
            <div className="workspace-page flex h-full min-h-0 flex-col">
                <PageHeader
                    title={messages.calendar}
                    subtitle={messages.calendarSubtitle}
                    actions={
                        <span className="shinrai-badge shinrai-badge-muted">
                            {messages.googleNotConnected}
                        </span>
                    }
                />
                {commandCenter}
                <GoogleConnectPanel
                    description={messages.connectGoogleCalendarCta}
                    variant="page"
                />
            </div>
        );
    }

    const calendarSidebar = (
        <>
            <WorkspacePrimaryBtn onClick={() => setEventModalOpen(true)}>
                <svg className="h-5 w-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                    <line x1="12" y1="5" x2="12" y2="19" />
                    <line x1="5" y1="12" x2="19" y2="12" />
                </svg>
                <span>{messages.calendarCreate}</span>
            </WorkspacePrimaryBtn>
            <MiniMonth
                anchor={view === "month" ? monthAnchor : weekStart}
                selectedDay={view === "day" ? focusDay : undefined}
                onSelectDay={(day) => {
                    setFocusDay(startOfDay(day));
                    setWeekStart(startOfWeek(day));
                    setMonthAnchor(startOfMonth(day));
                    setView("day");
                }}
                onMonthChange={(m) => {
                    setMonthAnchor(m);
                    setView("month");
                }}
            />
            <div className="space-y-2">
                <p className="text-[10px] font-semibold uppercase tracking-wider text-[var(--color-muted)]">
                    {messages.calendarMyCalendars}
                </p>
                <label className="flex cursor-pointer items-center gap-2 text-xs text-[var(--fg)]">
                    <input type="checkbox" defaultChecked className="rounded border-[var(--line)] text-[var(--accent)]" />
                    <span>{messages.calendar}</span>
                </label>
            </div>
        </>
    );

    return (
        <div className="workspace-page flex h-full min-h-0 flex-col">
            <PageHeader
                title={messages.calendar}
                subtitle={messages.calendarSubtitle}
                actions={
                    <span className="shinrai-badge shinrai-badge-muted">
                        {messages.agentCalendarStatus.replace(
                            "{n}",
                            String(weekEvents.length),
                        )}
                    </span>
                }
            />
            {pending.length > 0 && (
                <div className="stagger-in shrink-0 space-y-2 border-b border-[var(--line)] px-3 py-2">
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
            {commandCenter}
            <WorkspaceShell sidebar={calendarSidebar} className="calendar-google-shell min-h-0 flex-1">
                <WorkspaceTopbar
                    left={
                        <div className="calendar-google-nav">
                            <button
                                type="button"
                                className="shinrai-btn shinrai-btn-ghost px-3 py-1.5 text-xs"
                                onClick={jumpToday}
                            >
                                {messages.jumpToToday}
                            </button>
                            <button
                                type="button"
                                className="email-gmail-action-btn"
                                onClick={navigatePrev}
                                aria-label={messages.calendarPrevWeek}
                            >
                                <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                    <polyline points="15 18 9 12 15 6" />
                                </svg>
                            </button>
                            <button
                                type="button"
                                className="email-gmail-action-btn"
                                onClick={navigateNext}
                                aria-label={messages.calendarNextWeek}
                            >
                                <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                    <polyline points="9 18 15 12 9 6" />
                                </svg>
                            </button>
                            <h2 className="calendar-google-title">{monthLabel}</h2>
                        </div>
                    }
                    right={
                        <Tabs
                            items={viewTabs}
                            selectedKey={view}
                            onSelectionChange={(key) => setView(key as CalendarView)}
                        />
                    }
                />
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
                    ) : view === "month" ? (
                        <MonthGrid
                            monthStart={monthAnchor}
                            events={events}
                            onSelectDay={(day) => {
                                setFocusDay(startOfDay(day));
                                setView("day");
                            }}
                            onSelectEvent={setSelected}
                        />
                    ) : view === "day" ? (
                        <DayAgendaView day={focusDay} events={events} onSelect={setSelected} />
                    ) : (
                        <WeekGrid weekStart={weekStart} events={events} onSelect={setSelected} />
                    )}
                    <EventDrawer event={selected} onClose={() => setSelected(null)} />
                </div>
            </WorkspaceShell>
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
