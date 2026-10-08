/**
 * actions/extract.ts — THE DETERMINISTIC EXTRACTION ENGINE (A3).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * This module is the reason the milestone does not need a model for most work.
 * Everything here is a PURE FUNCTION over text + an injected clock:
 *   "Please review before Friday."   → review, deadline = that Friday   (no LLM)
 *   "Can you approve the purchase?"  → approve                          (no LLM)
 *   "承認をお願いします"               → approve                          (no LLM)
 * Only genuinely compositional statements ("deploy after legal signs off and QA
 * confirms regression") fall through to actions/reasoning.ts.
 *
 * SINGLE SOURCE OF TRUTH FOR WORK INTENT
 * The approval / ask / review vocabularies live HERE and are imported by
 * lib/google/smartInbox.ts, so inbox bucketing and Action extraction can never
 * drift apart. Adding a phrase improves every connector and every surface at
 * once — that is the "do not duplicate action logic" requirement in code.
 *
 * NEVER INVENT
 * `detectDeadline` returns null unless a date was literally stated. There is no
 * "probably end of week" path. Every detector returns the VERBATIM matched span
 * so the resulting Action can quote its own proof.
 */
import type { ActionType } from "./types.ts";

/* ── vocabularies (bilingual by construction) ────────────────────────────────
   Exported because smartInbox.ts consumes them — one vocabulary, two consumers. */

/** Someone is asking for a decision/authorization. */
export const APPROVAL_MARKER =
    /(\bapprov(e|al|als|ed|ing)\b|\bsign[- ]?off\b|\bauthori[sz](e|ation)\b|\bpurchase order\b|\bP\.?O\.?\s?#|\brequisition\b|\bexpense report\b|\bawaiting your (approval|decision|sign)\b|\bdecision required\b|\bapproval required\b|承認|決裁|稟議|ご承認|お伺い書)/i;

/** Someone is asking for eyes on something. */
export const REVIEW_MARKER =
    /(\breview\b|\btake a look\b|\bhave a look\b|\blook over\b|\bfeedback on\b|\bcomments? on\b|\bcheck (this|the|it)\b|\bproofread\b|確認|レビュー|ご査収|目を通)/i;

/**
 * A direct ask aimed at the reader.
 *
 * Japanese business mail asks politely (〜をお願いいたします / お願い申し上げます / いただけますでしょうか /
 * いただけますと幸いです) and with a FULL-WIDTH ？. But よろしくお願いいたします closes nearly every Japanese
 * business email, the way "Best regards" does, so お願い directly after よろしく / 宜しく / 何卒 / どうぞ is a
 * closing, not an ask — matching it would put every Japanese email in Needs Reply.
 */
export const DIRECT_ASK_MARKER =
    /(\?|？|\bcould you\b|\bcan you\b|\bwould you\b|\bplease (confirm|review|advise|reply|respond|send|share|let me know|provide)\b|\blet me know\b|\bawaiting your\b|\bwaiting for your\b|\bany update\b|ご確認|ご返信|お知らせください|ご連絡ください|(?:いただけ|頂け)(?:ます|ません|ない)(?:でしょう)?か|(?:いただけ|頂け)(?:ます|れば|ると)と?幸い|(?<!よろしく|宜しく|何卒|どうぞ)お願い(?:します|いたします|致します|申し上げます)|ご教示|ご回答|ご返答|ご検討|お返事|お見積|見積(?:り|もり)?(?:依頼|をお願い))/i;

/** Someone wants time booked. */
export const SCHEDULE_MARKER =
    /(\bschedule (a|the|our)\b|\bset up a (call|meeting|time)\b|\bbook (a|some) time\b|\bcan we meet\b|\bare you (free|available)\b|\bfind a time\b|\bcatch up\b|打ち合わせ|ミーティング|日程|ご都合)/i;

/** Urgency, for deterministic priority. */
export const URGENT_MARKER =
    /(\burgent\b|\basap\b|\bimmediately\b|\bcritical\b|\bemergency\b|\boverdue\b|\bpast due\b|\bblocker\b|\bescalat(e|ion)\b|至急|大至急|緊急|本日中)/i;

/**
 * Compositional/conditional language: the work depends on other work. This is
 * the ONLY deterministic signal that justifies spending a model call, because
 * resolving "after X and once Y" genuinely requires reasoning, not matching.
 */
export const COMPOUND_MARKER =
    /(\bafter\b.{0,80}\b(and|then|once)\b|\bonce\b.{0,80}\b(and|then)\b|\bdepends? on\b|\bblocked (by|on)\b|\bprerequisite\b|\bin order to\b.{0,60}\bmust\b|\bfirst\b.{0,60}\bthen\b|してから|完了後|次第|条件)/i;

export interface DetectedSpan {
    /** The verbatim matched text — becomes the evidence quote. */
    quote: string;
}

/** Match and return the verbatim span, with a little surrounding context. */
function span(text: string, re: RegExp): DetectedSpan | null {
    const m = re.exec(text);
    if (!m || m.index === undefined) return null;
    // Widen to sentence-ish bounds so the quote reads as a real sentence rather
    // than a bare keyword — evidence a human can actually judge.
    const start = Math.max(0, text.lastIndexOf(".", m.index) + 1);
    const dot = text.indexOf(".", m.index + m[0].length);
    const end = dot === -1 ? Math.min(text.length, m.index + 200) : Math.min(dot + 1, text.length);
    const quote = text.slice(start, end).replace(/\s+/g, " ").trim();
    return { quote: quote || m[0] };
}

/* ── deadlines ───────────────────────────────────────────────────────────────
   Everything below resolves against an INJECTED `nowIso`. No Date.now() here —
   that is what makes "by Friday" reproducible in a test and in production. */

const WEEKDAYS: Record<string, number> = {
    sunday: 0, sun: 0, 日曜日: 0, 日曜: 0,
    monday: 1, mon: 1, 月曜日: 1, 月曜: 1,
    tuesday: 2, tue: 2, tues: 2, 火曜日: 2, 火曜: 2,
    wednesday: 3, wed: 3, 水曜日: 3, 水曜: 3,
    thursday: 4, thu: 4, thurs: 4, 木曜日: 4, 木曜: 4,
    friday: 5, fri: 5, 金曜日: 5, 金曜: 5,
    saturday: 6, sat: 6, 土曜日: 6, 土曜: 6,
};

const MONTHS: Record<string, number> = {
    jan: 0, january: 0, feb: 1, february: 1, mar: 2, march: 2, apr: 3, april: 3,
    may: 4, jun: 5, june: 5, jul: 6, july: 6, aug: 7, august: 7,
    sep: 8, sept: 8, september: 8, oct: 9, october: 9, nov: 10, november: 10,
    dec: 11, december: 11,
};

/** End of the given UTC day — a stated day means "by the close of that day". */
function endOfUtcDay(d: Date): string {
    return new Date(
        Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate(), 23, 59, 59, 0),
    ).toISOString();
}

export interface DetectedDeadline {
    /** ISO-8601, end of the stated day. */
    iso: string;
    /** The verbatim phrase that stated it. */
    quote: string;
}

/**
 * Find a STATED deadline. Returns null when the text states none — the caller
 * then leaves `deadline: null`. There is deliberately no fallback guess: an
 * invented deadline is the single most damaging thing this layer could produce.
 */
export function detectDeadline(text: string, nowIso: string): DetectedDeadline | null {
    if (!text) return null;
    const now = new Date(nowIso);
    if (Number.isNaN(now.getTime())) return null;

    // 1. Explicit ISO date — unambiguous, highest precedence.
    const iso = /\b(\d{4})-(\d{2})-(\d{2})\b/.exec(text);
    if (iso) {
        const d = new Date(Date.UTC(Number(iso[1]), Number(iso[2]) - 1, Number(iso[3])));
        if (!Number.isNaN(d.getTime())) {
            return { iso: endOfUtcDay(d), quote: matchQuote(text, iso.index, iso[0].length) };
        }
    }

    // 2. Japanese numeric date — 8月15日.
    const ja = /(\d{1,2})月(\d{1,2})日/.exec(text);
    if (ja) {
        const d = resolveMonthDay(now, Number(ja[1]) - 1, Number(ja[2]));
        if (d) return { iso: endOfUtcDay(d), quote: matchQuote(text, ja.index, ja[0].length) };
    }

    // 3. English month/day — "by Aug 15", "before 15 August".
    const md = /\b([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b/.exec(text);
    if (md && MONTHS[md[1]!.toLowerCase()] !== undefined) {
        const d = resolveMonthDay(now, MONTHS[md[1]!.toLowerCase()]!, Number(md[2]));
        if (d) return { iso: endOfUtcDay(d), quote: matchQuote(text, md.index, md[0].length) };
    }
    const dm = /\b(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,9})\b/.exec(text);
    if (dm && MONTHS[dm[2]!.toLowerCase()] !== undefined) {
        const d = resolveMonthDay(now, MONTHS[dm[2]!.toLowerCase()]!, Number(dm[1]));
        if (d) return { iso: endOfUtcDay(d), quote: matchQuote(text, dm.index, dm[0].length) };
    }

    // 4. Today / EOD.
    const today = /(\btoday\b|\bEOD\b|\bend of (the )?day\b|本日中|今日中)/i.exec(text);
    if (today) {
        return { iso: endOfUtcDay(now), quote: matchQuote(text, today.index, today[0].length) };
    }

    // 5. Tomorrow.
    const tomorrow = /(\btomorrow\b|明日|翌日)/i.exec(text);
    if (tomorrow) {
        const d = new Date(now.getTime() + 86_400_000);
        return { iso: endOfUtcDay(d), quote: matchQuote(text, tomorrow.index, tomorrow[0].length) };
    }

    // 6. Named weekday — "before Friday", "金曜日まで". The next occurrence,
    //    treating the named day as today when it IS today (the common reading).
    const wd =
        /\b(?:by|before|due|until|on)\s+(sunday|monday|tuesday|wednesday|thursday|friday|saturday|sun|mon|tue|tues|wed|thu|thurs|fri|sat)\b/i.exec(
            text,
        ) ?? /(日曜日|月曜日|火曜日|水曜日|木曜日|金曜日|土曜日|日曜|月曜|火曜|水曜|木曜|金曜|土曜)(?:まで|中)/.exec(text);
    if (wd) {
        const name = (wd[1] ?? "").toLowerCase();
        const target = WEEKDAYS[name];
        if (target !== undefined) {
            const delta = (target - now.getUTCDay() + 7) % 7;
            const d = new Date(now.getTime() + delta * 86_400_000);
            return { iso: endOfUtcDay(d), quote: matchQuote(text, wd.index, wd[0].length) };
        }
    }

    // 7. "within N days" / "N日以内".
    const within = /\bwithin\s+(\d{1,2})\s+days?\b/i.exec(text) ?? /(\d{1,2})日以内/.exec(text);
    if (within) {
        const n = Number(within[1]);
        if (Number.isFinite(n) && n > 0 && n <= 90) {
            const d = new Date(now.getTime() + n * 86_400_000);
            return { iso: endOfUtcDay(d), quote: matchQuote(text, within.index, within[0].length) };
        }
    }

    return null;
}

/** Resolve a month/day against now, rolling to next year only when already past. */
function resolveMonthDay(now: Date, month: number, day: number): Date | null {
    if (month < 0 || month > 11 || day < 1 || day > 31) return null;
    let d = new Date(Date.UTC(now.getUTCFullYear(), month, day));
    if (d.getUTCMonth() !== month) return null; // e.g. Feb 30
    // A stated date that already passed this year means next year's — but only
    // when it is clearly behind us, not merely earlier today.
    if (d.getTime() < now.getTime() - 86_400_000) {
        d = new Date(Date.UTC(now.getUTCFullYear() + 1, month, day));
    }
    return d;
}

/** Pull a readable quote around a match index. */
function matchQuote(text: string, index: number, length: number): string {
    const start = Math.max(0, index - 60);
    const end = Math.min(text.length, index + length + 60);
    return text.slice(start, end).replace(/\s+/g, " ").trim();
}

/* ── work-intent classification ──────────────────────────────────────────── */

export interface DetectedIntent {
    action_type: ActionType;
    /** The concrete signal, for `Action.reasoning`. */
    reasoning: string;
    quote: string;
}

/**
 * Classify the work a piece of text asks for. Ordered by specificity: an
 * approval request is more specific than "someone asked something", so approval
 * wins. Returns null when the text asks for nothing actionable — that is a
 * legitimate and common answer, and it is why most mail produces no Action.
 */
export function detectIntent(text: string): DetectedIntent | null {
    if (!text || !text.trim()) return null;

    const approve = span(text, APPROVAL_MARKER);
    if (approve) {
        return {
            action_type: "approve",
            reasoning: "the message asks for an approval or sign-off",
            quote: approve.quote,
        };
    }
    const review = span(text, REVIEW_MARKER);
    if (review) {
        return {
            action_type: "review",
            reasoning: "the message asks you to review something",
            quote: review.quote,
        };
    }
    const schedule = span(text, SCHEDULE_MARKER);
    if (schedule) {
        return {
            action_type: "schedule",
            reasoning: "the message proposes meeting or asks for a time",
            quote: schedule.quote,
        };
    }
    const ask = span(text, DIRECT_ASK_MARKER);
    if (ask) {
        return {
            action_type: "reply",
            reasoning: "the message contains a direct question or request",
            quote: ask.quote,
        };
    }
    return null;
}

/**
 * True when the text is compositional enough that deterministic rules would
 * under-serve it — the ONLY gate that permits a model call. Requires BOTH a
 * dependency phrase and enough substance to be worth the latency, so a short
 * "please review after lunch" never triggers inference.
 */
export function needsReasoning(text: string): boolean {
    if (!text) return false;
    const trimmed = text.trim();
    if (trimmed.length < 80) return false;
    return COMPOUND_MARKER.test(trimmed);
}

/** Deterministic priority. Urgency wording and deadline proximity only. */
export function computePriority(
    text: string,
    deadlineIso: string | null,
    nowIso: string,
): ActionPriorityResult {
    if (URGENT_MARKER.test(text)) {
        return { priority: "urgent", reason: "the message uses urgent wording" };
    }
    if (deadlineIso) {
        const ms = Date.parse(deadlineIso) - Date.parse(nowIso);
        if (Number.isFinite(ms)) {
            if (ms < 0) return { priority: "urgent", reason: "the stated deadline has passed" };
            if (ms <= 2 * 86_400_000) {
                return { priority: "high", reason: "the stated deadline is within two days" };
            }
            if (ms <= 7 * 86_400_000) {
                return { priority: "normal", reason: "the stated deadline is this week" };
            }
            return { priority: "low", reason: "the stated deadline is more than a week away" };
        }
    }
    return { priority: "normal", reason: "no urgency wording and no stated deadline" };
}

export interface ActionPriorityResult {
    priority: import("./types.ts").ActionPriority;
    reason: string;
}
