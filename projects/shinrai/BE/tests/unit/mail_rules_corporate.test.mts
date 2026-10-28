/**
 * mail_rules_corporate.test.mts — the smart inbox's corporate rules (2026-10-28).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Measured on a real 4,764-thread mailbox before this change: Urgent 166 and Approvals 60 were almost all bank alerts and
 * marketing, every gmail.com sender counted as "someone you work with" (the owner is on gmail.com), only the FIRST address of a
 * To line was ever compared with the owner's, Cc was never stored, and "do not reply" mail could sit in Needs Reply. Each rule
 * below is pinned with a case that must fire and a case that must not.
 */
import assert from "node:assert/strict";
import test from "node:test";

import { classifyThread, replyBlockedReason, ownText, type ClassifyInput } from "../../src/lib/google/smartInbox.ts";
import { isAutoReplyHeader, isAutoSubmitted, isListMail, parseSignals, recipientsOf, signalsFromHeaders, splitAddressList } from "../../src/lib/google/mailSignals.ts";
import { correspondentsFrom, isPublicMailDomain } from "../../src/lib/google/correspondents.ts";

const NOW = new Date("2026-10-28T09:00:00.000Z");
const daysAgo = (n: number) => new Date(NOW.getTime() - n * 86_400_000).toISOString();
const ME = "ansh@acme.co.jp";

type Msg = { from: string; to?: string[]; cc?: string[]; body?: string; headers?: Record<string, unknown> | null; ageDays?: number };
function mk(opts: {
    subject?: string;
    labels?: string[];
    unread?: number;
    me?: string;
    messages: Msg[];
    correspondents?: ClassifyInput["correspondents"];
    aiNeedsReply?: boolean | null;
    cachedUrgency?: string | null;
}) {
    const me = opts.me ?? ME;
    const msgs = opts.messages.map((m) => ({
        from_addr: m.from,
        to_addrs: JSON.stringify(m.to ?? [me]),
        cc_addrs: JSON.stringify(m.cc ?? []),
        sent_at: daysAgo(m.ageDays ?? 1),
        body_text: m.body ?? "Hello.",
        snippet: (m.body ?? "Hello.").slice(0, 100),
        headers: m.headers === null ? "" : JSON.stringify(m.headers ?? {}),
    }));
    return classifyThread({
        thread: {
            thread_id: "t1",
            subject: opts.subject ?? "Hello",
            snippet: msgs.at(-1)?.snippet ?? "",
            labels: JSON.stringify(opts.labels ?? ["INBOX"]),
            unread: opts.unread ?? 1,
            last_message_at: msgs.at(-1)?.sent_at ?? daysAgo(1),
        },
        messages: msgs,
        myAddress: me,
        nowIso: NOW.toISOString(),
        ...(opts.correspondents ? { correspondents: opts.correspondents } : {}),
        ...(opts.aiNeedsReply !== undefined ? { aiNeedsReply: opts.aiNeedsReply } : {}),
        ...(opts.cachedUrgency !== undefined ? { cachedUrgency: opts.cachedUrgency } : {}),
    });
}
const has = (c: { buckets: string[] }, b: string) => c.buckets.includes(b);

// ── recipients and headers ───────────────────────────────────────────────────────────────────────────────────────────

test("a recipient line is split into its addresses; commas in quotes, brackets and comments are not separators", () => {
    assert.deepEqual(splitAddressList(`"Sato, Taro" <taro@x.jp>, Bob <b@y.com>; c@z.com`), [`"Sato, Taro" <taro@x.jp>`, "Bob <b@y.com>", "c@z.com"]);
    assert.deepEqual(splitAddressList("Ann (Sales, Tokyo) <a@x.jp>"), ["Ann (Sales, Tokyo) <a@x.jp>"]);
    assert.deepEqual(splitAddressList(""), []);
    // a stored row from before the split: one entry holding the whole line
    assert.deepEqual(recipientsOf(JSON.stringify(["Lead <lead@acme.co.jp>, Ansh <ansh@acme.co.jp>"])), ["Lead <lead@acme.co.jp>", "Ansh <ansh@acme.co.jp>"]);
    assert.deepEqual(recipientsOf("not json"), []);
});

test("the owner second in a To line is addressed directly (only the first address used to be compared)", () => {
    const c = mk({ messages: [{ from: "Client <c@client.example>", to: ["Lead <lead@acme.co.jp>, Ansh <ansh@acme.co.jp>"], body: "Could you send the quotation?" }] });
    assert.ok(has(c, "needs_reply"), JSON.stringify(c));
    assert.doesNotMatch(c.reasons.needs_reply ?? "", /copied/);
});

test("signal headers: only the few kept, a person's mail gives {}", () => {
    const s = signalsFromHeaders([
        { name: "List-Unsubscribe", value: "<mailto:u@x>" },
        { name: "Precedence", value: "Bulk" },
        { name: "Auto-Submitted", value: "auto-generated; x" },
        { name: "Reply-To", value: "noreply@x.com" },
        { name: "Feedback-ID", value: "123:abc" },
        { name: "Received", value: "ignored" },
    ]);
    assert.deepEqual(s, { list_unsubscribe: true, precedence: "bulk", auto_submitted: "auto-generated", feedback_id: true, reply_to: "noreply@x.com" });
    assert.deepEqual(signalsFromHeaders([{ name: "From", value: "a@b" }]), {});
    assert.ok(isListMail(s) && isAutoSubmitted(s) && !isAutoReplyHeader(s));
    assert.ok(isAutoReplyHeader({ auto_submitted: "auto-replied" }));
    assert.ok(!isAutoSubmitted({ auto_submitted: "no" }));
    assert.equal(parseSignals(""), null, "'' = never read");
    assert.deepEqual(parseSignals("{}"), {});
});

// ── who is a colleague ───────────────────────────────────────────────────────────────────────────────────────────────

test("an owner on gmail.com has no colleagues at gmail.com: a stranger's copied invitation is not 'someone you work with'", () => {
    assert.ok(isPublicMailDomain("gmail.com") && isPublicMailDomain("docomo.ne.jp") && !isPublicMailDomain("acme.co.jp"));
    const c = mk({
        me: "ansh@gmail.com",
        messages: [{ from: "Organiser <organiser.x@gmail.com>", to: ["list@gmail.com"], body: "Please register for the hackathon by Friday." }],
    });
    assert.ok(!has(c, "needs_reply"), JSON.stringify(c));
    assert.ok(!has(c, "team_updates"));
});

test("on a company domain a colleague still counts: copied with an ask → Needs Reply; an announcement → Team Updates", () => {
    const asked = mk({ messages: [{ from: "Lead <lead@acme.co.jp>", to: ["team@acme.co.jp"], cc: [ME], body: "Ansh, please send the figures by noon.", headers: {} }] });
    assert.ok(has(asked, "needs_reply"), JSON.stringify(asked));
    const memo = mk({ unread: 0, messages: [{ from: "HR <hr-news@acme.co.jp>", to: ["all@acme.co.jp"], body: "The office is closed on Monday.", headers: {} }] });
    assert.ok(has(memo, "team_updates"), JSON.stringify(memo));
    assert.ok(!has(memo, "needs_reply"));
});

test("correspondents count every address of a sent line, not just the first", () => {
    const c = correspondentsFrom([JSON.stringify(["A <a@one.example>, B <b@two.example>"])], ME);
    assert.ok(c.addresses.has("a@one.example") && c.addresses.has("b@two.example"));
});

// ── no reply possible ────────────────────────────────────────────────────────────────────────────────────────────────

test("'Please do not reply to this email' from a stranger is never Needs Reply — and the reason says why (EN + JA)", () => {
    for (const body of [
        "Your interview is scheduled. Can you join on time?\n\nPlease do not reply to this email; this mailbox is not monitored.",
        "面接の日程が決まりました。ご確認いただけますか？\n\n※このメールは送信専用です。ご返信いただいてもお答えできません。",
    ]) {
        // a person-like address: only the message's own words say nobody reads replies
        const c = mk({ messages: [{ from: "Akiko <akiko@hr-portal.example>", body }] });
        assert.ok(!has(c, "needs_reply"), body);
        assert.match(c.reasons.fyi ?? "", /no-reply|replies are not read/);
    }
});

test("the same words forwarded by a person the owner works with do not block the person", () => {
    const corr = { addresses: new Set(["boss@partner.example"]), domains: new Set(["partner.example"]), version: "1" };
    const c = mk({
        correspondents: corr,
        messages: [{ from: "Boss <boss@partner.example>", body: "Can you handle this?\n\n---------- Forwarded message ---------\nPlease do not reply to this email." }],
    });
    assert.ok(has(c, "needs_reply"), JSON.stringify(c));
});

test("a no-reply Reply-To, an Auto-Submitted header, or a bulk-sending service marks a stranger's mail as automated", () => {
    for (const headers of [{ reply_to: "no-reply@vendor.example" }, { auto_submitted: "auto-generated" }, { feedback_id: true }]) {
        const c = mk({ messages: [{ from: "Vendor <hello.person@vendor.example>", body: "Could you confirm your details?", headers }] });
        assert.ok(!has(c, "needs_reply"), JSON.stringify(headers));
        assert.ok(c.reasons.fyi, JSON.stringify(c));
    }
    // a person's own mail has none of them: still Needs Reply
    assert.ok(has(mk({ messages: [{ from: "Vendor <hello.person@vendor.example>", body: "Could you confirm your details?", headers: {} }] }), "needs_reply"));
});

test("replyBlockedReason: nothing is drafted to a mail nobody reads", () => {
    assert.equal(replyBlockedReason({ from_addr: "noreply@x.com", body_text: "Hi" }), "automated_sender");
    assert.equal(replyBlockedReason({ from_addr: "news@x.com", body_text: "Hi", headers: JSON.stringify({ reply_to: "donotreply@x.com" }) }), "automated_sender");
    assert.equal(replyBlockedReason({ from_addr: "ops.person@x.com", body_text: "Hi", headers: JSON.stringify({ reply_to: "donotreply@x.com" }) }), "no_reply_address");
    assert.equal(replyBlockedReason({ from_addr: "ops.person@x.com", body_text: "Hi", headers: JSON.stringify({ auto_submitted: "auto-generated" }) }), "automated_sender");
    assert.equal(replyBlockedReason({ from_addr: "ops.person@x.com", body_text: "Your report.\nThis is an automated message, please do not reply." }), "no_reply_notice");
    assert.equal(replyBlockedReason({ from_addr: "Taro <taro@client.example>", body_text: "Can we meet on Monday?", headers: "{}" }), null);
    // an out-of-office reply is not a system message: answering the person later is fine
    assert.equal(replyBlockedReason({ from_addr: "Taro <taro@client.example>", body_text: "I am out of office.", headers: JSON.stringify({ auto_submitted: "auto-replied" }) }), null);
});

// ── auto-replies and bounces ─────────────────────────────────────────────────────────────────────────────────────────

test("an out-of-office answer to MY mail keeps the thread Waiting On (the real answer is still to come)", () => {
    for (const reply of [
        { headers: { auto_submitted: "auto-replied" }, body: "Thanks for your email." },
        { headers: null, body: "I am currently out of the office until Monday with limited access to email." },
        { headers: null, body: "ただいま不在にしております。10月30日に戻ります。" },
    ]) {
        const c = mk({
            messages: [
                { from: ME, to: ["taro@client.example"], body: "Could you send the contract?", ageDays: 2 },
                { from: "Taro <taro@client.example>", body: reply.body, headers: reply.headers, ageDays: 1 },
            ],
        });
        assert.ok(has(c, "waiting_on"), JSON.stringify(c));
        assert.ok(!has(c, "needs_reply"));
        assert.match(c.reasons.waiting_on ?? "", /out of office/);
    }
});

test("a bounce of my mail is urgent (resend it), never a newsletter", () => {
    const c = mk({
        subject: "Delivery Status Notification (Failure)",
        messages: [{ from: "Mail Delivery Subsystem <mailer-daemon@googlemail.com>", body: "Address not found. Your message wasn't delivered to x@y.com. Unsubscribe" }],
    });
    assert.ok(has(c, "urgent") && has(c, "fyi"), JSON.stringify(c));
    assert.match(c.reasons.urgent ?? "", /not delivered/);
    assert.ok(!has(c, "newsletters") && !has(c, "needs_reply"));
    assert.ok(c.reasons.fyi);
});

// ── acknowledgements ─────────────────────────────────────────────────────────────────────────────────────────────────

test("an automatic acknowledgement from a stranger is FYI (EN + JA); a real question in it keeps it", () => {
    for (const [subject, body] of [
        ["Thanks for applying!", "We have received your application and will be in touch."],
        ["Your request #48213 has been received", "Our team will look into it."],
        ["ご応募ありがとうございます", "応募を受け付けました。選考結果は追ってご連絡いたします。"],
    ]) {
        const c = mk({ subject, messages: [{ from: "Careers <hiring.desk@company.example>", body }] });
        assert.ok(!has(c, "needs_reply"), subject);
        assert.match(c.reasons.fyi ?? "", /acknowledgement/, subject);
    }
    const asks = mk({ subject: "Thanks for applying", messages: [{ from: "Mei <mei@company.example>", body: "Thanks for applying. Could you share two times that suit you for a call?" }] });
    assert.ok(has(asks, "needs_reply"));
});

// ── security ─────────────────────────────────────────────────────────────────────────────────────────────────────────

test("codes, verification and sign-in alerts go to Security — never Needs Reply, never a newsletter (EN + JA)", () => {
    for (const subject of ["Your DevSemble OTP Code", "845469 is your confirmation code", "New sign-in to your account", "Reset your password", "【重要】認証コードのお知らせ", "ログイン通知"]) {
        const c = mk({ subject, messages: [{ from: "Service <contact@service.example>", body: "Please enter the code to continue. Unsubscribe" }] });
        assert.ok(has(c, "security"), subject);
        assert.ok(!has(c, "needs_reply") && !has(c, "newsletters"), subject);
        assert.equal(c.primary, "security", subject);
    }
});

test("only a possible break-in is urgent; awareness mail about fraud is not Security at all", () => {
    const breakIn = mk({ subject: "Suspicious sign-in attempt blocked", messages: [{ from: "Google <no-reply@accounts.google.com>", body: "Someone tried to sign in." }] });
    assert.ok(has(breakIn, "security") && has(breakIn, "urgent"));
    const routine = mk({ subject: "Your login code", messages: [{ from: "Turnitin <noreply@turnitin.com>", body: "Use 123456. If this wasn't you, unauthorised access may be possible." }] });
    assert.ok(has(routine, "security") && !has(routine, "urgent"), JSON.stringify(routine));
    const awareness = mk({ subject: "Genuine Support Never Asks for OTP/Password", messages: [{ from: "Bank <services@bank-direct.example>", body: "Beware of fraud." }] });
    assert.ok(!has(awareness, "security"));
});

test("a colleague writing about a password is a person, not a Security notice", () => {
    const c = mk({ subject: "Reset your password for the shared drive", messages: [{ from: "IT <it.desk@acme.co.jp>", body: "Can you reset your password today?", headers: {} }] });
    assert.ok(!has(c, "security"));
    assert.ok(has(c, "needs_reply"));
});

// ── broadcasts and lists ─────────────────────────────────────────────────────────────────────────────────────────────

test("Bcc'd (in neither To nor Cc, headers read), undisclosed recipients, or a crowd: a broadcast, not a conversation", () => {
    const bcc = mk({ messages: [{ from: "Organiser <org@events.example>", to: ["attendees@events.example"], body: "Can you join us on Friday?", headers: {} }] });
    assert.ok(!has(bcc, "needs_reply"));
    assert.match(bcc.reasons.fyi ?? "", /group or list/);
    const undisclosed = mk({ messages: [{ from: "Organiser <org@events.example>", to: ["undisclosed-recipients:;"], body: "Can you join?", headers: null }] });
    assert.ok(!has(undisclosed, "needs_reply"));
    const crowd = Array.from({ length: 20 }, (_, i) => `p${i}@events.example`);
    const many = mk({ messages: [{ from: "Organiser <org@events.example>", to: [ME, ...crowd], body: "Can you join?", headers: {} }] });
    assert.ok(!has(many, "needs_reply"));
    // headers never read (old mail) and not in To: the old rule (copied) still applies, nothing is guessed
    const old = mk({ messages: [{ from: "Organiser <org@events.example>", to: ["someone@events.example"], body: "Can you join?", headers: null }] });
    assert.ok(!has(old, "needs_reply"));
});

test("List-Unsubscribe from a stranger is a newsletter; Gmail's Updates tab and people the owner knows are left alone", () => {
    const promo = mk({ labels: ["INBOX", "CATEGORY_PERSONAL"], messages: [{ from: "Kim <kim@resume-tool.example>", body: "Ansh, what do you think of this line?", headers: { list_unsubscribe: true } }] });
    assert.ok(has(promo, "newsletters"), JSON.stringify(promo));
    const shipping = mk({ labels: ["INBOX", "CATEGORY_UPDATES"], messages: [{ from: "Shop <orders@shop.example>", body: "Your order has shipped.", headers: { list_unsubscribe: true } }] });
    assert.ok(!has(shipping, "newsletters"));
    const corr = { addresses: new Set(["recruiter@firm.example"]), domains: new Set(["firm.example"]), version: "1" };
    const known = mk({ correspondents: corr, messages: [{ from: "Recruiter <recruiter@firm.example>", body: "Could you share your notice period?", headers: { list_unsubscribe: true } }] });
    assert.ok(!has(known, "newsletters") && has(known, "needs_reply"), JSON.stringify(known));
    assert.ok(has(mk({ messages: [{ from: "Digest <digest.team@news.example>", body: "This week.", headers: { precedence: "bulk" } }] }), "newsletters"));
});

// ── approvals ────────────────────────────────────────────────────────────────────────────────────────────────────────

test("Approvals = a request for MY decision (EN + JA), not the word 'approved'", () => {
    for (const [subject, body] of [
        ["PO-4471", "Please approve the attached purchase order."],
        ["Expense report", "An expense report is awaiting your approval."],
        ["Contract", "The supplier contract needs your signature by Friday."],
        ["稟議書の件", "稟議書をお送りします。ご承認のほどよろしくお願いいたします。"],
        ["見積書", "見積書の承認依頼です。"],
    ]) {
        const c = mk({ subject, messages: [{ from: "Sato <sato@supplier.example>", body }] });
        assert.ok(has(c, "approvals"), subject);
    }
    for (const [subject, body, from] of [
        ["Registration approved for Builders Meetup", "See you there.", "Events <events@calendar.example>"],
        ["Registration pending approval", "The organiser will review it.", "Events <events@calendar.example>"],
        ["You have done a UPI txn", "If not authorised by you, call us. Rs.200 debited.", "HDFC Bank InstaAlerts <alerts@hdfcbank.example>"],
        ["Pre-approved loan offer", "You are pre-approved!", "Bank <offers@bank.example>"],
    ]) {
        const c = mk({ subject, messages: [{ from, body }] });
        assert.ok(!has(c, "approvals"), subject);
    }
    // my own request for someone else's approval is Waiting On, not Approvals
    const mine = mk({ subject: "Leave", messages: [{ from: ME, to: ["boss@acme.co.jp"], body: "Please approve my leave request for Friday." }] });
    assert.ok(!has(mine, "approvals") && has(mine, "waiting_on"));
});

// ── urgency ──────────────────────────────────────────────────────────────────────────────────────────────────────────

test("urgent words in marketing or a bank's standard alert are not urgency; a person's urgent ask is", () => {
    // a system's reminder in Gmail's Updates tab: "final", "deadline", "immediately" — and nothing to do with a person
    const reminder = mk({
        subject: "Final reminder: last chance to complete your assessment — deadline tonight!",
        labels: ["INBOX", "CATEGORY_UPDATES"],
        messages: [{ from: "CodeSignal <no-reply@codesignal.com>", body: "Complete it immediately." }],
    });
    assert.ok(!has(reminder, "urgent"), JSON.stringify(reminder));
    // the same words from a stranger's mailing tool, outside any Gmail tab
    const promo = mk({ subject: "Final reminder: deadline tonight!", messages: [{ from: "Contest <hello@contest.example>", body: "Register immediately.", headers: { feedback_id: true } }] });
    assert.ok(!has(promo, "urgent"), JSON.stringify(promo));
    const bank = mk({ subject: "You have done a UPI txn. Check details!", messages: [{ from: "HDFC Bank InstaAlerts <alerts@hdfcbank.example>", body: "Rs.20 debited. If not you, call immediately." }] });
    assert.ok(has(bank, "finance") && !has(bank, "urgent"));
    const ask = mk({ subject: "Urgent: contract", messages: [{ from: "Client <c@client.example>", body: "Could you send the signed contract ASAP?" }] });
    assert.ok(has(ask, "urgent") && has(ask, "needs_reply"));
    // the model's "urgent" counts only for mail that involves me
    assert.ok(!has(mk({ cachedUrgency: "urgent", messages: [{ from: "Contest <hello@contest.example>", body: "Hi", headers: { feedback_id: true } }] }), "urgent"));
});

test("a monitoring alert marked critical is urgent; a failed or overdue payment is urgent; a normal receipt is not", () => {
    const alert = mk({ subject: "CRITICAL: disk usage 98% on db-1", messages: [{ from: "PagerDuty <pagerduty@acme-ops.example>", body: "Triggered." }] });
    assert.ok(has(alert, "urgent"), JSON.stringify(alert));
    const failed = mk({ subject: "Payment failed for ACME PRIVATE LIMITED", messages: [{ from: "Payments <no-reply@razorpay.com>", body: "Your payment failed." }] });
    assert.ok(has(failed, "finance") && has(failed, "urgent"), JSON.stringify(failed));
    const receipt = mk({ subject: "Payment successful - receipt", messages: [{ from: "Payments <no-reply@razorpay.com>", body: "Thank you." }] });
    assert.ok(has(receipt, "finance") && !has(receipt, "urgent"));
});

// ── finance ──────────────────────────────────────────────────────────────────────────────────────────────────────────

test("the bank about MY card, KYC or account is Finance; the bank's card offers and research mailings are not", () => {
    for (const subject of ["Debit Card Hotlisting and Re-issuance - New Request", "CKYC ID Update Notification", "Your account is nearing inactive status", "Bill for your Airtel Mobile - October"]) {
        const from = subject.startsWith("Bill") ? "ebill@airtel.example" : "HDFC Bank Care <care@hdfcbank.bank.in>";
        assert.ok(has(mk({ subject, messages: [{ from, body: "Details inside." }] }), "finance"), subject);
    }
    for (const [subject, from] of [
        ["Lifetime Free Paytm AU Credit Card", "Paytm AU Bank Credit Card <mail@info.paytm.com>"],
        ["Event Update - RBI Monetary Policy - October", "Axis Direct <services@axisdirect.in>"],
        ["Action Needed: Update Your Saved NetBanking URL", "HDFC Bank <information@mailers.hdfcbank.bank.in>"],
    ]) {
        assert.ok(!has(mk({ subject, messages: [{ from, body: "Read more." }] }), "finance"), subject);
    }
});

// ── own text ─────────────────────────────────────────────────────────────────────────────────────────────────────────

test("ownText stops at a quoted reply or a forwarded message (EN + JA)", () => {
    assert.equal(ownText("Sounds good.\nOn Mon, 1 Oct 2026, Taro wrote:\n> old").trim(), "Sounds good.");
    assert.equal(ownText("See below.\n---------- Forwarded message ---------\nFrom: x").trim(), "See below.");
    assert.equal(ownText("了解です。\n2026年10月1日(月) 10:00 Taro <t@x.jp> wrote:\n> 古い").trim(), "了解です。");
});
