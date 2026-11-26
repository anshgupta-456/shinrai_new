/**
 * relativeDates.ts — an email's "today" is the day it was sent, and the model is GIVEN that day, not asked to work it out.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Mail reaches the model with its sent time as a UTC timestamp ("Date: 2026-11-22T06:04:26.000Z"), and a mail sent on
 * the 22nd that says "your interview today at 3:00 PM" was answered on the 24th as "Today, 24 November, 3:00 PM"
 * (2026-11-24). The same rule as the clock line and the local calendar times (AGENTS.md 2026-11-17): a model must be
 * given local dates, not asked to compute them. So every email Date line the Assistant reads says, in the user's zone,
 * which day that was and how long ago — and the instructions say what "today" inside a message means.
 */

/** The user's zone: SHINRAI_DEFAULT_TZ (the gateway is given the same), else this machine's. Read when used. */
export function userTimeZone(): string {
    const configured = process.env.SHINRAI_DEFAULT_TZ?.trim();
    if (configured) {
        try {
            new Intl.DateTimeFormat("en-US", { timeZone: configured });
            return configured;
        } catch {
            /* not a zone: fall back */
        }
    }
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
}

function dayKey(d: Date, zone: string): string {
    return new Intl.DateTimeFormat("en-CA", { timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit" }).format(d);
}

/** Whole calendar days from `then` to `now`, counted in `zone` (not 24-hour periods). */
export function daysBefore(then: Date, now: Date, zone: string): number {
    const a = Date.parse(`${dayKey(then, zone)}T00:00:00Z`);
    const b = Date.parse(`${dayKey(now, zone)}T00:00:00Z`);
    return Math.round((b - a) / 86_400_000);
}

/** "Sunday, 22 Nov 2026, 11:34 — 2 days before today" in `zone`. */
export function describeSent(iso: string, now: Date, zone: string): string | null {
    const t = Date.parse(iso);
    if (Number.isNaN(t)) return null;
    const d = new Date(t);
    const when = new Intl.DateTimeFormat("en-GB", {
        timeZone: zone,
        weekday: "long",
        day: "numeric",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
        hour12: false,
    }).format(d);
    const n = daysBefore(d, now, zone);
    const rel = n === 0 ? "today" : n === 1 ? "yesterday" : n > 1 ? `${n} days before today` : n === -1 ? "tomorrow" : `${-n} days after today`;
    return `${when} — ${rel}`;
}

/** "Wednesday, 25 Nov 2026" — today in `zone`. */
export function describeToday(now: Date, zone: string): string {
    return new Intl.DateTimeFormat("en-GB", { timeZone: zone, weekday: "long", day: "numeric", month: "short", year: "numeric" }).format(now);
}

const EMAIL_DATE_LINE = /\bDate: (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2}))/g;

/** Words a message uses for days relative to when it was sent (EN and JA). */
const RELATIVE_DAY_WORDS = /\b(?:today|tonight|tomorrow|yesterday|this (?:morning|afternoon|evening))\b|今日|本日|今夜|明日|昨日/i;

const RELATIVE_DAY_WORD = /\b(?:today|tonight|tomorrow|yesterday|this (?:morning|afternoon|evening))\b|今日|本日|今夜|明日|昨日/gi;
const WORD_DAYS: Record<string, number> = {
    today: 0, tonight: 0, "this morning": 0, "this afternoon": 0, "this evening": 0, tomorrow: 1, yesterday: -1,
    今日: 0, 本日: 0, 今夜: 0, 明日: 1, 昨日: -1,
};

/** "Sunday, 22 Nov" for a YYYY-MM-DD day. */
function shortDay(key: string): string {
    const parts = Object.fromEntries(
        new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", weekday: "long", day: "numeric", month: "short" })
            .formatToParts(new Date(`${key}T12:00:00Z`))
            .map((p) => [p.type, p.value]),
    );
    return `${parts.weekday}, ${parts.day} ${parts.month}`;
}

/** A relative day in a message, where it is, and the day it meant (YYYY-MM-DD, the user's zone). */
export type RelativeDayMention = { at: number; word: string; meant: number; day: string };

/**
 * Each "today", "tomorrow", 本日 … in an email excerpt with the day it meant, counted from its own message's Date line
 * (the nearest one above it; the subject and anything above the first Date line count from the first). A quoted line
 * ("> …") belongs to an older message and is skipped. No Date line: nothing to count from, nothing returned. Used to
 * write the day beside the word (below) and to check an answer against what its cited mail meant (dateClaims.ts).
 */
export function relativeDayMentions(text: string, zone: string): RelativeDayMention[] {
    const dates = [...text.matchAll(EMAIL_DATE_LINE)].map((m) => ({ at: m.index ?? 0, iso: m[1]! }));
    if (dates.length === 0) return [];
    const out: RelativeDayMention[] = [];
    let pos = 0;
    for (const line of text.split(/(?<=\n)/)) {
        const start = pos;
        pos += line.length;
        if (/^\s*>/.test(line)) continue;
        for (const m of line.matchAll(RELATIVE_DAY_WORD)) {
            const at = start + (m.index ?? 0);
            const meant = WORD_DAYS[m[0].toLowerCase().replace(/\s+/g, " ")] ?? WORD_DAYS[m[0]];
            if (meant === undefined) continue;
            let owner = dates[0]!;
            for (const d of dates) if (d.at < at) owner = d;
            const sent = dayKey(new Date(Date.parse(owner.iso)), zone);
            const day = new Date(Date.parse(`${sent}T12:00:00Z`) + meant * 86_400_000).toISOString().slice(0, 10);
            out.push({ at, word: m[0], meant, day });
        }
    }
    return out;
}

/**
 * Each "today", "tomorrow", 本日 … followed by the day it meant. Three live runs on 2026-11-25 still called a
 * three-day-old "your interview today" today with the day stated on the Date line; the day now sits next to the word.
 */
function annotateRelativeDays(text: string, zone: string): string {
    let out = text;
    for (const m of relativeDayMentions(text, zone).reverse()) {
        const end = m.at + m.word.length;
        const tag = /^[\x00-\x7f]+$/.test(m.word) ? ` [= ${shortDay(m.day)}]` : `[= ${shortDay(m.day)}]`;
        out = out.slice(0, end) + tag + out.slice(end);
    }
    return out;
}

/** The day `days` after the day `iso` falls on in `zone`: "Monday, 23 Nov 2026". */
function sentDayPlus(iso: string, days: number, zone: string): string {
    const key = dayKey(new Date(Date.parse(iso)), zone);
    return describeToday(new Date(Date.parse(`${key}T12:00:00Z`) + days * 86_400_000), "UTC");
}

/**
 * Every "Date: <ISO>" in an email excerpt, written as the user's day, weekday and how long ago. When the excerpt says
 * "today", "tomorrow" (or 本日, 明日 …), the line also names the days those words meant when it was sent: told only
 * "Sunday 22 Nov — 3 days before today", the model still answered "your interview is today" from the subject
 * (2026-11-25). Other text unchanged.
 */
export function localizeEmailDates(text: string, now: Date, zone: string): string {
    const relative = RELATIVE_DAY_WORDS.test(text);
    const annotated = relative ? annotateRelativeDays(text, zone) : text;
    return annotated.replace(EMAIL_DATE_LINE, (whole, iso: string) => {
        const d = describeSent(iso, now, zone);
        if (!d) return whole;
        if (!relative) return `Date: ${d}`;
        return `Date: ${d} ("today" in this message means ${sentDayPlus(iso, 0, zone)}; "tomorrow" means ${sentDayPlus(iso, 1, zone)})`;
    });
}

/** The instruction every turn carries: what a relative date inside a message or document means. */
export const RELATIVE_DATES_RULE =
    "DATES INSIDE MESSAGES: words such as \"today\", \"tomorrow\", \"yesterday\", \"this Friday\" or \"next week\" written " +
    "inside an email, message or document are relative to the day it was SENT or written (its Date / sent time), not to " +
    "the current date. Before you state such a date, work it out from that message's own date and say the actual date " +
    "(for example: the email sent on Sunday 22 November says \"today at 3:00 PM\" — so Sunday 22 November, 3:00 PM). " +
    "Never call an event \"today\" because an older message said so.";
