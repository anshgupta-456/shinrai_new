"use client";

import type { CSSProperties } from "react";
import type { CalendarEventSummary } from "@/lib/coreClient";
import { useApp } from "@/lib/app-context";
import { useCalendarFormatter } from "@/lib/calendarDisplay";
import {
    addDays,
    eventsForDay,
    HOUR_END,
    HOUR_HEIGHT,
    HOUR_START,
    isAllDayEvent,
    layoutDayEvents,
    sameDay,
    startOfWeek,
} from "./calendarUtils";

interface WeekGridProps {
    weekStart: Date;
    events: CalendarEventSummary[];
    onSelect: (ev: CalendarEventSummary) => void;
}

export function WeekGrid({ weekStart, events, onSelect }: WeekGridProps) {
    const { messages, locale } = useApp();
    const { formatter, mode } = useCalendarFormatter();
    const days = Array.from({ length: 7 }, (_, i) => addDays(weekStart, i));
    const today = new Date();
    const hours = Array.from({ length: HOUR_END - HOUR_START }, (_, i) => HOUR_START + i);
    const totalHeight = (HOUR_END - HOUR_START) * HOUR_HEIGHT;

    const weekEnd = addDays(weekStart, 7);
    const weekEmpty = !events.some((ev) => {
        const s = new Date(ev.starts_at);
        return s >= weekStart && s < weekEnd;
    });
    const nextEvent = [...events]
        .map((ev) => ({ ev, s: new Date(ev.starts_at) }))
        .filter(({ s }) => s >= today)
        .sort((a, b) => a.s.getTime() - b.s.getTime())[0];

    const now = new Date();
    const nowMinutes = now.getHours() * 60 + now.getMinutes();
    const nowTop =
        nowMinutes >= HOUR_START * 60 && nowMinutes <= HOUR_END * 60
            ? ((nowMinutes - HOUR_START * 60) / 60) * HOUR_HEIGHT
            : null;

    const allDayByDay = days.map((day) => eventsForDay(day, events).filter(isAllDayEvent));
    const hasAllDay = allDayByDay.some((list) => list.length > 0);

    return (
        <div className="relative flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border border-[var(--line)] cal-week-shell shadow-[var(--shadow-1)]">
            {weekEmpty && (
                <div className="pointer-events-none absolute inset-0 z-20 flex flex-col items-center justify-center gap-2 cal-week-empty-overlay text-sm text-[var(--color-muted)] backdrop-blur-[2px]">
                    <p>{messages.noEventsThisWeek}</p>
                    {nextEvent && (
                        <button
                            type="button"
                            className="pointer-events-auto shinrai-btn shinrai-btn-ghost text-sm"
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

            <div className="grid shrink-0 grid-cols-[3rem_repeat(7,minmax(0,1fr))] border-b border-[var(--line)] bg-[var(--glass-bg-strong)]">
                <div className="border-r border-[var(--line)]" />
                {days.map((day) => {
                    const isToday = sameDay(day, today);
                    const col = formatter.formatDayColumn(day);
                    return (
                        <div
                            key={day.toISOString()}
                            title={col.aria}
                            className={`border-r border-[var(--line)] px-2 py-2 text-center last:border-r-0 ${
                                isToday ? "text-[var(--accent)]" : ""
                            }`}
                        >
                            <div className="text-[0.625rem] font-semibold uppercase tracking-wide text-[var(--color-muted)]">
                                {col.weekday}
                            </div>
                            <div
                                className={`font-display text-lg font-semibold tabular ${isToday ? "text-[var(--accent)]" : ""}`}
                            >
                                {day.getDate()}
                                {isToday && (
                                    <span className="ml-1 inline-block h-1.5 w-1.5 rounded-full bg-[var(--accent)] align-middle" />
                                )}
                            </div>
                            {col.eraYear && (
                                <div key={mode} className="cal-era-fade cal-era-label" lang="ja">
                                    {col.eraYear}
                                </div>
                            )}
                        </div>
                    );
                })}
            </div>

            {hasAllDay && (
                <div className="grid shrink-0 grid-cols-[3rem_repeat(7,minmax(0,1fr))] border-b border-[var(--line)] bg-[var(--surface)]">
                    <div className="flex items-center justify-end border-r border-[var(--line)] pr-1 text-[0.625rem] text-[var(--color-muted)]">
                        {locale === "ja" ? "終日" : "All"}
                    </div>
                    {days.map((day, idx) => (
                        <div
                            key={day.toISOString()}
                            className="flex min-h-[2rem] flex-col gap-0.5 border-r border-[var(--line)] p-1 last:border-r-0"
                        >
                            {allDayByDay[idx].map((ev) => (
                                <button
                                    key={ev.event_id}
                                    type="button"
                                    className="cal-event-block cal-event-block--allday truncate text-left text-[0.625rem]"
                                    onClick={() => onSelect(ev)}
                                >
                                    {ev.title}
                                </button>
                            ))}
                        </div>
                    ))}
                </div>
            )}

            <div className="min-h-0 flex-1 overflow-y-auto">
                <div className="flex" style={{ minHeight: totalHeight }}>
                    <div className="w-12 shrink-0 border-r border-[var(--line)]">
                        {hours.map((hour) => (
                            <div
                                key={hour}
                                className="cal-hour-label flex items-start justify-end border-b border-[var(--line)] pt-1"
                                style={{ height: HOUR_HEIGHT }}
                            >
                                {hour > 0 ? `${String(hour).padStart(2, "0")}:00` : ""}
                            </div>
                        ))}
                    </div>
                    <div className="grid min-w-0 flex-1 grid-cols-7">
                        {days.map((day) => {
                            const isToday = sameDay(day, today);
                            const positioned = layoutDayEvents(day, events);
                            return (
                                <div
                                    key={day.toISOString()}
                                    className={`relative border-r border-[var(--line)] last:border-r-0 ${
                                        isToday ? "cal-day-col-today" : "cal-day-col"
                                    }`}
                                    style={{ height: totalHeight }}
                                >
                                    {hours.map((hour) => (
                                        <div
                                            key={hour}
                                            className="border-b border-[var(--line)]"
                                            style={{ height: HOUR_HEIGHT }}
                                        />
                                    ))}
                                    {isToday && nowTop !== null && (
                                        <div className="cal-now-line" style={{ top: nowTop }} aria-hidden />
                                    )}
                                    {positioned.map(({ ev, column, columnCount, top, height }) => (
                                        <button
                                            key={ev.event_id}
                                            type="button"
                                            className="cal-event-block"
                                            style={
                                                {
                                                    top: `${top}px`,
                                                    height: `${height}px`,
                                                    left: `calc(${(column / columnCount) * 100}% + 2px)`,
                                                    width: `calc(${100 / columnCount}% - 4px)`,
                                                } as CSSProperties
                                            }
                                            onClick={() => onSelect(ev)}
                                        >
                                            <span className="line-clamp-2 font-semibold">{ev.title}</span>
                                            <span className="opacity-90 tabular">
                                                {formatter.formatTime(new Date(ev.starts_at))}
                                            </span>
                                        </button>
                                    ))}
                                </div>
                            );
                        })}
                    </div>
                </div>
            </div>
        </div>
    );
}

interface EventDrawerProps {
    event: CalendarEventSummary | null;
    onClose: () => void;
}

export function EventDrawer({ event, onClose }: EventDrawerProps) {
    const { messages } = useApp();
    const { formatter } = useCalendarFormatter();
    if (!event) return null;
    const start = new Date(event.starts_at);
    const end = new Date(event.ends_at);
    const startDate = formatter.formatEventDate(start);
    return (
        <aside className="w-full shrink-0 glass-panel border-l border-[var(--glass-border)] p-5 md:w-80">
            <div className="mb-4 flex items-start justify-between gap-2">
                <h3 className="font-display text-lg font-semibold leading-snug">{event.title}</h3>
                <button
                    type="button"
                    className="shinrai-btn shinrai-btn-ghost px-2 py-1 text-xs"
                    aria-label={messages.close}
                    onClick={onClose}
                >
                    ×
                </button>
            </div>
            <dl className="space-y-4 text-sm">
                <div>
                    <dt className="text-xs font-semibold uppercase tracking-wide text-[var(--color-muted)]">
                        {messages.time}
                    </dt>
                    <dd className="mt-1 tabular">
                        {startDate.primary} · {formatter.formatTime(start)} – {formatter.formatTime(end)}
                        {startDate.secondary && (
                            <span className="mt-0.5 block text-xs text-[var(--color-muted)]" lang="ja">
                                {startDate.secondary}
                            </span>
                        )}
                    </dd>
                </div>
                {event.location && (
                    <div>
                        <dt className="text-xs font-semibold uppercase tracking-wide text-[var(--color-muted)]">
                            {messages.eventLocation}
                        </dt>
                        <dd className="mt-1">{event.location}</dd>
                    </div>
                )}
                {event.attendees?.length ? (
                    <div>
                        <dt className="text-xs font-semibold uppercase tracking-wide text-[var(--color-muted)]">
                            {messages.eventAttendees}
                        </dt>
                        <dd className="mt-1">{event.attendees.join(", ")}</dd>
                    </div>
                ) : null}
                {event.description && (
                    <div>
                        <dt className="text-xs font-semibold uppercase tracking-wide text-[var(--color-muted)]">
                            {messages.eventNotes}
                        </dt>
                        <dd className="mt-1 whitespace-pre-wrap leading-relaxed">{event.description}</dd>
                    </div>
                )}
            </dl>
        </aside>
    );
}

export { startOfWeek, addDays };
