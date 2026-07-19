"use client";

import { useApp } from "@/lib/app-context";
import { useCalendarFormatter } from "@/lib/calendarDisplay";
import { addMonths, daysInMonth, monthGridCells, sameDay, startOfMonth } from "./calendarUtils";

export interface MiniMonthProps {
    anchor: Date;
    selectedDay?: Date;
    onSelectDay: (day: Date) => void;
    onMonthChange?: (monthStart: Date) => void;
}

/** Real mini-month with correct month math + clickable date jump. */
export function MiniMonth({ anchor, selectedDay, onSelectDay, onMonthChange }: MiniMonthProps) {
    const { messages } = useApp();
    const { formatter, mode } = useCalendarFormatter();
    const monthStart = startOfMonth(anchor);
    const cells = monthGridCells(monthStart);
    const weekdayInitials = messages.calendarWeekdayInitials.split(",");
    const monthLabel = formatter.formatMonth(monthStart);
    const today = new Date();

    return (
        <div className="rounded-lg border border-[var(--line)] bg-[var(--surface)] p-3 text-xs">
            <div className="mb-2 flex items-center justify-between gap-2">
                <button
                    type="button"
                    className="email-gmail-action-btn"
                    aria-label={messages.calendarPrevWeek}
                    onClick={() => onMonthChange?.(addMonths(monthStart, -1))}
                >
                    <svg className="h-3.5 w-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                        <polyline points="15 18 9 12 15 6" />
                    </svg>
                </button>
                <p className="text-center font-semibold" aria-label={monthLabel.aria}>
                    <span key={mode} className="cal-era-fade block leading-tight">
                        {monthLabel.primary}
                        {monthLabel.secondary && (
                            <span className="block text-[0.625rem] font-medium text-[var(--color-muted)]" lang="ja">
                                {monthLabel.secondary}
                            </span>
                        )}
                    </span>
                </p>
                <button
                    type="button"
                    className="email-gmail-action-btn"
                    aria-label={messages.calendarNextWeek}
                    onClick={() => onMonthChange?.(addMonths(monthStart, 1))}
                >
                    <svg className="h-3.5 w-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                        <polyline points="9 18 15 12 9 6" />
                    </svg>
                </button>
            </div>
            <div className="mb-1 grid grid-cols-7 gap-1 text-center font-medium opacity-80">
                {weekdayInitials.map((day, idx) => (
                    <span key={`${day}-${idx}`}>{day}</span>
                ))}
            </div>
            <div className="grid grid-cols-7 gap-1 text-center">
                {cells.map(({ date, inMonth }) => {
                    const isToday = sameDay(date, today);
                    const isSelected = selectedDay ? sameDay(date, selectedDay) : false;
                    const dim = !inMonth;
                    return (
                        <button
                            key={date.toISOString()}
                            type="button"
                            disabled={dim && date.getDate() > daysInMonth(monthStart)}
                            className={`rounded-full p-1 transition-colors hover:bg-[var(--line)]/40 ${
                                isSelected ? "bg-[var(--accent)] font-semibold text-white" : ""
                            } ${isToday && !isSelected ? "ring-1 ring-[var(--accent)]" : ""} ${
                                dim ? "opacity-40" : ""
                            }`}
                            onClick={() => onSelectDay(date)}
                        >
                            {date.getDate()}
                        </button>
                    );
                })}
            </div>
        </div>
    );
}
