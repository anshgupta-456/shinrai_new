"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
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
    const [weekStart, setWeekStart] = useState(() => startOfWeek(new Date()));
    const [events, setEvents] = useState<CalendarEventSummary[]>([]);
    const [selected, setSelected] = useState<CalendarEventSummary | null>(null);
    const [loading, setLoading] = useState(true);

    const apiOpts = session ? { token: session.token, product: session.product } : null;

    const load = useCallback(async () => {
        if (!apiOpts) return;
        setLoading(true);
        try {
            const status = await getGoogleStatus(apiOpts);
            setConnected(status.connected);
            if (!status.connected) {
                setEvents([]);
                return;
            }
            const from = weekStart.toISOString();
            const to = addDays(weekStart, 7).toISOString();
            setEvents(await listCalendarEvents(apiOpts, from, to));
        } catch {
            setConnected(false);
            setEvents([]);
        } finally {
            setLoading(false);
        }
    }, [apiOpts, weekStart]);

    useEffect(() => {
        void load();
    }, [load]);

    const monthLabel = weekStart.toLocaleDateString(undefined, { month: "long", year: "numeric" });

    if (!connected && !loading) {
        return (
            <div className="p-8 text-center">
                <h1 className="font-display mb-2 text-2xl font-semibold">{messages.calendar}</h1>
                <p className="text-sm text-[var(--color-muted)]">{messages.connectGoogleCalendarCta}</p>
                <Link href="/settings" className="shinrai-btn shinrai-btn-primary mt-4 inline-flex">
                    {messages.settings}
                </Link>
            </div>
        );
    }

    return (
        <div className="flex h-[calc(100vh-3.5rem)] flex-col p-4">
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
                ) : (
                    <WeekGrid weekStart={weekStart} events={events} onSelect={setSelected} />
                )}
                <EventDrawer event={selected} onClose={() => setSelected(null)} />
            </div>
        </div>
    );
}
