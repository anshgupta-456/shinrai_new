/**
 * calendarInvites.test.mts — an event with guests must actually INVITE them: Google sends no mail unless the
 * request says sendUpdates=all, and a PATCH that names attendees must carry them.
 */
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { test, before, after } from "node:test";

const seen: Array<{ method: string; search: string; body: any }> = [];
const server = createServer(async (req, res) => {
    let raw = "";
    for await (const c of req) raw += c;
    const url = new URL(req.url ?? "", "http://x");
    seen.push({ method: req.method ?? "", search: url.search, body: raw ? JSON.parse(raw) : null });
    res.writeHead(200, { "content-type": "application/json" });
    res.end(JSON.stringify({ id: "ev1", hangoutLink: "https://meet.google.com/abc-defg-hij" }));
});
let calendar: typeof import("../../src/lib/google/calendar.ts");

before(async () => {
    await new Promise<void>((r) => server.listen(0, "127.0.0.1", r));
    process.env.SHINRAI_GCAL_API_BASE = `http://127.0.0.1:${(server.address() as { port: number }).port}`;
    calendar = await import("../../src/lib/google/calendar.ts");
});
after(() => server.close());

const base = { title: "Kickoff", starts_at: "2026-11-02T10:00:00+09:00", ends_at: "2026-11-02T11:00:00+09:00" };

test("an event with guests asks Google to email them", async () => {
    seen.length = 0;
    await calendar.createEvent("tok", { ...base, attendees: "a@example.com, b@example.co.jp" });
    const req = seen[0]!;
    assert.equal(new URL(`http://x${req.search}`).searchParams.get("sendUpdates"), "all");
    assert.deepEqual(req.body.attendees, [{ email: "a@example.com" }, { email: "b@example.co.jp" }]);
});

test("an event with no guests sends nothing", async () => {
    seen.length = 0;
    await calendar.createEvent("tok", base);
    assert.equal(new URL(`http://x${seen[0]!.search}`).searchParams.get("sendUpdates"), null);
});

test("an update that changes guests carries them and notifies them", async () => {
    seen.length = 0;
    await calendar.updateEvent("tok", { event_id: "ev1", attendees: "c@example.com" });
    const req = seen[0]!;
    assert.equal(req.method, "PATCH");
    assert.deepEqual(req.body.attendees, [{ email: "c@example.com" }]);
    assert.equal(new URL(`http://x${req.search}`).searchParams.get("sendUpdates"), "all");
});

test("a time change notifies the guests (Google skips an event with none); a note-only edit stays quiet", async () => {
    seen.length = 0;
    await calendar.updateEvent("tok", { event_id: "ev1", starts_at: "2026-11-02T13:00:00+09:00", ends_at: "2026-11-02T14:00:00+09:00" });
    assert.equal(new URL(`http://x${seen[0]!.search}`).searchParams.get("sendUpdates"), "all");
    seen.length = 0;
    await calendar.updateEvent("tok", { event_id: "ev1", notes: "agenda" });
    assert.equal(new URL(`http://x${seen[0]!.search}`).searchParams.get("sendUpdates"), null);
});

test("malformed guest addresses are dropped, never sent to Google", async () => {
    seen.length = 0;
    await calendar.createEvent("tok", { ...base, attendees: "good@example.com, not-an-email, x@y" });
    assert.deepEqual(seen[0]!.body.attendees, [{ email: "good@example.com" }]);
});
