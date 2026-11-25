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
import { isKnownAddress, isKnownOrganisation, isPublicMailDomain, type Correspondents } from "./correspondents.ts";
import { isAutoReplyHeader, isAutoSubmitted, isListMail, parseSignals, recipientsOf } from "./mailSignals.ts";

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
    | "security"
    | "newsletters"
    | "team_updates"
    | "fyi";

/** Precedence for the single-chip view. Suppressors first, catch-all last. */
export const BUCKET_PRECEDENCE: SmartBucket[] = [
    "finance",
    "security",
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
    /**
     * True when the rules put this in Needs Reply but the sender is a stranger (never written to, not the owner's
     * organisation, not in a thread the owner took part in). The model reads these too, and its "no" moves the thread out of
     * Needs Reply — mail from people the owner works with is never taken out by the model.
     */
    ai_review_candidate?: boolean;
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
    /(\bbill (for|of|is ready|generated|is due)\b|\byour (e-?)?bill\b|\bstatement is ready\b|請求のお知らせ|ご請求|\bupi txn\b|\bupi transaction\b|\btransaction (alert|successful|declined|summary)\b|purchase confirmation|\bpayment (successful|received|confirmation)\b|\b(invoice|receipt|tax invoice)\b|\bbilling (account|statement)\b|入金|出金|引き落とし|請求書|領収書|お取引のお知らせ)/i;

/** "Rs. 1,250 debited" / "INR 57.00 was credited": money moved, the amount is in the subject. Without an amount, "credited your
 *  account with reward points" (a job site) would be money mail. */
const DEBIT_CREDIT_WITH_AMOUNT =
    /(\bdebited\b|\bcredited\b)/i;
const SUBJECT_AMOUNT = /(\brs\b\.?|\binr\b|\busd\b|₹|\$|¥|円)\s?[\d,]+/i;

/** Mailboxes that send money notices by nature (billing@, invoices@, receipts@, payments@ ...): not a person's. */
const FINANCE_LOCALPART =
    /^(e?bills?|billing|invoices?|receipts?|payments?|accounts?|accounting|finance|statements?|orders?|alerts?)([-_.+].*)?$/i;

/** A financial sender's marketing: never finance, whatever words it borrows. Checked against the SUBJECT. */
const FINANCE_PROMO_MARKER =
    /(\blifetime free\b|\bearn\b|\bvouchers?\b|\bunlock\b|\bclaim (your|now)\b|\bcongratulations\b|\bperks\b|\brewards?\b|\bgold coins\b|\bconviction ideas\b|\bevent update\b|\bterms of (service|use)\b|\bprivacy policy\b|\bmonetary policy\b|\bresearch\b|\bq[1-4] ?fy\d*|\bpre-?qualified\b|\bupgrade\b|\bexclusive\b|\boffers?\b|\bcashback\b|\bdiscount\b|\bsale\b|\bwebinar\b|\bawareness\b|before you click|\brecommendations?\b|morning note|technical outlook|trade setup|\bnewsletter\b|\bwin\b|\bwinners?\b|limited time|pre-?approved|\bquiz\b|\bfestive\b|\bmasterclass\b|\bdigest\b|\bbulletin\b|\bbeware\b|know your|\bexplor(e|ed|ing)\b|\bgetting started\b|\bis ready\b|\bnifty\b|\bsensex\b|\bmarkets?\b|\bstocks?\b|\binvest(ing|ors?)\b|キャンペーン|おすすめ|セミナー)/i;

const URGENT_MARKER =
    /(\burgent\b|\basap\b|\bimmediately\b|\bcritical\b|\bemergency\b|\boverdue\b|\bpast due\b|\bdeadline\b|\beod\b|\bend of day\b|\btime[- ]sensitive\b|\bblocker\b|\bescalat(e|ion)\b|至急|大至急|緊急|本日中|期限|締切)/i;

/** A direct ask aimed at the reader — question mark, or an imperative request. The ONE vocabulary the action
 *  extractor also uses (actions/extract.ts); a private copy here had already drifted from it. */
const DIRECT_ASK_MARKER = SHARED_DIRECT_ASK_MARKER;

/** Automated internal notification senders (CI, ticketing, monitoring). */
const AUTOMATION_LOCALPART =
    /^(jenkins|ci|build|github|gitlab|jira|confluence|sentry|datadog|pagerduty|grafana|alertmanager|bot|automation|deploy|release)([-.+].*)?$/i;

/**
 * The message itself says nobody reads a reply: "Please do not reply to this email", "This mailbox is not monitored",
 * "This is an automated message", "このメールは送信専用です". Looked for at the top and the bottom of mail from someone the
 * owner does not work with (a colleague forwarding such a mail is still a person).
 */
const NO_REPLY_NOTICE =
    /(\b(please )?(do not|don'?t|dont) (reply|respond)(?![- ]all)\b|\bthis (e-?mail|mailbox|inbox|address|account) is (not monitored|unmonitored|not checked|not attended)|\breplies (to this (e-?mail|message|address) )?(are|will) not (be )?(read|monitored|answered|received|checked)|\b(this is|this was|is) an? (automated|automatic|auto-?generated|system[- ]generated|computer[- ]generated) (e-?mail|message|notification|response|mail|notice)\b|\b(automatically|auto-?) ?generated (e-?mail|message|notification)\b|\bsent from an? (unmonitored|no-?reply|send-?only)|\bcannot (receive|accept) repl(y|ies)|送信専用|返信(は)?(できません|出来ません|不可|いただいても|頂いても)|ご返信(いただいても|頂いても|には)|このメールに(は)?(返信|ご返信)(しないで|されても|いただいても|できません)|自動(配信|送信)(され|して|メール|です)|システム(より|から)自動)/i;

/** An out-of-office / vacation reply, by its opening words (the owner's own text, before any quote). */
const AUTO_REPLY_BODY =
    /^(automatic reply|auto[- ]?reply|out of (the )?office|i am (currently )?(out of (the )?office|away|on (annual |parental |sick )?(leave|vacation|holiday))|i'?m (currently )?(out of (the )?office|away|on (annual |parental |sick )?(leave|vacation|holiday))|i will be (out of (the )?office|away|on leave)|thank(s| you) for your (e-?mail|message)[.,!]?\s+i (am|will be|'m) (currently )?(out|away|on (leave|vacation|holiday))|自動返信|(ただいま|現在)?不在(にしております|のため|です)|休暇(中|を(頂|いただ)いて))/i;

/** A delivery failure: the mail system telling the owner that a message they sent did not arrive. */
const BOUNCE_SENDER = /^(mailer-?daemon|postmaster|mail-?daemon|mailerdaemon)([-_.+].*)?$/i;
const BOUNCE_MARKER =
    /(delivery status notification|undeliver(able|ed)|mail delivery (failed|subsystem|failure)|returned mail|message (not|wasn'?t|was not|could not be) delivered|address not found|delivery (has )?failed|couldn'?t be delivered|配信(エラー|不能|できませんでした|に失敗))/i;

/**
 * An automatic acknowledgement or confirmation: "Thanks for applying", "We have received your request", "Your ticket
 * #12345 has been created", "ご応募ありがとうございます". Nothing in it waits on the owner. Only for senders the owner does not
 * work with, and only when it asks nothing.
 */
const ACKNOWLEDGEMENT_MARKER =
    /(\bthank(s| you) for (applying|your (application|submission|interest|order|purchase|payment|registration|request|inquiry|enquiry|booking|reservation|subscription|signing up)|submitting|registering|signing up|subscribing|contacting us|reaching out to us|booking|your recent (order|purchase|visit))|\bwe('ve| have) (received|got) your (application|request|submission|order|registration|inquiry|enquiry|message|email|payment|booking)|\byour (application|request|submission|order|registration|inquiry|enquiry|ticket|case|booking|reservation|message) (has been|was|is) (received|submitted|confirmed|registered|created|logged|booked|placed)|\b(ticket|case|request|reference|order) (number|no\.?|#|id)\s*[:#]?\s*[a-z0-9-]*\d[a-z0-9-]*|\bapplication (received|submitted|confirmation)\b|\bregistration (confirmed|successful|complete|confirmation)\b|\border (confirmed|confirmation|placed|received)\b|\bbooking (confirmed|confirmation)\b|受付(完了|いたしました|しました|番号)|お問い合わせ(いただき|頂き)?(まことに|誠に)?ありがとうございます|ご(応募|登録|注文|予約|購入|申込|申し込み)(いただき|頂き)?(まことに|誠に)?ありがとうございます|(応募|登録|注文|予約|申込|申し込み)(を)?(受け付けました|受付いたしました|完了しました))/i;

/**
 * Security and sign-in mail for THIS account: one-time codes, verification links, password resets, new sign-ins. Matched
 * against the subject and the opening lines only — awareness newsletters ("beware of phishing", "enable MFA") talk about
 * security without being an alert about the reader's account.
 */
const SECURITY_MARKER =
    /(\botp\b|one[- ]time (password|passcode|pin|code|verification)|\bverification (code|link|email)\b|\bsecurity code\b|\bconfirmation code\b|\b(login|log-in|sign[- ]?in|access|authentication|auth|2fa|mfa) code\b|\bpasscode\b|\byour code is\b|\bverify your (email|e-mail|account|identity|address|device|login|sign[- ]?in)\b|\bconfirm your (email|e-mail|account|address)\b|\b(reset|change|recover) your password\b|\bpassword (reset|change|changed|recovery|was changed|has been (changed|reset|updated)|updated)\b|\bnew (sign[- ]?in|login|log-in|device)\b|\b(sign[- ]?in|login|log-in) (attempt|alert|notification|detected|from)\b|\bsigned in (to|from|on|with)\b|\bsuspicious (activity|sign[- ]?in|login|log-in)\b|\bunusual (activity|sign[- ]?in|login|log-in)\b|\bsecurity alert\b|\baccount (locked|compromised|recovery)\b|\btwo[- ]?(factor|step) (authentication|verification) (code|enabled|disabled|turned)|認証コード|確認コード|ワンタイムパスワード|セキュリティコード|パスワード(の)?(再設定|変更|リセット)|ログイン(通知|のお知らせ|がありました|を検知)|新しい(端末|デバイス)|不正(アクセス|ログイン|利用)|本人確認|メールアドレス(の)?確認)/i;

/** Security AWARENESS mail ("Genuine support never asks for your OTP", "Beware of fraud"): advice, not an alert about the reader's account. */
const SECURITY_AWARENESS =
    /(\bnever (asks?|share|ask(s)? for|request)\b|\bbeware\b|\bawareness\b|\bstay (safe|alert|secure|vigilant)\b|\bscams?\b|\bfraud(s|sters?)?\b|\bphishing\b|\btips?\b|\bprotect (yourself|your)\b|\bcyber ?(crime|security|safety)\b|注意喚起|詐欺|ご注意)/i;

/** In the opening lines of security mail: a report that someone else acted on the account. */
const SECURITY_SEVERE_EVENT =
    /(\b(someone|somebody) (just )?(tried|has tried|attempted|signed in|logged in|used your password|has your password)|\bwe (blocked|prevented|stopped) (a |an )?(suspicious |unusual )?(sign[- ]?in|login|log-in|attempt)|\byour account (has been|was) (locked|suspended|compromised)|不正(アクセス|ログイン|利用)を(検知|確認)|身に覚えのない)/i;

/** Within security mail, what may mean someone else is in the account. */
const SECURITY_SEVERE =
    /(\bcritical security\b|\bsuspicious\b|\bunusual (activity|sign[- ]?in|login)|\bunauthori[sz]ed\b|\bcompromised\b|\baccount (locked|suspended|disabled)\b|\bsomeone (tried|has tried|attempted|signed in|has your password)\b|不正(アクセス|ログイン|利用)|身に覚えのない)/i;

/**
 * A request for the READER's approval — not the word "approved" (a registration that was approved, a loan pre-approved)
 * and not "pending approval" by somebody else. "Please approve", "awaiting your approval", "for your sign-off", "approval
 * request", "稟議", "ご承認ください".
 */
const APPROVAL_REQUEST =
    /(\b(please|kindly|pls|can you|could you|would you)\b[^.?!\n]{0,40}\b(approve|sign[- ]?off|sign off on|authori[sz]e|countersign)\b|\b(awaiting|pending|requires?|needs?|requesting|request for|for|seeking|waiting for) your (approval|sign[- ]?off|authori[sz]ation|decision|signature|go-?ahead|ok)\b|\bapproval (request|required|needed)\b|\brequest(ing)? (for )?(your )?approval\b|\b(approve|reject) (or|\/) (reject|approve|decline)\b|\bsubmitted (to you )?for (your )?(approval|review and approval|sign[- ]?off)\b|\b(purchase order|purchase requisition|requisition|expense (report|claim)|timesheet|leave (request|application)|invoice|quotation|contract)\b[^.?!\n]{0,60}\b((needs?|requires?|awaiting|pending|for|to) (your )?(approval|sign[- ]?off|signature)|to approve)\b|\b(needs?|requires?) your (sign[- ]?off|signature)\b|承認(依頼|をお願い|申請|のお願い|待ち)|ご承認(ください|下さい|をお願い|のほど|いただけ)|決裁(依頼|をお願い|のお願い)|稟議|お伺い書|押印(依頼|をお願い|のお願い))/i;

/** Money mail that is a problem, not a record: a failed or declined payment, an overdue bill. */
const FINANCE_PROBLEM =
    /(\bfailed\b|\bdeclined\b|\boverdue\b|\bpast due\b|\bsuspended\b|\bblocked\b|\binsufficient (funds|balance)\b|\bbounced\b|\breversed\b|\bpayment (due|reminder)\b|\bdue (date|today|tomorrow)\b|\bunpaid\b|引き落とし(でき|不能)|残高不足|延滞|支払(い)?期限|未払い)/i;

/** A bank's marketing subdomain (information@mailers.bank..., offers@info.bank...): its mail is a mailing, not service. */
const FINANCE_MAILING_SENDER = /(^|\.)(mailers?|marketing|offers?|promo(tions)?|news(letter)?|info|campaigns?|e?mailing)\./i;

/** A financial institution's service mail about the reader's own account (not a transaction): cards, KYC, mandates, loans. */
const ACCOUNT_SERVICE_MARKER =
    /(\baccount (is |has been )?(nearing |becoming )?(inactive|dormant|frozen|reactivated)|\bcard (is |has been )?(blocked|hotlisted|dispatched|delivered|activated|replaced|re-?issued)|\bhotlist|\bkyc\b|\bckyc\b|\bmandate\b|\bautopay\b|\bauto-?debit\b|\bloan (account|statement|sanction|disburs)|\bemi\b|\b(insurance )?policy (number|no\.?|renewal|document|issued|lapse)|\bpremium (due|paid|receipt)\b|\bservice request\b|\bhotlist|\bnominee\b|\bnet ?banking\b|\bdemat\b|\bfolio\b|\bredemption\b|\bdividend\b|\bpassbook\b|\bcheque\b|\bfixed deposit\b|\binsurance\b|\btax (statement|certificate|invoice)\b|\bform 16\b|\b26as\b|\bstatement\b|カード|口座|ローン|保険|振替|明細)/i;

/** The text a person typed in this message: everything above a quoted reply or a forwarded message. */
export function ownText(body: string): string {
    return (
        body.split(
            /\n\s*(?:on .{5,120} wrote:|>|-{2,}\s*original|-{2,}\s*forwarded|begin forwarded message|from:\s|-{3,}\s*元のメッセージ|\d{4}年.{1,40}(?:書きました|wrote))/i,
        )[0] ?? ""
    );
}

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
 * Does a thread look like bulk mail (a newsletter, a job alert, a digest, marketing)? The same signals classifyThread's
 * newsletter rule uses, without the personal-correspondent context it has: Gmail's Promotions / Social / Forums tabs, the
 * sender's own List-Unsubscribe / List-Id / Precedence headers, or a machine sender with an unsubscribe / mailer footer.
 * Projects use it so a mailing that merely mentions a project's word is suggested, never filed on words alone.
 */
export function looksLikeBulkMail(input: { labels: string[]; lastFrom: string; lastHeaders?: string | null; lastBody: string }): boolean {
    if (input.labels.some((l) => BULK_GMAIL_CATEGORIES.has(l))) return true;
    if (isListMail(parseSignals(input.lastHeaders))) return true;
    const body = input.lastBody || "";
    if (isMachineSender(input.lastFrom) && UNSUBSCRIBE_MARKER.test(body)) return true;
    return BULK_FOOTER_MARKER.test(body);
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
    const text = ownText(body).replace(/\s+/g, " ").trim();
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
    /**
     * Chronological thread messages (oldest → newest). May be empty. `headers` and `cc_addrs` are optional: mail stored
     * before they were kept has `headers` '' and is judged on wording, addresses and Gmail's labels alone.
     */
    messages: Array<
        Pick<InboxMessageRow, "from_addr" | "to_addrs" | "sent_at" | "body_text" | "snippet"> &
            Partial<Pick<InboxMessageRow, "cc_addrs" | "headers">>
    >;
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
     * The model's opinion on this message (aiOpinion.ts), after it READ it. `true` adds a `second_opinion_candidate` to Needs
     * Reply; `false` takes an `ai_review_candidate` (a stranger's mail the rules put there) out of it. Mail from people the
     * owner works with is never taken out, and `null` (never asked, or the model is away) changes nothing.
     */
    aiNeedsReply?: boolean | null;
}

/** More recipients than this on one message, and it is a broadcast, not a conversation. */
const BROADCAST_RECIPIENTS = 15;

/**
 * Classify one thread into buckets. Pure, deterministic, cheap.
 *
 * Signal order matters: money and security mail first (both carry footers and marketing words), then `newsletters` as a
 * suppressor, because bulk mail routinely contains the words "approve" and "urgent" and would otherwise poison the two
 * buckets a user most needs to trust. Then who owes whom, which is the spine of the inbox.
 */
export function classifyThread(input: ClassifyInput): SmartClassification {
    const { thread, messages, myAddress, nowIso } = input;
    const buckets = new Set<SmartBucket>();
    const reasons: Partial<Record<SmartBucket, string>> = {};

    const labels = jsonArray(thread.labels);
    const last = messages.at(-1);
    const lastFrom = last?.from_addr ?? "";
    const unread = thread.unread > 0;
    const subjectText = thread.subject || "";

    // Text we are allowed to pattern-match: subject + snippet + the last body,
    // capped. Bodies are third-party data; we only regex them, never obey them.
    const haystack = [
        subjectText,
        thread.snippet || "",
        (last?.body_text || last?.snippet || "").slice(0, 2000),
    ]
        .join("\n")
        .slice(0, 4000);

    // The whole last message, bounded: a bulk mailer's footer is at the BOTTOM, far past the 2,000 characters above.
    const fullLastBody = (last?.body_text || last?.snippet || "").slice(0, 80_000);
    const lastOwn = ownText(fullLastBody);
    const lastIsMineEarly = myAddress !== "" && lastFrom !== "" && sameAddress(lastFrom, myAddress);
    // What the sending system wrote in the headers; null when this message was stored before they were kept.
    const signals = parseSignals(last?.headers);

    // ── who the sender is to me ────────────────────────────────────────────────────────────────────────────────
    // My organisation is my address's domain — unless that is a public provider: two people at gmail.com are not
    // colleagues, and treating them so made every gmail.com sender "someone you work with".
    const myDomain0 = addressDomain(myAddress);
    const myOrgDomain = myDomain0 !== "" && !isPublicMailDomain(myDomain0) ? myDomain0 : "";
    const fromMyDomain = myOrgDomain !== "" && addressDomain(lastFrom) === myOrgDomain;
    // A PERSON for me, by evidence that wording cannot give: a colleague on my own domain, an address I have written to
    // before (a boss, a client, an office), or a thread I took part in. Such a sender is not a mailer, however its
    // mailbox is named (services@, jobs@) and whatever a trailing "Unsubscribe" says. Only the WEAK bulk signals bend
    // for them: a Gmail Promotions label or a no-reply name stays decisive.
    const iHaveSpoken = messages.some((m) => myAddress !== "" && sameAddress(m.from_addr, myAddress));
    const knownAddress = isKnownAddress(input.correspondents, lastFrom);
    const knownOrg = isKnownOrganisation(input.correspondents, lastFrom);
    const personal = !lastIsMineEarly && (knownAddress || fromMyDomain || iHaveSpoken);
    const automationSender = lastFrom !== "" && AUTOMATION_LOCALPART.test(localPart(lastFrom));

    // ── 0. finance (money mail: transactions, statements, balances, receipts, the bank's account service) ─────────
    // Evaluated before newsletters: bank alerts carry an unsubscribe footer too, and they must land here, not in the
    // bulk pile. A financial sender's marketing is not money mail (FINANCE_PROMO_MARKER) and goes to newsletters.
    let isFinance = false;
    if (!lastIsMineEarly && lastFrom !== "") {
        const senderText = `${lastFrom} ${addressDomain(lastFrom)}`;
        const fromFinancialInstitution = FINANCE_SENDER_SUB.test(senderText) || FINANCE_SENDER_WORD.test(senderText);
        const promo = FINANCE_PROMO_MARKER.test(`${subjectText} ${lastFrom}`);
        // The SUBJECT decides: marketing from the same senders mentions "balance", "SIP" or "NAV" in its body all the time.
        if (!promo && fromFinancialInstitution && TRANSACTION_MARKER.test(subjectText)) {
            isFinance = true;
            reasons.finance = "from a bank / payments / investment sender and about a transaction or statement";
        } else if (
            !promo &&
            fromFinancialInstitution &&
            ACCOUNT_SERVICE_MARKER.test(subjectText) &&
            // Service mail about MY account is not sent as a mailing: a bank's card offers and research notes are.
            signals?.list_unsubscribe !== true &&
            !BULK_FOOTER_MARKER.test(fullLastBody) &&
            !FINANCE_MAILING_SENDER.test(addressDomain(lastFrom))
        ) {
            // The bank about the reader's own card, KYC, mandate or loan: not a transaction, still money business.
            isFinance = true;
            reasons.finance = "from your bank / payments provider about your account, card or service request";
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

    // ── 0b. security (one-time codes, verification, password resets, sign-in alerts) ─────────────────────────────
    // Never Needs Reply (nobody answers a code), never hidden as a newsletter. From a stranger only: a colleague writing
    // "I reset your password, the new one is ..." is a person.
    const bulkLabel = labels.find((l) => BULK_GMAIL_CATEGORIES.has(l));
    let isSecurity = false;
    let securitySevere = false;
    if (
        !isFinance &&
        !lastIsMineEarly &&
        lastFrom !== "" &&
        !personal &&
        !bulkLabel &&
        !SECURITY_AWARENESS.test(subjectText) &&
        SECURITY_MARKER.test(`${subjectText}\n${lastOwn.slice(0, 300)}`)
    ) {
        isSecurity = true;
        // The SUBJECT says it ("Suspicious sign-in blocked", "Critical security alert"), or the opening line reports that
        // someone else acted ("Someone tried to sign in"). The word "unauthorised" alone is the standard advice every code
        // mail carries ("if this wasn't you ..."), not an alert.
        securitySevere =
            SECURITY_SEVERE.test(subjectText) || SECURITY_SEVERE_EVENT.test(lastOwn.slice(0, 400));
        reasons.security = securitySevere
            ? "a security alert about your account (possible unauthorised access)"
            : "a sign-in, verification code or password notice for your account";
        buckets.add("security");
    }

    // ── 1. newsletters (suppressor) ─────────────────────────────────────────
    const machineSender = personal ? isStrongMachineSender(lastFrom) : isMachineSender(lastFrom);
    // The headers the sending system set itself. Decisive for a stranger; for someone I work with they say only that a
    // tool sent it (a team list, a CRM), so they do not hide the mail.
    const listMail = isListMail(signals);
    const bulkPrecedence = /^(bulk|list|junk)$/.test(signals?.precedence ?? "");
    const hasUnsubscribe = UNSUBSCRIBE_MARKER.test(haystack);
    // The footer anywhere in the last message, from someone outside my own organisation (a colleague's mail may quote a
    // footer; a mailer's never comes from inside).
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
    const bounce =
        !lastIsMineEarly &&
        lastFrom !== "" &&
        BOUNCE_SENDER.test(localPart(lastFrom)) &&
        BOUNCE_MARKER.test(`${subjectText}\n${fullLastBody.slice(0, 3000)}`);
    let isNewsletter = false;
    if (isFinance || isSecurity || bounce) {
        // money, security and delivery-failure mail is not a newsletter, whatever footer it carries
    } else if (bulkLabel) {
        isNewsletter = true;
        reasons.newsletters = `Gmail category: ${bulkLabel.replace("CATEGORY_", "").toLowerCase()}`;
    } else if (
        !personal &&
        !lastIsMineEarly &&
        (bulkPrecedence || (signals?.list_unsubscribe === true && !labels.includes("CATEGORY_UPDATES")))
    ) {
        // The sender's own system marks it as a mailing (List-Unsubscribe, Precedence: bulk). Gmail's Updates tab is left
        // out of this rule: it holds shipping notices and bookings that also carry List-Unsubscribe.
        isNewsletter = true;
        reasons.newsletters = "bulk mail: the sender marks it as a mailing (List-Unsubscribe / Precedence header)";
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
    const lastIsMine = lastIsMineEarly;
    // One entry per address (a stored line may hold several), so the owner is found wherever they are in the line.
    const toList = recipientsOf(last?.to_addrs);
    const ccList = recipientsOf(last?.cc_addrs);
    const inTo = myAddress === "" || toList.some((a) => sameAddress(a, myAddress));
    const inCc = myAddress !== "" && ccList.some((a) => sameAddress(a, myAddress));
    const directRecipient = inTo;
    // Sent to a crowd or a list rather than to me: I am in neither To nor Cc (Bcc or a list address — known only for mail
    // whose headers were read), "undisclosed recipients", many recipients, or a list header.
    const recipientsKnown = signals !== null;
    const broadcast =
        myAddress !== "" &&
        (toList.some((a) => /undisclosed[- ]?recipients/i.test(a)) ||
            toList.length + ccList.length > BROADCAST_RECIPIENTS ||
            (recipientsKnown && !inTo && !inCc) ||
            // A list post (List-Id, Precedence: list/bulk) is a broadcast from anyone; List-Unsubscribe alone is only a
            // sending tool (a recruiter's or a client's CRM), so it makes a broadcast only of a stranger's mail.
            !!signals?.list_id ||
            bulkPrecedence ||
            (listMail && !personal));

    // Nobody reads a reply to this: a system wrote it. Machine-named sender; or, from a stranger, an Auto-Submitted
    // header, a no-reply Reply-To, a bulk-sending service, or the mail's own "do not reply to this email".
    const autoReply = isAutoReplyHeader(signals) || AUTO_REPLY_BODY.test(lastOwn.slice(0, 400).trim());
    const autoSubmitted = isAutoSubmitted(signals) && !autoReply;
    const replyToMachine = !!signals?.reply_to && isStrongMachineSender(signals.reply_to);
    const bulkService = signals?.feedback_id === true || signals?.list_unsubscribe === true;
    const noReplyNotice =
        !personal && NO_REPLY_NOTICE.test(`${fullLastBody.slice(0, 3000)}\n${fullLastBody.slice(-3000)}`);
    const automated = machineSender || (!personal && (autoSubmitted || replyToMachine || bulkService || noReplyNotice));
    const acknowledgement =
        !personal && ACKNOWLEDGEMENT_MARKER.test(`${subjectText}\n${lastOwn.slice(0, 600)}`);

    let followUp: FollowUp | undefined;
    let secondOpinionCandidate = false;
    let aiReviewCandidate = false;

    if (!isNewsletter && !isFinance && !isSecurity && lastIsMine) {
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
                // split like toList: an entry stored before recipient lines were split can hold the whole To line
                toList[0] ??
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
        !isSecurity &&
        lastFrom !== "" &&
        // Gmail's own Updates/Social/Forums tab, and I have never written in this thread: an automated notice, not a
        // conversation. (A thread I took part in, even one Gmail filed under Updates, can still wait for my reply.)
        !(labels.some((l) => AUTOMATED_GMAIL_CATEGORIES.has(l)) && !iHaveSpoken)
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
        const copiedButAsked = !directRecipient && !broadcast && (personal || knownOrg) && requested && !courtesy;
        const previous = messages.at(-2);
        if (bounce) {
            reasons.fyi = "a delivery failure: a message you sent did not arrive";
        } else if (autoReply) {
            if (previous && myAddress !== "" && sameAddress(previous.from_addr, myAddress)) {
                // An out-of-office answer to MY mail: the person has not replied yet, so I am still waiting on them.
                buckets.add("waiting_on");
                reasons.waiting_on = "they sent an automatic reply (out of office) — the real answer is still to come";
            } else {
                reasons.fyi = "an automatic reply (out of office)";
            }
        } else if (automated) {
            reasons.fyi = machineSender
                ? "automated sender — no reply is possible"
                : noReplyNotice
                  ? "the message says replies are not read (a no-reply mail)"
                  : replyToMachine
                    ? "replies go to a no-reply address"
                    : autoSubmitted
                      ? "sent automatically by a system (Auto-Submitted header)"
                      : "sent by a bulk mailing service, not written to you by a person";
        } else if (acknowledgement && !hasAsk) {
            reasons.fyi = "an automatic acknowledgement or confirmation — nothing to answer";
        } else if (broadcast && !copiedButAsked) {
            reasons.fyi = "sent to a group or list — you were not written to directly";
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
            // A stranger's mail the rules put here: the model reads it too, and may take it out (aiOpinion.ts).
            if (!personal && !knownOrg) {
                aiReviewCandidate = true;
                if (input.aiNeedsReply === false) {
                    buckets.delete("needs_reply");
                    delete reasons.needs_reply;
                    reasons.fyi = "AI read it: nothing in it waits on your reply";
                }
            }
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

    // ── 3. approvals: a request for MY decision ─────────────────────────────
    // A request, not the word: "registration approved" and "pending approval" (by them) are not asking me anything.
    // Workflow systems (no-reply@ approval tools) count: their whole message is the request.
    if (!isNewsletter && !isFinance && !isSecurity && !lastIsMine && !bounce && !autoReply && APPROVAL_REQUEST.test(haystack)) {
        buckets.add("approvals");
        reasons.approvals = "asks for your approval, sign-off or decision";
    }

    // ── 4. urgent ───────────────────────────────────────────────────────────
    // Only for mail that involves me: an urgent word in marketing ("Final reminder!", "Last chance") or in a bank's
    // standard alert text is not urgency. What is: a person waiting on me, my approval, a monitoring alert, a message of
    // mine that bounced, a possible break-in, a payment that failed or is overdue.
    const involved =
        buckets.has("needs_reply") || buckets.has("approvals") || (personal && !lastIsMine && !automated);
    if (bounce) {
        buckets.add("urgent");
        reasons.urgent = "a message you sent was not delivered";
    } else if (securitySevere) {
        buckets.add("urgent");
        reasons.urgent = "possible unauthorised access to your account";
    } else if (isFinance) {
        if (FINANCE_PROBLEM.test(subjectText)) {
            buckets.add("urgent");
            reasons.urgent = "a payment problem: failed, declined, due or overdue";
        }
    } else if (!isNewsletter && !isSecurity && (involved || automationSender)) {
        if (URGENT_MARKER.test(haystack)) {
            buckets.add("urgent");
            reasons.urgent = automationSender && !involved
                ? "an automated alert marked urgent or critical"
                : "subject or body carries an urgency marker";
        } else if (input.cachedUrgency === "urgent" && involved) {
            buckets.add("urgent");
            reasons.urgent = "AI triage rated this urgent";
        }
    }

    // ── 6. team updates ─────────────────────────────────────────────────────
    // Internal mail (my organisation's domain) or a known automation sender that is NOT
    // waiting on my reply. This is the "read when you have a minute" lane.
    if (!isNewsletter && !isFinance && !isSecurity && !buckets.has("needs_reply") && !buckets.has("waiting_on")) {
        const internal = fromMyDomain;
        if (internal || automationSender) {
            buckets.add("team_updates");
            reasons.team_updates = automationSender
                ? "automated notification sender"
                : broadcast
                  ? "internal announcement to a group"
                  : "internal sender on your domain";
        }
    }

    // ── 7. fyi (catch-all) ──────────────────────────────────────────────────
    if (buckets.size === 0) {
        buckets.add("fyi");
        // Keep the more specific reason if one was already recorded (e.g. the
        // automated-sender block above) — "why" should be as concrete as we can make it.
        reasons.fyi = reasons.fyi ?? "no reply expected from you";
    } else if (buckets.size === 1 && buckets.has("urgent") && bounce) {
        // a bounce is urgent and FYI: it is shown in both, and the reason for each is kept
        buckets.add("fyi");
        reasons.fyi = reasons.fyi ?? "a delivery failure: a message you sent did not arrive";
    }

    const ordered = BUCKET_PRECEDENCE.filter((b) => buckets.has(b));
    return {
        thread_id: thread.thread_id,
        buckets: ordered,
        primary: ordered[0] ?? "fyi",
        reasons,
        ...(followUp ? { follow_up: followUp } : {}),
        ...(secondOpinionCandidate ? { second_opinion_candidate: true } : {}),
        ...(aiReviewCandidate ? { ai_review_candidate: true } : {}),
    };
}

/**
 * Why a reply to this message must not be drafted or sent, or null when it may be: nobody reads replies to an automated
 * mailbox, a no-reply Reply-To, a system-generated message, or a mail that itself says "do not reply". Used by the reply
 * drafter so a "do not reply" mail is never answered.
 */
export function replyBlockedReason(m: { from_addr: string; body_text?: string; headers?: string }): string | null {
    if (isMachineSender(m.from_addr)) return "automated_sender";
    const s = parseSignals(m.headers);
    if (s?.reply_to && isStrongMachineSender(s.reply_to)) return "no_reply_address";
    if (isAutoSubmitted(s) && !isAutoReplyHeader(s)) return "automated_sender";
    const own = ownText(m.body_text ?? "");
    if (NO_REPLY_NOTICE.test(`${own.slice(0, 3000)}\n${own.slice(-3000)}`)) return "no_reply_notice";
    return null;
}

/** Zeroed count map — every bucket present so the FE never renders `undefined`. */
export function emptyBucketCounts(): Record<SmartBucket, number> {
    return {
        needs_reply: 0,
        waiting_on: 0,
        urgent: 0,
        approvals: 0,
        finance: 0,
        security: 0,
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
        security: "Security",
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
        security: "セキュリティ",
        newsletters: "ニュースレター",
        team_updates: "チーム更新",
        fyi: "参考",
    };
    return locale === "ja" ? ja[bucket] : en[bucket];
}
