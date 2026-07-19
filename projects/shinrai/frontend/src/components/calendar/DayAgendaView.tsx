"use client";

import type { CalendarEventSummary } from "@/lib/coreClient";
import { useApp } from "@/lib/app-context";
import { useCalendarFormatter } from "@/lib/calendarDisplay";
import {
    eventsForDay,
    HOUR_END,
    HOUR_HEIGHT,
    HOUR_START,
    isAllDayEvent,
    layoutDayEvents,
    sameDay,
} from "./calendarUtils";

interface DayAgendaViewProps {
    day: Date;
    events: CalendarEventSummary[];
    onSelect: (ev: CalendarEventSummary) => void;
}

export function DayAgendaView({ day, events, onSelect }: DayAgendaViewProps) {
    const { messages, locale } = useApp();
    const { formatter, mode } = useCalendarFormatter();
    const dayEvents = eventsForDay(day, events);
    const allDay = dayEvents.filter(isAllDayEvent);
    const positioned = layoutDayEvents(day, events);
    const hours = Array.from({ length: HOUR_END - HOUR_START }, (_, i) => HOUR_START + i);
    const totalHeight = (HOUR_END - HOUR_START) * HOUR_HEIGHT;
    const today = new Date();
    const isToday = sameDay(day, today);
    const now = new Date();
    const nowMinutes = now.getHours() * 60 + now.getMinutes();
    const nowTop =
        isToday && nowMinutes >= HOUR_START * 60 && nowMinutes <= HOUR_END * 60
            ? ((nowMinutes - HOUR_START * 60) / 60) * HOUR_HEIGHT
            : null;

    const dayLabel = formatter.formatDay(day);

    return (
        <div className="relative flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border border-[var(--line)] cal-week-shell shadow-[var(--shadow-1)]">
            <div className="shrink-0 border-b border-[var(--line)] bg-[var(--glass-bg-strong)] px-4 py-2">
                <h2 className="font-display text-lg font-semibold" aria-label={dayLabel.aria}>
                    <span key={mode} className="cal-era-fade">{dayLabel.primary}</span>
                </h2>
                {dayLabel.secondary && (
                    <p
                        className="cal-era-fade text-xs font-medium text-[var(--color-muted)]"
                        key={`${mode}-sub`}
                        aria-hidden
                    >
                        {dayLabel.secondary}
                    </p>
                )}
            </div>
            {allDay.length > 0 && (
                <div className="shrink-0 border-b border-[var(--line)] px-4 py-2">
                    <p className="mb-1 text-[0.625rem] font-semibold uppercase tracking-wide text-[var(--color-muted)]">
                        {locale === "ja" ? "終日" : "All day"}
                    </p>
                    <div className="flex flex-wrap gap-1">
                        {allDay.map((ev) => (
                            <button
                                key={ev.event_id}
                                type="button"
                                className="cal-event-block cal-event-block--allday"
                                onClick={() => onSelect(ev)}
                            >
                                {ev.title}
                            </button>
                        ))}
                    </div>
                </div>
            )}
            {dayEvents.length === 0 ? (
                <div className="flex flex-1 items-center justify-center text-sm text-[var(--color-muted)]">
                    {messages.noEventsThisWeek}
                </div>
            ) : (
                <div className="min-h-0 flex-1 overflow-y-auto">
                    <div className="flex" style={{ minHeight: totalHeight }}>
                        <div className="w-12 shrink-0 border-r border-[var(--line)]">
                            {hours.map((hour) => (
                                <div
                                    key={hour}
                                    className="cal-hour-label flex items-start justify-end border-b border-[var(--line)] pt-1"
                                    style={{ height: HOUR_HEIGHT }}
                                >
                                    {String(hour).padStart(2, "0")}:00
                                </div>
                            ))}
                        </div>
                        <div className="relative min-w-0 flex-1" style={{ height: totalHeight }}>
                            {hours.map((hour) => (
                                <div
                                    key={hour}
                                    className="border-b border-[var(--line)]"
                                    style={{ height: HOUR_HEIGHT }}
                                />
                            ))}
                            {nowTop !== null && (
                                <div className="cal-now-line" style={{ top: nowTop }} aria-hidden />
                            )}
                            {positioned.map(({ ev, column, columnCount, top, height }) => (
                                <button
                                    key={ev.event_id}
                                    type="button"
                                    className="cal-event-block"
                                    style={{
                                        top: `${top}px`,
                                        height: `${height}px`,
                                        left: `calc(${(column / columnCount) * 100}% + 2px)`,
                                        width: `calc(${100 / columnCount}% - 4px)`,
                                    }}
                                    onClick={() => onSelect(ev)}
                                >
                                    <span className="line-clamp-2 font-semibold">{ev.title}</span>
                                    <span className="opacity-90 tabular">
                                        {formatter.formatTime(new Date(ev.starts_at))}
                                    </span>
                                </button>
                            ))}
                        </div>
                    </div>
                </div>
            )}
        </div>
    );
}
