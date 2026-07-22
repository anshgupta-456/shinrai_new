/**
 * calendarEventApi.ts — SQLite calendar_events row → FE CalendarEventSummary.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import type { CalendarEventRow } from "../types/shinraiDb.d.ts";

export interface CalendarEventSummary {
    event_id: string;
    title: string;
    starts_at: string;
    ends_at: string;
    location: string;
    attendees: string[];
    description: string;
    status: string;
}

type EventMeta = {
    status?: string;
    attendees?: unknown;
    description?: string;
};

function parseMeta(raw: string): EventMeta {
    if (!raw) return {};
    try {
        return JSON.parse(raw) as EventMeta;
    } catch {
        return {};
    }
}

export function calendarRowToSummary(row: CalendarEventRow): CalendarEventSummary {
    const meta = parseMeta(row.meta);
    const attendees = Array.isArray(meta.attendees)
        ? meta.attendees.filter((v): v is string => typeof v === "string" && v.length > 0)
        : [];
    return {
        event_id: row.event_id,
        title: row.title?.trim() || "Untitled Event",
        starts_at: row.starts_at,
        ends_at: row.ends_at,
        location: row.location ?? "",
        attendees,
        description: typeof meta.description === "string" ? meta.description : "",
        status: typeof meta.status === "string" && meta.status ? meta.status : "confirmed",
    };
}
