import assert from "node:assert/strict";
import test from "node:test";

import { buildHomeView, tasksFor, whenLabel, type HomeInputs } from "../../src/lib/homeView.ts";

// 20 Oct 2026, 11:00 local time
const NOW = new Date(2026, 9, 20, 11, 0, 0).getTime();
const at = (h: number, m = 0, dayOffset = 0) => new Date(2026, 9, 20 + dayOffset, h, m, 0).toISOString();

const event = (id: string, startH: number, endH: number, dayOffset = 0) =>
    ({ event_id: id, title: `Event ${id}`, starts_at: at(startH, 0, dayOffset), ends_at: at(endH, 0, dayOffset), location: "", attendees: [], description: "", status: "confirmed", meet_url: "" });
const action = (id: string, deadline: string | null, over: Record<string, unknown> = {}) =>
    ({ id, title: `Action ${id}`, description: "", action_type: "reply", source: "gmail", source_connector: "gmail", source_reference: { kind: "email_thread", id: `th-${id}` }, owner: "me", assignee: "me", priority: "normal", deadline, created_at: at(8), updated_at: at(8), status: "accepted", confidence: 0.9, evidence: [], reasoning: "", suggested_by: "deterministic", accepted_by: null, completed_at: null, ...over });
const approval = (id: string, expires?: string) => ({ draft_id: id, action_kind: "email_send_reply_draft", title: `Approval ${id}`, summary: "", status: "pending", created_at: at(9), ...(expires ? { expires_at: expires } : {}) });
const thread = (id: string, buckets: string[], hours = 2) =>
    ({ thread_id: id, subject: `Mail ${id}`, from: "x@y.example", snippet: "", date: new Date(NOW - hours * 3_600_000).toISOString(), unread: true, label_ids: [], smart: { buckets, primary: buckets[0], reasons: {} } });
const briefing = (needs: number, waiting: number) => ({ generated_at: "", locale: "en", scanned: 100, unread: 0, counts: { needs_reply: needs, waiting_on: waiting, urgent: 0, approvals: 0, finance: 0, newsletters: 0, team_updates: 0, fyi: 0 }, lines: [], follow_ups: [], grounded_on: { source: "", threads: 0, ai_classified: 0, mailbox: "" } });
const input = (over: Partial<Record<keyof HomeInputs, unknown>> = {}): HomeInputs =>
    ({ now: NOW, events: [], actions: [], approvals: [], inbox: [], briefing: null, ...over }) as HomeInputs;

test("empty sources are an honest zero: no demo task, no demo count, nothing invented", () => {
    const v = buildHomeView(input());
    assert.deepEqual(v.stats, { overdue: 0, dueToday: 0, needsReply: 0, openLoops: 0 });
    assert.deepEqual(v.tasks, []);
    assert.deepEqual(v.ring, { done: 0, total: 0 });
    assert.deepEqual(v.focus, []);
    for (const tab of ["today", "all", "overdue", "reply"] as const) assert.deepEqual(tasksFor(v, tab), []);
    assert.ok(!JSON.stringify(v).match(/Arjun|roadmap|Hiroshi|Design review|Weekly metrics/i));
});

test("today's events: due-today counts only what has not ended; the ring counts what has", () => {
    // now is 11:00. a (9–10) has ended; b (10–11) ends exactly now, which is not "before now"; c and d are ahead.
    const v = buildHomeView(input({ events: [event("a", 9, 10), event("b", 10, 11), event("c", 14, 15), event("d", 16, 17), event("tomorrow", 9, 10, 1), event("yesterday", 9, 10, -1)] }));
    assert.equal(v.ring.total, 4, "yesterday's and tomorrow's events are not today's");
    assert.equal(v.ring.done, 1, "only the 9–10 event has ended");
    assert.equal(v.stats.dueToday, 3, "b, c and d are still ahead");
    assert.deepEqual(v.focus.map((t) => t.id), ["ev-b", "ev-c", "ev-d"], "the next three, earliest first; an ended event is never offered as focus");
});

test("overdue = open actions past their deadline + approvals past their expiry; completed and dismissed actions are not open", () => {
    const v = buildHomeView(input({
        actions: [
            action("late", at(8)),
            action("later", at(15)),
            action("tomorrow", at(9, 0, 1)),
            action("nodate", null),
            action("done", at(8), { status: "completed" }),
            action("dismissed", at(8), { status: "dismissed" }),
        ],
        approvals: [approval("ok", at(18)), approval("expired", at(7)), approval("nodate")],
    }));
    assert.equal(v.stats.overdue, 2, "one late action + one expired approval");
    assert.equal(v.stats.dueToday, 1, "the action due this afternoon");
    assert.equal(v.stats.openLoops, 3, "every approval waiting on you");
    assert.ok(!v.tasks.some((t) => t.id === "ac-done" || t.id === "ac-dismissed"));
});

test("needs reply is the inbox's own whole-inbox count when the briefing is there, else what the page holds", () => {
    const inbox = [thread("1", ["needs_reply"]), thread("2", ["fyi"]), thread("3", ["needs_reply", "urgent"])];
    assert.equal(buildHomeView(input({ inbox, briefing: briefing(41, 6) })).stats.needsReply, 41);
    assert.equal(buildHomeView(input({ inbox, briefing: briefing(41, 6) })).stats.openLoops, 6, "waiting on others, no approvals");
    assert.equal(buildHomeView(input({ inbox })).stats.needsReply, 2);
    assert.deepEqual(buildHomeView(input({ inbox })).tasks.map((t) => t.id).sort(), ["ml-1", "ml-3"]);
});

test("the tabs filter for real", () => {
    const v = buildHomeView(input({
        events: [event("e", 14, 15)],
        actions: [action("late", at(8)), action("future", at(9, 0, 3))],
        approvals: [approval("p", at(7))],
        inbox: [thread("m", ["needs_reply"])],
        briefing: briefing(9, 0),
    }));
    assert.deepEqual(tasksFor(v, "overdue").map((t) => t.id).sort(), ["ac-late", "ap-p"]);
    assert.deepEqual(tasksFor(v, "reply").map((t) => t.id), ["ml-m"]);
    assert.ok(tasksFor(v, "today").some((t) => t.id === "ev-e"));
    assert.ok(!tasksFor(v, "today").some((t) => t.id === "ac-future" || t.id === "ml-m"), "a future action and a mail are not 'today'");
    assert.equal(tasksFor(v, "all").length, 5);
    assert.equal(v.counts.overdue, 2);
    assert.equal(v.counts.reply, 9, "the reply tab counts the whole inbox");
});

test("ordering: overdue first (most overdue first), then what is next, then undated, mail last (newest first)", () => {
    const v = buildHomeView(input({
        events: [event("later", 15, 16), event("soon", 12, 13)],
        actions: [action("old", at(1)), action("recent", at(9)), action("undated", null)],
        inbox: [thread("old", ["needs_reply"], 30), thread("new", ["needs_reply"], 1)],
    }));
    assert.deepEqual(v.tasks.map((t) => t.id), ["ac-old", "ac-recent", "ev-soon", "ev-later", "ac-undated", "ml-new", "ml-old"]);
});

test("a click goes to the thing itself: the mail thread, the calendar, approvals, or the Assistant for an action with no home", () => {
    const v = buildHomeView(input({
        events: [event("e", 14, 15)],
        actions: [action("mailact", at(8)), action("other", at(8), { source_reference: { kind: "pull_request", id: "7" } }), action("cal", at(8), { source_reference: { kind: "calendar_event", id: "x" } })],
        approvals: [approval("p")],
    }));
    const by = Object.fromEntries(v.tasks.map((t) => [t.id, t.target]));
    assert.deepEqual(by["ac-mailact"], { to: "email", thread: "th-mailact" });
    assert.deepEqual(by["ac-other"], { to: "assistant", prefill: "Action other" });
    assert.deepEqual(by["ac-cal"], { to: "calendar" });
    assert.deepEqual(by["ev-e"], { to: "calendar" });
    assert.deepEqual(by["ap-p"], { to: "approvals" });
});

test("focus falls back to what is waiting on you when nothing is scheduled", () => {
    const v = buildHomeView(input({ approvals: [approval("p")], actions: [action("late", at(8))] }));
    assert.deepEqual(v.focus.map((t) => t.id).sort(), ["ac-late", "ap-p"]);
});

test("whenLabel: a time today, tomorrow, a date ahead, how long ago behind", () => {
    const en = (iso: string) => whenLabel(new Date(iso).getTime(), NOW, "en");
    assert.match(en(at(14)), /2:00\s?PM/);
    assert.match(en(at(9, 0, 1)), /^Tomorrow /);
    assert.match(en(at(9, 0, 5)), /(Sat|Sun|Mon|Tue|Wed|Thu|Fri)/);
    assert.match(en(at(8)), /8:00\s?AM/, "earlier today is its clock time");
    assert.equal(whenLabel(new Date(2026, 9, 19, 20).getTime(), NOW, "en"), "15h ago", "yesterday evening, within a day");
    assert.equal(whenLabel(new Date(2026, 9, 17, 9).getTime(), NOW, "en"), "3d ago");
    assert.equal(whenLabel(null, NOW, "en"), "");
    assert.match(whenLabel(new Date(2026, 9, 17, 9).getTime(), NOW, "ja"), /3日前/);
});
