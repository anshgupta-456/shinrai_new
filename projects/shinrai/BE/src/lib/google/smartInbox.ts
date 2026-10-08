/**
 * smartInbox.ts — DETERMINISTIC smart-inbox classification (Phase 1 foundation).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The founder's rule for this lane: "deterministic wherever possible". Everything
 * in this file is a PURE FUNCTION over data we already hold (Gmail labels, sender
 * address, recipient position, timestamps). ZERO model calls, zero Gmail quota —
 * so bucketing an inbox costs nothing and can run on every render.
 *
 * The model's only contribution is the OPTIONAL cached `urgency` verdict already
 * produced by triage.ts; it can promote a thread into `urgent`, never demote one
 * out of `needs_reply`. A model outage degrades the buckets, it never breaks them.
 *
 * EXPLAINABILITY IS BUILT IN, NOT BOLTED ON. Every bucket assignment carries a
 * `reasons[]` string naming the concrete signal that fired ("last message is from
 * you", "Gmail category: promotions"). That is the same TRUST law the citation
 * ladder applies to documents: never assert without saying what it rests on.
 *
 * Bucket definitions are deliberately CONSERVATIVE. A false `newsletters` hides
 * real mail, and a false `needs_reply` trains the user to ignore the badge — both
 * are worse than an honest `fyi`.
 */

import type { InboxMessageRow, InboxThreadRow } from "../../types/shinraiDb.d.ts";
import { DIRECT_ASK_MARKER as SHARED_DIRECT_ASK_MARKER } from "../actions/extract.ts";
import { bareAddress, sameAddress, type UiLocale } from "./triage.ts";

/**
 * The seven inbox buckets. A thread can carry SEVERAL (an urgent approval is both);
 * `primary` picks one for the list-row chip via a fixed precedence.
 */
export type SmartBucket =
    | "needs_reply"
    | "waiting_on"
    | "urgent"
    | "approvals"
    | "newsletters"
    | "team_updates"
    | "fyi";

/** Precedence for the single-chip view. Suppressors first, catch-all last. */
export const BUCKET_PRECEDENCE: SmartBucket[] = [
    "newsletters",
    "approvals",
    "urgent",
    "needs_reply",
    "waiting_on",
    "team_updates",
    "fyi",
];

export interface FollowUp {
    thread_id: string;
    subject: string;
    /** Who owes the reply (the last non-me participant), bare address. */
    counterpart: string;
    /** Whole days since my last message went out. */
    days_waiting: number;
    /** ISO timestamp of my last message in the thread. */
    since: string;
}

export interface SmartClassification {
    thread_id: string;
    buckets: SmartBucket[];
    primary: SmartBucket;
    /** Human-readable signal per bucket — the "why?" behind every chip. */
    reasons: Partial<Record<SmartBucket, string>>;
    /** Present only when this thread is a stale outbound ask. */
    follow_up?: FollowUp;
}

// ── signal vocabularies ─────────────────────────────────────────────────────
// Bilingual by construction (invariant: EN+JA, never an afterthought).

/** Gmail's own tab categories. PROMOTIONS/SOCIAL/FORUMS are bulk by definition.
 *  CATEGORY_UPDATES is deliberately EXCLUDED — it carries receipts, invoices and
 *  booking confirmations, which are exactly the transactional mail a user must
 *  still see. Treating it as a newsletter would hide real money. */
const BULK_GMAIL_CATEGORIES = new Set([
    "CATEGORY_PROMOTIONS",
    "CATEGORY_SOCIAL",
    "CATEGORY_FORUMS",
]);

/**
 * Machine-sender markers. Matched as SUBSTRINGS of the local-part and of the
 * domain's first label, because real bulk senders bury them anywhere:
 *   noreply@mail.amazon.jobs                        → local-part
 *   deloittesh-jobnotification@noreply44.jobs2web.com → BOTH, and the local-part
 *     prefix is a brand, so anchored matching finds neither.
 * Digits are common too ("noreply44"), so no end-anchor either.
 */
const MACHINE_SENDER_MARKER =
    /(no-?reply|do-?not-?reply|donotreply|notification|newsletter|mailer-?daemon|bounce|unsubscribe)/i;

const UNSUBSCRIBE_MARKER =
    /(unsubscribe|opt[- ]?out|manage (your )?preferences|配信停止|購読解除|メール配信の停止)/i;

const APPROVAL_MARKER =
    /(\bapprov(e|al|als|ed|ing)\b|\bsign[- ]?off\b|\bauthori[sz](e|ation)\b|\bpurchase order\b|\bP\.?O\.?\s?#|\brequisition\b|\bexpense report\b|\bawaiting your (approval|decision|sign)\b|\bdecision required\b|\bapproval required\b|承認|決裁|稟議|ご承認|お伺い書)/i;

const URGENT_MARKER =
    /(\burgent\b|\basap\b|\bimmediately\b|\bcritical\b|\bemergency\b|\boverdue\b|\bpast due\b|\bdeadline\b|\beod\b|\bend of day\b|\btime[- ]sensitive\b|\bblocker\b|\bescalat(e|ion)\b|至急|大至急|緊急|本日中|期限|締切)/i;

/** A direct ask aimed at the reader — question mark, or an imperative request. The ONE vocabulary the action
 *  extractor also uses (actions/extract.ts); a private copy here had already drifted from it. */
const DIRECT_ASK_MARKER = SHARED_DIRECT_ASK_MARKER;

/** Automated internal notification senders (CI, ticketing, monitoring). */
const AUTOMATION_LOCALPART =
    /^(jenkins|ci|build|github|gitlab|jira|confluence|sentry|datadog|pagerduty|grafana|alertmanager|bot|automation|deploy|release)([-.+].*)?$/i;

// ── helpers ─────────────────────────────────────────────────────────────────

function jsonArray(raw: string | null | undefined): string[] {
    try {
        const v = JSON.parse(raw || "[]");
        return Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : [];
    } catch {
        return [];
    }
}

/** Domain of an address, lowercased and bare. Empty when unparseable. */
export function addressDomain(raw: string): string {
    const at = bareAddress(raw).lastIndexOf("@");
    return at < 0 ? "" : bareAddress(raw).slice(at + 1);
}

function localPart(raw: string): string {
    const bare = bareAddress(raw);
    const at = bare.lastIndexOf("@");
    return at < 0 ? bare : bare.slice(0, at);
}

/**
 * True when the sender is an unattended mailbox. This is the single strongest
 * deterministic signal in the whole classifier: a no-reply address CANNOT receive
 * a reply, so such a thread must never sit in Needs Reply no matter how many
 * questions its marketing copy asks. Checked against the local-part AND the
 * domain's first label (`…@noreply44.jobs2web.com` hides it in the domain).
 */
export function isMachineSender(raw: string): boolean {
    if (!raw) return false;
    const firstDomainLabel = addressDomain(raw).split(".")[0] ?? "";
    return (
        MACHINE_SENDER_MARKER.test(localPart(raw)) ||
        MACHINE_SENDER_MARKER.test(firstDomainLabel)
    );
}

/** Whole days between two ISO timestamps; 0 when unparseable or negative. */
export function daysBetween(fromIso: string, nowIso: string): number {
    const a = Date.parse(fromIso);
    const b = Date.parse(nowIso);
    if (!Number.isFinite(a) || !Number.isFinite(b) || b <= a) return 0;
    return Math.floor((b - a) / 86_400_000);
}

export interface ClassifyInput {
    thread: Pick<
        InboxThreadRow,
        "thread_id" | "subject" | "snippet" | "labels" | "unread" | "last_message_at"
    >;
    /** Chronological thread messages (oldest → newest). May be empty. */
    messages: Pick<InboxMessageRow, "from_addr" | "to_addrs" | "sent_at" | "body_text" | "snippet">[];
    /** The connected mailbox address. Empty degrades gracefully (no me/them signals). */
    myAddress: string;
    /** Cached model verdict, when triage has already run. Advisory only. */
    cachedUrgency?: string | null;
    /** Now, ISO. Injected so the function stays pure and testable. */
    nowIso: string;
    /** Days of silence before an outbound ask becomes a follow-up. Default 3. */
    followUpAfterDays?: number;
}

/**
 * Classify one thread into buckets. Pure, deterministic, cheap.
 *
 * Signal order matters: `newsletters` is evaluated FIRST and acts as a suppressor,
 * because bulk mail routinely contains the words "approve" and "urgent" and would
 * otherwise poison the two buckets a user most needs to trust.
 */
export function classifyThread(input: ClassifyInput): SmartClassification {
    const { thread, messages, myAddress, nowIso } = input;
    const buckets = new Set<SmartBucket>();
    const reasons: Partial<Record<SmartBucket, string>> = {};

    const labels = jsonArray(thread.labels);
    const last = messages.at(-1);
    const lastFrom = last?.from_addr ?? "";
    const unread = thread.unread > 0;

    // Text we are allowed to pattern-match: subject + snippet + the last body,
    // capped. Bodies are third-party data; we only regex them, never obey them.
    const haystack = [
        thread.subject || "",
        thread.snippet || "",
        (last?.body_text || last?.snippet || "").slice(0, 2000),
    ]
        .join("\n")
        .slice(0, 4000);

    // ── 1. newsletters (suppressor) ─────────────────────────────────────────
    const bulkLabel = labels.find((l) => BULK_GMAIL_CATEGORIES.has(l));
    const machineSender = isMachineSender(lastFrom);
    const hasUnsubscribe = UNSUBSCRIBE_MARKER.test(haystack);
    let isNewsletter = false;
    if (bulkLabel) {
        isNewsletter = true;
        reasons.newsletters = `Gmail category: ${bulkLabel.replace("CATEGORY_", "").toLowerCase()}`;
    } else if (machineSender && hasUnsubscribe) {
        // Either signal alone is too weak to call it a NEWSLETTER: plenty of real
        // transactional mail (receipts, invoices, 2FA) comes from no-reply@, and
        // plenty of human mail quotes an unsubscribe footer. Both together is bulk.
        isNewsletter = true;
        reasons.newsletters = "no-reply sender with an unsubscribe link";
    }
    if (isNewsletter) buckets.add("newsletters");

    // ── 2. who owes whom (the spine of the inbox) ───────────────────────────
    const lastIsMine = myAddress !== "" && lastFrom !== "" && sameAddress(lastFrom, myAddress);
    const directRecipient =
        myAddress === "" ||
        jsonArray(last?.to_addrs).some((a) => sameAddress(a, myAddress));

    let followUp: FollowUp | undefined;

    if (!isNewsletter && lastIsMine) {
        buckets.add("waiting_on");
        reasons.waiting_on = "last message is from you — they owe the reply";

        // ── 5. follow-up detection: my ask has gone quiet ───────────────────
        const days = daysBetween(last?.sent_at || thread.last_message_at, nowIso);
        const threshold = input.followUpAfterDays ?? 3;
        if (days >= threshold) {
            const counterpart =
                [...messages]
                    .reverse()
                    .map((m) => m.from_addr)
                    .find((f) => f && !sameAddress(f, myAddress)) ??
                jsonArray(last?.to_addrs)[0] ??
                "";
            followUp = {
                thread_id: thread.thread_id,
                subject: thread.subject,
                counterpart: counterpart ? bareAddress(counterpart) : "",
                days_waiting: days,
                since: last?.sent_at || thread.last_message_at,
            };
        }
    } else if (!isNewsletter && lastFrom !== "") {
        // Someone else spoke last. It needs a reply when it is addressed TO me
        // and either is unread or contains an explicit ask. Cc-only mail is FYI —
        // that distinction is most of what makes a smart inbox feel smart.
        // A no-reply sender is a HARD block here, not a weak signal. Job alerts and
        // "Reminder to complete your assessment" blasts are full of question marks
        // and imperatives, and they were the dominant false positive on real mail.
        // Nobody can reply to them, so Needs Reply is simply the wrong answer.
        const hasAsk = DIRECT_ASK_MARKER.test(haystack);
        if (machineSender) {
            reasons.fyi = "automated sender — no reply is possible";
        } else if (directRecipient && (unread || hasAsk)) {
            buckets.add("needs_reply");
            reasons.needs_reply = hasAsk
                ? "addressed to you and contains a direct question or request"
                : "addressed to you and unread";
        }
    }

    // ── 3. approvals ────────────────────────────────────────────────────────
    if (!isNewsletter && APPROVAL_MARKER.test(haystack)) {
        buckets.add("approvals");
        reasons.approvals = "mentions an approval, sign-off or purchase order";
    }

    // ── 4. urgent ───────────────────────────────────────────────────────────
    if (!isNewsletter) {
        if (URGENT_MARKER.test(haystack)) {
            buckets.add("urgent");
            reasons.urgent = "subject or body carries an urgency marker";
        } else if (input.cachedUrgency === "urgent") {
            buckets.add("urgent");
            reasons.urgent = "AI triage rated this urgent";
        }
    }

    // ── 6. team updates ─────────────────────────────────────────────────────
    // Internal mail (same domain as me) or a known automation sender that is NOT
    // waiting on my reply. This is the "read when you have a minute" lane.
    if (!isNewsletter && !buckets.has("needs_reply") && !buckets.has("waiting_on")) {
        const myDomain = addressDomain(myAddress);
        const senderDomain = addressDomain(lastFrom);
        const internal = myDomain !== "" && senderDomain !== "" && myDomain === senderDomain;
        const automation = lastFrom !== "" && AUTOMATION_LOCALPART.test(localPart(lastFrom));
        if (internal || automation) {
            buckets.add("team_updates");
            reasons.team_updates = automation
                ? "automated notification sender"
                : "internal sender on your domain";
        }
    }

    // ── 7. fyi (catch-all) ──────────────────────────────────────────────────
    if (buckets.size === 0) {
        buckets.add("fyi");
        // Keep the more specific reason if one was already recorded (e.g. the
        // automated-sender block above) — "why" should be as concrete as we can make it.
        reasons.fyi = reasons.fyi ?? "no reply expected from you";
    }

    const ordered = BUCKET_PRECEDENCE.filter((b) => buckets.has(b));
    return {
        thread_id: thread.thread_id,
        buckets: ordered,
        primary: ordered[0] ?? "fyi",
        reasons,
        ...(followUp ? { follow_up: followUp } : {}),
    };
}

/** Zeroed count map — every bucket present so the FE never renders `undefined`. */
export function emptyBucketCounts(): Record<SmartBucket, number> {
    return {
        needs_reply: 0,
        waiting_on: 0,
        urgent: 0,
        approvals: 0,
        newsletters: 0,
        team_updates: 0,
        fyi: 0,
    };
}

/** Tally buckets across classifications. A thread counts in EVERY bucket it holds. */
export function countBuckets(items: SmartClassification[]): Record<SmartBucket, number> {
    const counts = emptyBucketCounts();
    for (const item of items) {
        for (const b of item.buckets) counts[b] += 1;
    }
    return counts;
}

/** Bucket display names, bilingual. UI chrome follows the locale, not the mail. */
export function bucketLabel(bucket: SmartBucket, locale: UiLocale): string {
    const en: Record<SmartBucket, string> = {
        needs_reply: "Needs Reply",
        waiting_on: "Waiting On",
        urgent: "Urgent",
        approvals: "Approvals",
        newsletters: "Newsletters",
        team_updates: "Team Updates",
        fyi: "FYI",
    };
    const ja: Record<SmartBucket, string> = {
        needs_reply: "要返信",
        waiting_on: "返信待ち",
        urgent: "緊急",
        approvals: "承認",
        newsletters: "ニュースレター",
        team_updates: "チーム更新",
        fyi: "参考",
    };
    return locale === "ja" ? ja[bucket] : en[bucket];
}
