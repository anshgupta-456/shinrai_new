"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { GoogleConnectPanel } from "@/components/google/GoogleConnectPanel";
import { useApp } from "@/lib/app-context";
import {
    EventDrawer,
    startOfWeek,
    WeekGrid,
    addDays,
} from "@/components/calendar/WeekGrid";
import {
    getGoogleStatus,
    listCalendarEvents,
    type CalendarEventSummary,
} from "@/lib/coreClient";

export default function CalendarPage() {
    const { messages, session } = useApp();
    const [connected, setConnected] = useState(false);
    const [statusChecked, setStatusChecked] = useState(false);
    const [weekStart, setWeekStart] = useState(() => startOfWeek(new Date()));
    const [events, setEvents] = useState<CalendarEventSummary[]>([]);
    const [selected, setSelected] = useState<CalendarEventSummary | null>(null);
    const [loading, setLoading] = useState(false);
    const [fetchError, setFetchError] = useState<string | null>(null);

    const apiOpts = session ? { token: session.token, product: session.product } : null;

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
            // fetch 4 weeks ahead: the grid filters per-day, and the
            // empty-week notice can then point at the NEXT event
            const from = weekStart.toISOString();
            const to = addDays(weekStart, 28).toISOString();
            setEvents(await listCalendarEvents(apiOpts, from, to));
        } catch {
            setConnected(false);
            setEvents([]);
            setFetchError(messages.googleOAuthError);
        } finally {
            setLoading(false);
            setStatusChecked(true);
        }
    }, [session, weekStart]); // eslint-disable-line react-hooks/exhaustive-deps

    useEffect(() => {
        void load();
    }, [load]);

    const monthLabel = weekStart.toLocaleDateString(undefined, { month: "long", year: "numeric" });

    if (!apiOpts || !statusChecked) {
        return (
            <div className="flex min-h-[50vh] items-center justify-center text-sm text-[var(--color-muted)]">
                …
            </div>
        );
    }

    if (!connected) {
        return (
            <GoogleConnectPanel
                title={messages.calendar}
                description={messages.connectGoogleCalendarCta}
                variant="page"
            />
        );
    }

    return (
        <div className="flex h-full min-h-0 flex-col p-4">
            <header className="mb-4 flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-2">
                    <button
                        type="button"
                        className="shinrai-btn shinrai-btn-ghost text-sm"
                        onClick={() => setWeekStart((w) => addDays(w, -7))}
                        aria-label="Previous week"
                    >
                        ◀
                    </button>
                    <h1 className="font-display text-xl font-semibold">{monthLabel}</h1>
                    <button
                        type="button"
                        className="shinrai-btn shinrai-btn-ghost text-sm"
                        onClick={() => setWeekStart((w) => addDays(w, 7))}
                        aria-label="Next week"
                    >
                        ▶
                    </button>
                    <button
                        type="button"
                        className="shinrai-btn shinrai-btn-ghost text-sm"
                        onClick={() => setWeekStart(startOfWeek(new Date()))}
                    >
                        {messages.jumpToToday}
                    </button>
                </div>
                <div className="flex items-center gap-2">
                    <span className="rounded-lg border border-[var(--line)] px-2 py-1 text-xs">
                        {messages.weekView}
                    </span>
                    <Link href="/assistant" className="shinrai-btn shinrai-btn-primary text-sm">
                        {messages.newEvent}
                    </Link>
                </div>
            </header>
            <div className="flex min-h-0 flex-1 gap-0">
                {loading ? (
                    <div className="flex flex-1 items-center justify-center text-sm text-[var(--color-muted)]">
                        …
                    </div>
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
        </div>
    );
}
