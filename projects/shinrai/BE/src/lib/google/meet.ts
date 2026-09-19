/**
 * meet.ts — Google Meet URL allowlist + conference create helpers.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Calendar already has OAuth (`calendar.events`). Meet links live on the event
 * (`hangoutLink` / `conferenceData`); we never scrape Meet itself.
 */
export interface GoogleConferenceEvent {
    hangoutLink?: string;
    location?: string;
    description?: string;
    conferenceData?: {
        entryPoints?: Array<{ entryPointType?: string; uri?: string }>;
    };
}

const MEET_HOSTS = new Set(["meet.google.com", "stream.meet.google.com"]);

export function isGoogleMeetUrl(raw: string): boolean {
    try {
        const u = new URL(raw.trim());
        if (u.protocol !== "https:") return false;
        if (u.username || u.password) return false;
        return MEET_HOSTS.has(u.hostname.toLowerCase());
    } catch {
        return false;
    }
}

function firstMeetUrl(...candidates: Array<string | undefined>): string | null {
    for (const c of candidates) {
        if (typeof c === "string" && isGoogleMeetUrl(c)) return c.trim();
    }
    return null;
}

const MEET_IN_TEXT = /https:\/\/(?:stream\.)?meet\.google\.com\/[^\s<>"']+/i;

export function extractGoogleMeetUrl(ev: GoogleConferenceEvent): string | null {
    const fromHangout = firstMeetUrl(ev.hangoutLink);
    if (fromHangout) return fromHangout;

    const video = (ev.conferenceData?.entryPoints ?? []).find(
        (p) => p.entryPointType === "video" && typeof p.uri === "string",
    );
    const fromEntry = firstMeetUrl(video?.uri);
    if (fromEntry) return fromEntry;

    const fromLocation = firstMeetUrl(ev.location);
    if (fromLocation) return fromLocation;

    const desc = typeof ev.description === "string" ? ev.description : "";
    const m = desc.match(MEET_IN_TEXT);
    return m && isGoogleMeetUrl(m[0]) ? m[0] : null;
}

/** Default ON so SHINRAI-created events get a Meet room; explicit false opts out. */
export function wantsMeetConference(raw: string | undefined | null): boolean {
    if (raw === undefined || raw === null) return true;
    const v = String(raw).trim().toLowerCase();
    if (v === "" || v === "true" || v === "1" || v === "yes" || v === "on") return true;
    if (v === "false" || v === "0" || v === "no" || v === "off") return false;
    return true;
}

export function meetConferenceCreateRequest(requestId: string): {
    createRequest: {
        requestId: string;
        conferenceSolutionKey: { type: "hangoutsMeet" };
    };
} {
    const id = requestId.trim().slice(0, 64) || `shinrai-${Date.now()}`;
    return {
        createRequest: {
            requestId: id,
            conferenceSolutionKey: { type: "hangoutsMeet" },
        },
    };
}
