/**
 * needs_reply_rules.test.mts — mail that waits for an answer without a question mark or a "thanks":
 * how a manager, a client or an office actually writes. Also who counts as "a person for me" (correspondents).
 */
import assert from "node:assert/strict";
import test from "node:test";

import {
    INSTRUCTION_MARKER,
    classifyThread,
    isStrongMachineSender,
    needsReplyWideWindowDays,
    type ClassifyInput,
} from "../../src/lib/google/smartInbox.ts";
import {
    correspondentsFrom,
    forgetCorrespondents,
    isKnownAddress,
    isKnownOrganisation,
    knownCorrespondents,
    NO_CORRESPONDENTS,
} from "../../src/lib/google/correspondents.ts";

const ME = "ansh@shristyverse.com";
const NOW = "2026-10-20T09:00:00.000Z";
const daysAgo = (n: number) => new Date(Date.parse(NOW) - n * 86_400_000).toISOString();

function mail(over: {
    from: string;
    body: string;
    subject?: string;
    to?: string[];
    unread?: boolean;
    ageDays?: number;
    labels?: string[];
    messages?: ClassifyInput["messages"];
    known?: string[];
}): ClassifyInput {
    const sentAt = daysAgo(over.ageDays ?? 1);
    return {
        thread: {
            thread_id: "t",
            subject: over.subject ?? "Hello",
            snippet: "",
            labels: JSON.stringify(over.labels ?? ["INBOX"]),
            unread: over.unread === false ? 0 : 1,
            last_message_at: sentAt,
        },
        messages: over.messages ?? [
            { from_addr: over.from, to_addrs: JSON.stringify(over.to ?? [ME]), sent_at: sentAt, body_text: over.body, snippet: "" },
        ],
        myAddress: ME,
        nowIso: NOW,
        ...(over.known ? { correspondents: correspondentsFrom([JSON.stringify(over.known)], ME) } : {}),
    };
}

const longBody = (footer: string) => `${"Dear all, a note about the programme. ".repeat(60)}\n${footer}`;

// ── requests that are not questions ─────────────────────────────────────────────────────────────────────────────────

test("an instruction with no question and no 'thanks' is a request: 'Submit the Q3 report by Friday.'", () => {
    const c = classifyThread(mail({ from: "Mehta <mehta@acme.example>", body: "Submit the Q3 report by Friday.", unread: false }));
    assert.ok(c.buckets.includes("needs_reply"));
    assert.match(c.reasons.needs_reply ?? "", /asks for something/);
});

test("how bosses and offices write: bare instructions, needs and deadlines are all requests", () => {
    for (const body of [
        "Please arrange the car for the 24th.",
        "I need the revised figures before the board meeting.",
        "Kindly send the signed copy.",
        "Share the deck with the team today.",
        "Your approval is required for the attached PO.",
        "For your review and sign-off.",
        "We need this by EOD.",
        "Revert with the status of the shipment.",
        "Booking is open. Decide your dates today.",
        "Pick a slot for the call.",
        "Reply with your travel plan.",
        "Choose option B and tell us.",
        "資料をご提出ください。",
        "至急ご対応をお願いします。",
        "明日までに報告書の提出をお願いします。",
    ]) {
        assert.ok(INSTRUCTION_MARKER.test(body), body);
        const c = classifyThread(mail({ from: "Boss <boss@acme.example>", body, unread: false }));
        assert.ok(c.buckets.includes("needs_reply"), body);
    }
});

test("an instruction keeps waiting longer than a plain mail (45 days, not 14)", () => {
    const asked = classifyThread(mail({ from: "Mehta <mehta@acme.example>", body: "Submit the Q3 report.", unread: false, ageDays: 30 }));
    assert.ok(asked.buckets.includes("needs_reply"), "30-day-old instruction");
    const plain = classifyThread(mail({ from: "Mehta <mehta@acme.example>", body: "The schedule has changed.", unread: false, ageDays: 30 }));
    assert.ok(!plain.buckets.includes("needs_reply"), "30-day-old plain mail has aged out");
    const veryOld = classifyThread(mail({ from: "Mehta <mehta@acme.example>", body: "Submit the Q3 report.", unread: false, ageDays: 60 }));
    assert.ok(!veryOld.buckets.includes("needs_reply"), "60 days is past even the long window");
    assert.equal(needsReplyWideWindowDays({}), 45);
    assert.equal(needsReplyWideWindowDays({ SHINRAI_NEEDS_REPLY_WIDE_DAYS: "90" }), 90);
});

test("an instruction inside bulk, money or automated mail is not a request to me", () => {
    const bulk = classifyThread(mail({ from: "Careers <careers@recruit.example>", body: longBody("Please submit your application by Friday.\nUnsubscribe"), unread: false }));
    assert.ok(!bulk.buckets.includes("needs_reply"));
    const robot = classifyThread(mail({ from: "noreply@portal.example", body: "Please submit the form by Friday.", unread: false }));
    assert.ok(!robot.buckets.includes("needs_reply"));
    const promo = classifyThread(mail({ from: "Shop <deals@shop.example>", body: "Please check out our sale, ends today!", labels: ["INBOX", "CATEGORY_PROMOTIONS"] }));
    assert.ok(!promo.buckets.includes("needs_reply"));
});

// ── people I work with ──────────────────────────────────────────────────────────────────────────────────────────────

test("a colleague on my own domain: even a bare line with no marker waits, for the long window", () => {
    const c = classifyThread(mail({ from: "Boss <boss@shristyverse.com>", body: "The Tokyo trip is confirmed for November.", unread: false, ageDays: 20 }));
    assert.ok(c.buckets.includes("needs_reply"));
    const stranger = classifyThread(mail({ from: "Someone <someone@elsewhere.example>", body: "The Tokyo trip is confirmed for November.", unread: false, ageDays: 20 }));
    assert.ok(!stranger.buckets.includes("needs_reply"), "an unknown sender's plain mail ages out at 14 days");
});

test("someone I have written to: their mail is a person's even from a mailer-style mailbox with a trailing Unsubscribe", () => {
    const known = ["registrar@university.example"];
    const c = classifyThread(
        mail({ from: "Registrar <registrar@university.example>", body: longBody("Please confirm your attendance.\nUnsubscribe"), unread: false, ageDays: 3, known }),
    );
    assert.ok(c.buckets.includes("needs_reply"));
    assert.ok(!c.buckets.includes("newsletters"));
    const services = classifyThread(mail({ from: "Student Services <services@university.example>", body: "Your form is incomplete. Submit it by Monday.", unread: false, known: ["services@university.example"] }));
    assert.ok(services.buckets.includes("needs_reply"), "a services@ mailbox I have written to is a person");
    const unknownServices = classifyThread(mail({ from: "Student Services <services@university.example>", body: "Your form is incomplete. Submit it by Monday.", unread: false }));
    assert.ok(!unknownServices.buckets.includes("needs_reply"), "the same mailbox, never written to, stays a mailer");
});

test("what stays decisive even for a known sender: a no-reply name and Gmail's Promotions label", () => {
    const noreply = classifyThread(mail({ from: "noreply@university.example", body: "Please confirm.", unread: false, known: ["noreply@university.example"] }));
    assert.ok(!noreply.buckets.includes("needs_reply"));
    assert.equal(isStrongMachineSender("noreply@university.example"), true);
    assert.equal(isStrongMachineSender("services@university.example"), false);
    const promo = classifyThread(mail({ from: "Shop <orders@shop.example>", body: "Please rate us!", labels: ["INBOX", "CATEGORY_PROMOTIONS"], known: ["orders@shop.example"] }));
    assert.ok(!promo.buckets.includes("needs_reply"));
    assert.ok(promo.buckets.includes("newsletters"));
});

test("copied, but someone I work with asks for something: it is still mine; an unknown sender's cc is not", () => {
    const body = "Team — please send me your inputs by Thursday.";
    const boss = classifyThread(mail({ from: "Boss <boss@shristyverse.com>", body, to: ["team@shristyverse.com"], unread: false }));
    assert.ok(boss.buckets.includes("needs_reply"));
    assert.match(boss.reasons.needs_reply ?? "", /copied/);
    const stranger = classifyThread(mail({ from: "X <x@elsewhere.example>", body, to: ["team@elsewhere.example"], unread: false }));
    assert.ok(!stranger.buckets.includes("needs_reply"));
    const bossFyi = classifyThread(mail({ from: "Boss <boss@shristyverse.com>", body: "FYI the office is closed Monday.", to: ["team@shristyverse.com"], unread: false }));
    assert.ok(!bossFyi.buckets.includes("needs_reply"), "copied and nothing asked");
});

test("Gmail's Important marker lengthens the wait for a personal mail", () => {
    const important = classifyThread(mail({ from: "Kyoko <kyoko@techjapan.example>", body: "Here are the details of the inquiry.", unread: false, ageDays: 30, labels: ["INBOX", "IMPORTANT"] }));
    assert.ok(important.buckets.includes("needs_reply"));
    const plain = classifyThread(mail({ from: "Kyoko <kyoko@techjapan.example>", body: "Here are the details of the inquiry.", unread: false, ageDays: 30 }));
    assert.ok(!plain.buckets.includes("needs_reply"));
});

test("a thread I took part in: their reply waits, even in the Updates tab, and a thanks still does not", () => {
    const messages: ClassifyInput["messages"] = [
        { from_addr: ME, to_addrs: JSON.stringify(["office@institute.example"]), sent_at: daysAgo(10), body_text: "Sending my documents.", snippet: "" },
        { from_addr: "Office <office@institute.example>", to_addrs: JSON.stringify([ME]), sent_at: daysAgo(9), body_text: "Documents received. Interview is on the 28th.", snippet: "" },
    ];
    const c = classifyThread(mail({ from: "unused", body: "", labels: ["INBOX", "CATEGORY_UPDATES"], unread: false, messages }));
    assert.ok(c.buckets.includes("needs_reply"));
    const thanks = classifyThread(mail({ from: "unused", body: "", labels: ["INBOX"], unread: false, messages: [messages[0]!, { ...messages[1]!, body_text: "Thanks." }] }));
    assert.ok(!thanks.buckets.includes("needs_reply"));
});

// ── correspondents ──────────────────────────────────────────────────────────────────────────────────────────────────

test("correspondentsFrom: addresses and organisation domains from my sent mail; public providers and myself excluded", () => {
    const c = correspondentsFrom(
        [
            JSON.stringify(["Priya <priya@vendor.example>", "friend@gmail.com"]),
            JSON.stringify([ME, "Cc Person <cc@vendor.example>"]),
            "not json",
            JSON.stringify(["no-at-sign"]),
        ],
        ME,
    );
    assert.deepEqual([...c.addresses].sort(), ["cc@vendor.example", "friend@gmail.com", "priya@vendor.example"]);
    assert.deepEqual([...c.domains], ["vendor.example"], "gmail.com says nothing about an organisation; my own address is left out");
    assert.equal(isKnownAddress(c, "PRIYA <Priya@Vendor.example>"), true);
    assert.equal(isKnownAddress(c, "other@vendor.example"), false);
    assert.equal(isKnownOrganisation(c, "other@vendor.example"), true);
    assert.equal(isKnownOrganisation(c, "someone@gmail.com"), false);
    assert.equal(isKnownAddress(undefined, "a@b.c"), false);
    assert.equal(isKnownAddress(NO_CORRESPONDENTS, "a@b.c"), false);
});

test("knownCorrespondents reads the store once a minute per mailbox, not once per request", () => {
    forgetCorrespondents();
    let reads = 0;
    const h = { listRecipientsOfMessagesFrom: (_a: string) => (reads++, [JSON.stringify(["a@x.example"])]) };
    const t0 = 1_000_000;
    assert.ok(knownCorrespondents(h, "t1:corporate", ME, t0).addresses.has("a@x.example"));
    knownCorrespondents(h, "t1:corporate", ME, t0 + 30_000);
    assert.equal(reads, 1, "second call within a minute is cached");
    knownCorrespondents(h, "t1:corporate", ME, t0 + 61_000);
    assert.equal(reads, 2, "re-read after a minute");
    knownCorrespondents(h, "t2:corporate", ME, t0 + 61_000);
    assert.equal(reads, 3, "another mailbox has its own entry");
    assert.equal(knownCorrespondents(h, "t3:corporate", "", t0).addresses.size, 0, "no mailbox address, no signal");
    forgetCorrespondents();
});
