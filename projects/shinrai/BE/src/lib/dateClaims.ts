/**
 * dateClaims.ts — a deterministic check of the ANSWER: a day called "today", "tomorrow" or "yesterday" (今日 / 本日 /
 * 明日 / 昨日) that its own date contradicts.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * 2026-11-25: every input was right — today's date at the top of the sources, each mail's sent day and age, and the
 * day its own "today" meant written beside the word — and the 9B model still answered "Your tndrr interview is today,
 * Sunday 22 November" on Wednesday 25 November (2 of 3 runs). More input does not fix a comparison the model gets
 * wrong; this reads the answer and, when a relative day and an explicit date in it disagree, adds one line under it.
 *
 * Built to leave correct answers alone: words inside quotes (a mail's subject) and negated ones ("not today") are not
 * claims; a date written right beside the word belongs to it ("today, Sunday 22 Nov" — wrong; "today is Wednesday 25
 * Nov" — right); otherwise the nearest date in the same sentence counts, or in a neighbouring sentence about the same
 * thing (a shared word). The answer itself is never rewritten.
 */

import { relativeDayMentions } from "./relativeDates.ts";

export interface DateClaim {
    /** The word as the answer used it ("today", "本日" …). */
    word: string;
    /** The date the answer tied to it, YYYY-MM-DD. */
    date: string;
    /** That date minus today, in days (the user's zone). */
    days: number;
    /** What the word means: 0 today, 1 tomorrow, -1 yesterday. */
    meant: number;
}

const DAY = 86_400_000;

const MONTHS: Record<string, number> = {
    january: 1, jan: 1, february: 2, feb: 2, march: 3, mar: 3, april: 4, apr: 4, may: 5, june: 6, jun: 6, july: 7, jul: 7,
    august: 8, aug: 8, september: 9, sept: 9, sep: 9, october: 10, oct: 10, november: 11, nov: 11, december: 12, dec: 12,
};
const MONTH = "(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sept|sep|oct|nov|dec)\\.?";
const DAYNUM = "(\\d{1,2})(?:st|nd|rd|th)?";
const WEEKDAY = "(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day,?\\s+)?";

type Ymd = { y?: number; mo: number; d: number };
const DATE_FORMS: { re: RegExp; get: (m: RegExpExecArray) => Ymd | null }[] = [
    { re: /\b(\d{4})-(\d{2})-(\d{2})\b/g, get: (m) => ({ y: +m[1]!, mo: +m[2]!, d: +m[3]! }) },
    {
        re: new RegExp(`\\b${WEEKDAY}${DAYNUM}\\s+${MONTH}(?:,?\\s+(\\d{4}))?\\b`, "gi"),
        get: (m) => ({ d: +m[1]!, mo: MONTHS[m[2]!.toLowerCase()] ?? 0, ...(m[3] ? { y: +m[3] } : {}) }),
    },
    {
        re: new RegExp(`\\b${WEEKDAY}${MONTH}\\s+${DAYNUM}(?:,?\\s+(\\d{4}))?\\b`, "gi"),
        get: (m) => ({ mo: MONTHS[m[1]!.toLowerCase()] ?? 0, d: +m[2]!, ...(m[3] ? { y: +m[3] } : {}) }),
    },
    { re: /(?:(\d{4})年)?(\d{1,2})月(\d{1,2})日/g, get: (m) => ({ mo: +m[2]!, d: +m[3]!, ...(m[1] ? { y: +m[1] } : {}) }) },
];

const CLAIM = /\b(today|tonight|tomorrow|yesterday)\b|今日|本日|今夜|明日|昨日/gi;
const MEANS: Record<string, number> = { today: 0, tonight: 0, tomorrow: 1, yesterday: -1, 今日: 0, 本日: 0, 今夜: 0, 明日: 1, 昨日: -1 };
const SENTENCE_END = /[.!?。\n]/;
const STOP = new Set([
    "your", "with", "this", "that", "from", "have", "will", "been", "were", "they", "them", "there", "their", "what",
    "when", "which", "about", "since", "scheduled", "today", "tonight", "tomorrow", "yesterday", "days", "ago",
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", ...Object.keys(MONTHS),
]);

function dayKey(ms: number, zone: string): string {
    return new Intl.DateTimeFormat("en-CA", { timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date(ms));
}

function keyOf(y: number, mo: number, d: number): string | null {
    const ms = Date.UTC(y, mo - 1, d);
    const back = new Date(ms);
    if (back.getUTCMonth() !== mo - 1 || back.getUTCDate() !== d) return null; // 31 November and the like
    return back.toISOString().slice(0, 10);
}

/** Date mentions in the answer, with where they sit. A date with no year takes the year that puts it nearest today. */
function dateMentions(text: string, today: string): { start: number; end: number; key: string }[] {
    const t = Date.parse(`${today}T00:00:00Z`);
    const y0 = +today.slice(0, 4);
    const found: { start: number; end: number; key: string }[] = [];
    for (const form of DATE_FORMS) {
        form.re.lastIndex = 0;
        for (let m = form.re.exec(text); m !== null; m = form.re.exec(text)) {
            const ymd = form.get(m);
            if (!ymd || ymd.mo < 1 || ymd.mo > 12) continue;
            const candidates = ymd.y !== undefined ? [ymd.y] : [y0 - 1, y0, y0 + 1];
            let best: string | null = null;
            for (const y of candidates) {
                const k = keyOf(y, ymd.mo, ymd.d);
                if (k && (best === null || Math.abs(Date.parse(`${k}T00:00:00Z`) - t) < Math.abs(Date.parse(`${best}T00:00:00Z`) - t))) best = k;
            }
            if (best === null) continue;
            const start = m.index;
            const end = m.index + m[0].length;
            if (found.some((f) => start < f.end && f.start < end)) continue; // one span, one date
            found.push({ start, end, key: best });
        }
    }
    return found.sort((a, b) => a.start - b.start);
}

/**
 * Each explicit date in `text` followed by how far it is from today: "16th November 2026 [= 9 days ago]". For text a
 * model summarises (the project status note): a date written only inside a mail could not be placed, and a meeting of
 * the 16th was offered on the 25th as "confirm attendance" (2026-11-25). A date with no year takes the year nearest
 * `ref` — the day the text was written — not today.
 */
export function markDatesInText(text: string, now: Date, zone: string, ref?: Date): string {
    const today = dayKey(now.getTime(), zone);
    const refKey = ref && !Number.isNaN(ref.getTime()) ? dayKey(ref.getTime(), zone) : today;
    const t0 = Date.parse(`${today}T00:00:00Z`);
    let out = text;
    for (const m of dateMentions(text, refKey).reverse()) {
        const n = Math.round((Date.parse(`${m.key}T00:00:00Z`) - t0) / DAY);
        const rel = n === 0 ? "today" : n === -1 ? "yesterday" : n === 1 ? "tomorrow" : n < 0 ? `${-n} days ago` : `in ${n} days`;
        out = `${out.slice(0, m.end)} [= ${rel}]${out.slice(m.end)}`;
    }
    return out;
}

/** Spans inside double quotes, “ ”, or 「 」 — the answer quoting a mail, not speaking for itself. */
function quotedSpans(text: string): [number, number][] {
    const spans: [number, number][] = [];
    for (const re of [/"[^"\n]*"/g, /“[^”\n]*”/g, /「[^」\n]*」/g]) {
        for (const m of text.matchAll(re)) spans.push([m.index ?? 0, (m.index ?? 0) + m[0].length]);
    }
    return spans;
}

function sentenceBounds(text: string): [number, number][] {
    const out: [number, number][] = [];
    let start = 0;
    for (const m of text.matchAll(/[.!?。]+(?=\s|$)|\n+/g)) {
        const end = (m.index ?? 0) + m[0].length;
        // A blank line between two sentences is not a sentence of its own: they stay neighbours.
        if (text.slice(start, end).trim() !== "") out.push([start, end]);
        start = end;
    }
    if (text.slice(start).trim() !== "") out.push([start, text.length]);
    return out;
}

function contentWords(s: string): Set<string> {
    return new Set((s.toLowerCase().match(/[a-z]{4,}/g) ?? []).filter((w) => !STOP.has(w)));
}

/** A gap a date can sit across and still belong to the word beside it. */
function joins(gap: string, max: number): boolean {
    const g = gap.replace(/\b[ap]\.m\./gi, "").replace(/\d+:\d{2}/g, "");
    CLAIM.lastIndex = 0;
    return gap.length <= max && !SENTENCE_END.test(g) && !CLAIM.test(gap);
}

/** The answer's relative days whose own date says otherwise. */
export function checkRelativeDateClaims(answer: string, now: Date, zone: string): DateClaim[] {
    return analyse(answer, now, zone).issues;
}

type Claim = { start: number; end: number; word: string; meant: number };

function analyse(answer: string, now: Date, zone: string) {
    const today = dayKey(now.getTime(), zone);
    const t0 = Date.parse(`${today}T00:00:00Z`);
    const dates = dateMentions(answer, today);
    const quotes = quotedSpans(answer);
    const sentences = sentenceBounds(answer);
    const lines: [number, number][] = [];
    for (let at = 0; at <= answer.length; ) {
        const nl = answer.indexOf("\n", at);
        const end = nl < 0 ? answer.length : nl;
        lines.push([at, end]);
        at = end + 1;
    }

    const claims: Claim[] = [];
    CLAIM.lastIndex = 0;
    for (let m = CLAIM.exec(answer); m !== null; m = CLAIM.exec(answer)) {
        const start = m.index;
        const end = start + m[0].length;
        const word = /^[\x00-\x7f]+$/.test(m[0]) ? m[0].toLowerCase() : m[0];
        const meant = MEANS[word];
        if (meant === undefined) continue;
        const line = lines.find(([a, b]) => start >= a && start <= b);
        if (line && /^\s*>/.test(answer.slice(line[0], line[1]))) continue; // a quoted block (or this check's own note)
        if (quotes.some(([a, b]) => start > a && end < b)) continue;
        if (/\b(?:not|isn['’]t|wasn['’]t|never)[\s*_]*$/i.test(answer.slice(Math.max(0, start - 12), start))) continue;
        if (/^(?:では|じゃ)な/.test(answer.slice(end, end + 4))) continue;
        claims.push({ start, end, word, meant });
    }

    // A date written right beside a word belongs to that word; it is then no one else's.
    const owner = new Map<number, number>(); // date index -> claim index
    const attached = new Map<number, number>(); // claim index -> date index
    claims.forEach((c, ci) => {
        const after = dates.findIndex((d, di) => !owner.has(di) && d.start >= c.end && joins(answer.slice(c.end, d.start), 25));
        const before = after >= 0 ? -1 : dates.findIndex((d, di) => !owner.has(di) && d.end <= c.start && joins(answer.slice(d.end, c.start), 15));
        const di = after >= 0 ? after : before;
        if (di >= 0) {
            owner.set(di, ci);
            attached.set(ci, di);
        }
    });

    const sentenceOf = (pos: number) => sentences.findIndex(([a, b]) => pos >= a && pos < b);
    const out: DateClaim[] = [];
    claims.forEach((c, ci) => {
        let di = attached.get(ci);
        if (di === undefined) {
            const si = sentenceOf(c.start);
            const free = dates.map((d, i) => ({ d, i })).filter(({ i }) => !owner.has(i));
            const same = free.filter(({ d }) => sentenceOf(d.start) === si);
            if (same.length) {
                di = same.sort((x, y) => Math.abs(x.d.start - c.start) - Math.abs(y.d.start - c.start))[0]!.i;
            } else if (si >= 0) {
                // A neighbouring sentence only when it is about the same thing ("…interview is today." / "Your interview
                // is scheduled for Sunday, 22 November").
                const mine = contentWords(answer.slice(...sentences[si]!));
                const near = free
                    .filter(({ d }) => Math.abs(sentenceOf(d.start) - si) === 1)
                    .filter(({ d }) => {
                        const theirs = contentWords(answer.slice(...sentences[sentenceOf(d.start)]!));
                        return [...mine].some((w) => theirs.has(w));
                    })
                    .sort((x, y) => Math.abs(x.d.start - c.start) - Math.abs(y.d.start - c.start));
                if (near.length) di = near[0]!.i;
            }
        }
        if (di === undefined) return;
        const key = dates[di]!.key;
        const days = Math.round((Date.parse(`${key}T00:00:00Z`) - t0) / DAY);
        if (days === c.meant) return;
        if (out.some((o) => o.date === key && o.meant === c.meant)) return;
        out.push({ word: c.word, date: key, days, meant: c.meant });
    });
    return { today, t0, claims, attached, dates, issues: out };
}

/** A cited source whose own "today" / "tomorrow" meant another day than the answer gives it. */
export interface SourceDateClaim {
    ref: number;
    /** The word as the source used it. */
    word: string;
    /** The day it meant (YYYY-MM-DD) and that day minus today. */
    date: string;
    days: number;
    meant: number;
}

/**
 * An answer that uses "today" / "tomorrow" as the source did, for the source's day. Live 2026-11-25, run 3: "Yes, your
 * tndrr interview is today, Wednesday, 25 November 2026" citing [1] — right by its own date, wrong by its source, whose
 * "today" was Sunday 22 November. Only claims the answer makes itself (not negated, not quoted, not "today is <date>"),
 * and only sources it cites with [n].
 */
export function sourceDateClaims(answer: string, now: Date, zone: string, textByRef: Record<number, string>): SourceDateClaim[] {
    const a = analyse(answer, now, zone);
    const asserted = a.claims.filter((c, ci) => {
        const di = a.attached.get(ci);
        const definitional = di !== undefined && a.dates[di]!.key === a.today && /^[\s*_]*(?:['’]s date\s+)?(?:is|was|は)/i.test(answer.slice(c.end, c.end + 14));
        return !definitional;
    });
    if (asserted.length === 0) return [];
    const cited = new Set<number>();
    for (const m of answer.matchAll(/\[(\d{1,3}(?:\s*[,，、]\s*\d{1,3})*)\]/g)) {
        for (const n of m[1]!.split(/[,，、]/)) cited.add(Number(n.trim()));
    }
    const out: SourceDateClaim[] = [];
    for (const ref of [...cited].sort((x, y) => x - y)) {
        const text = textByRef[ref];
        if (!text) continue;
        for (const m of relativeDayMentions(text, zone)) {
            if (!asserted.some((c) => c.meant === m.meant)) continue;
            const days = Math.round((Date.parse(`${m.day}T00:00:00Z`) - a.t0) / DAY);
            if (days === m.meant) continue; // the source's "today" is today: the answer agrees with it
            if (out.some((o) => o.ref === ref && o.date === m.day)) continue;
            if (a.issues.some((i) => i.date === m.day && i.meant === m.meant)) continue; // already said
            out.push({ ref, word: m.word, date: m.day, days, meant: m.meant });
        }
    }
    return out;
}

const JA_WEEKDAY = ["日", "月", "火", "水", "木", "金", "土"];

function enDay(key: string, withYear: boolean): string {
    const parts = Object.fromEntries(
        new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", weekday: "long", day: "numeric", month: "short", ...(withYear ? { year: "numeric" } : {}) })
            .formatToParts(new Date(`${key}T12:00:00Z`))
            .map((p) => [p.type, p.value]),
    );
    return `${parts.weekday}, ${parts.day} ${parts.month}${withYear ? ` ${parts.year}` : ""}`;
}

function jaDay(key: string, withYear: boolean): string {
    const d = new Date(`${key}T12:00:00Z`);
    return `${withYear ? `${d.getUTCFullYear()}年` : ""}${d.getUTCMonth() + 1}月${d.getUTCDate()}日（${JA_WEEKDAY[d.getUTCDay()]}）`;
}

/** One line saying what today is and how far each contradicted date was; null when there is nothing to say. */
export function dateCheckNote(claims: DateClaim[], now: Date, zone: string, answer: string, fromSources: SourceDateClaim[] = []): string | null {
    if (claims.length === 0 && fromSources.length === 0) return null;
    const today = dayKey(now.getTime(), zone);
    const ja = (answer.match(/[぀-ヿ一-鿿]/g) ?? []).length > (answer.match(/[A-Za-z]/g) ?? []).length;
    if (ja) {
        const word = (n: number) => (n === 0 ? "今日" : n === 1 ? "明日" : "昨日");
        const when = (d: number) => (d === 0 ? "今日" : d === -1 ? "昨日" : d === 1 ? "明日" : d < 0 ? `${-d}日前` : `${d}日後`);
        const parts = claims.map((c) => `${jaDay(c.date, false)}は${when(c.days)}で、${word(c.meant)}ではありません。`);
        for (const s of fromSources) {
            const base = s.meant === 0 ? "送信日の" : s.meant === 1 ? "送信日の翌日、" : "送信日の前日、";
            parts.push(`出典[${s.ref}]の「${s.word}」は${base}${jaDay(s.date, false)}のことで、${when(s.days)}です。`);
        }
        return `**日付の確認：** 今日は${jaDay(today, true)}です。${parts.join("")}`;
    }
    const word = (n: number) => (n === 0 ? "today" : n === 1 ? "tomorrow" : "yesterday");
    const parts = claims.map((c) => {
        const when = c.days === 0 ? "is today" : c.days === -1 ? "was yesterday" : c.days === 1 ? "is tomorrow" : c.days < 0 ? `was ${-c.days} days ago` : `is in ${c.days} days`;
        return `${enDay(c.date, false)} ${when}, not ${word(c.meant)}.`;
    });
    for (const s of fromSources) {
        const ago = s.days === 0 ? "today" : s.days === -1 ? "yesterday" : s.days === 1 ? "tomorrow" : s.days < 0 ? `${-s.days} days ago` : `in ${s.days} days`;
        const base = s.meant === 0 ? "the day it was sent" : s.meant === 1 ? "the day after it was sent" : "the day before it was sent";
        parts.push(`The "${/^[\x00-\x7f]+$/.test(s.word) ? s.word.toLowerCase() : s.word}" in source [${s.ref}] means ${base}, ${enDay(s.date, false)} — ${ago}.`);
    }
    return `**Date check:** today is ${enDay(today, true)}. ${parts.join(" ")}`;
}

/**
 * The answer, with the date check under it when a relative day contradicts its own date — or, given the turn's sources,
 * the day a cited mail's own "today" meant. Added once.
 */
export function withDateCheck(answer: string, now: Date, zone: string, sources?: { textByRef?: Record<number, string> }): string {
    if (/\*\*(?:Date check:|日付の確認：)\*\*/.test(answer)) return answer;
    const fromSources = sources?.textByRef ? sourceDateClaims(answer, now, zone, sources.textByRef) : [];
    const note = dateCheckNote(checkRelativeDateClaims(answer, now, zone), now, zone, answer, fromSources);
    return note ? `${answer}\n\n> ${note}` : answer;
}
