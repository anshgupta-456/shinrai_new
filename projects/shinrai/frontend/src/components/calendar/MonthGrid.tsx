"use client";

import type { CalendarEventSummary } from "@/lib/coreClient";
import { useApp } from "@/lib/app-context";
import {
    addDays,
    eventsForDay,
    isAllDayEvent,
    monthGridCells,
    sameDay,
    startOfMonth,
} from "./calendarUtils";

interface MonthGridProps {
    monthStart: Date;
    events: CalendarEventSummary[];
    onSelectDay: (day: Date) => void;
    onSelectEvent: (ev: CalendarEventSummary) => void;
}

export function MonthGrid({ monthStart, events, onSelectDay, onSelectEvent }: MonthGridProps) {
    const { messages, locale } = useApp();
    const cells = monthGridCells(monthStart);
    const today = new Date();
    const anchor = startOfMonth(monthStart);

    return (
        <div className="relative flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border border-[var(--line)] cal-week-shell shadow-[var(--shadow-1)]">
            <div className="grid shrink-0 grid-cols-7 border-b border-[var(--line)] bg-[var(--glass-bg-strong)]">
                {messages.calendarWeekdayInitials.split(",").map((day, idx) => (
                    <div
                        key={`${day}-${idx}`}
                        className="border-r border-[var(--line)] px-2 py-2 text-center text-[0.625rem] font-semibold uppercase tracking-wide text-[var(--color-muted)] last:border-r-0"
                    >
                        {day}
                    </div>
                ))}
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto">
                <div className="grid grid-cols-7">
                    {cells.map(({ date, inMonth }) => {
                        const dayEvents = eventsForDay(date, events);
                        const allDay = dayEvents.filter(isAllDayEvent);
                        const timed = dayEvents.filter((ev) => !isAllDayEvent(ev)).slice(0, 3);
                        const isToday = sameDay(date, today);
                        return (
                            <button
                                key={date.toISOString()}
                                type="button"
                                className={`cal-month-cell min-h-[5.5rem] border-b border-r border-[var(--line)] p-1.5 text-left last:border-r-0 ${
                                    inMonth ? "" : "opacity-40"
                                } ${isToday ? "cal-day-col-today" : ""}`}
                                onClick={() => onSelectDay(date)}
                            >
                                <span
                                    className={`inline-flex h-6 w-6 items-center justify-center rounded-full text-xs font-semibold ${
                                        isToday ? "bg-[var(--accent)] text-white" : ""
                                    }`}
                                >
                                    {date.getDate()}
                                </span>
                                <div className="mt-1 space-y-0.5">
                                    {allDay.map((ev) => (
                                        <span
                                            key={ev.event_id}
                                            className="cal-month-event-pill block truncate"
                                            onClick={(e) => {
                                                e.stopPropagation();
                                                onSelectEvent(ev);
                                            }}
                                        >
                                            {ev.title}
                                        </span>
                                    ))}
                                    {timed.map((ev) => (
                                        <span
                                            key={ev.event_id}
                                            className="cal-month-event-pill cal-month-event-pill--timed block truncate"
                                            onClick={(e) => {
                                                e.stopPropagation();
                                                onSelectEvent(ev);
                                            }}
                                        >
                                            {new Date(ev.starts_at).toLocaleTimeString(
                                                locale === "ja" ? "ja-JP" : "en-US",
                                                { hour: "2-digit", minute: "2-digit" },
                                            )}{" "}
                                            {ev.title}
                                        </span>
                                    ))}
                                    {dayEvents.length > allDay.length + timed.length && (
                                        <span className="text-[0.625rem] text-[var(--color-muted)]">
                                            +{dayEvents.length - allDay.length - timed.length}
                                        </span>
                                    )}
                                </div>
                            </button>
                        );
                    })}
                </div>
            </div>
            <span className="sr-only">
                {anchor.toLocaleDateString(locale === "ja" ? "ja-JP" : "en-US", {
                    month: "long",
                    year: "numeric",
                })}
            </span>
        </div>
    );
}

export { addDays };
