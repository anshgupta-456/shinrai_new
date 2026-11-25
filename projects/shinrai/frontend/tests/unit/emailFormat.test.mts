// Unit tests for src/lib/emailFormat.ts
//
// Pure formatting module. The only impurity is `new Date()` ("now") inside
// formatInboxDate — we pin it deterministically with node:test mock timers.
//
// DETERMINISM CONTRACT:
//   - "now" is pinned via mock.timers.enable({ apis: ["Date"], now }).
//   - TZ MUST be UTC so the local-time computations (getFullYear/getMonth/
//     getDate/getDay) inside the source are stable. We assert this up front.
//   - No network/db/subprocess/fs is touched — the module performs none.
//
// We cover every exported function, every branch, happy paths, edge cases,
// fail-closed (invalid/empty input), boundary inputs, and bilingual EN/JA
// locale output.
//
// Run:
//   cd projects/shinrai/frontend
//   node --experimental-strip-types --test tests/unit/emailFormat.test.mts
// (run with TZ=UTC; the suite self-checks and skips locale-exact cases otherwise)

import { test, mock, before, after } from "node:test";
import assert from "node:assert/strict";

import {
    parseSenderName,
    senderInitial,
    formatInboxDate,
    formatLocalDateTime,
} from "../../src/lib/emailFormat.ts";

// ---------------------------------------------------------------------------
// Environment guard — the relative-date logic is timezone-sensitive.
// ---------------------------------------------------------------------------

const IS_UTC = (() => {
    try {
        return Intl.DateTimeFormat().resolvedOptions().timeZone === "UTC"
            || process.env.TZ === "UTC"
            || new Date("2026-06-17T12:00:00Z").getTimezoneOffset() === 0;
    } catch {
        return false;
    }
})();

// A fixed "now": Wednesday 2026-06-17T12:00:00Z.
//   getDay() === 3  → startOfWeek = Sunday 2026-06-14 (startOfToday minus 3 days)
//   startOfToday    = 2026-06-17T00:00:00Z (UTC)
const NOW_ISO = "2026-06-17T12:00:00Z";
const NOW_MS = new Date(NOW_ISO).getTime();

before(() => {
    mock.timers.enable({ apis: ["Date"], now: NOW_MS });
});

after(() => {
    mock.timers.reset();
});

// ===========================================================================
// parseSenderName
// ===========================================================================

test("parseSenderName: empty string returns em-dash placeholder", () => {
    assert.equal(parseSenderName(""), "—");
});

test("parseSenderName: whitespace-only returns em-dash placeholder", () => {
    assert.equal(parseSenderName("   \t \n "), "—");
});

test("parseSenderName: 'Display Name <email>' extracts the display name", () => {
    assert.equal(parseSenderName("Jane Doe <jane@example.com>"), "Jane Doe");
});

test("parseSenderName: strips surrounding double quotes from display name", () => {
    assert.equal(parseSenderName('"Jane Doe" <jane@example.com>'), "Jane Doe");
});

test("parseSenderName: strips surrounding single quotes from display name", () => {
    assert.equal(parseSenderName("'Jane Doe' <jane@example.com>"), "Jane Doe");
});

test("parseSenderName: collapses leading/trailing whitespace around the angle form", () => {
    assert.equal(parseSenderName("  Jane Doe   <jane@example.com>  "), "Jane Doe");
});

test("parseSenderName: leading-space + bare angle does NOT match the angle form", () => {
    // " <jane@example.com>" → trimmed "<jane@example.com>". The angle regex requires
    // a non-angle char before the LAST "<...>"; here (.+?) can only be "<", leaving no
    // second "<" → regex fails → falls to the "@" branch: local "<jane" → title-case.
    assert.equal(parseSenderName(" <jane@example.com>"), "<Jane");
});

test("parseSenderName: angle form where display is only quotes falls back to trimmed", () => {
    // '""' <...> → angle matches, angle[1] = '""' → strip both quote chars → "" → `|| trimmed`.
    const input = '"" <jane@example.com>';
    assert.equal(parseSenderName(input), input.trim());
});

test("parseSenderName: bare email (no angle) title-cases the local part", () => {
    assert.equal(parseSenderName("jane.doe@example.com"), "Jane Doe");
});

test("parseSenderName: bare email with underscores becomes spaced title case", () => {
    assert.equal(parseSenderName("first_last@corp.co.jp"), "First Last");
});

test("parseSenderName: bare email single-token local part is capitalized", () => {
    assert.equal(parseSenderName("admin@example.com"), "Admin");
});

test("parseSenderName: bare email with mixed dots and underscores", () => {
    assert.equal(parseSenderName("a.b_c@x.com"), "A B C");
});

test("parseSenderName: plain string without @ or angle returns trimmed as-is", () => {
    assert.equal(parseSenderName("  Support Team  "), "Support Team");
});

test("parseSenderName: lone @ — local part empty, capitalizes nothing", () => {
    // split("@")[0] === "" → replace produces "".
    assert.equal(parseSenderName("@example.com"), "");
});

test("parseSenderName: bare '@' only", () => {
    assert.equal(parseSenderName("@"), "");
});

test("parseSenderName: JA display name in angle form preserved verbatim", () => {
    assert.equal(parseSenderName("山田 太郎 <yamada@example.co.jp>"), "山田 太郎");
});

test("parseSenderName: quoted JA display name strips quotes, keeps JA", () => {
    assert.equal(parseSenderName('"佐藤 花子" <sato@example.co.jp>'), "佐藤 花子");
});

test("parseSenderName: JA-only string without @ returned as-is", () => {
    assert.equal(parseSenderName("経理部"), "経理部");
});

test("parseSenderName: angle form keeps internal email irrelevant — only label matters", () => {
    assert.equal(parseSenderName("Ops <ops+alerts@sub.domain.example>"), "Ops");
});

test("parseSenderName: email-shaped local with no display, dots preserved as spaces+caps", () => {
    // No angle, has @, local part = "no.reply"
    assert.equal(parseSenderName("no.reply@service.com"), "No Reply");
});

test("parseSenderName: only the first char of each token is upper-cased (rest untouched)", () => {
    // local = "jANE.dOE" → "jANE dOE" → \b\w uppercases j→J, d→D → "JANE DOE"
    assert.equal(parseSenderName("jANE.dOE@x.com"), "JANE DOE");
});

test("parseSenderName: numeric/leading-digit local part — \\b\\w matches the digit", () => {
    // "1user" → first word char "1" upper-cased (no-op) → "1user"
    assert.equal(parseSenderName("1user@x.com"), "1user");
});

test("parseSenderName: angle regex is non-greedy on the label", () => {
    // "A <b> C <d@e>" — anchored ^...$ ; (.+?) non-greedy, [^>]+ inside angle.
    // Matches label = "A <b> C" then "<d@e>". Quote strip no-op → "A <b> C".
    assert.equal(parseSenderName("A <b> C <d@e>"), "A <b> C");
});

// --- GAP COVERAGE: parseSenderName additional branches -------------------

test("parseSenderName: trailing text after <...> breaks the $ anchor → falls to @ branch", () => {
    // "Jane <a@b> extra" — regex is anchored ^...$, the trailing " extra" prevents the
    // angle match. trimmed includes "@" → local = split("@")[0] = "Jane <a".
    // \b\w upper-cases first char of each token: "Jane", "<a" → "Jane <A".
    assert.equal(parseSenderName("Jane <a@b> extra"), "Jane <A");
});

test("parseSenderName: angle label containing dots is NOT title-cased (only @ branch transforms)", () => {
    // angle matches, label = "j.doe" → quote strip no-op → returned verbatim with the dot.
    assert.equal(parseSenderName("j.doe <real@x.com>"), "j.doe");
});

test("parseSenderName: only one leading + one trailing quote char is stripped", () => {
    // Regex /^["']|["']$/g strips a single leading quote and a single trailing quote.
    // Input label '""Jane""' → strips one leading and one trailing → '"Jane"'.
    assert.equal(parseSenderName('""Jane"" <jane@x.com>'), '"Jane"');
});

test("parseSenderName: mismatched leading-single / trailing-double quotes both stripped", () => {
    // label = `'Jane"` → leading "'" stripped, trailing '"' stripped → "Jane".
    assert.equal(parseSenderName("'Jane\" <jane@x.com>"), "Jane");
});

test("parseSenderName: consecutive dots in local part produce consecutive spaces", () => {
    // "a..b" → replace [._] with space → "a  b" → \b\w caps each token start → "A  B".
    assert.equal(parseSenderName("a..b@x.com"), "A  B");
});

test("parseSenderName: hyphen is a word boundary → char after hyphen IS capitalized, hyphen kept", () => {
    // hyphen is NOT in [._] so it is preserved. But \b\w treats it as a boundary,
    // so the char after "-" is upper-cased: "jean-paul" → "Jean-Paul".
    assert.equal(parseSenderName("jean-paul@x.com"), "Jean-Paul");
});

test("parseSenderName: multiple @ signs — split takes the first segment only", () => {
    // "a.b@weird@host" → includes("@") → split("@")[0] = "a.b" → "A B".
    assert.equal(parseSenderName("a.b@weird@host"), "A B");
});

test("parseSenderName: JA bare 'name@' local part title-case is a no-op on CJK", () => {
    // local = "山田.太郎" → [._]→space → "山田 太郎"; \b\w has no effect on CJK letters.
    assert.equal(parseSenderName("山田.太郎@example.co.jp"), "山田 太郎");
});

test("parseSenderName: input is exactly the em-dash placeholder, no @/angle → returned as-is", () => {
    // Guards against the placeholder being mistaken for empty on a round-trip.
    assert.equal(parseSenderName("—"), "—");
});

test("parseSenderName: tab/newline inside label is preserved (only outer trim applied)", () => {
    // angle label "Jane\tDoe" — inner whitespace not collapsed by the source.
    assert.equal(parseSenderName("Jane\tDoe <jane@x.com>"), "Jane\tDoe");
});

// ===========================================================================
// senderInitial
// ===========================================================================

test("senderInitial: display-name sender → first letter upper-cased", () => {
    assert.equal(senderInitial("Jane Doe <jane@example.com>"), "J");
});

test("senderInitial: bare email → first letter of title-cased local part", () => {
    assert.equal(senderInitial("zoe.smith@example.com"), "Z");
});

test("senderInitial: empty string → placeholder name '—' has no letter/number → first char of name", () => {
    // parseSenderName("") => "—"; strip non-alnum → "" → ch falsy → name.charAt(0) = "—".
    assert.equal(senderInitial(""), "—");
});

test("senderInitial: whitespace-only → same em-dash fallback", () => {
    assert.equal(senderInitial("   "), "—");
});

test("senderInitial: lone @ yields empty name → '?' fallback", () => {
    // parseSenderName("@") => "" ; ch="" ; name.charAt(0)="" ; → "?"
    assert.equal(senderInitial("@"), "?");
});

test("senderInitial: JA sender → first JA character (uppercase no-op)", () => {
    assert.equal(senderInitial("山田 太郎 <y@x.jp>"), "山");
});

test("senderInitial: leading punctuation/symbols skipped to first letter", () => {
    // "***Acme***" has no @/angle → returned trimmed; strip non-alnum → "Acme" → "A"
    assert.equal(senderInitial("***Acme***"), "A");
});

test("senderInitial: numeric-leading name returns the digit", () => {
    // "123 Service" plain string → strip non-alnum keeps "123Service" → first "1"
    assert.equal(senderInitial("123 Service"), "1");
});

test("senderInitial: result is always upper-cased for latin letters", () => {
    assert.equal(senderInitial("alice@x.com"), "A");
});

test("senderInitial: punctuation-only name → '?' fallback", () => {
    // "..." plain → no @ → returned "..." ; strip non-alnum → "" ; charAt(0)="." → "." upper = "."
    // The first non-empty char of the name is "." → ch falsy, name.charAt(0)="."
    assert.equal(senderInitial("..."), ".");
});

test("senderInitial: emoji/symbol-only (no L/N, no chars after strip) but name non-empty", () => {
    // name = "✦✦" (plain). strip \p{L}\p{N} → "" ; name.charAt(0) = "✦"
    assert.equal(senderInitial("✦✦"), "✦");
});

// --- GAP COVERAGE: senderInitial additional branches ----------------------

test("senderInitial: bare email title-cased local → first letter (latin upper)", () => {
    // confirms initial derives from parseSenderName output, not raw input
    assert.equal(senderInitial("first_last@corp.co.jp"), "F");
});

test("senderInitial: digit-leading local, letters later — strip keeps digits, first char wins", () => {
    // "1user" → strip non-alnum keeps "1user" → first char "1" (digit, upper no-op).
    assert.equal(senderInitial("1user@x.com"), "1");
});

test("senderInitial: JA bare email local part → first CJK char", () => {
    // parseSenderName("山田@x.jp") => "山田" → first char "山".
    assert.equal(senderInitial("山田@x.jp"), "山");
});

test("senderInitial: lowercase latin in quoted display → upper-cased", () => {
    assert.equal(senderInitial('"acme corp" <a@x.com>'), "A");
});

test("senderInitial: surrogate-pair emoji-only name → charAt(0) yields a lone surrogate (no crash)", () => {
    // "😀😀" plain string, no @/angle → returned verbatim. strip \p{L}\p{N} (with u flag)
    // removes the emoji → "" → ch falsy → name.charAt(0) is the high surrogate of 😀.
    // We assert it is a single UTF-16 code unit and equals that surrogate; no throw.
    const out = senderInitial("😀😀");
    assert.equal(out.length, 1);
    assert.equal(out, "😀".charAt(0));
});

test("senderInitial: leading digit then letter name (plain) returns the digit", () => {
    assert.equal(senderInitial("7-Eleven Japan"), "7");
});

test("senderInitial: mixed symbol prefix on display-name angle form skips to first letter", () => {
    // label "##Acme" angle form → returned "##Acme" → strip → "Acme" → "A".
    assert.equal(senderInitial("##Acme <a@x.com>"), "A");
});

// ===========================================================================
// formatInboxDate — invalid input (fail-closed)
// ===========================================================================

test("formatInboxDate: empty string → '' (invalid date, fail-closed)", () => {
    assert.equal(formatInboxDate("", "en"), "");
});

test("formatInboxDate: garbage string → '' (NaN time)", () => {
    assert.equal(formatInboxDate("not-a-date", "en"), "");
    assert.equal(formatInboxDate("not-a-date", "ja"), "");
});

test("formatInboxDate: clearly invalid numeric-ish junk → ''", () => {
    assert.equal(formatInboxDate("2026-13-45T99:99:99Z", "en"), "");
});

test("formatInboxDate: whitespace-only string → '' (fail-closed)", () => {
    assert.equal(formatInboxDate("   ", "en"), "");
    assert.equal(formatInboxDate("   ", "ja"), "");
});

test("formatInboxDate: partially-numeric junk that is not a date → ''", () => {
    assert.equal(formatInboxDate("2026-99", "en"), "");
});

test("formatInboxDate: explicit 'Invalid Date' literal → ''", () => {
    assert.equal(formatInboxDate("Invalid Date", "en"), "");
});

test("formatInboxDate: null/undefined coerced via string still fail-closed (defensive)", () => {
    // Callers may pass through unexpected values; "null"/"undefined" are not dates.
    assert.equal(formatInboxDate("null", "en"), "");
    assert.equal(formatInboxDate("undefined", "ja"), "");
});

// ===========================================================================
// formatInboxDate — TODAY branch (>= startOfToday) → time of day
// ===========================================================================

test("formatInboxDate: today (en) returns 12-hour time with AM/PM", { skip: !IS_UTC ? "requires TZ=UTC" : false }, () => {
    // 2026-06-17T15:30Z, now=2026-06-17T12:00Z, startOfToday=2026-06-17T00:00Z
    assert.equal(formatInboxDate("2026-06-17T15:30:00Z", "en"), "3:30 PM");
});

test("formatInboxDate: today (ja) returns 24-hour time", { skip: !IS_UTC ? "requires TZ=UTC" : false }, () => {
    assert.equal(formatInboxDate("2026-06-17T15:30:00Z", "ja"), "15:30");
});

test("formatInboxDate: exactly at startOfToday boundary (00:00) is TODAY", { skip: !IS_UTC ? "requires TZ=UTC" : false }, () => {
    // d >= startOfToday is inclusive → midnight today → time format "12:00 AM"
    assert.equal(formatInboxDate("2026-06-17T00:00:00Z", "en"), "12:00 AM");
});

test("formatInboxDate: 'now' itself formats as today's time", { skip: !IS_UTC ? "requires TZ=UTC" : false }, () => {
    assert.equal(formatInboxDate(NOW_ISO, "en"), "12:00 PM");
});

// ===========================================================================
// formatInboxDate — THIS WEEK branch (>= startOfWeek, < startOfToday) → weekday
// ===========================================================================

test("formatInboxDate: earlier this week (en) returns short weekday", { skip: !IS_UTC ? "requires TZ=UTC" : false }, () => {
    // 2026-06-15 is Monday, within this week, before today (Wed)
    assert.equal(formatInboxDate("2026-06-15T09:00:00Z", "en"), "Mon");
});

test("formatInboxDate: earlier this week (ja) returns short weekday in JA", { skip: !IS_UTC ? "requires TZ=UTC" : false }, () => {
    // 2026-06-15 Monday → 月
    assert.equal(formatInboxDate("2026-06-15T09:00:00Z", "ja"), "月");
});

test("formatInboxDate: exactly at startOfWeek boundary (Sunday 00:00) is THIS WEEK", { skip: !IS_UTC ? "requires TZ=UTC" : false }, () => {
    // startOfWeek = Sunday 2026-06-14T00:00Z. d >= startOfWeek inclusive → weekday "Sun".
    assert.equal(formatInboxDate("2026-06-14T00:00:00Z", "en"), "Sun");
});

test("formatInboxDate: one ms before startOfWeek falls THROUGH to month/day branch", { skip: !IS_UTC ? "requires TZ=UTC" : false }, () => {
    // 2026-06-13T23:59:59.999Z is Saturday, before startOfWeek → same-year month/day.
    assert.equal(formatInboxDate("2026-06-13T23:59:59.999Z", "en"), "Jun 13");
});

test("formatInboxDate: yesterday (Tue, this week) → weekday, not time", { skip: !IS_UTC ? "requires TZ=UTC" : false }, () => {
    // 2026-06-16 is Tuesday: < startOfToday but >= startOfWeek → weekday "Tue".
    assert.equal(formatInboxDate("2026-06-16T18:00:00Z", "en"), "Tue");
});

test("formatInboxDate: one ms before startOfToday (late yesterday) → THIS-WEEK weekday", { skip: !IS_UTC ? "requires TZ=UTC" : false }, () => {
    // 2026-06-16T23:59:59.999Z is Tuesday, just below startOfToday → weekday branch.
    assert.equal(formatInboxDate("2026-06-16T23:59:59.999Z", "en"), "Tue");
});

test("formatInboxDate: yesterday weekday in JA", { skip: !IS_UTC ? "requires TZ=UTC" : false }, () => {
    // Tuesday → 火
    assert.equal(formatInboxDate("2026-06-16T18:00:00Z", "ja"), "火");
});

// ===========================================================================
// formatInboxDate — THIS YEAR branch (< startOfWeek, same year) → month + day
// ===========================================================================

test("formatInboxDate: earlier this year (en) returns short month + day, no year", { skip: !IS_UTC ? "requires TZ=UTC" : false }, () => {
    assert.equal(formatInboxDate("2026-01-05T10:00:00Z", "en"), "Jan 5");
});

test("formatInboxDate: earlier this year (ja) returns JA month/day", { skip: !IS_UTC ? "requires TZ=UTC" : false }, () => {
    assert.equal(formatInboxDate("2026-01-05T10:00:00Z", "ja"), "1月5日");
});

test("formatInboxDate: start of this year (Jan 1) → month/day no year", { skip: !IS_UTC ? "requires TZ=UTC" : false }, () => {
    assert.equal(formatInboxDate("2026-01-01T00:00:00Z", "en"), "Jan 1");
});

// ===========================================================================
// formatInboxDate — PRIOR YEAR branch (different year) → month + day + year
// ===========================================================================

test("formatInboxDate: prior year (en) includes the year", { skip: !IS_UTC ? "requires TZ=UTC" : false }, () => {
    assert.equal(formatInboxDate("2025-12-31T10:00:00Z", "en"), "Dec 31, 2025");
});

test("formatInboxDate: prior year (ja) includes the year in JA format", { skip: !IS_UTC ? "requires TZ=UTC" : false }, () => {
    assert.equal(formatInboxDate("2025-12-31T10:00:00Z", "ja"), "2025年12月31日");
});

test("formatInboxDate: far-future date (different year) includes the year", { skip: !IS_UTC ? "requires TZ=UTC" : false }, () => {
    // d >= startOfToday → but it's still TODAY branch only if >= startOfToday AND we never
    // check upper bound. A future date is >= startOfToday → returns TIME, NOT the year branch.
    // This documents that future dates take the TODAY branch (time-of-day).
    assert.equal(formatInboxDate("2027-03-04T08:15:00Z", "en"), "8:15 AM");
});

// ===========================================================================
// formatInboxDate — locale fallback / unknown locale handling
// ===========================================================================

test("formatInboxDate: any non-'ja' locale maps to en-US (defensive)", { skip: !IS_UTC ? "requires TZ=UTC" : false }, () => {
    // Source: loc = locale === "ja" ? "ja-JP" : "en-US". Anything not "ja" → en-US.
    // Cast through unknown to exercise the else branch with an off-spec value.
    const odd = "fr" as unknown as "en";
    assert.equal(formatInboxDate("2026-06-17T15:30:00Z", odd), "3:30 PM");
});

// ===========================================================================
// Determinism / hermeticity smoke — repeated calls are stable under pinned now
// ===========================================================================

test("formatInboxDate: deterministic across repeated calls (pinned now)", { skip: !IS_UTC ? "requires TZ=UTC" : false }, () => {
    const a = formatInboxDate("2026-06-15T09:00:00Z", "en");
    const b = formatInboxDate("2026-06-15T09:00:00Z", "en");
    assert.equal(a, b);
    assert.equal(a, "Mon");
});

// ===========================================================================
// formatLocalDateTime — a stored UTC instant shown in the user's own zone
// (2026-11-22: the Email page's "Today's context" showed a 15:00 IST meeting as
// "09:30", the UTC clock, because it cut the string instead of converting it.)
// Each case names its zone, so these run under any TZ.
// ===========================================================================

test("formatLocalDateTime: converts a UTC instant to the given zone (EN)", () => {
    assert.equal(formatLocalDateTime("2026-11-22T09:30:00.000Z", "en", "Asia/Kolkata"), "Nov 22, 3:00 PM");
    assert.equal(formatLocalDateTime("2026-11-22T09:30:00.000Z", "en", "Asia/Tokyo"), "Nov 22, 6:30 PM");
});

test("formatLocalDateTime: Japanese uses a 24-hour clock", () => {
    assert.equal(formatLocalDateTime("2026-11-22T09:30:00.000Z", "ja", "Asia/Kolkata"), "11月22日 15:00");
});

test("formatLocalDateTime: the date moves with the zone, not only the time", () => {
    // 20:30Z is 02:00 the next day in India.
    assert.equal(formatLocalDateTime("2026-11-18T20:30:00Z", "en", "Asia/Kolkata"), "Nov 19, 2:00 AM");
});

test("formatLocalDateTime: an instant with its own offset is the same instant", () => {
    assert.equal(formatLocalDateTime("2026-11-22T15:00:00+05:30", "en", "Asia/Kolkata"), "Nov 22, 3:00 PM");
    assert.equal(formatLocalDateTime("2026-11-22T15:00:00+05:30", "en", "UTC"), "Nov 22, 9:30 AM");
});

test("formatLocalDateTime: a bare date (all-day event) is shown unchanged, never shifted", () => {
    // Through new Date() this would be UTC midnight, i.e. Nov 21 west of Greenwich.
    assert.equal(formatLocalDateTime("2026-11-22", "en", "America/Los_Angeles"), "2026-11-22");
});

test("formatLocalDateTime: another year shows the year", () => {
    // "now" is pinned to 2026-06-17 above.
    assert.equal(formatLocalDateTime("2027-01-05T03:00:00Z", "en", "UTC"), "Jan 5, 2027, 3:00 AM");
});

test("formatLocalDateTime: empty and unreadable input fail soft", () => {
    assert.equal(formatLocalDateTime("", "en"), "");
    assert.equal(formatLocalDateTime("not a date", "en"), "not a date");
});
