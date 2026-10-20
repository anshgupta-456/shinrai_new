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
import { isKnownAddress, isKnownOrganisation, type Correspondents } from "./correspondents.ts";

/**
 * The eight inbox buckets. A thread can carry SEVERAL (an urgent approval is both);
 * `primary` picks one for the list-row chip via a fixed precedence.
 */
export type SmartBucket =
    | "needs_reply"
    | "waiting_on"
    | "urgent"
    | "approvals"
    | "finance"
    | "newsletters"
    | "team_updates"
    | "fyi";

/** Precedence for the single-chip view. Suppressors first, catch-all last. */
export const BUCKET_PRECEDENCE: SmartBucket[] = [
    "finance",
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
    /**
     * True when the rules left this out of Needs Reply but it could still be a person waiting on the reader (not bulk, not
     * money mail, not automated, addressed to the reader or copied by someone they work with, recent, not a courtesy line).
     * Only these threads are put to the model for a second opinion (aiOpinion.ts).
     */
    second_opinion_candidate?: boolean;
}

/** The model's stored second opinion for a message (`model_meta.needs_reply`): true / false, or null when never asked. */
export function aiNeedsReplyOf(modelMeta: string | null | undefined): boolean | null {
    if (!modelMeta) return null;
    try {
        const v = (JSON.parse(modelMeta) as { needs_reply?: unknown }).needs_reply;
        return typeof v === "boolean" ? v : null;
    } catch {
        return null;
    }
}

// ── signal vocabularies ─────────────────────────────────────────────────────
// Bilingual by construction (invariant: EN+JA, never an afterthought).

/** Gmail's own tab categories. PROMOTIONS/SOCIAL/FORUMS are bulk by definition.
 *  CATEGORY_UPDATES is deliberately EXCLUDED — it carries receipts, invoices and
 *  booking confirmations, which are exactly the transactional mail a user must
 *  still see. Treating it as a newsletter would hide real money. */
/** Gmail's automated tabs. UPDATES is not a NEWSLETTER (it carries receipts and bookings: they stay visible), but Gmail
 *  itself judged it automated, so on its own it is not a conversation that waits for my reply. */
const AUTOMATED_GMAIL_CATEGORIES = new Set(["CATEGORY_UPDATES", "CATEGORY_PROMOTIONS", "CATEGORY_SOCIAL", "CATEGORY_FORUMS"]);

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

/**
 * The footer every bulk mailer carries, in its many wordings. Looked for in the WHOLE last message: on a real mailbox the
 * footer sat far below the first 2,000 characters of a long digest, and the mail was taken for a personal message.
 * Phrases, not single words, so a person writing "I asked IT to unsubscribe me" is not mistaken for a mailer.
 */
const BULK_FOOTER_MARKER =
    /(click (here|below) to unsubscribe|unsubscribe (from|link|here|at|now)|\bunsubscribe\b\s*[|·:<\[(-]|[|·]\s*unsubscribe|stop receiving|opt[- ]?out|(manage|update|change|edit) (your )?(email |mail |subscription |communication )?(preferences|subscription|settings)|view (this |the )?(email|message|mail|newsletter) in (your |a )?browser|(having )?trouble (viewing|reading|seeing)|you('re| are) receiving (this|these)|you (received|are getting|get) this (email|mail|message)|why (am i|did i|are you) (receiving|getting|sending)|sent (to you )?because you (signed|subscribed|registered|are subscribed|have an account)|配信停止|購読解除|メール配信の停止|配信を停止|ブラウザで(表示|見る))/i;

/**
 * Mailbox names that are a mailer's by nature (alerts@, updates@, careers@, jobs@, services@ ...), not a person's. The
 * name must BE the mailbox (optionally with a -/_/./+ suffix): a person called Jobs or a team alias like hi@ or
 * support@ is not swept up, and a reply sent to such an address would go nowhere anyway.
 */
const GENERIC_BULK_LOCALPART =
    /^(alerts?|updates?|news(letters?)?|digest|marketing|promo(tion)?s?|offers?|deals?|careers?|recruit(ing|ment|er)?s?|jobs?|talent|campus|events?|student|services?|notifications?|security|verif(y|ication))([-_.+].*)?$/i;

/** Senders that are financial institutions: distinctive tokens matched anywhere, short ambiguous ones as whole words. */
const FINANCE_SENDER_SUB =
    /(bank|hdfc|icici|kotak|yesbank|idfc|indusind|canara|bandhan|paytm|phonepe|gpay|googlepay|razorpay|bhim|npci|nsdl|cdsl|kfintech|camsonline|mutual ?fund|zerodha|groww|upstox|angel(one|broking)|motilal|sebi|americanexpress|paypal|stripe|creditcard|銀行|三菱ufj|三井住友|みずほ|ゆうちょ|paypay|楽天カード|証券|信販)/i;
const FINANCE_SENDER_WORD = /\b(nse|bse|cams|axis|amex|sbi|pnb|bob|visa|mastercard|wise|upi|demat)\b/i;

/** Wording that makes a mail a transaction / statement / balance — the money moved, or here is the record of it. */
const TRANSACTION_MARKER =
    /(\bdebited\b|\bcredited\b|\btxn\b|\btransactions?\b|purchase confirmation|\bpayment (successful|received|confirmation|failed|reminder|due)\b|\baccount (update|statement|summary|has been|(is|was) (now )?(closed|suspended|blocked|restricted|deactivated))\b|\ba\/c\b|\bstatement\b|\be-?cas\b|\bcas\b|\bbalance\b|\bneft\b|\bimps\b|\brtgs\b|\bemi\b|\bcontract note\b|振込|入金|出金|残高|利用明細|お取引|引き落とし|引落|請求額|ご利用代金)/i;

/** Transaction wording strong enough to count WITHOUT a financial sender (a payment app's no-reply, a vendor's receipt). */
const STRONG_TRANSACTION_SUBJECT =
    /(\bupi txn\b|\bupi transaction\b|\btransaction (alert|successful|declined|summary)\b|purchase confirmation|\bpayment (successful|received|confirmation)\b|\b(invoice|receipt|tax invoice)\b|\bbilling (account|statement)\b|入金|出金|引き落とし|請求書|領収書|お取引のお知らせ)/i;

/** "Rs. 1,250 debited" / "INR 57.00 was credited": money moved, the amount is in the subject. Without an amount, "credited your
 *  account with reward points" (a job site) would be money mail. */
const DEBIT_CREDIT_WITH_AMOUNT =
    /(\bdebited\b|\bcredited\b)/i;
const SUBJECT_AMOUNT = /(\brs\b\.?|\binr\b|\busd\b|₹|\$|¥|円)\s?[\d,]+/i;

/** Mailboxes that send money notices by nature (billing@, invoices@, receipts@, payments@ ...): not a person's. */
const FINANCE_LOCALPART =
    /^(billing|invoices?|receipts?|payments?|accounts?|accounting|finance|statements?|orders?|alerts?)([-_.+].*)?$/i;

/** A financial sender's marketing: never finance, whatever words it borrows. Checked against the SUBJECT. */
const FINANCE_PROMO_MARKER =
    /(\boffers?\b|\bcashback\b|\bdiscount\b|\bsale\b|\bwebinar\b|\bawareness\b|before you click|\brecommendations?\b|morning note|technical outlook|trade setup|\bnewsletter\b|\bwin\b|\bwinners?\b|limited time|pre-?approved|\bquiz\b|\bfestive\b|\bmasterclass\b|\bdigest\b|\bbulletin\b|\bbeware\b|know your|\bexplor(e|ed|ing)\b|\bgetting started\b|\bis ready\b|\bnifty\b|\bsensex\b|\bmarkets?\b|\bstocks?\b|\binvest(ing|ors?)\b|キャンペーン|おすすめ|セミナー)/i;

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
        MACHINE_SENDER_MARKER.test(firstDomainLabel) ||
        GENERIC_BULK_LOCALPART.test(localPart(raw))
    );
}

/**
 * How long an unanswered personal mail stays in Needs Reply: SHINRAI_NEEDS_REPLY_DAYS, default 14. Read when used, not
 * when the module loads (a setting read at load time sees the environment before `.env` is in it).
 */
export function needsReplyWindowDays(env: NodeJS.ProcessEnv = process.env): number {
    const n = Math.floor(Number(env.SHINRAI_NEEDS_REPLY_DAYS));
    return Number.isFinite(n) && n > 0 ? n : 14;
}

/** Days an unanswered mail from someone I work with (or that asks for something) stays in Needs Reply: SHINRAI_NEEDS_REPLY_WIDE_DAYS, default 45. */
export function needsReplyWideWindowDays(env: NodeJS.ProcessEnv = process.env): number {
    const n = Math.floor(Number(env.SHINRAI_NEEDS_REPLY_WIDE_DAYS));
    return Number.isFinite(n) && n > 0 ? Math.max(n, needsReplyWindowDays(env)) : Math.max(45, needsReplyWindowDays(env));
}

/**
 * A request that is not a question and not polite: how a manager, a client or an office actually writes. "Submit the
 * report by Friday", "Please arrange the car", "I need the figures", "ご提出ください", "至急ご対応を". Used ONLY on mail that
 * already passed the bulk / money / automated filters, and only to decide whether something is asked of the reader — a
 * separate list from DIRECT_ASK_MARKER because that one also creates tasks, and must stay narrow.
 */
export const INSTRUCTION_MARKER =
    /(\bplease\b|\bkindly\b|\brevert\b|\bget back to\b|\bneed (you|your|this|these|it|to)\b|\bwe need\b|\bi need\b|\brequire[ds]?\b|\brequest(ing)? you\b|\byour (response|reply|input|feedback|approval|confirmation|action|attention|decision|signature)\b|\bfor your (review|approval|action|confirmation|signature|sign-?off|input|attention|decision)\b|\bdo the needful\b|\baction (required|needed|items?)\b|\bby (eod|cob|end of (the )?day|tomorrow|today|tonight|noon|monday|tuesday|wednesday|thursday|friday|saturday|sunday|next week|\d{1,2}(:\d{2})?\s?(am|pm)|\d{1,2}(st|nd|rd|th)?\s(of\s)?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec))\b|\bdeadline\b|\bmust\b|\bmandatory\b|\bsubmit\b|\bfollow(ing)? up\b|\bstatus (of|on|update)\b|\bupdate me\b|\btell me\b|\bsend me\b|\bcan we\b|\bshall we\b|\bwill you\b|\bdo you (have|know|think)\b|\bi('d| would) like (you|to)\b|\bwant you to\b|(?:^|[.!?\n]\s*)(?:share|send|forward|submit|prepare|arrange|review|check|confirm|schedule|book|call|complete|finish|attend|join|sign|approve|provide|bring|come|fix|update|ensure|coordinate|organi[sz]e|collect|upload|fill|look into|take care|make sure|decide|choose|pick|select|reply|respond|finali[sz]e|order)\b|ください|下さい|(?<!よろしく|宜しく|何卒|どうぞ)お願い|までに|期限|締切|提出|至急|必ず|必須|ご対応|ご提出|ご準備|ご報告|ご承認|ご参加|ご出席|ご記入|ご入力)/i;

/** Unattended by NAME only (no-reply, mailer-daemon ...), not the broader mailer-style names (jobs@, services@): the part of
 *  isMachineSender that stays true even for an address the owner has written to. */
export function isStrongMachineSender(raw: string): boolean {
    if (!raw) return false;
    const firstDomainLabel = addressDomain(raw).split(".")[0] ?? "";
    return MACHINE_SENDER_MARKER.test(localPart(raw)) || MACHINE_SENDER_MARKER.test(firstDomainLabel);
}

/** A message that only closes the loop ("Thanks.", "Got it", "了解です"): nothing in it waits for an answer. */
const COURTESY_ONLY =
    /^(thanks|thank you|thx|ty|ok|okay|noted|got it|received|sounds good|will do|perfect|great|cheers|ありがとう|有難う|了解|承知|かしこまり|拝受|受領|助かりました)/i;

export function isCourtesyOnly(body: string): boolean {
    // The new text only: what a person typed above a quoted reply ("On ... wrote:", "> ...", "-----Original").
    const own = body.split(/\n\s*(?:on .{5,80} wrote:|>|-{2,}\s*original|from:\s)/i)[0] ?? "";
    const text = own.replace(/\s+/g, " ").trim();
    if (text.length === 0 || text.length > 160) return false;
    return COURTESY_ONLY.test(text) && !DIRECT_ASK_MARKER.test(text);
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
    /** Who the owner has written to (correspondents.ts). Absent = no such signal; the rules degrade to wording only. */
    correspondents?: Correspondents;
    /**
     * The model's second opinion on this message (aiOpinion.ts). It can only PROMOTE: `true` adds a candidate thread to Needs
     * Reply; `false` or `null` changes nothing, so a model outage or a wrong "no" never hides mail.
     */
    aiNeedsReply?: boolean | null;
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

    // The whole last message, bounded: a bulk mailer's footer is at the BOTTOM, far past the 2,000 characters above.
    const fullLastBody = (last?.body_text || last?.snippet || "").slice(0, 80_000);
    const lastIsMineEarly = myAddress !== "" && lastFrom !== "" && sameAddress(lastFrom, myAddress);

    // ── 0. finance (money mail: transactions, statements, balances, receipts) ─────────────────────────────
    // Evaluated before newsletters: bank alerts carry an unsubscribe footer too, and they must land here, not in the
    // bulk pile. A financial sender's marketing is not money mail (FINANCE_PROMO_MARKER) and goes to newsletters.
    let isFinance = false;
    if (!lastIsMineEarly && lastFrom !== "") {
        const senderText = `${lastFrom} ${addressDomain(lastFrom)}`;
        const fromFinancialInstitution = FINANCE_SENDER_SUB.test(senderText) || FINANCE_SENDER_WORD.test(senderText);
        const subjectText = thread.subject || "";
        const promo = FINANCE_PROMO_MARKER.test(`${subjectText} ${lastFrom}`);
        // The SUBJECT decides: marketing from the same senders mentions "balance", "SIP" or "NAV" in its body all the time.
        if (!promo && fromFinancialInstitution && TRANSACTION_MARKER.test(subjectText)) {
            isFinance = true;
            reasons.finance = "from a bank / payments / investment sender and about a transaction or statement";
        } else if (
            !promo &&
            (STRONG_TRANSACTION_SUBJECT.test(subjectText) ||
                (DEBIT_CREDIT_WITH_AMOUNT.test(subjectText) && SUBJECT_AMOUNT.test(subjectText))) &&
            // Only from an unattended or billing-style sender: a colleague's "Can you confirm the invoice amount?" is a
            // question for me, not a notice.
            (fromFinancialInstitution || isMachineSender(lastFrom) || FINANCE_LOCALPART.test(localPart(lastFrom)))
        ) {
            isFinance = true;
            reasons.finance = "the subject is a payment, receipt or transaction notice";
        }
    }
    if (isFinance) buckets.add("finance");

    // ── 1. newsletters (suppressor) ─────────────────────────────────────────
    const bulkLabel = labels.find((l) => BULK_GMAIL_CATEGORIES.has(l));
    // The footer anywhere in the last message, from someone outside my own domain (a colleague's mail may quote a
    // footer; a mailer's never comes from inside).
    const myDomain0 = addressDomain(myAddress);
    const fromMyDomain = myDomain0 !== "" && addressDomain(lastFrom) === myDomain0;
    // A PERSON for me, by evidence that wording cannot give: a colleague on my own domain, an address I have written to
    // before (a boss, a client, an office), or a thread I took part in. Such a sender is not a mailer, however its
    // mailbox is named (services@, jobs@) and whatever a trailing "Unsubscribe" says. Only the WEAK bulk signals bend
    // for them: a Gmail Promotions label or a no-reply name stays decisive.
    const iHaveSpoken = messages.some((m) => myAddress !== "" && sameAddress(m.from_addr, myAddress));
    const knownAddress = isKnownAddress(input.correspondents, lastFrom);
    const knownOrg = isKnownOrganisation(input.correspondents, lastFrom);
    const personal = !lastIsMineEarly && (knownAddress || fromMyDomain || iHaveSpoken);
    const machineSender = personal ? isStrongMachineSender(lastFrom) : isMachineSender(lastFrom);
    const hasUnsubscribe = UNSUBSCRIBE_MARKER.test(haystack);
    const bulkFooter =
        !lastIsMineEarly && !fromMyDomain && BULK_FOOTER_MARKER.test(`${fullLastBody}\n${thread.snippet || ""}`);
    // A bare "Unsubscribe" link label in the TAIL of the message is a footer too (plain-text conversion drops the
    // punctuation around it). Only the tail: the same word in the middle of a person's sentence is not.
    const footerTail = fullLastBody.slice(-1500);
    // Standalone only: alone on its line or between separators ("... | Unsubscribe | ..."), never inside a sentence.
    const bulkFooterTail =
        !lastIsMineEarly &&
        !fromMyDomain &&
        !personal &&
        /(?:^|[\n|·•>\])])\s*unsubscribe\s*(?:$|[\n|·•<\[(])/i.test(footerTail);
    let isNewsletter = false;
    if (isFinance) {
        // finance mail is not a newsletter, whatever footer it carries
    } else if (bulkLabel) {
        isNewsletter = true;
        reasons.newsletters = `Gmail category: ${bulkLabel.replace("CATEGORY_", "").toLowerCase()}`;
    } else if (machineSender && hasUnsubscribe) {
        // Either signal alone is too weak to call it a NEWSLETTER: plenty of real
        // transactional mail (receipts, invoices, 2FA) comes from no-reply@, and
        // plenty of human mail quotes an unsubscribe footer. Both together is bulk.
        isNewsletter = true;
        reasons.newsletters = "no-reply sender with an unsubscribe link";
    } else if (bulkFooter || bulkFooterTail) {
        // A mailer's footer (unsubscribe, view in browser, you are receiving this ...) anywhere in the message. Gmail
        // files much of this under Updates, which the category rule above deliberately leaves alone.
        isNewsletter = true;
        reasons.newsletters = "bulk mail: carries an unsubscribe / manage-preferences footer";
    }
    if (isNewsletter) buckets.add("newsletters");

    // ── 2. who owes whom (the spine of the inbox) ───────────────────────────
    const lastIsMine = myAddress !== "" && lastFrom !== "" && sameAddress(lastFrom, myAddress);
    const directRecipient =
        myAddress === "" ||
        jsonArray(last?.to_addrs).some((a) => sameAddress(a, myAddress));

    let followUp: FollowUp | undefined;
    let secondOpinionCandidate = false;

    if (!isNewsletter && !isFinance && lastIsMine) {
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
    } else if (
        !isNewsletter &&
        !isFinance &&
        lastFrom !== "" &&
        // Gmail's own Updates/Social/Forums tab, and I have never written in this thread: an automated notice, not a
        // conversation. (A thread I took part in, even one Gmail filed under Updates, can still wait for my reply.)
        !(labels.some((l) => AUTOMATED_GMAIL_CATEGORIES.has(l)) && !messages.some((m) => myAddress !== "" && sameAddress(m.from_addr, myAddress)))
    ) {
        // Someone else spoke last. It needs a reply when it is addressed TO me
        // and either is unread or contains an explicit ask. Cc-only mail is FYI —
        // that distinction is most of what makes a smart inbox feel smart.
        // A no-reply sender is a HARD block here, not a weak signal. Job alerts and
        // "Reminder to complete your assessment" blasts are full of question marks
        // and imperatives, and they were the dominant false positive on real mail.
        // Nobody can reply to them, so Needs Reply is simply the wrong answer.
        const hasAsk = DIRECT_ASK_MARKER.test(haystack);
        // A request that is not a question ("Submit the report by Friday", "ご提出ください"): how bosses and offices write.
        const instruction = INSTRUCTION_MARKER.test(haystack);
        const requested = hasAsk || instruction;
        // A person's mail that is addressed to me and that I have not answered stays on my list whether or not I have
        // opened it: opening is not replying. It leaves when I reply (then I spoke last), or when it is old — and "old"
        // is longer for someone I work with, for a message that asks for something, and for one Gmail marked Important.
        const ageDays = daysBetween(last?.sent_at || thread.last_message_at, nowIso);
        const wide = personal || knownOrg || requested || labels.includes("IMPORTANT");
        const window = wide ? needsReplyWideWindowDays() : needsReplyWindowDays();
        const courtesy = isCourtesyOnly(fullLastBody);
        const stillOpen = ageDays <= window && !courtesy;
        // I am only copied, but someone I work with is asking for something in a mail that names no one else: still mine.
        const copiedButAsked = !directRecipient && (personal || knownOrg) && requested && !courtesy;
        if (machineSender) {
            reasons.fyi = "automated sender — no reply is possible";
        } else if (copiedButAsked) {
            buckets.add("needs_reply");
            reasons.needs_reply = "you were copied by someone you work with, and the message asks for something";
        } else if (directRecipient && (unread || hasAsk || (instruction && ageDays <= needsReplyWideWindowDays()) || stillOpen)) {
            buckets.add("needs_reply");
            reasons.needs_reply = hasAsk
                ? "addressed to you and contains a direct question or request"
                : instruction
                  ? "addressed to you and asks for something (an instruction or a deadline)"
                  : unread
                    ? "addressed to you and unread"
                    : "addressed to you and you have not replied yet";
        } else if (
            !courtesy &&
            ageDays <= needsReplyWideWindowDays() &&
            (directRecipient || personal || knownOrg)
        ) {
            // The rules found nothing, but this could be a person waiting: the model may be asked (aiOpinion.ts).
            secondOpinionCandidate = true;
            if (input.aiNeedsReply === true) {
                buckets.add("needs_reply");
                reasons.needs_reply = "AI second opinion: this reads as waiting on you";
            }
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
        ...(secondOpinionCandidate ? { second_opinion_candidate: true } : {}),
    };
}

/** Zeroed count map — every bucket present so the FE never renders `undefined`. */
export function emptyBucketCounts(): Record<SmartBucket, number> {
    return {
        needs_reply: 0,
        waiting_on: 0,
        urgent: 0,
        approvals: 0,
        finance: 0,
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
        finance: "Finance",
        newsletters: "Newsletters",
        team_updates: "Team Updates",
        fyi: "FYI",
    };
    const ja: Record<SmartBucket, string> = {
        needs_reply: "要返信",
        waiting_on: "返信待ち",
        urgent: "緊急",
        approvals: "承認",
        finance: "金融・お支払い",
        newsletters: "ニュースレター",
        team_updates: "チーム更新",
        fyi: "参考",
    };
    return locale === "ja" ? ja[bucket] : en[bucket];
}
