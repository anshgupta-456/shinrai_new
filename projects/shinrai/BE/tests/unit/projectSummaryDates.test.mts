/**
 * projectSummaryDates.test.mts — the project status note is told today's date and when each item happened.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Live 2026-11-25: the "Internship applications" note, written on 23 Nov, listed "Prepare for the tndrr AI interview
 * scheduled for 2026-11-22" as a NEXT step. The prompt never said what day it was, gave item dates as bare UTC days,
 * and told the model to "name dates as written in the items". Zones are named, so this holds on any machine.
 */
import assert from "node:assert/strict";
import test from "node:test";

import { summaryPrompt } from "../../src/lib/projects/context.ts";

const NOW = new Date("2026-11-25T10:30:00Z"); // Wednesday 25 Nov, 16:00 in India
const project = { project_id: "prj_0000000000000001", name: "Internship applications", description: "", people: [], keywords: [] };
const item = (id: string, at: string, title: string) => ({ kind: "email_thread", id, title, at, people: [], text: title, parent: null, brainDocIds: [] });
const items = [
    item("t1", "2026-11-24T20:30:00Z", "Offer letter"), // the 25th in India, still the 24th in UTC
    item("t2", "2026-11-22T06:26:00Z", "tndrr AI Internship – Your interview today at 3:00 PM"),
];
const prompt = () => summaryPrompt(project as never, items as never, "en", NOW, "Asia/Kolkata");

test("the note is told what day it is, in the user's zone", () => {
    assert.match(prompt().user, /Today is Wednesday, 25 Nov 2026\./);
});

test("each item says when it happened, counted in the user's zone", () => {
    const { user } = prompt();
    assert.match(user, /\(Sunday, 22 Nov 2026, 11:56 — 3 days before today\)/);
    assert.match(user, /\(Wednesday, 25 Nov 2026, 02:00 — today\)/);
    assert.doesNotMatch(user, /\(2026-11-2\d\)/, "no bare UTC day");
});

test("a past event is never a next step, and an item's own 'today' is the day it was sent", () => {
    const { system } = prompt();
    assert.match(system, /already happened/);
    assert.match(system, /never a next step/);
    assert.match(system, /relative to the day it was sent/);
    assert.doesNotMatch(system, /Name dates as written in the items/);
});
