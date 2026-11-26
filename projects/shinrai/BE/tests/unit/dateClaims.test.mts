/**
 * dateClaims.test.mts — an answer that calls a day "today" (or tomorrow / yesterday) when its own date says otherwise.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * 2026-11-25: told today's date, the interview's date and how many days lay between, the 9B model still answered "Your
 * tndrr interview is today, Sunday 22 November" (it was Wednesday 25 November). The answers below are the live ones.
 * A correct answer must never be flagged: that is the other half of every case here.
 */
import assert from "node:assert/strict";
import test from "node:test";

import { checkRelativeDateClaims, dateCheckNote, withDateCheck } from "../../src/lib/dateClaims.ts";

const NOW = new Date("2026-11-25T10:30:00Z"); // Wednesday 25 Nov, 16:00 in India
const Z = "Asia/Kolkata";
const claims = (a: string) => checkRelativeDateClaims(a, NOW, Z).map((c) => `${c.word}→${c.date}`);

test("the live wrong answers are caught", () => {
    assert.deepEqual(claims("Your tndrr interview is today, Sunday 22 November 2026, at 3:00 PM – 3:10 PM IST [1].\nYes, it is today."), ["today→2026-11-22"]);
    assert.deepEqual(claims("Yes, your tndrr interview is today.\n\nYour interview is scheduled for **Sunday, November 22, 2026, at 3:00 PM – 3:10 PM IST** (10 minutes)."), ["today→2026-11-22"]);
    assert.deepEqual(
        claims("Your tndrr interview is scheduled for **Sunday, 22 November 2026 at 3:00 PM IST** [1].\nSince today is **Wednesday, 25 November 2026**, the interview is **not today** — it was yesterday."),
        ["yesterday→2026-11-22"],
    );
    assert.deepEqual(claims("Yes, it was today — November 22, 2026 — as the interview email stated."), ["today→2026-11-22"]);
    assert.deepEqual(claims("tndrrの面接は本日、11月22日（日）15時です。"), ["本日→2026-11-22"]);
});

test("a correct answer is left alone", () => {
    for (const ok of [
        "Your interview was on Sunday, 22 November 2026 — three days ago. Today is Wednesday, 25 November 2026.",
        "Since today is **Wednesday, 25 November 2026**, the interview (Sunday, 22 November) is **not today**.",
        "Your call is today at 4 PM (Wednesday, 25 Nov).",
        "The review is tomorrow, Thursday 26 November, and the deadline was yesterday (24 Nov).",
        'The email "Your interview today at 3:00 PM" was sent on Sunday, 22 Nov.',
        "I'll send it tomorrow.",
        "No interview is scheduled for today.",
        // a neighbouring sentence's date about something else is not the meeting's date
        "Your deadline was Friday, 20 November. The team meeting is today.",
        "面接は11月22日（日）でした。今日は11月25日です。",
    ]) {
        assert.deepEqual(claims(ok), [], ok);
    }
});

test("the note says what today is and how far away the date was, in the answer's language", () => {
    const en = dateCheckNote(checkRelativeDateClaims("It is today, Sunday 22 November 2026.", NOW, Z), NOW, Z, "It is today.");
    assert.equal(en, "**Date check:** today is Wednesday, 25 Nov 2026. Sunday, 22 Nov was 3 days ago, not today.");
    const tomorrow = dateCheckNote(checkRelativeDateClaims("The call is tomorrow, Friday 27 November.", NOW, Z), NOW, Z, "The call");
    assert.equal(tomorrow, "**Date check:** today is Wednesday, 25 Nov 2026. Friday, 27 Nov is in 2 days, not tomorrow.");
    const ja = dateCheckNote(checkRelativeDateClaims("面接は本日、11月22日です。", NOW, Z), NOW, Z, "面接は本日、11月22日です。");
    assert.equal(ja, "**日付の確認：** 今日は2026年11月25日（水）です。11月22日（日）は3日前で、今日ではありません。");
    assert.equal(dateCheckNote([], NOW, Z, "x"), null);
});

test("an answer that calls today what a cited email meant by its own 'today' is caught from the source", () => {
    // Live run 3: "Yes, your tndrr interview is today, Wednesday, 25 November 2026" citing [1] — consistent with itself,
    // wrong by its source: the mail of Sunday 22 Nov said "your interview today".
    const mail = "[Email thread_id: t1 | Subject: tndrr AI Internship – Your interview today at 3:00 PM]\nFrom: info@tndrr.in  Date: 2026-11-22T06:04:26.000Z\nYour interview is scheduled for today at 3:00 PM.";
    const sources = { textByRef: { 1: mail, 2: "Policy text, nothing relative." } };
    const wrong = "Yes, your tndrr interview is today, Wednesday, 25 November 2026.\nThis comes from the email you received [1].";
    assert.equal(
        withDateCheck(wrong, NOW, Z, sources),
        `${wrong}\n\n> **Date check:** today is Wednesday, 25 Nov 2026. The "today" in source [1] means the day it was sent, Sunday, 22 Nov — 3 days ago.`,
    );
    // not cited, a definition of today, a negated or quoted "today": no note
    for (const ok of [
        "Yes, your tndrr interview is today, Wednesday, 25 November 2026.", // cites nothing
        "Yes, your review is today, Wednesday, 25 November 2026 [2].", // cites a source whose words are not relative
        "Your interview was on Sunday, 22 November [1]. Today is Wednesday, 25 November 2026.",
        "Your interview is not today; it was on Sunday, 22 November [1].",
        'The email said "your interview today" [1], and it was sent on Sunday, 22 November.',
    ]) {
        assert.equal(withDateCheck(ok, NOW, Z, sources), ok, ok);
    }
    const ja = withDateCheck("面接は本日です[1]。", NOW, Z, { textByRef: { 1: "本日15時に面接です。\nDate: 2026-11-22T06:26:00Z" } });
    assert.match(ja, /> \*\*日付の確認：\*\* 今日は2026年11月25日（水）です。出典\[1\]の「本日」は送信日の11月22日（日）のことで、3日前です。$/);
});

test("the answer gets the note after it, once; a correct answer comes back unchanged", () => {
    const wrong = "Your tndrr interview is today, Sunday 22 November 2026.";
    const out = withDateCheck(wrong, NOW, Z);
    assert.equal(out, `${wrong}\n\n> **Date check:** today is Wednesday, 25 Nov 2026. Sunday, 22 Nov was 3 days ago, not today.`);
    assert.equal(withDateCheck(out, NOW, Z), out, "a note is never added twice");
    const right = "Your interview was on Sunday, 22 November — three days ago.";
    assert.equal(withDateCheck(right, NOW, Z), right);
});
