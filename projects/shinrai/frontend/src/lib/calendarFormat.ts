/**
 * calendarFormat — the OPTIONAL Japanese Era (元号 / Gengō) presentation layer.
 *
 * PRESENTATION ONLY. This module is the SINGLE place in the app where a stored
 * ISO / Gregorian date is converted to Japanese-era text. Rendering components
 * never compute era information — they only call a `CalendarFormatter`. Nothing
 * here mutates a date, duplicates an event, or touches storage / the API /
 * Google Calendar: dates stay ISO/Gregorian everywhere except at the moment of
 * display.
 *
 * Era conversion delegates to the platform `Intl` Japanese calendar (full-ICU),
 * so era boundaries (Heisei→Reiwa on 2019-05-01, 令和元年), Gregorian↔era year
 * boundaries, and leap years are resolved by the runtime rather than by a
 * hand-maintained era table that would rot.
 *
 * The visible-text contract (spec):
 *   Gregorian : August 2026        · Week of August 3 · MON 03
 *   Japanese  : 令和8年8月          · 令和8年           · 月 / 03 / 令和8
 *   Dual      : August 2026 · 令和8年 (primary + smaller secondary annotation)
 *
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import type { Locale } from "@/lib/i18n";

export type CalendarDisplayMode = "gregorian" | "japanese" | "dual";

export const CALENDAR_DISPLAY_MODES: readonly CalendarDisplayMode[] = [
    "gregorian",
    "japanese",
    "dual",
] as const;

export function isCalendarDisplayMode(v: unknown): v is CalendarDisplayMode {
    return v === "gregorian" || v === "japanese" || v === "dual";
}

/** A formatted date for a component to render. `secondary` carries the smaller
 *  era/annotation line (present only in japanese/dual). `aria` is the full
 *  screen-reader label. */
export interface DisplayText {
    primary: string;
    secondary?: string;
    aria: string;
}

/** Week-grid day-column header parts (weekday · day · optional era chip). */
export interface DayColumnText {
    weekday: string;
    day: string;
    /** Compact era-year chip ("令和8"); present only in japanese/dual. */
    eraYear?: string;
    aria: string;
}

export interface CalendarFormatter {
    readonly mode: CalendarDisplayMode;
    /** Month header — mini calendar, month view. */
    formatMonth(monthStart: Date): DisplayText;
    /** Calendar hero — "Week of August 3" + optional era annotation. */
    formatHero(weekStart: Date): DisplayText;
    /** Week-navigation range label (the `< … >` control). */
    formatWeek(weekStart: Date): DisplayText;
    /** Single-day full label — day agenda header. */
    formatDay(date: Date): DisplayText;
    /** Week-grid day-column header. */
    formatDayColumn(date: Date): DayColumnText;
    /** Event full date — event cards, drawer, date-picker hint. */
    formatEventDate(date: Date): DisplayText;
    /** Tooltip — weekday + full date. */
    formatTooltip(date: Date): DisplayText;
    /** Wall-clock time — mode-independent, locale-aware (era never affects time). */
    formatTime(date: Date): string;
}

/* ── shared formatting primitives ─────────────────────────────────────────── */

const JCAL = "ja-JP-u-ca-japanese";
const EN = "en-US";
const EN_JCAL = "en-US-u-ca-japanese";

function localeTag(locale: Locale): string {
    return locale === "ja" ? "ja-JP" : EN;
}

function addDays(d: Date, n: number): Date {
    const x = new Date(d);
    x.setDate(x.getDate() + n);
    return x;
}

/** Gregorian text in the UI locale. */
function greg(d: Date, locale: Locale, opts: Intl.DateTimeFormatOptions): string {
    return d.toLocaleDateString(localeTag(locale), opts);
}
/** Gregorian text pinned to en-US — for the hero / week-nav / day-column, which
 *  are en-US today; preserving that keeps the default view visually identical. */
function gregEn(d: Date, opts: Intl.DateTimeFormatOptions): string {
    return d.toLocaleDateString(EN, opts);
}

/* Japanese-era visible text (identical in both UI locales — the kanji do not
 * change with the chrome language). The Intl formatters have fixed options, so
 * they are constructed ONCE at module load and reused (formatting is stateless)
 * rather than rebuilt on every call. */
const FMT_ERA_FULL = new Intl.DateTimeFormat(JCAL, {
    era: "long",
    year: "numeric",
    month: "long",
    day: "numeric",
});
const FMT_ERA_MONTH = new Intl.DateTimeFormat(JCAL, { era: "long", year: "numeric", month: "long" });
const FMT_ERA_YEAR = new Intl.DateTimeFormat(JCAL, { era: "long", year: "numeric" });
const FMT_ERA_ROMAN_YEAR = new Intl.DateTimeFormat(EN_JCAL, { era: "long", year: "numeric" });

function eraFull(d: Date): string {
    return FMT_ERA_FULL.format(d);
}
function eraMonth(d: Date): string {
    return FMT_ERA_MONTH.format(d);
}
function eraYear(d: Date): string {
    return FMT_ERA_YEAR.format(d);
}
/** Era-year with the trailing 年 stripped — the compact day-column chip ("令和8"). */
function eraYearShort(d: Date): string {
    return eraYear(d).replace(/年$/u, "");
}

/** Romanized era for English screen-reader labels → { name: "Reiwa", year: "8" }. */
function eraRoman(d: Date): { name: string; year: string } {
    const parts = FMT_ERA_ROMAN_YEAR.formatToParts(d);
    return {
        name: parts.find((p) => p.type === "era")?.value ?? "",
        year: parts.find((p) => p.type === "year")?.value ?? "",
    };
}

/** Day-level era screen-reader label → "Reiwa 8, August 3" (en) / "令和8年8月3日" (ja). */
function eraAria(d: Date, locale: Locale): string {
    if (locale === "ja") return eraFull(d);
    const { name, year } = eraRoman(d);
    return `${name} ${year}, ${gregEn(d, { month: "long", day: "numeric" })}`;
}
/** Month-level era label → "Reiwa 8, August 2026" (en) / "令和8年8月" (ja). */
function eraAriaMonth(d: Date, locale: Locale): string {
    if (locale === "ja") return eraMonth(d);
    const { name, year } = eraRoman(d);
    return `${name} ${year}, ${gregEn(d, { month: "long", year: "numeric" })}`;
}
/** Compact era-year label → "Reiwa 8" (en) / "令和8年" (ja). Appended to a
 *  Gregorian aria in Dual mode so the era is stated once, without restating the date. */
function eraYearAria(d: Date, locale: Locale): string {
    if (locale === "ja") return eraYear(d);
    const { name, year } = eraRoman(d);
    return `${name} ${year}`;
}

/** Compact en week range → "August 3–9, 2026". */
function enRange(weekStart: Date): string {
    const weekEnd = addDays(weekStart, 6);
    const year = weekEnd.getFullYear();
    if (
        weekStart.getMonth() === weekEnd.getMonth() &&
        weekStart.getFullYear() === weekEnd.getFullYear()
    ) {
        return `${gregEn(weekStart, { month: "long" })} ${weekStart.getDate()}–${weekEnd.getDate()}, ${year}`;
    }
    return `${gregEn(weekStart, { month: "short", day: "numeric" })} – ${gregEn(weekEnd, {
        month: "short",
        day: "numeric",
    })}, ${year}`;
}

/** The current hero string, byte-for-byte with the live page ("Week of August 3"). */
function heroPrimary(weekStart: Date): string {
    return `Week of ${gregEn(weekStart, { month: "long", day: "numeric" })}`;
}
/** The current week-nav range label, byte-for-byte ("August 3 — August 9, 2026"). */
function weekPrimary(weekStart: Date): string {
    const weekEnd = addDays(weekStart, 6);
    return `${gregEn(weekStart, { month: "long", day: "numeric" })} — ${gregEn(weekEnd, {
        month: "long",
        day: "numeric",
    })}, ${weekEnd.getFullYear()}`;
}

function time(d: Date, locale: Locale): string {
    return d.toLocaleTimeString(locale === "ja" ? "ja-JP" : EN, { hour: "2-digit", minute: "2-digit" });
}

/* ── Gregorian (default) ──────────────────────────────────────────────────── */

export class GregorianFormatter implements CalendarFormatter {
    readonly mode = "gregorian" as const;
    private readonly locale: Locale;
    constructor(locale: Locale) {
        this.locale = locale;
    }

    formatMonth(monthStart: Date): DisplayText {
        const p = greg(monthStart, this.locale, { month: "long", year: "numeric" });
        return { primary: p, aria: p };
    }
    formatHero(weekStart: Date): DisplayText {
        const p = heroPrimary(weekStart);
        return { primary: p, aria: p };
    }
    formatWeek(weekStart: Date): DisplayText {
        const p = weekPrimary(weekStart);
        return { primary: p, aria: p };
    }
    formatDay(date: Date): DisplayText {
        const p = greg(date, this.locale, {
            weekday: "long",
            month: "long",
            day: "numeric",
            year: "numeric",
        });
        return { primary: p, aria: p };
    }
    formatDayColumn(date: Date): DayColumnText {
        const weekday = gregEn(date, { weekday: "short" });
        const day = String(date.getDate()).padStart(2, "0");
        return { weekday, day, aria: gregEn(date, { weekday: "long", month: "long", day: "numeric" }) };
    }
    formatEventDate(date: Date): DisplayText {
        return {
            primary: greg(date, this.locale, { month: "short", day: "numeric" }),
            aria: greg(date, this.locale, { month: "long", day: "numeric", year: "numeric" }),
        };
    }
    formatTooltip(date: Date): DisplayText {
        const weekday = greg(date, this.locale, { weekday: "long" });
        const full = greg(date, this.locale, { month: "long", day: "numeric", year: "numeric" });
        return { primary: weekday, secondary: full, aria: `${weekday}, ${full}` };
    }
    formatTime(date: Date): string {
        return time(date, this.locale);
    }
}

/* ── Japanese Era (元号) ──────────────────────────────────────────────────── */

export class JapaneseEraFormatter implements CalendarFormatter {
    readonly mode = "japanese" as const;
    private readonly locale: Locale;
    constructor(locale: Locale) {
        this.locale = locale;
    }

    formatMonth(monthStart: Date): DisplayText {
        return { primary: eraMonth(monthStart), aria: eraAriaMonth(monthStart, this.locale) };
    }
    formatHero(weekStart: Date): DisplayText {
        // Hero keeps the branded "Week of …" primary; era rides underneath.
        return {
            primary: heroPrimary(weekStart),
            secondary: eraYear(weekStart),
            aria: `${heroPrimary(weekStart)} · ${eraYearAria(weekStart, this.locale)}`,
        };
    }
    formatWeek(weekStart: Date): DisplayText {
        return { primary: eraMonth(weekStart), aria: eraAriaMonth(weekStart, this.locale) };
    }
    formatDay(date: Date): DisplayText {
        const weekday = greg(date, this.locale, { weekday: "long" });
        return { primary: eraFull(date), secondary: weekday, aria: `${weekday}, ${eraAria(date, this.locale)}` };
    }
    formatDayColumn(date: Date): DayColumnText {
        return {
            weekday: greg(date, "ja", { weekday: "short" }), // 月・火・…
            day: String(date.getDate()).padStart(2, "0"),
            eraYear: eraYearShort(date),
            aria: eraAria(date, this.locale),
        };
    }
    formatEventDate(date: Date): DisplayText {
        return { primary: eraFull(date), aria: eraAria(date, this.locale) };
    }
    formatTooltip(date: Date): DisplayText {
        const weekday = greg(date, this.locale, { weekday: "long" });
        return { primary: weekday, secondary: eraFull(date), aria: `${weekday}, ${eraAria(date, this.locale)}` };
    }
    formatTime(date: Date): string {
        return time(date, this.locale);
    }
}

/* ── Dual (Gregorian primary + era annotation) ────────────────────────────── */

export class DualFormatter implements CalendarFormatter {
    readonly mode = "dual" as const;
    private readonly locale: Locale;
    private readonly gregorian: GregorianFormatter;
    constructor(locale: Locale) {
        this.locale = locale;
        this.gregorian = new GregorianFormatter(locale);
    }

    formatMonth(monthStart: Date): DisplayText {
        const g = this.gregorian.formatMonth(monthStart);
        return { primary: g.primary, secondary: eraYear(monthStart), aria: `${g.aria}, ${eraYearAria(monthStart, this.locale)}` };
    }
    formatHero(weekStart: Date): DisplayText {
        return {
            primary: heroPrimary(weekStart),
            secondary: `${enRange(weekStart)} • ${eraYear(weekStart)}`,
            aria: `${heroPrimary(weekStart)}, ${eraYearAria(weekStart, this.locale)}`,
        };
    }
    formatWeek(weekStart: Date): DisplayText {
        return {
            primary: `${gregEn(weekStart, { month: "long", year: "numeric" })} • ${eraYear(weekStart)}`,
            aria: `${weekPrimary(weekStart)}, ${eraYearAria(weekStart, this.locale)}`,
        };
    }
    formatDay(date: Date): DisplayText {
        const g = this.gregorian.formatDay(date);
        return { primary: g.primary, secondary: eraFull(date), aria: `${g.aria}, ${eraYearAria(date, this.locale)}` };
    }
    formatDayColumn(date: Date): DayColumnText {
        const g = this.gregorian.formatDayColumn(date);
        return { weekday: g.weekday, day: g.day, eraYear: eraYearShort(date), aria: `${g.aria}, ${eraYearAria(date, this.locale)}` };
    }
    formatEventDate(date: Date): DisplayText {
        return {
            primary: greg(date, this.locale, { month: "short", day: "numeric", year: "numeric" }),
            secondary: eraFull(date),
            aria: `${greg(date, this.locale, { month: "long", day: "numeric", year: "numeric" })}, ${eraYearAria(date, this.locale)}`,
        };
    }
    formatTooltip(date: Date): DisplayText {
        const weekday = greg(date, this.locale, { weekday: "long" });
        const full = greg(date, this.locale, { month: "long", day: "numeric", year: "numeric" });
        return {
            primary: weekday,
            secondary: `${full} · ${eraFull(date)}`,
            aria: `${weekday}, ${full}, ${eraYearAria(date, this.locale)}`,
        };
    }
    formatTime(date: Date): string {
        return time(date, this.locale);
    }
}

/** The single entry point components use to obtain a formatter. */
export function getCalendarFormatter(mode: CalendarDisplayMode, locale: Locale): CalendarFormatter {
    switch (mode) {
        case "japanese":
            return new JapaneseEraFormatter(locale);
        case "dual":
            return new DualFormatter(locale);
        default:
            return new GregorianFormatter(locale);
    }
}
