/**
 * Calendar Intelligence — binding, linking, agenda, follow-ups.
 * Calendar data is supplied by Core calendar APIs / client; MI does not call Google directly.
 */

import type { ActionItem, CalendarBinding } from "./types.ts";

const bindings = new Map<string, CalendarBinding>();

function key(tenant: string, meetingId: string): string {
    return `${tenant}\0${meetingId}`;
}

export type CalendarEventInput = {
    event_id: string;
    title?: string;
    starts_at?: string;
    ends_at?: string | null;
    description?: string | null;
};

export function bindMeetingToCalendar(
    tenant: string,
    meetingId: string,
    event: CalendarEventInput,
    actions: ActionItem[] = [],
): CalendarBinding {
    const agenda = extractAgenda(event.description || event.title || "");
    const follow_ups = actions
        .filter((a) => !a.completed)
        .slice(0, 20)
        .map((a) => `${a.owner}: ${a.action}${a.due ? ` (due ${a.due})` : ""}`);
    const binding: CalendarBinding = {
        meeting_id: meetingId,
        event_id: event.event_id,
        title: event.title || meetingId,
        starts_at: event.starts_at || "",
        ends_at: event.ends_at ?? null,
        agenda,
        follow_ups,
    };
    bindings.set(key(tenant, meetingId), binding);
    // Also index by event_id for linking lookups.
    bindings.set(key(tenant, event.event_id), binding);
    return binding;
}

export function getCalendarBinding(tenant: string, meetingId: string): CalendarBinding | null {
    return bindings.get(key(tenant, meetingId)) || null;
}

export function linkMeetingId(eventId: string): string {
    // Corporate MeetingsView uses event_id as meeting_id.
    return String(eventId || "").slice(0, 120);
}

export function extractAgenda(text: string): string[] {
    const lines = String(text || "")
        .split(/\r?\n/)
        .map((l) => l.trim())
        .filter(Boolean);
    const bullets = lines.filter((l) => /^[-*•]/.test(l) || /^\d+\./.test(l));
    if (bullets.length) return bullets.map((l) => l.replace(/^[-*•\d.]+\s*/, "")).slice(0, 30);
    if (lines.length) return lines.slice(0, 10);
    return [];
}

export function buildFollowups(actions: ActionItem[]): string[] {
    return actions
        .filter((a) => !a.completed)
        .sort((a, b) => {
            const p = { high: 0, normal: 1, low: 2 };
            return p[a.priority] - p[b.priority];
        })
        .map((a) => `${a.owner}: ${a.action}${a.due ? ` · due ${a.due}` : ""}`);
}

export function _resetCalendarForTests(): void {
    bindings.clear();
}
