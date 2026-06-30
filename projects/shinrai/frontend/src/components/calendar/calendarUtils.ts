import type { CalendarEventSummary } from "@/lib/coreClient";

export const HOUR_START = 0;
export const HOUR_END = 24;
export const HOUR_HEIGHT = 48;

export type CalendarView = "month" | "week" | "day";

export function startOfWeek(d: Date): Date {
    const x = new Date(d);
    const day = x.getDay();
    const diff = day === 0 ? -6 : 1 - day;
    x.setDate(x.getDate() + diff);
    x.setHours(0, 0, 0, 0);
    return x;
}

export function startOfMonth(d: Date): Date {
    const x = new Date(d);
    x.setDate(1);
    x.setHours(0, 0, 0, 0);
    return x;
}

export function startOfDay(d: Date): Date {
    const x = new Date(d);
    x.setHours(0, 0, 0, 0);
    return x;
}

export function addDays(d: Date, n: number): Date {
    const x = new Date(d);
    x.setDate(x.getDate() + n);
    return x;
}

export function addMonths(d: Date, n: number): Date {
    const x = new Date(d);
    x.setMonth(x.getMonth() + n);
    return x;
}

export function sameDay(a: Date, b: Date): boolean {
    return (
        a.getFullYear() === b.getFullYear() &&
        a.getMonth() === b.getMonth() &&
        a.getDate() === b.getDate()
    );
}

export function daysInMonth(d: Date): number {
    return new Date(d.getFullYear(), d.getMonth() + 1, 0).getDate();
}

export function isAllDayEvent(ev: CalendarEventSummary): boolean {
    const start = new Date(ev.starts_at);
    const end = new Date(ev.ends_at);
    return (
        start.getHours() === 0 &&
        start.getMinutes() === 0 &&
        end.getHours() === 0 &&
        end.getMinutes() === 0 &&
        end.getTime() - start.getTime() >= 24 * 60 * 60 * 1000 - 1
    );
}

export function eventsForDay(day: Date, events: CalendarEventSummary[]): CalendarEventSummary[] {
    return events.filter((ev) => sameDay(new Date(ev.starts_at), day));
}

export interface PositionedEvent {
    ev: CalendarEventSummary;
    column: number;
    columnCount: number;
    top: number;
    height: number;
}

/** Simple column-packing for overlapping timed events in a day column. */
export function layoutDayEvents(day: Date, events: CalendarEventSummary[]): PositionedEvent[] {
    const timed = eventsForDay(day, events).filter((ev) => !isAllDayEvent(ev));
    const sorted = [...timed].sort(
        (a, b) => new Date(a.starts_at).getTime() - new Date(b.starts_at).getTime(),
    );

    const positioned: PositionedEvent[] = [];
    const active: Array<{ end: number; column: number }> = [];

    for (const ev of sorted) {
        const start = new Date(ev.starts_at);
        const end = new Date(ev.ends_at);
        const startMin = start.getHours() * 60 + start.getMinutes();
        const endMin = Math.max(end.getHours() * 60 + end.getMinutes(), startMin + 30);
        const gridStart = HOUR_START * 60;
        const gridEnd = HOUR_END * 60;
        const clampedStart = Math.max(startMin, gridStart);
        const clampedEnd = Math.min(endMin, gridEnd);

        for (let i = active.length - 1; i >= 0; i--) {
            if (active[i].end <= startMin) active.splice(i, 1);
        }

        const used = new Set(active.map((a) => a.column));
        let column = 0;
        while (used.has(column)) column++;
        active.push({ end: endMin, column });

        const columnCount = Math.max(...active.map((a) => a.column), column) + 1;
        positioned.push({
            ev,
            column,
            columnCount,
            top: ((clampedStart - gridStart) / 60) * HOUR_HEIGHT,
            height: Math.max(((clampedEnd - clampedStart) / 60) * HOUR_HEIGHT, 28),
        });
    }

    return positioned;
}

export function eventBlockStyle(ev: CalendarEventSummary): {
    top: string;
    height: string;
    left?: string;
    width?: string;
} {
    const start = new Date(ev.starts_at);
    const end = new Date(ev.ends_at);
    const startMin = start.getHours() * 60 + start.getMinutes();
    const endMin = Math.max(end.getHours() * 60 + end.getMinutes(), startMin + 30);
    const gridStart = HOUR_START * 60;
    const gridEnd = HOUR_END * 60;
    const clampedStart = Math.max(startMin, gridStart);
    const clampedEnd = Math.min(endMin, gridEnd);
    const top = ((clampedStart - gridStart) / 60) * HOUR_HEIGHT;
    const height = Math.max(((clampedEnd - clampedStart) / 60) * HOUR_HEIGHT, 28);
    return { top: `${top}px`, height: `${height}px` };
}

export function monthGridCells(monthStart: Date): Array<{ date: Date; inMonth: boolean }> {
    const first = startOfMonth(monthStart);
    const start = startOfWeek(first);
    const cells: Array<{ date: Date; inMonth: boolean }> = [];
    for (let i = 0; i < 42; i++) {
        const date = addDays(start, i);
        cells.push({ date, inMonth: date.getMonth() === monthStart.getMonth() });
    }
    return cells;
}
