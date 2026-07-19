/**
 * Unit tests for src/lib/calendarFormat.ts — the Japanese Era presentation layer.
 *
 * The source's ONLY import is `import type { Locale } from "@/lib/i18n"`, which
 * `--experimental-strip-types` erases at runtime, so importing the source drags
 * in no React/Next/CSS/i18n and touches no network/db/fs. We register the
 * project alias hook for defense-in-depth. Everything here is pure, deterministic
 * (dates built via the local `new Date(y, m, d)` constructor → no timezone drift
 * for date-only fields), and offline. Era text comes from full-ICU `Intl`.
 *
 * Run:
 *   cd projects/shinrai/frontend
 *   node --experimental-strip-types --test tests/unit/calendarFormat.test.mts
 *
 * SHINRAI invariants exercised:
 *  - presentation-only: the formatter never mutates a Date (asserted).
 *  - era conversion is centralized + correct across Gregorian↔era year
 *    boundaries, leap years, and the 平成→令和 era transition (令和元年).
 *  - bilingual: aria labels romanize the era for en and stay JA for ja.
 *  - default (Gregorian) output is byte-identical to the live pre-feature strings.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { register } from "node:module";
import { pathToFileURL } from "node:url";

register("./_alias-hook.mjs", pathToFileURL(import.meta.dirname + "/"));

const {
    GregorianFormatter,
    JapaneseEraFormatter,
    DualFormatter,
    getCalendarFormatter,
    isCalendarDisplayMode,
    CALENDAR_DISPLAY_MODES,
}: typeof import("../../src/lib/calendarFormat.ts") = await import("../../src/lib/calendarFormat.ts");

// Aug 3 2026 is a Monday; Aug 4 a Tuesday. 2026 == 令和8 (Reiwa 8).
const AUG3 = new Date(2026, 7, 3);
const AUG4 = new Date(2026, 7, 4);
const AUG3_14 = new Date(2026, 7, 3, 14, 0);

test("getCalendarFormatter maps mode → concrete class", () => {
    assert.ok(getCalendarFormatter("gregorian", "en") instanceof GregorianFormatter);
    assert.ok(getCalendarFormatter("japanese", "en") instanceof JapaneseEraFormatter);
    assert.ok(getCalendarFormatter("dual", "en") instanceof DualFormatter);
    // unknown → safe default (Gregorian)
    assert.ok(getCalendarFormatter("nonsense" as never, "en") instanceof GregorianFormatter);
    assert.equal(getCalendarFormatter("japanese", "en").mode, "japanese");
});

test("isCalendarDisplayMode guards the persisted value", () => {
    assert.equal(isCalendarDisplayMode("gregorian"), true);
    assert.equal(isCalendarDisplayMode("japanese"), true);
    assert.equal(isCalendarDisplayMode("dual"), true);
    assert.equal(isCalendarDisplayMode("kanji"), false);
    assert.equal(isCalendarDisplayMode(null), false);
    assert.deepEqual([...CALENDAR_DISPLAY_MODES], ["gregorian", "japanese", "dual"]);
});

/* ── Month header ─────────────────────────────────────────────────────────── */
test("formatMonth — Gregorian is unchanged; Japanese/Dual add era", () => {
    assert.deepEqual(new GregorianFormatter("en").formatMonth(AUG3), {
        primary: "August 2026",
        aria: "August 2026",
    });
    assert.equal(new GregorianFormatter("ja").formatMonth(AUG3).primary, "2026年8月");

    assert.equal(new JapaneseEraFormatter("en").formatMonth(AUG3).primary, "令和8年8月");
    assert.equal(new JapaneseEraFormatter("en").formatMonth(AUG3).aria, "Reiwa 8, August 2026");
    assert.equal(new JapaneseEraFormatter("ja").formatMonth(AUG3).aria, "令和8年8月");

    const dual = new DualFormatter("en").formatMonth(AUG3);
    assert.equal(dual.primary, "August 2026");
    assert.equal(dual.secondary, "令和8年");
    assert.equal(dual.aria, "August 2026, Reiwa 8");
});

/* ── Hero ─────────────────────────────────────────────────────────────────── */
test("formatHero — primary is the branded 'Week of …'; era rides underneath", () => {
    assert.deepEqual(new GregorianFormatter("en").formatHero(AUG3), {
        primary: "Week of August 3",
        aria: "Week of August 3",
    });

    const ja = new JapaneseEraFormatter("en").formatHero(AUG3);
    assert.equal(ja.primary, "Week of August 3");
    assert.equal(ja.secondary, "令和8年");

    const dual = new DualFormatter("en").formatHero(AUG3);
    assert.equal(dual.primary, "Week of August 3");
    assert.equal(dual.secondary, "August 3–9, 2026 • 令和8年");
});

/* ── Week navigation ──────────────────────────────────────────────────────── */
test("formatWeek — Gregorian range unchanged; Japanese=era month; Dual=month•era", () => {
    assert.equal(new GregorianFormatter("en").formatWeek(AUG3).primary, "August 3 — August 9, 2026");
    assert.equal(new JapaneseEraFormatter("en").formatWeek(AUG3).primary, "令和8年8月");
    assert.equal(new DualFormatter("en").formatWeek(AUG3).primary, "August 2026 • 令和8年");
});

/* ── Day column (week grid header) ────────────────────────────────────────── */
test("formatDayColumn — weekday/day + era chip only in japanese/dual", () => {
    const g = new GregorianFormatter("en").formatDayColumn(AUG3);
    assert.equal(g.weekday, "Mon");
    assert.equal(g.day, "03");
    assert.equal(g.eraYear, undefined);

    const j = new JapaneseEraFormatter("en").formatDayColumn(AUG3);
    assert.equal(j.weekday, "月"); // Japanese-era mode uses the JA weekday kanji
    assert.equal(j.day, "03");
    assert.equal(j.eraYear, "令和8"); // compact chip, no trailing 年
    assert.equal(j.aria, "Reiwa 8, August 3");

    const d = new DualFormatter("en").formatDayColumn(AUG3);
    assert.equal(d.weekday, "Mon"); // dual keeps the Gregorian weekday
    assert.equal(d.eraYear, "令和8");
});

/* ── Day view header ──────────────────────────────────────────────────────── */
test("formatDay — full localized date; era leads in japanese, annotates in dual", () => {
    assert.equal(new GregorianFormatter("en").formatDay(AUG3).primary, "Monday, August 3, 2026");

    const j = new JapaneseEraFormatter("en").formatDay(AUG3);
    assert.equal(j.primary, "令和8年8月3日");
    assert.equal(j.secondary, "Monday");

    const d = new DualFormatter("en").formatDay(AUG3);
    assert.equal(d.primary, "Monday, August 3, 2026");
    assert.equal(d.secondary, "令和8年8月3日");
});

/* ── Event date ───────────────────────────────────────────────────────────── */
test("formatEventDate — short Gregorian, full era, both in dual", () => {
    assert.equal(new GregorianFormatter("en").formatEventDate(AUG3).primary, "Aug 3");
    assert.equal(new GregorianFormatter("en").formatEventDate(AUG3).aria, "August 3, 2026");

    assert.equal(new JapaneseEraFormatter("en").formatEventDate(AUG3).primary, "令和8年8月3日");
    assert.equal(new JapaneseEraFormatter("en").formatEventDate(AUG3).aria, "Reiwa 8, August 3");

    const d = new DualFormatter("en").formatEventDate(AUG3);
    assert.equal(d.primary, "Aug 3, 2026");
    assert.equal(d.secondary, "令和8年8月3日");
});

/* ── Tooltip ──────────────────────────────────────────────────────────────── */
test("formatTooltip — weekday + full date, era-aware", () => {
    const g = new GregorianFormatter("en").formatTooltip(AUG4);
    assert.equal(g.primary, "Tuesday");
    assert.equal(g.secondary, "August 4, 2026");
    assert.equal(g.aria, "Tuesday, August 4, 2026");

    const j = new JapaneseEraFormatter("en").formatTooltip(AUG4);
    assert.equal(j.primary, "Tuesday");
    assert.equal(j.secondary, "令和8年8月4日");

    const d = new DualFormatter("en").formatTooltip(AUG4);
    assert.equal(d.secondary, "August 4, 2026 · 令和8年8月4日");
});

/* ── Time is mode-independent ─────────────────────────────────────────────── */
test("formatTime — identical across all modes (era never affects the clock)", () => {
    const en = new GregorianFormatter("en").formatTime(AUG3_14);
    assert.equal(new JapaneseEraFormatter("en").formatTime(AUG3_14), en);
    assert.equal(new DualFormatter("en").formatTime(AUG3_14), en);
    assert.match(en, /2.?:00/); // "02:00 PM"
    // ja locale → 24h
    assert.equal(new DualFormatter("ja").formatTime(AUG3_14), "14:00");
});

/* ── Gregorian↔era YEAR BOUNDARY (Dec 31 令和8 → Jan 1 令和9) ──────────────── */
test("year boundary — Dec 31 2026 = 令和8, Jan 1 2027 = 令和9", () => {
    const dec31 = new Date(2026, 11, 31);
    const jan1 = new Date(2027, 0, 1);
    assert.equal(new JapaneseEraFormatter("en").formatEventDate(dec31).primary, "令和8年12月31日");
    assert.equal(new JapaneseEraFormatter("en").formatEventDate(jan1).primary, "令和9年1月1日");
    assert.equal(new JapaneseEraFormatter("en").formatMonth(jan1).primary, "令和9年1月");
    assert.equal(new DualFormatter("en").formatMonth(jan1).secondary, "令和9年");
});

/* ── Leap year ────────────────────────────────────────────────────────────── */
test("leap year — Feb 29 2024 = 令和6年2月29日", () => {
    const feb29 = new Date(2024, 1, 29);
    assert.equal(feb29.getDate(), 29); // the leap day exists
    assert.equal(new JapaneseEraFormatter("en").formatEventDate(feb29).primary, "令和6年2月29日");
});

/* ── Era TRANSITION (平成31 → 令和元年) ───────────────────────────────────── */
test("era transition — Apr 30 2019 = 平成31, May 1 2019 = 令和元年", () => {
    const apr30 = new Date(2019, 3, 30);
    const may1 = new Date(2019, 4, 1);
    assert.equal(new JapaneseEraFormatter("en").formatEventDate(apr30).primary, "平成31年4月30日");
    assert.equal(new JapaneseEraFormatter("en").formatEventDate(may1).primary, "令和元年5月1日");
});

/* ── Presentation-only: the formatter never mutates its input ─────────────── */
test("formatting never mutates the Date argument", () => {
    const d = new Date(2026, 7, 3, 14, 30, 15, 123);
    const snapshot = d.getTime();
    const f = new DualFormatter("ja");
    f.formatMonth(d);
    f.formatHero(d);
    f.formatWeek(d);
    f.formatDay(d);
    f.formatDayColumn(d);
    f.formatEventDate(d);
    f.formatTooltip(d);
    f.formatTime(d);
    assert.equal(d.getTime(), snapshot);
});
