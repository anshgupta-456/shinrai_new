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

test("a date written inside an item says how far it is from today", () => {
    // Live 2026-11-25: rewritten on the 25th, the note still said "Confirm attendance for the Korinno Technologies
    // meeting" — whose date (16 November) was only in the mail's text, which the note-writer could not place.
    const mail = {
        kind: "email_thread", id: "t3", title: "Interview Invitation – KorInno", at: "2026-11-15T09:00:00Z", people: [], parent: null, brainDocIds: [],
        text: "Your interview is scheduled on 16th November 2026 at 11:30 AM. Please also keep 1 December free.",
    };
    const { user, system } = summaryPrompt(project as never, [mail] as never, "en", NOW, "Asia/Kolkata");
    assert.match(user, /16th November 2026 \[= 9 days ago\] at 11:30 AM/);
    assert.match(user, /1 December \[= in 6 days\] free/, "a year-less date takes the year nearest the day the mail was written");
    assert.match(system, /\[= 9 days ago\]/, "the note-writer is told what the marks mean");
    // written on 1 Feb 2026, "20 December" is the December before it, not the coming one
    const old = { ...mail, id: "t4", at: "2026-02-01T09:00:00Z", text: "Final report due 20 December." };
    assert.match(summaryPrompt(project as never, [old] as never, "en", NOW, "Asia/Kolkata").user, /20 December \[= 340 days ago\]/);
});

test("a past event is never a next step, and an item's own 'today' is the day it was sent", () => {
    const { system } = prompt();
    assert.match(system, /already happened/);
    assert.match(system, /never a next step/);
    assert.match(system, /relative to the day it was sent/);
    assert.doesNotMatch(system, /Name dates as written in the items/);
});
