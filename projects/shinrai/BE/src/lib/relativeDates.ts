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

/** Every "Date: <ISO>" in an email excerpt, written as the user's day, weekday and how long ago. Other text unchanged. */
export function localizeEmailDates(text: string, now: Date, zone: string): string {
    return text.replace(EMAIL_DATE_LINE, (whole, iso: string) => {
        const d = describeSent(iso, now, zone);
        return d ? `Date: ${d}` : whole;
    });
}

/** The instruction every turn carries: what a relative date inside a message or document means. */
export const RELATIVE_DATES_RULE =
    "DATES INSIDE MESSAGES: words such as \"today\", \"tomorrow\", \"yesterday\", \"this Friday\" or \"next week\" written " +
    "inside an email, message or document are relative to the day it was SENT or written (its Date / sent time), not to " +
    "the current date. Before you state such a date, work it out from that message's own date and say the actual date " +
    "(for example: the email sent on Sunday 22 November says \"today at 3:00 PM\" — so Sunday 22 November, 3:00 PM). " +
    "Never call an event \"today\" because an older message said so.";
