/**
 * google_meet.test.mts — Meet URL extraction + Calendar conference create.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import assert from "node:assert/strict";
import { afterEach, test } from "node:test";

import {
    extractGoogleMeetUrl,
    wantsMeetConference,
} from "../../src/lib/google/meet.ts";
import { calendarRowToSummary } from "../../src/lib/calendarEventApi.ts";
import { createEvent, listEvents, mapGoogleCalendarEvent } from "../../src/lib/google/calendar.ts";
import type { CalendarEventRow } from "../../src/types/shinraiDb.d.ts";

afterEach(() => {
    delete process.env.SHINRAI_GCAL_API_BASE;
});

test("extractGoogleMeetUrl prefers hangoutLink", () => {
    assert.equal(
        extractGoogleMeetUrl({
            hangoutLink: "https://meet.google.com/aaa-bbbb-ccc",
            location: "https://meet.google.com/zzz-yyyy-xxx",
        }),
        "https://meet.google.com/aaa-bbbb-ccc",
    );
});

test("extractGoogleMeetUrl reads conferenceData video entry", () => {
    assert.equal(
        extractGoogleMeetUrl({
            conferenceData: {
                entryPoints: [
                    { entryPointType: "phone", uri: "tel:+1-555-0100" },
                    { entryPointType: "video", uri: "https://meet.google.com/foo-barz-baz" },
                ],
            },
        }),
        "https://meet.google.com/foo-barz-baz",
    );
});

test("extractGoogleMeetUrl rejects non-Meet https hosts", () => {
    assert.equal(
        extractGoogleMeetUrl({ hangoutLink: "https://evil.example/meet.google.com/aaa-bbbb-ccc" }),
        null,
    );
    assert.equal(extractGoogleMeetUrl({ hangoutLink: "javascript:alert(1)" }), null);
});

test("wantsMeetConference defaults on, opt-out with false", () => {
    assert.equal(wantsMeetConference(undefined), true);
    assert.equal(wantsMeetConference(""), true);
    assert.equal(wantsMeetConference("true"), true);
    assert.equal(wantsMeetConference("false"), false);
    assert.equal(wantsMeetConference("0"), false);
});

test("mapGoogleCalendarEvent surfaces meet_url", () => {
    const mapped = mapGoogleCalendarEvent({
        id: "evt_1",
        summary: "Standup",
        hangoutLink: "https://meet.google.com/aaa-bbbb-ccc",
        start: { dateTime: "2026-08-19T10:00:00+09:00" },
        end: { dateTime: "2026-08-19T10:30:00+09:00" },
    });
    assert.equal(mapped.meet_url, "https://meet.google.com/aaa-bbbb-ccc");
});

test("calendarRowToSummary reads meet_url from meta", () => {
    const row: CalendarEventRow = {
        event_id: "evt_1",
        cal_id: "primary",
        uid: "evt_1",
        title: "Standup",
        starts_at: "2026-08-19T10:00:00.000Z",
        ends_at: "2026-08-19T10:30:00.000Z",
        rrule: "",
        location: "",
        origin: "google",
        meta: JSON.stringify({
            status: "confirmed",
            attendees: ["a@example.com"],
            meet_url: "https://meet.google.com/aaa-bbbb-ccc",
        }),
        tenant_id: "t1",
        product: "corporate",
    };
    const summary = calendarRowToSummary(row);
    assert.equal(summary.meet_url, "https://meet.google.com/aaa-bbbb-ccc");
});

test("listEvents requests conferenceDataVersion=1", async () => {
    const urls: string[] = [];
    const real = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL) => {
        urls.push(String(input));
        return new Response(JSON.stringify({ items: [] }), { status: 200 });
    }) as typeof fetch;
    try {
        await listEvents("tok", "2026-08-19T00:00:00Z", "2026-08-20T00:00:00Z");
        assert.ok(urls[0]?.includes("conferenceDataVersion=1"), urls[0]);
    } finally {
        globalThis.fetch = real;
    }
});

test("createEvent attaches hangoutsMeet conference by default", async () => {
    let url = "";
    let body: Record<string, unknown> = {};
    const real = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
        url = String(input);
        body = JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
        return new Response(
            JSON.stringify({
                id: "evt_created",
                hangoutLink: "https://meet.google.com/aaa-bbbb-ccc",
            }),
            { status: 200 },
        );
    }) as typeof fetch;
    try {
        const out = await createEvent("tok", {
            title: "Review",
            starts_at: "2026-08-20T10:00:00+09:00",
            ends_at: "2026-08-20T11:00:00+09:00",
            nonce: "nonce-meet-1",
        });
        assert.ok(url.includes("conferenceDataVersion=1"), url);
        const conf = body.conferenceData as { createRequest?: { conferenceSolutionKey?: { type?: string } } };
        assert.equal(conf?.createRequest?.conferenceSolutionKey?.type, "hangoutsMeet");
        assert.equal(out.meet_url, "https://meet.google.com/aaa-bbbb-ccc");
    } finally {
        globalThis.fetch = real;
    }
});

test("createEvent skips Meet when attach_meet is false", async () => {
    let body: Record<string, unknown> = {};
    const real = globalThis.fetch;
    globalThis.fetch = (async (_input: RequestInfo | URL, init?: RequestInit) => {
        body = JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
        return new Response(JSON.stringify({ id: "evt_created" }), { status: 200 });
    }) as typeof fetch;
    try {
        await createEvent("tok", {
            title: "Lunch",
            starts_at: "2026-08-20T12:00:00+09:00",
            ends_at: "2026-08-20T13:00:00+09:00",
            attach_meet: "false",
        });
        assert.equal(body.conferenceData, undefined);
    } finally {
        globalThis.fetch = real;
    }
});
