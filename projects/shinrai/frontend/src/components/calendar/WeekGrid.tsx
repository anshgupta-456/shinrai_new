"use client";

import type { CalendarEventSummary } from "@/lib/coreClient";
import { useApp } from "@/lib/app-context";

function startOfWeek(d: Date): Date {
    const x = new Date(d);
    const day = x.getDay();
    const diff = day === 0 ? -6 : 1 - day;
    x.setDate(x.getDate() + diff);
    x.setHours(0, 0, 0, 0);
    return x;
}

function addDays(d: Date, n: number): Date {
    const x = new Date(d);
    x.setDate(x.getDate() + n);
    return x;
}

function sameDay(a: Date, b: Date): boolean {
    return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
}

interface WeekGridProps {
    weekStart: Date;
    events: CalendarEventSummary[];
    onSelect: (ev: CalendarEventSummary) => void;
}

export function WeekGrid({ weekStart, events, onSelect }: WeekGridProps) {
    const { messages, locale } = useApp();
    const days = Array.from({ length: 7 }, (_, i) => addDays(weekStart, i));
    const today = new Date();
    const dayLabels = days.map((d) =>
        d.toLocaleDateString(locale === "ja" ? "ja-JP" : "en-US", {
            weekday: "short",
            day: "numeric",
        }),
    );

    function eventsForDay(day: Date): CalendarEventSummary[] {
        return events.filter((ev) => {
            const start = new Date(ev.starts_at);
            return sameDay(start, day);
        });
    }

    // empty-week intelligence: never a featureless white box
    const weekEnd = addDays(weekStart, 7);
    const weekEmpty = !events.some((ev) => {
        const s = new Date(ev.starts_at);
        return s >= weekStart && s < weekEnd;
    });
    const nextEvent = [...events]
        .map((ev) => ({ ev, s: new Date(ev.starts_at) }))
        .filter(({ s }) => s >= weekEnd || (s >= today && s >= weekEnd))
        .sort((a, b) => a.s.getTime() - b.s.getTime())[0];

    return (
        <div className="relative grid flex-1 grid-cols-7 gap-px overflow-hidden rounded-lg border border-[var(--line)] bg-[var(--line)]">
            {weekEmpty && (
                <div className="pointer-events-none absolute inset-0 z-10 flex flex-col items-center justify-center gap-1 text-sm text-[var(--color-muted)]">
                    <p>{messages.noEventsThisWeek}</p>
                    {nextEvent && (
                        <button
                            type="button"
                            className="pointer-events-auto text-[var(--accent)] underline-offset-2 hover:underline"
                            onClick={() => onSelect(nextEvent.ev)}
                        >
                            {messages.nextEventLabel}: {nextEvent.ev.title} ·{" "}
                            {nextEvent.s.toLocaleDateString(locale === "ja" ? "ja-JP" : "en-US", {
                                month: "short",
                                day: "numeric",
                            })}
                        </button>
                    )}
                </div>
            )}
            {days.map((day, i) => {
                const isToday = sameDay(day, today);
                return (
                <div
                    key={day.toISOString()}
                    className={`flex min-h-[12rem] flex-col ${isToday ? "bg-[color-mix(in_srgb,var(--accent)_10%,rgb(255_255_255/0.45))]" : "bg-[rgb(255_255_255/0.40)]"}`}
                >
                    <div
                        className={`border-b border-[var(--line)] px-2 py-1.5 text-center text-xs font-medium ${isToday ? "text-[var(--accent)]" : ""}`}
                    >
                        {dayLabels[i]}
                        {isToday && (
                            <span className="ml-1 inline-block h-1.5 w-1.5 rounded-full bg-[var(--accent)] align-middle" />
                        )}
                    </div>
                    <div className="flex-1 space-y-1 overflow-y-auto p-1">
                        {eventsForDay(day).map((ev) => (
                            <button
                                key={ev.event_id}
                                type="button"
                                onClick={() => onSelect(ev)}
                                className="block w-full rounded px-1.5 py-1 text-left text-xs text-white"
                                style={{ background: "var(--accent)" }}
                            >
                                <span className="line-clamp-2 font-medium">{ev.title}</span>
                                <span className="opacity-80">
                                    {new Date(ev.starts_at).toLocaleTimeString(undefined, {
                                        hour: "2-digit",
                                        minute: "2-digit",
                                    })}
                                </span>
                            </button>
                        ))}
                    </div>
                </div>
                );
            })}
        </div>
    );
}

interface EventDrawerProps {
    event: CalendarEventSummary | null;
    onClose: () => void;
}

export function EventDrawer({ event, onClose }: EventDrawerProps) {
    const { messages } = useApp();
    if (!event) return null;
    return (
        <aside className="w-full shrink-0 glass-panel border-l border-[var(--glass-border)] p-4 md:w-80">
            <div className="mb-4 flex items-start justify-between gap-2">
                <h3 className="font-display text-lg font-semibold">{event.title}</h3>
                <button
                    type="button"
                    className="shinrai-btn shinrai-btn-ghost text-xs"
                    aria-label={messages.close}
                    onClick={onClose}
                >
                    ×
                </button>
            </div>
            <dl className="space-y-3 text-sm">
                <div>
                    <dt className="text-xs text-[var(--color-muted)]">{messages.time}</dt>
                    <dd>
                        {new Date(event.starts_at).toLocaleString()} –{" "}
                        {new Date(event.ends_at).toLocaleString()}
                    </dd>
                </div>
                {event.location && (
                    <div>
                        <dt className="text-xs text-[var(--color-muted)]">{messages.eventLocation}</dt>
                        <dd>{event.location}</dd>
                    </div>
                )}
                {event.attendees.length > 0 && (
                    <div>
                        <dt className="text-xs text-[var(--color-muted)]">{messages.eventAttendees}</dt>
                        <dd>{event.attendees.join(", ")}</dd>
                    </div>
                )}
                {event.description && (
                    <div>
                        <dt className="text-xs text-[var(--color-muted)]">{messages.eventNotes}</dt>
                        <dd className="whitespace-pre-wrap">{event.description}</dd>
                    </div>
                )}
            </dl>
        </aside>
    );
}

export { startOfWeek, addDays };
