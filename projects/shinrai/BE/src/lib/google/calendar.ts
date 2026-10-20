/**
 * calendar.ts — Google Calendar API adapter.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import {
    extractGoogleMeetUrl,
    meetConferenceCreateRequest,
    wantsMeetConference,
} from "./meet.ts";

export interface CalendarEventSummary {
    event_id: string;
    title: string;
    starts_at: string;
    ends_at: string;
    location: string;
    attendees: string[];
    description: string;
    status: string;
    /** https://meet.google.com/… when the event has a Meet room; otherwise "". */
    meet_url: string;
}

interface GoogleEvent {
    id: string;
    status?: string;
    summary?: string;
    description?: string;
    location?: string;
    hangoutLink?: string;
    conferenceData?: {
        entryPoints?: Array<{ entryPointType?: string; uri?: string }>;
    };
    start?: { dateTime?: string; date?: string };
    end?: { dateTime?: string; date?: string };
    attendees?: { email?: string }[];
}

// Test seam: the smoke points this at a local fake (never set in production).
const GCAL_BASE = process.env.SHINRAI_GCAL_API_BASE || "https://www.googleapis.com";

export function mapGoogleCalendarEvent(ev: GoogleEvent): CalendarEventSummary {
    return {
        event_id: ev.id,
        title: ev.summary ?? "(no title)",
        starts_at: ev.start?.dateTime ?? ev.start?.date ?? "",
        ends_at: ev.end?.dateTime ?? ev.end?.date ?? "",
        location: ev.location ?? "",
        attendees: (ev.attendees ?? []).map((a) => a.email ?? "").filter(Boolean),
        description: ev.description ?? "",
        status: ev.status ?? "confirmed",
        meet_url: extractGoogleMeetUrl(ev) ?? "",
    };
}

export async function listEvents(
    accessToken: string,
    from: string,
    to: string,
): Promise<CalendarEventSummary[]> {
    const url = new URL(
        `${GCAL_BASE}/calendar/v3/calendars/primary/events`,
    );
    url.searchParams.set("timeMin", from);
    url.searchParams.set("timeMax", to);
    url.searchParams.set("singleEvents", "true");
    url.searchParams.set("orderBy", "startTime");
    url.searchParams.set("maxResults", "250");
    url.searchParams.set("conferenceDataVersion", "1");
    const res = await fetch(url, { headers: { Authorization: `Bearer ${accessToken}` } });
    if (!res.ok) throw new Error(`Calendar listEvents failed: ${res.status}`);
    const data = (await res.json()) as { items?: GoogleEvent[] };
    return (data.items ?? []).map(mapGoogleCalendarEvent);
}

/** Google requires a zone when dateTime carries no offset (model-minted
 *  times are usually local-naive, e.g. "2026-06-13T10:00:00"). */
const DEFAULT_TZ = process.env.SHINRAI_DEFAULT_TZ || "Asia/Tokyo";

function gcalTime(dateTime: string): { dateTime: string; timeZone?: string } {
    const hasOffset = /(?:Z|[+-]\d{2}:?\d{2})$/.test(dateTime.trim());
    return hasOffset ? { dateTime } : { dateTime, timeZone: DEFAULT_TZ };
}

const EMAIL_RE = /^[^\s@<>,;]+@[^\s@<>,;]+\.[^\s@<>,;]+$/;

/** "a@x.com, b@y.jp" → Google attendee objects; anything that is not an address is dropped, never forwarded. */
export function parseAttendees(raw: string | undefined): { email: string }[] {
    const seen = new Set<string>();
    const out: { email: string }[] = [];
    for (const part of (raw ?? "").split(/[,;\n]/)) {
        const email = part.trim();
        if (!EMAIL_RE.test(email) || seen.has(email.toLowerCase())) continue;
        seen.add(email.toLowerCase());
        out.push({ email });
    }
    return out;
}

export async function createEvent(
    accessToken: string,
    args: {
        title: string;
        starts_at: string;
        ends_at: string;
        location?: string;
        attendees?: string;
        notes?: string;
        nonce?: string;
        attach_meet?: string;
    },
): Promise<{ event_id: string; meet_url: string }> {
    const attendeeList = parseAttendees(args.attendees);
    const body: Record<string, unknown> = {
        summary: args.title,
        description: args.notes ?? "",
        location: args.location ?? "",
        start: gcalTime(args.starts_at),
        end: gcalTime(args.ends_at),
    };
    if (attendeeList.length) body.attendees = attendeeList;
    if (args.nonce) {
        body.extendedProperties = { private: { shinrai_nonce: args.nonce } };
    }
    if (wantsMeetConference(args.attach_meet)) {
        body.conferenceData = meetConferenceCreateRequest(args.nonce ?? args.title);
    }
    const createUrl = new URL(`${GCAL_BASE}/calendar/v3/calendars/primary/events`);
    createUrl.searchParams.set("conferenceDataVersion", "1");
    // Google sends the invitation mail only when asked; the default is to add the guests silently.
    if (attendeeList.length) createUrl.searchParams.set("sendUpdates", "all");
    const res = await fetch(
        createUrl,
        {
            method: "POST",
            headers: {
                Authorization: `Bearer ${accessToken}`,
                "Content-Type": "application/json",
            },
            body: JSON.stringify(body),
        },
    );
    if (!res.ok) {
        const text = await res.text();
        throw new Error(`Calendar createEvent failed: ${res.status} ${text.slice(0, 200)}`);
    }
    const ev = (await res.json()) as GoogleEvent;
    return { event_id: ev.id, meet_url: extractGoogleMeetUrl(ev) ?? "" };
}

export async function updateEvent(
    accessToken: string,
    args: {
        event_id: string;
        title?: string;
        starts_at?: string;
        ends_at?: string;
        location?: string;
        attendees?: string;
        notes?: string;
        nonce?: string;
    },
): Promise<{ event_id: string }> {
    const patch: Record<string, unknown> = {};
    if (args.title) patch.summary = args.title;
    if (args.notes) patch.description = args.notes;
    if (args.location) patch.location = args.location;
    if (args.starts_at) patch.start = gcalTime(args.starts_at);
    if (args.ends_at) patch.end = gcalTime(args.ends_at);
    if (args.nonce) {
        patch.extendedProperties = { private: { shinrai_nonce: args.nonce } };
    }
    const guests = parseAttendees(args.attendees);
    if (guests.length) patch.attendees = guests;
    // Guests hear about a change of who/when/where/what (Google sends nothing when the event has no guests);
    // an edit of the notes alone stays quiet.
    const notify = guests.length > 0 || Boolean(args.starts_at || args.ends_at || args.location || args.title);
    const patchUrl = new URL(`${GCAL_BASE}/calendar/v3/calendars/primary/events/${encodeURIComponent(args.event_id)}`);
    if (notify) patchUrl.searchParams.set("sendUpdates", "all");
    const res = await fetch(
        patchUrl,
        {
            method: "PATCH",
            headers: {
                Authorization: `Bearer ${accessToken}`,
                "Content-Type": "application/json",
            },
            body: JSON.stringify(patch),
        },
    );
    if (!res.ok) {
        const text = await res.text();
        throw new Error(`Calendar updateEvent failed: ${res.status} ${text.slice(0, 200)}`);
    }
    return { event_id: args.event_id };
}
