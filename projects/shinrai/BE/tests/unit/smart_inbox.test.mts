/**
 * smart_inbox.test.mts — the deterministic smart-inbox classifier.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * These are the tests that matter: the classifier is pure, so its behaviour is
 * fully pinnable here, and every bucket a user sees is decided by this code. The
 * suppressor cases (a newsletter shouting "URGENT — approve now!") are the ones
 * that keep the Approvals and Urgent buckets trustworthy.
 */
import assert from "node:assert/strict";
import test from "node:test";

import {
    BUCKET_PRECEDENCE,
    addressDomain,
    bucketLabel,
    classifyThread,
    countBuckets,
    daysBetween,
    emptyBucketCounts,
    isMachineSender,
    isCourtesyOnly,
    needsReplyWindowDays,
    type ClassifyInput,
} from "../../src/lib/google/smartInbox.ts";
import { relativeDayLabel } from "../../src/lib/google/briefing.ts";

const ME = "kunio@shristyverse.com";
const NOW = "2026-08-07T09:00:00.000Z";

function input(over: {
    subject?: string;
    snippet?: string;
    labels?: string[];
    unread?: boolean;
    from?: string;
    to?: string[];
    body?: string;
    sentAt?: string;
    myAddress?: string;
    cachedUrgency?: string | null;
    followUpAfterDays?: number;
    messages?: ClassifyInput["messages"];
}): ClassifyInput {
    const sentAt = over.sentAt ?? "2026-08-07T08:00:00.000Z";
    const messages =
        over.messages ??
        [
            {
                from_addr: over.from ?? "rahul@acme.com",
                to_addrs: JSON.stringify(over.to ?? [ME]),
                sent_at: sentAt,
                body_text: over.body ?? "",
                snippet: over.snippet ?? "",
            },
        ];
    return {
        thread: {
            thread_id: "t1",
            subject: over.subject ?? "Hello",
            snippet: over.snippet ?? "",
            labels: JSON.stringify(over.labels ?? ["INBOX"]),
            unread: over.unread === false ? 0 : 1,
            last_message_at: sentAt,
        },
        messages,
        myAddress: over.myAddress ?? ME,
        cachedUrgency: over.cachedUrgency ?? null,
        nowIso: NOW,
        ...(over.followUpAfterDays !== undefined
            ? { followUpAfterDays: over.followUpAfterDays }
            : {}),
    };
}

// ── helpers ─────────────────────────────────────────────────────────────────

test("addressDomain extracts the domain from a display-name address", () => {
    assert.equal(addressDomain("Rahul K <rahul@acme.com>"), "acme.com");
    assert.equal(addressDomain("plain@example.co.jp"), "example.co.jp");
    assert.equal(addressDomain("garbage"), "");
});

test("daysBetween floors to whole days and never goes negative", () => {
    assert.equal(daysBetween("2026-08-01T00:00:00Z", "2026-08-07T00:00:00Z"), 6);
    assert.equal(daysBetween("2026-08-07T00:00:00Z", "2026-08-07T23:00:00Z"), 0);
    assert.equal(daysBetween("2026-08-09T00:00:00Z", "2026-08-07T00:00:00Z"), 0);
    assert.equal(daysBetween("not-a-date", NOW), 0);
});

// ── the spine: who owes whom ────────────────────────────────────────────────

test("last message from me → waiting_on, never needs_reply", () => {
    const c = classifyThread(input({ from: ME, to: ["rahul@acme.com"] }));
    assert.ok(c.buckets.includes("waiting_on"));
    assert.ok(!c.buckets.includes("needs_reply"));
    assert.match(c.reasons.waiting_on ?? "", /from you/);
});

test("unread message addressed to me → needs_reply", () => {
    const c = classifyThread(input({ unread: true }));
    assert.ok(c.buckets.includes("needs_reply"));
});

test("READ message with a direct question still → needs_reply", () => {
    const c = classifyThread(input({ unread: false, body: "Could you confirm the delivery date?" }));
    assert.ok(c.buckets.includes("needs_reply"));
    assert.match(c.reasons.needs_reply ?? "", /question or request/);
});

test("cc-only recipient is NOT needs_reply even when unread", () => {
    // The To/Cc distinction is most of what makes a smart inbox feel smart.
    const c = classifyThread(input({ unread: true, to: ["someone-else@acme.com"] }));
    assert.ok(!c.buckets.includes("needs_reply"));
});

test("Japanese direct ask is detected (bilingual by construction)", () => {
    const c = classifyThread(input({ unread: false, body: "納期についてご確認ください。" }));
    assert.ok(c.buckets.includes("needs_reply"));
});

// Japanese business mail asks politely: お願いいたします / お願い申し上げます, not the plain お願いします, and
// it asks with a FULL-WIDTH question mark. Missing these put a customer's quote request in FYI (2026-10-07, live:
// 「ポンプ部品の見積をお願いいたします」 read as "no reply expected from you").
test("a Japanese request in keigo (〜をお願いいたします) is an ask", () => {
    const body =
        "いつもお世話になっております。北斗バルブの田中です。\n\n" +
        "ポンプ部品の見積をお願いいたします。数量は120個、納期は11月28日を希望します。\n\n" +
        "よろしくお願いいたします。";
    const c = classifyThread(input({ unread: false, subject: "見積依頼：ポンプ部品", body }));
    assert.ok(c.buckets.includes("needs_reply"), JSON.stringify(c));
});

test("a full-width question mark is a question", () => {
    const c = classifyThread(input({ unread: false, body: "納期は何日になりますでしょうか？" }));
    assert.ok(c.buckets.includes("needs_reply"));
});

test("Japanese polite request forms are asks", () => {
    for (const body of [
        // The keigo request form on its own — no 見積, no ？, nothing else that would also count as an ask.
        "先月分の納品書の再発行をお願いいたします。",
        "ご教示いただけますでしょうか。",
        "お見積りをいただけますと幸いです。",
        "添付の提案書について、ご検討のほどお願い申し上げます。",
        "ご回答をお待ちしております。",
    ]) {
        const c = classifyThread(input({ unread: false, body }));
        assert.ok(c.buckets.includes("needs_reply"), body);
    }
});

test("a Japanese closing formula alone is NOT an ask — it never makes the REASON 'a question or request'", () => {
    // よろしくお願いいたします closes nearly every Japanese business email, the way "Best regards" does. It is not a request.
    for (const body of [
        "資料を共有いたします。\n\nよろしくお願いいたします。",
        "本日の議事録をお送りします。\n\n何卒よろしくお願い申し上げます。",
        "ご査収のほど、宜しくお願い致します。",
    ]) {
        // Copied to me only: nothing is mine to answer.
        const c = classifyThread(input({ unread: false, to: ["other@acme.com"], body }));
        assert.ok(!c.buckets.includes("needs_reply"), body);
        // Addressed to me and unanswered: it waits for me because I have not replied — not because it asked anything.
        const direct = classifyThread(input({ unread: false, body }));
        assert.ok(direct.buckets.includes("needs_reply"), `addressed to me: ${body}`);
        assert.doesNotMatch(direct.reasons.needs_reply ?? "", /question or request/, body);
        assert.match(direct.reasons.needs_reply ?? "", /not replied/, body);
    }
});

// ── opened is not answered ─────────────────────────────────────────────────────────────────────────────────────────

test("a mail from a person that I have OPENED but not answered stays in Needs Reply, with no question in it", () => {
    const c = classifyThread(input({ unread: false, from: "Priya <priya@vendor.example>", subject: "Updated delivery schedule", body: "Here is the updated schedule for the pump order. Delivery moves to the 24th." }));
    assert.ok(c.buckets.includes("needs_reply"));
    assert.match(c.reasons.needs_reply ?? "", /not replied/);
});

test("…and leaves Needs Reply once I answer (I spoke last)", () => {
    const c = classifyThread(
        input({
            unread: false,
            messages: [
                { from_addr: "Priya <priya@vendor.example>", to_addrs: JSON.stringify([ME]), sent_at: "2026-08-06T08:00:00.000Z", body_text: "Here is the updated schedule.", snippet: "" },
                { from_addr: ME, to_addrs: JSON.stringify(["priya@vendor.example"]), sent_at: "2026-08-06T09:00:00.000Z", body_text: "Thanks, confirmed.", snippet: "" },
            ],
        }),
    );
    assert.ok(!c.buckets.includes("needs_reply"));
    assert.ok(c.buckets.includes("waiting_on"));
});

test("an unanswered personal mail stops waiting after the window (14 days by default), so the list cannot grow for ever", () => {
    const old = classifyThread(input({ unread: false, sentAt: "2026-07-10T08:00:00.000Z", body: "Here is the schedule." }));
    assert.ok(!old.buckets.includes("needs_reply"), "28 days old");
    const recent = classifyThread(input({ unread: false, sentAt: "2026-07-30T08:00:00.000Z", body: "Here is the schedule." }));
    assert.ok(recent.buckets.includes("needs_reply"), "8 days old");
    // an explicit question is always asked, however old
    const asked = classifyThread(input({ unread: false, sentAt: "2026-07-10T08:00:00.000Z", body: "Could you confirm the delivery date?" }));
    assert.ok(asked.buckets.includes("needs_reply"));
});

test("the window is a setting: SHINRAI_NEEDS_REPLY_DAYS, 14 when missing or junk", () => {
    assert.equal(needsReplyWindowDays({}), 14);
    assert.equal(needsReplyWindowDays({ SHINRAI_NEEDS_REPLY_DAYS: "30" }), 30);
    assert.equal(needsReplyWindowDays({ SHINRAI_NEEDS_REPLY_DAYS: "abc" }), 14);
    assert.equal(needsReplyWindowDays({ SHINRAI_NEEDS_REPLY_DAYS: "0" }), 14);
});

test("a message that only closes the loop (Thanks. / Got it / 了解です) does not wait for an answer", () => {
    for (const body of ["Thanks.", "Thank you!", "Got it, will do.", "OK noted", "了解です。", "ありがとうございます！"]) {
        const c = classifyThread(input({ unread: false, body }));
        assert.ok(!c.buckets.includes("needs_reply"), body);
        assert.ok(isCourtesyOnly(body), body);
    }
    // …even with a long quoted history under it
    const quoted = "Thanks!\n\nOn Mon, 5 Oct 2026 at 10:00, Rahul <rahul@acme.com> wrote:\n> Could you confirm the delivery date?\n> Regards";
    assert.ok(isCourtesyOnly(quoted));
    // but "thanks" followed by a real request is not courtesy-only
    assert.equal(isCourtesyOnly("Thanks. Could you also send the invoice?"), false);
    assert.equal(isCourtesyOnly("Thanks for the update on this. " + "Details follow. ".repeat(20)), false);
});

test("opened-but-unanswered does not drag bulk, money or automated mail back into Needs Reply", () => {
    const bulk = classifyThread(input({ unread: false, from: "Duolingo <hello@duolingo.example>", body: longBody("Unsubscribe") }));
    assert.ok(!bulk.buckets.includes("needs_reply"));
    const money = classifyThread(input({ unread: false, from: "Axis Bank Alerts <alerts@axis.bank.example>", subject: "INR 57.00 was credited to your A/c." }));
    assert.ok(!money.buckets.includes("needs_reply"));
    const robot = classifyThread(input({ unread: false, from: "noreply@vendor.example", body: "Your order shipped." }));
    assert.ok(!robot.buckets.includes("needs_reply"));
    const cc = classifyThread(input({ unread: false, to: ["other@acme.com"], body: "FYI the schedule changed." }));
    assert.ok(!cc.buckets.includes("needs_reply"), "copied only");
});

// ── newsletters: the suppressor ─────────────────────────────────────────────

test("Gmail promotions category → newsletters", () => {
    const c = classifyThread(input({ labels: ["INBOX", "CATEGORY_PROMOTIONS"] }));
    assert.equal(c.primary, "newsletters");
    assert.match(c.reasons.newsletters ?? "", /promotions/);
});

test("CATEGORY_UPDATES is NOT a newsletter — it carries receipts and invoices — but it is not a conversation either", () => {
    // Still not hidden in Newsletters (a receipt must stay visible)...
    const c = classifyThread(input({ labels: ["INBOX", "CATEGORY_UPDATES"], unread: true }));
    assert.ok(!c.buckets.includes("newsletters"));
    // ...but Gmail itself judged it automated, and I never wrote in this thread: it does not wait for MY reply.
    // (On a real mailbox 430 of 1,249 threads sat in Needs Reply, almost all of them Updates-tab mailers.)
    assert.ok(!c.buckets.includes("needs_reply"));
    assert.equal(c.primary, "fyi");
});

test("an Updates-tab thread I took part in can still wait for my reply", () => {
    const c = classifyThread(
        input({
            labels: ["INBOX", "CATEGORY_UPDATES"],
            unread: true,
            messages: [
                { from_addr: ME, to_addrs: JSON.stringify(["support@vendor.example"]), sent_at: "2026-08-06T08:00:00.000Z", body_text: "Can you extend my licence?", snippet: "" },
                { from_addr: "Priya <priya@vendor.example>", to_addrs: JSON.stringify([ME]), sent_at: "2026-08-07T08:00:00.000Z", body_text: "Sure, which date should we extend it to?", snippet: "" },
            ],
        }),
    );
    assert.ok(c.buckets.includes("needs_reply"));
});

test("a bare 'Unsubscribe' link label in the tail of a mail is a footer; the same word mid-sentence is not", () => {
    const tail = classifyThread(input({ from: "Duolingo <hello@duolingo.example>", labels: ["INBOX"], unread: true, body: longBody("Sent from Duolingo HQ.\nUnsubscribe") }));
    assert.ok(tail.buckets.includes("newsletters"));
    assert.ok(!tail.buckets.includes("needs_reply"));
    const mid = classifyThread(input({ from: "Rahul <rahul@acme.com>", unread: true, body: `Please unsubscribe me from the ops list, thanks.${" Details follow.".repeat(200)}` }));
    assert.ok(mid.buckets.includes("needs_reply"));
});

test("no-reply sender alone is NOT enough to call it a newsletter", () => {
    // Transactional mail routinely comes from no-reply@ and must stay visible.
    const c = classifyThread(input({ from: "no-reply@bank.com", unread: true }));
    assert.ok(!c.buckets.includes("newsletters"));
});

test("no-reply sender WITH an unsubscribe link → newsletters", () => {
    const c = classifyThread(
        input({ from: "newsletter@vendor.com", body: "Click here to unsubscribe." }),
    );
    assert.ok(c.buckets.includes("newsletters"));
});

// ── machine senders (regressions found on a REAL mailbox, 2026-08-07) ───────

test("isMachineSender finds the marker in the local-part, the domain, or both", () => {
    assert.equal(isMachineSender("noreply@mail.amazon.jobs"), true);
    assert.equal(isMachineSender("deloittesh-jobnotification@noreply44.jobs2web.com"), true);
    assert.equal(isMachineSender("Trello <do-not-reply@trello.com>"), true);
    // Real humans and brand aliases must NOT be swept up.
    assert.equal(isMachineSender("hi@mlh.io"), false);
    assert.equal(isMachineSender("rahul@acme.com"), false);
    assert.equal(isMachineSender(""), false);
});

test("a no-reply sender is NEVER needs_reply, however many questions it asks", () => {
    // The dominant false positive on real mail: job-alert and "reminder to
    // complete your assessment" blasts. Nobody can reply to them.
    const c = classifyThread(
        input({
            from: "noreply@mail.amazon.jobs",
            subject: "Reminder to complete your Amazon Assessment",
            body: "Could you complete this today? Please confirm.",
            unread: true,
        }),
    );
    assert.ok(!c.buckets.includes("needs_reply"));
    assert.equal(c.primary, "fyi");
    assert.match(c.reasons.fyi ?? "", /automated sender/);
});

test("a no-reply marker hidden in the DOMAIN also blocks needs_reply", () => {
    const c = classifyThread(
        input({
            from: "deloittesh-jobnotification@noreply44.jobs2web.com",
            subject: "New jobs posted",
            unread: true,
        }),
    );
    assert.ok(!c.buckets.includes("needs_reply"));
});

test("a human at a brand alias still gets needs_reply", () => {
    // The mirror of the case above — over-blocking would hide real conversations.
    const c = classifyThread(input({ from: "hi@mlh.io", unread: true }));
    assert.ok(c.buckets.includes("needs_reply"));
});

test("a newsletter shouting URGENT and APPROVE lands in neither bucket", () => {
    // The whole reason newsletters is evaluated first. If this regresses, the
    // Urgent and Approvals buckets stop being trustworthy.
    const c = classifyThread(
        input({
            labels: ["INBOX", "CATEGORY_PROMOTIONS"],
            subject: "URGENT: approve your upgrade now!",
            body: "Act immediately. Approval required. Unsubscribe here.",
            unread: true,
        }),
    );
    assert.deepEqual(c.buckets, ["newsletters"]);
    assert.ok(!c.buckets.includes("urgent"));
    assert.ok(!c.buckets.includes("approvals"));
    assert.ok(!c.buckets.includes("needs_reply"));
});

// ── approvals + urgent ──────────────────────────────────────────────────────

test("purchase-order language → approvals", () => {
    const c = classifyThread(input({ subject: "Purchase order PO#4471 needs sign-off" }));
    assert.ok(c.buckets.includes("approvals"));
});

test("Japanese 承認 → approvals", () => {
    const c = classifyThread(input({ subject: "見積書のご承認のお願い" }));
    assert.ok(c.buckets.includes("approvals"));
});

test("urgency marker in the subject → urgent", () => {
    const c = classifyThread(input({ subject: "ASAP: invoice overdue" }));
    assert.ok(c.buckets.includes("urgent"));
    assert.match(c.reasons.urgent ?? "", /urgency marker/);
});

test("至急 → urgent (JA)", () => {
    const c = classifyThread(input({ subject: "【至急】本日中にご対応ください" }));
    assert.ok(c.buckets.includes("urgent"));
});

test("cached AI urgency can PROMOTE to urgent when no keyword fired", () => {
    const c = classifyThread(input({ subject: "Quick question", cachedUrgency: "urgent" }));
    assert.ok(c.buckets.includes("urgent"));
    assert.match(c.reasons.urgent ?? "", /AI triage/);
});

test("cached AI urgency can never DEMOTE a needs_reply thread", () => {
    // The model is advisory here. It adds a bucket; it cannot remove one.
    const c = classifyThread(input({ unread: true, cachedUrgency: "low" }));
    assert.ok(c.buckets.includes("needs_reply"));
});

// ── team updates + fyi ──────────────────────────────────────────────────────

test("internal sender with no ask → team_updates", () => {
    const c = classifyThread(
        input({ from: "hr@shristyverse.com", unread: false, to: ["all@shristyverse.com"] }),
    );
    assert.ok(c.buckets.includes("team_updates"));
    assert.match(c.reasons.team_updates ?? "", /internal sender/);
});

test("automation sender → team_updates", () => {
    const c = classifyThread(
        input({ from: "github@notifications.io", unread: false, to: ["team@x.com"] }),
    );
    assert.ok(c.buckets.includes("team_updates"));
    assert.match(c.reasons.team_updates ?? "", /automated/);
});

test("external read mail with no ask falls through to fyi", () => {
    const c = classifyThread(input({ unread: false, to: ["other@acme.com"], body: "Thanks." }));
    assert.deepEqual(c.buckets, ["fyi"]);
});

test("every classification carries a reason for its primary bucket", () => {
    // Explainability is a contract, not a nicety: no chip without a "why".
    for (const c of [
        classifyThread(input({ unread: true })),
        classifyThread(input({ from: ME })),
        classifyThread(input({ labels: ["CATEGORY_SOCIAL"] })),
        classifyThread(input({ unread: false, to: ["x@y.com"], body: "fyi" })),
    ]) {
        assert.ok(c.reasons[c.primary], `missing reason for ${c.primary}`);
    }
});

// ── follow-up detection ─────────────────────────────────────────────────────

test("my unanswered ask older than the threshold becomes a follow_up", () => {
    const c = classifyThread(
        input({
            from: ME,
            to: ["rahul@acme.com"],
            sentAt: "2026-08-01T09:00:00.000Z", // 6 days before NOW
            messages: [
                {
                    from_addr: "rahul@acme.com",
                    to_addrs: JSON.stringify([ME]),
                    sent_at: "2026-07-30T09:00:00.000Z",
                    body_text: "Here is the draft.",
                    snippet: "",
                },
                {
                    from_addr: ME,
                    to_addrs: JSON.stringify(["rahul@acme.com"]),
                    sent_at: "2026-08-01T09:00:00.000Z",
                    body_text: "Could you send the final report?",
                    snippet: "",
                },
            ],
        }),
    );
    assert.ok(c.follow_up, "expected a follow_up");
    assert.equal(c.follow_up?.days_waiting, 6);
    assert.equal(c.follow_up?.counterpart, "rahul@acme.com");
    assert.equal(c.follow_up?.since, "2026-08-01T09:00:00.000Z");
});

test("a fresh outbound message is waiting_on but NOT yet a follow_up", () => {
    const c = classifyThread(
        input({ from: ME, to: ["rahul@acme.com"], sentAt: "2026-08-06T09:00:00.000Z" }),
    );
    assert.ok(c.buckets.includes("waiting_on"));
    assert.equal(c.follow_up, undefined);
});

test("followUpAfterDays is configurable", () => {
    const base = {
        from: ME,
        to: ["rahul@acme.com"],
        sentAt: "2026-08-05T09:00:00.000Z", // 2 days
    };
    assert.equal(classifyThread(input(base)).follow_up, undefined); // default 3
    assert.ok(classifyThread(input({ ...base, followUpAfterDays: 2 })).follow_up);
});

test("an inbound thread never produces a follow_up", () => {
    const c = classifyThread(input({ sentAt: "2026-07-01T09:00:00.000Z", unread: true }));
    assert.equal(c.follow_up, undefined);
});

// ── degraded mode ───────────────────────────────────────────────────────────

test("empty myAddress degrades without throwing and without me/them claims", () => {
    const c = classifyThread(input({ myAddress: "", unread: true }));
    assert.ok(!c.buckets.includes("waiting_on"));
    assert.ok(c.buckets.length > 0);
});

test("malformed labels/to_addrs JSON never throws", () => {
    const bad = input({ unread: true });
    bad.thread.labels = "{not json";
    bad.messages[0]!.to_addrs = "also not json";
    const c = classifyThread(bad);
    assert.ok(c.buckets.length > 0);
});

test("a thread with no messages still classifies", () => {
    const c = classifyThread(input({ messages: [] }));
    assert.equal(c.primary, "fyi");
});

// ── aggregation + presentation ──────────────────────────────────────────────

test("primary follows the documented precedence", () => {
    const c = classifyThread(input({ subject: "URGENT: approval required", unread: true }));
    // urgent + approvals + needs_reply all fire; approvals outranks urgent.
    assert.ok(c.buckets.includes("approvals"));
    assert.ok(c.buckets.includes("urgent"));
    assert.equal(c.primary, "approvals");
    const positions = c.buckets.map((b) => BUCKET_PRECEDENCE.indexOf(b));
    assert.deepEqual(positions, [...positions].sort((a, b) => a - b), "buckets must be precedence-ordered");
});

test("countBuckets tallies a thread into EVERY bucket it holds", () => {
    const items = [
        classifyThread(input({ subject: "URGENT: approval required", unread: true })),
        classifyThread(input({ labels: ["CATEGORY_PROMOTIONS"] })),
    ];
    const counts = countBuckets(items);
    assert.equal(counts.approvals, 1);
    assert.equal(counts.urgent, 1);
    assert.equal(counts.needs_reply, 1);
    assert.equal(counts.newsletters, 1);
});

test("emptyBucketCounts exposes every bucket so the FE never renders undefined", () => {
    const counts = emptyBucketCounts();
    for (const b of BUCKET_PRECEDENCE) assert.equal(counts[b], 0);
});

test("bucket labels are bilingual", () => {
    assert.equal(bucketLabel("needs_reply", "en"), "Needs Reply");
    assert.equal(bucketLabel("needs_reply", "ja"), "要返信");
});

test("relativeDayLabel names the weekday inside a week, a date beyond it", () => {
    assert.equal(relativeDayLabel("2026-08-04T09:00:00Z", NOW, "en"), "Tuesday");
    assert.match(relativeDayLabel("2026-06-01T09:00:00Z", NOW, "en"), /Jun/);
});

// ── bulk mail that Gmail files under Updates, and the finance bucket (real-mailbox regressions, 2026-10-20) ──────────
// 430 of 1,249 threads were in Needs Reply on a real mailbox: job-site digests, event mailers, broker research notes and
// bank awareness mail. Gmail calls most of it "Updates" (not Promotions), and the unsubscribe footer sits far below the
// first 2,000 characters of the body.

const longBody = (footer: string) => `${"Dear reader, here is this week's roundup of opportunities. ".repeat(80)}\n${footer}`;

test("an Updates-category mailer whose unsubscribe footer is deep in a long body is a newsletter, not Needs Reply", () => {
    const c = classifyThread(
        input({
            from: "Internshala <student@mail.internshala.com>",
            labels: ["INBOX", "UNREAD", "CATEGORY_UPDATES"],
            subject: "15+ new internships for Web Development profile",
            body: longBody("To stop receiving these emails, click unsubscribe."),
        }),
    );
    assert.ok(c.buckets.includes("newsletters"));
    assert.ok(!c.buckets.includes("needs_reply"));
    assert.match(c.reasons.newsletters ?? "", /unsubscribe|footer|bulk/i);
});

test("footers other than the word 'unsubscribe' count: 'view in browser', 'you are receiving this', 'manage preferences'", () => {
    for (const footer of [
        "Trouble reading? View this email in your browser.",
        "You are receiving this email because you signed up on our site.",
        "Manage your email preferences or update your profile.",
        "配信停止はこちら",
    ]) {
        const c = classifyThread(input({ from: "Careers <careers@recruitment.example.com>", labels: ["INBOX", "CATEGORY_UPDATES"], body: longBody(footer) }));
        assert.ok(!c.buckets.includes("needs_reply"), footer);
    }
});

test("generic bulk-sender mailboxes (alerts@, updates@, careers@, jobs@, services@) never get Needs Reply", () => {
    for (const from of ["alerts@courses.example.com", "Updates <updates@unstop.example>", "careers@recruitment.example.com", "jobs@invariant-ai.example", "Services@broker.example"]) {
        const c = classifyThread(input({ from, unread: true, subject: "Your weekly picks", body: "Take a look?" }));
        assert.ok(!c.buckets.includes("needs_reply"), from);
    }
});

test("a real person who mentions unsubscribing in passing still gets Needs Reply (footer rule needs a bulk sender or footer wording)", () => {
    const c = classifyThread(input({ from: "Rahul <rahul@acme.com>", unread: true, body: "Hi, can you send the Q3 numbers? Also I asked IT to unsubscribe me from that list." }));
    // a human sentence containing the word is not a footer; the ask is real
    assert.ok(c.buckets.includes("needs_reply"));
});

test("a human at a brand alias with no bulk signal at all is still Needs Reply (existing guarantee)", () => {
    const c = classifyThread(input({ from: "hi@mlh.io", labels: ["INBOX"], unread: true }));
    assert.ok(c.buckets.includes("needs_reply"));
});

test("bank and depository transaction mail → finance, and never Needs Reply or Newsletters", () => {
    const cases: Array<{ from: string; subject: string; body?: string }> = [
        { from: "alerts@hdfcbank.bank.in", subject: "View: Account update for your HDFC Bank A/c", body: "Unsubscribe from alerts." },
        { from: "nse_alerts@nse.co.in", subject: "Funds/Securities Balance" },
        { from: "MOTILAL OSWAL MUTUAL FUND <mfservice@kfintech.com>", subject: "Motilal Oswal Mutual Fund – Purchase Confirmation - Folio 123" },
        { from: "NSDL-CAS@nsdl.co.in", subject: "Your NSDL CAS - September 2026", body: "unsubscribe" },
        { from: "Alerts <alerts@somebank.example>", subject: "Rs. 1,250.00 debited from A/c XX1234 on 20-10-26" },
        { from: "noreply@paymentsapp.example", subject: "❗ You have done a UPI txn. Check details!" },
        { from: "Billing <billing@vendor.example>", subject: "Your receipt from Vendor Inc. #1042" },
        { from: "三井住友銀行 <info@smbc.example>", subject: "【三井住友銀行】お取引のお知らせ（入金）" },
    ];
    for (const k of cases) {
        const c = classifyThread(input({ from: k.from, subject: k.subject, body: k.body ?? "", labels: ["INBOX", "CATEGORY_UPDATES"], unread: true }));
        assert.ok(c.buckets.includes("finance"), `${k.subject}: ${c.buckets.join(",")}`);
        assert.ok(!c.buckets.includes("needs_reply"), k.subject);
        assert.ok(!c.buckets.includes("newsletters"), k.subject);
        assert.equal(c.primary, "finance", k.subject);
        assert.ok((c.reasons.finance ?? "").length > 0, "every finance row says why");
    }
});

test("a bank's or broker's MARKETING is not finance: it is a newsletter", () => {
    const cases: Array<{ from: string; subject: string }> = [
        { from: "Axis Direct <Services@axisdirect.example>", subject: "Result Updates - Q2FY27: Our Latest Stock Recommendations" },
        { from: "Axis Direct <Services@axisdirect.example>", subject: "Daily Morning Note & Trade Setup for the Day" },
        { from: "Axis Bank <info@digital.axisbankmail.example>", subject: "Before You Click, Take a Second Look" },
        { from: "HDFC Bank <offers@hdfcbank.example>", subject: "Pre-approved offer: 10% cashback on your credit card this festive season" },
    ];
    for (const k of cases) {
        const c = classifyThread(input({ from: k.from, subject: k.subject, body: longBody("Unsubscribe | Manage preferences"), labels: ["INBOX", "CATEGORY_UPDATES"], unread: true }));
        assert.ok(!c.buckets.includes("finance"), k.subject);
        assert.ok(!c.buckets.includes("needs_reply"), k.subject);
        assert.ok(c.buckets.includes("newsletters"), k.subject);
    }
});

test("a finance mail that is also past due keeps its Urgent flag (the money deadline is the point)", () => {
    const c = classifyThread(input({ from: "billing@vendor.example", subject: "Invoice #77 is overdue", labels: ["INBOX", "CATEGORY_UPDATES"], unread: true }));
    assert.ok(c.buckets.includes("finance"));
    assert.ok(c.buckets.includes("urgent"));
});

test("a human writing about money is not finance: a colleague asking about an invoice still needs a reply", () => {
    const c = classifyThread(input({ from: "Rahul <rahul@acme.com>", subject: "Can you confirm the invoice amount?", body: "Hi, could you confirm the invoice amount before Friday?", unread: true }));
    assert.ok(c.buckets.includes("needs_reply"));
});

test("finance has a bilingual label, a count slot and a place in the precedence list", () => {
    assert.equal(bucketLabel("finance", "en"), "Finance");
    assert.match(bucketLabel("finance", "ja"), /金融|お金|支払|財務/);
    assert.equal(emptyBucketCounts().finance, 0);
    assert.ok(BUCKET_PRECEDENCE.includes("finance"));
    assert.ok(BUCKET_PRECEDENCE.indexOf("finance") < BUCKET_PRECEDENCE.indexOf("needs_reply"));
});

test("investment-platform digests, bulletins, awareness mail and 'your account is ready' are marketing, not money mail", () => {
    const cases: Array<{ from: string; subject: string }> = [
        { from: "Groww Digest <noreply@groww.example>", subject: "SEBI revises CAS framework, Jio Financial’s profit surges" },
        { from: "Groww Trading Bulletin <noreply@groww.example>", subject: "Nifty falls 0.7%, RSI at 50 and more - Trading Bulletin" },
        { from: "Axis Direct <Services@axisdirect.example>", subject: "Know Your Axis Direct Dealer - Save Verified Numbers" },
        { from: "Axis Bank <info@digital.axisbankmail.example>", subject: "Beware of apps that steal money from your account" },
        { from: "Team Razorpay <noreply@razorpay.example>", subject: "Your Razorpay Account is Ready! Start Transacting" },
        { from: "Motilal Oswal Mutual Fund <noreply@motilal.example>", subject: "Ever Explored Flexi Cap Investing?" },
    ];
    for (const k of cases) {
        const c = classifyThread(input({ from: k.from, subject: k.subject, labels: ["INBOX", "CATEGORY_UPDATES"], unread: true, body: longBody("Unsubscribe") }));
        assert.ok(!c.buckets.includes("finance"), k.subject);
        assert.ok(!c.buckets.includes("needs_reply"), k.subject);
    }
});

test("'credited your account' with reward points from a job site is not money mail; 'INR 57.00 was credited' from a bank is", () => {
    const reward = classifyThread(input({ from: "Internshala <student@mail.internshala.example>", subject: "Update: We’ve credited your account with your latest rewards", labels: ["INBOX", "CATEGORY_UPDATES"], unread: true }));
    assert.ok(!reward.buckets.includes("finance"));
    const bank = classifyThread(input({ from: "Axis Bank Alerts <alerts@axis.bank.example>", subject: "INR 57.00 was credited to your A/c.", labels: ["INBOX", "CATEGORY_UPDATES"], unread: true }));
    assert.ok(bank.buckets.includes("finance"));
});

test("an amount in the subject makes a debit/credit notice money mail even from an unknown-name sender", () => {
    const c = classifyThread(input({ from: "Alerts <alerts@smallcoop.example>", subject: "Rs. 1,250.00 debited from your account", labels: ["INBOX", "CATEGORY_UPDATES"], unread: true }));
    assert.ok(c.buckets.includes("finance"));
});
