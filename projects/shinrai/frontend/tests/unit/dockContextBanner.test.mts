/**
 * Unit tests for dockContextBanner() — the "Page context" dock strip builder.
 *
 * Source under test:
 *   ../../src/lib/dockContextBanner.ts
 *
 * Run:
 *   cd projects/shinrai/frontend
 *   node --experimental-strip-types --test tests/unit/dockContextBanner.test.mts
 *
 * Design notes:
 *  - dockContextBanner is a PURE function (no I/O, no Date, no network) — fully hermetic.
 *  - The source imports only `type { Messages }` from i18n, which is erased at runtime,
 *    so we construct a minimal, fully-controlled `Messages`-shaped object here. This makes
 *    the tests deterministic and independent of the real i18n catalog churn, while still
 *    exercising the exact template tokens the function substitutes.
 *  - We assert template substitution explicitly (so a regression in {token} replacement
 *    is caught), and we cover every regex branch, the page-label switch, the truncation
 *    boundary, multi-line handling, and bilingual (EN/JA) label rendering.
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import { dockContextBanner } from "../../src/lib/dockContextBanner.ts";

// ---------------------------------------------------------------------------
// Test fixtures — a controlled, sentinel-laden Messages object.
// Every key the function reads is given a UNIQUE, easily-asserted value with
// the same {token} placeholders the real catalog uses, so substitution is
// observable and unambiguous.
// ---------------------------------------------------------------------------

const EN = {
    // page labels
    email: "Email",
    calendar: "Calendar",
    meetings: "Meetings",
    files: "Files",
    brain: "Brain",
    grading: "Grading",
    exams: "Exams",
    // dock context templates (EN)
    dockContextInbox: "{threads} threads · {unread} unread",
    dockContextWeek: "Week of {date} · {summary}",
    dockContextMeetingsToday: "{n} meetings today",
    dockContextFilesIndexed: "{n} files indexed",
    dockContextGradingQueue: "{submissions} submissions · {pending} grades pending",
    dockContextExamsQueue: "{sources} sources · {exams} exams · {pending} drafts pending",
    dockContextBrainChunk: "{title} · page {page}",
    dockContextBrainSearch: 'Search: "{query}"',
    noEventsThisWeek: "No events this week.",
    // a few extra keys so the cast is a superset (harmless)
    dockContextLabel: "Page context",
} as unknown as import("../../src/lib/i18n.ts").Messages;

const JA = {
    email: "メール",
    calendar: "カレンダー",
    meetings: "会議",
    files: "ファイル",
    brain: "ブレイン",
    grading: "採点",
    exams: "試験",
    dockContextInbox: "スレッド {threads} 件 · 未読 {unread} 件",
    dockContextWeek: "{date} 週 · {summary}",
    dockContextMeetingsToday: "本日の会議 {n} 件",
    dockContextFilesIndexed: "インデックス済み {n} 件",
    dockContextGradingQueue: "提出 {submissions} 件 · 採点保留 {pending} 件",
    dockContextExamsQueue: "ソース {sources} · 試験 {exams} · 下書き {pending}",
    dockContextBrainChunk: "{title} · {page} ページ",
    dockContextBrainSearch: '検索: "{query}"',
    noEventsThisWeek: "今週の予定はありません。",
    dockContextLabel: "ページコンテキスト",
} as unknown as import("../../src/lib/i18n.ts").Messages;

// ---------------------------------------------------------------------------
// 1. Page-label switch — every known page + fallthrough.
// ---------------------------------------------------------------------------

test("page label: email maps to messages.email", () => {
    const out = dockContextBanner("anything here", "email", EN);
    assert.equal(out, "Email · anything here");
});

test("page label: calendar", () => {
    assert.equal(dockContextBanner("plain", "calendar", EN), "Calendar · plain");
});

test("page label: meetings", () => {
    assert.equal(dockContextBanner("plain", "meetings", EN), "Meetings · plain");
});

test("page label: files", () => {
    assert.equal(dockContextBanner("plain", "files", EN), "Files · plain");
});

test("page label: brain", () => {
    assert.equal(dockContextBanner("plain", "brain", EN), "Brain · plain");
});

test("page label: grading", () => {
    assert.equal(dockContextBanner("plain", "grading", EN), "Grading · plain");
});

test("page label: exams", () => {
    assert.equal(dockContextBanner("plain", "exams", EN), "Exams · plain");
});

test("page label: unknown page falls through to the raw page string", () => {
    assert.equal(dockContextBanner("plain", "settings", EN), "settings · plain");
});

test("page label: empty page string falls through to empty label", () => {
    assert.equal(dockContextBanner("plain", "", EN), " · plain");
});

test("page label: case sensitivity — 'Email' (capital) is NOT matched, falls through", () => {
    // The switch compares against lowercase literals only.
    assert.equal(dockContextBanner("plain", "Email", EN), "Email · plain");
    // (label happens to equal "Email" because page itself is "Email")
});

// ---------------------------------------------------------------------------
// 2. Email patterns.
// ---------------------------------------------------------------------------

test("email: 'Selected email thread' extracts the quoted subject verbatim", () => {
    const out = dockContextBanner('Selected email thread: "Q3 budget review"', "email", EN);
    assert.equal(out, "Email · Q3 budget review");
});

test("email: selected thread with inner punctuation/colon preserved", () => {
    const out = dockContextBanner('Selected email thread: "Re: 請求書について"', "email", EN);
    assert.equal(out, "Email · Re: 請求書について");
});

test("email: inbox overview singular 'thread' (optional s) matches and substitutes", () => {
    const out = dockContextBanner("Inbox overview: 1 thread, 0 unread", "email", EN);
    assert.equal(out, "Email · 1 threads · 0 unread");
});

test("email: inbox overview plural matches and substitutes both tokens", () => {
    const out = dockContextBanner("Inbox overview: 42 threads, 7 unread emails", "email", EN);
    assert.equal(out, "Email · 42 threads · 7 unread");
});

test("email: inbox overview with trailing detail still matches the prefix", () => {
    const out = dockContextBanner("Inbox overview: 12 threads, 3 unread (since 9am)", "email", EN);
    assert.equal(out, "Email · 12 threads · 3 unread");
});

// ---------------------------------------------------------------------------
// 3. Calendar patterns.
// ---------------------------------------------------------------------------

test("calendar: 'Selected event' (non-greedy) extracts subject up to closing quote", () => {
    const out = dockContextBanner('Selected event: "Standup" at 10:00', "calendar", EN);
    assert.equal(out, "Calendar · Standup");
});

test("calendar: visible week with events — summary truncated to 72 chars", () => {
    const longSummary = "x".repeat(100);
    const out = dockContextBanner(`Visible week starting 2026-06-14: ${longSummary}`, "calendar", EN);
    assert.equal(out, `Calendar · Week of 2026-06-14 · ${"x".repeat(72)}`);
});

test("calendar: visible week with short summary kept as-is", () => {
    const out = dockContextBanner("Visible week starting 2026-06-14: 3 meetings", "calendar", EN);
    assert.equal(out, "Calendar · Week of 2026-06-14 · 3 meetings");
});

test("calendar: visible week with 'no events' uses the localized empty label", () => {
    const out = dockContextBanner("Visible week starting 2026-06-14: no events", "calendar", EN);
    assert.equal(out, "Calendar · Week of 2026-06-14 · No events this week.");
});

test("calendar: visible week summary exactly 72 chars is unchanged (boundary)", () => {
    const s = "y".repeat(72);
    const out = dockContextBanner(`Visible week starting 2026-01-01: ${s}`, "calendar", EN);
    assert.equal(out, `Calendar · Week of 2026-01-01 · ${s}`);
});

test("calendar: malformed date (not YYYY-MM-DD) does NOT match week pattern", () => {
    // Falls through to raw detail since no other pattern matches.
    const out = dockContextBanner("Visible week starting 2026-6-1: stuff", "calendar", EN);
    assert.equal(out, "Calendar · Visible week starting 2026-6-1: stuff");
});

// ---------------------------------------------------------------------------
// 4. Meetings patterns.
// ---------------------------------------------------------------------------

test("meetings: 'Selected meeting' (non-greedy) extracts title", () => {
    const out = dockContextBanner('Selected meeting: "Board sync" 2pm', "meetings", EN);
    assert.equal(out, "Meetings · Board sync");
});

test("meetings: today's meetings count substitutes {n}", () => {
    const out = dockContextBanner("Today's meetings (5): standup, 1:1, review", "meetings", EN);
    assert.equal(out, "Meetings · 5 meetings today");
});

test("meetings: today's meetings zero count", () => {
    const out = dockContextBanner("Today's meetings (0):", "meetings", EN);
    assert.equal(out, "Meetings · 0 meetings today");
});

// ---------------------------------------------------------------------------
// 5. Files patterns.
// ---------------------------------------------------------------------------

test("files: 'Selected file' extracts name up to first paren and trims", () => {
    const out = dockContextBanner("Selected file: report.pdf (12 pages)", "files", EN);
    assert.equal(out, "Files · report.pdf");
});

test("files: 'Selected file' with no paren takes whole tail trimmed", () => {
    const out = dockContextBanner("Selected file: notes.txt", "files", EN);
    assert.equal(out, "Files · notes.txt");
});

test("files: indexed count substitutes {n} (exact-line anchor)", () => {
    const out = dockContextBanner("250 files indexed in the knowledge base.", "files", EN);
    assert.equal(out, "Files · 250 files indexed");
});

test("files: indexed count missing trailing period does NOT match (anchor strict)", () => {
    const out = dockContextBanner("250 files indexed in the knowledge base", "files", EN);
    assert.equal(out, "Files · 250 files indexed in the knowledge base");
});

// ---------------------------------------------------------------------------
// 6. Grading patterns.
// ---------------------------------------------------------------------------

test("grading: selected submission extracts name up to first paren, trimmed", () => {
    const out = dockContextBanner(
        "Selected submission file_id: sub_123, name: alice_essay.pdf (3 pages)",
        "grading",
        EN,
    );
    assert.equal(out, "Grading · alice_essay.pdf");
});

test("grading: queue counts substitute both tokens (exact-line anchor)", () => {
    const out = dockContextBanner(
        "30 submissions uploaded; 4 grade drafts awaiting approval.",
        "grading",
        EN,
    );
    assert.equal(out, "Grading · 30 submissions · 4 grades pending");
});

// ---------------------------------------------------------------------------
// 7. Exams patterns.
// ---------------------------------------------------------------------------

test("exams: selected exam source extracts name up to first paren, trimmed", () => {
    const out = dockContextBanner("Selected exam source: syllabus.docx (sec 2)", "exams", EN);
    assert.equal(out, "Exams · syllabus.docx");
});

test("exams: queue counts substitute all three tokens", () => {
    const out = dockContextBanner(
        "8 exam sources uploaded; 2 published exams; 1 drafts awaiting approval.",
        "exams",
        EN,
    );
    assert.equal(out, "Exams · 8 sources · 2 exams · 1 drafts pending");
});

// ---------------------------------------------------------------------------
// 8. Brain patterns.
// ---------------------------------------------------------------------------

test("brain: knowledge chunk substitutes title + page", () => {
    const out = dockContextBanner(
        'Selected knowledge chunk from "Annual Report 2025" (p.17) snippet…',
        "brain",
        EN,
    );
    assert.equal(out, "Brain · Annual Report 2025 · page 17");
});

test("brain: search query substitutes {query}", () => {
    const out = dockContextBanner('User is searching the knowledge base for: "vendor contracts"', "brain", EN);
    assert.equal(out, 'Brain · Search: "vendor contracts"');
});

test("brain: chunk pattern is non-greedy on title (stops at first closing quote+paren)", () => {
    const out = dockContextBanner('Selected knowledge chunk from "A" (p.3) and "B" (p.9)', "brain", EN);
    assert.equal(out, "Brain · A · page 3");
});

// ---------------------------------------------------------------------------
// 9. No-match fallthrough + truncation boundary.
// ---------------------------------------------------------------------------

test("no-match: short raw line passes through untruncated", () => {
    const out = dockContextBanner("Some freeform context the model saw", "email", EN);
    assert.equal(out, "Email · Some freeform context the model saw");
});

test("no-match: line of exactly 96 chars is NOT truncated (boundary)", () => {
    const line = "z".repeat(96);
    const out = dockContextBanner(line, "files", EN);
    assert.equal(out, `Files · ${line}`);
});

test("no-match: line of 97 chars IS truncated to 93 + ellipsis", () => {
    const line = "z".repeat(97);
    const out = dockContextBanner(line, "files", EN);
    assert.equal(out, `Files · ${"z".repeat(93)}…`);
});

test("no-match: very long line truncated to 93 chars + single ellipsis", () => {
    const line = "w".repeat(500);
    const out = dockContextBanner(line, "brain", EN);
    const detail = out.slice("Brain · ".length);
    assert.equal(detail.length, 94); // 93 chars + the … (1 code point)
    assert.equal(detail, `${"w".repeat(93)}…`);
});

test("matched patterns are NOT subject to the 96-char truncation", () => {
    // A matched 'Selected email thread' subject longer than 96 chars must survive intact:
    const subject = "S".repeat(120);
    const out = dockContextBanner(`Selected email thread: "${subject}"`, "email", EN);
    assert.equal(out, `Email · ${subject}`);
    assert.ok(out.length > 96 + "Email · ".length);
});

// ---------------------------------------------------------------------------
// 10. Multi-line + whitespace handling.
// ---------------------------------------------------------------------------

test("multi-line: only the FIRST line is used", () => {
    const ctx = 'Selected email thread: "First"\nIgnored second line\nthird';
    assert.equal(dockContextBanner(ctx, "email", EN), "Email · First");
});

test("multi-line: first line trimmed before matching", () => {
    const ctx = "   Today's meetings (3):   \nrest";
    assert.equal(dockContextBanner(ctx, "meetings", EN), "Meetings · 3 meetings today");
});

test("whitespace: surrounding whitespace on raw (no-match) line is trimmed", () => {
    assert.equal(dockContextBanner("   hello   ", "files", EN), "Files · hello");
});

test("empty context: empty string yields just the page label and separator", () => {
    assert.equal(dockContextBanner("", "files", EN), "Files · ");
});

test("empty context: whitespace-only first line trims to empty", () => {
    assert.equal(dockContextBanner("   \nx", "files", EN), "Files · ");
});

// ---------------------------------------------------------------------------
// 11. Bilingual (JA) rendering — invariant: UI chrome follows locale,
//      identifiers/quoted subjects stay canonical (never auto-translated).
// ---------------------------------------------------------------------------

test("bilingual: JA page label renders for email", () => {
    const out = dockContextBanner('Selected email thread: "見積もり"', "email", JA);
    // Subject content stays canonical; label localized.
    assert.equal(out, "メール · 見積もり");
});

test("bilingual: JA inbox template substitution", () => {
    const out = dockContextBanner("Inbox overview: 5 threads, 2 unread", "email", JA);
    assert.equal(out, "メール · スレッド 5 件 · 未読 2 件");
});

test("bilingual: JA 'no events' uses localized empty label", () => {
    const out = dockContextBanner("Visible week starting 2026-06-14: no events", "calendar", JA);
    assert.equal(out, "カレンダー · 2026-06-14 週 · 今週の予定はありません。");
});

test("bilingual: JA brain chunk substitution", () => {
    const out = dockContextBanner('Selected knowledge chunk from "報告書" (p.4)', "brain", JA);
    assert.equal(out, "ブレイン · 報告書 · 4 ページ");
});

test("bilingual: JA grading queue substitution", () => {
    const out = dockContextBanner(
        "10 submissions uploaded; 3 grade drafts awaiting approval.",
        "grading",
        JA,
    );
    assert.equal(out, "採点 · 提出 10 件 · 採点保留 3 件");
});

// ---------------------------------------------------------------------------
// 12. Pattern precedence — first matching pick in the OR-chain wins.
// ---------------------------------------------------------------------------

test("precedence: an inbox-overview line on the brain page still matches the inbox pattern", () => {
    // The pick-chain is page-independent: pattern order, not the page, decides the match.
    const out = dockContextBanner("Inbox overview: 9 threads, 1 unread", "brain", EN);
    assert.equal(out, "Brain · 9 threads · 1 unread");
});

test("precedence: 'Selected file' vs 'Selected submission' — submission line is NOT caught by the file regex", () => {
    // 'Selected submission file_id: ...' does not start with 'Selected file: ', so it
    // falls through to the submission pattern.
    const out = dockContextBanner(
        "Selected submission file_id: s1, name: x.pdf (1 page)",
        "grading",
        EN,
    );
    assert.equal(out, "Grading · x.pdf");
});

// ---------------------------------------------------------------------------
// 13. Robustness / fail-closed-ish: garbage input must not throw, always
//      returns a "label · detail" string (no exceptions = graceful degrade).
// ---------------------------------------------------------------------------

test("robustness: regex-special characters in raw line do not throw", () => {
    const out = dockContextBanner("(*+?){[]}\\^$.|", "files", EN);
    assert.equal(out, "Files · (*+?){[]}\\^$.|");
});

test("robustness: unicode + emoji raw line handled and prefixed", () => {
    const out = dockContextBanner("日本語のコンテキスト 🎌", "brain", EN);
    assert.equal(out, "Brain · 日本語のコンテキスト 🎌");
});

test("robustness: always returns a string starting with the page label separator", () => {
    const out = dockContextBanner("whatever", "email", EN);
    assert.ok(out.startsWith("Email · "));
    assert.equal(typeof out, "string");
});

// ===========================================================================
// ADDED BY COVERAGE CRITIC — gaps in the original suite.
// Rules honored: source NOT modified; no existing assertion weakened.
// ===========================================================================

// ---------------------------------------------------------------------------
// A. Negative cases for every pattern — the regex MUST NOT match, so the line
//    falls through to raw detail. The original suite tested positive matches
//    and a couple of negatives; these close the remaining negative branches so
//    a too-loose regex regression would be caught.
// ---------------------------------------------------------------------------

test("neg/email-thread: missing closing quote does NOT match (anchored $) — falls through", () => {
    const ctx = 'Selected email thread: "unterminated';
    assert.equal(dockContextBanner(ctx, "email", EN), `Email · ${ctx}`);
});

test("neg/email-thread: trailing chars after closing quote break the $ anchor — falls through", () => {
    const ctx = 'Selected email thread: "subject" extra';
    assert.equal(dockContextBanner(ctx, "email", EN), `Email · ${ctx}`);
});

test("neg/inbox: missing the 'unread' clause does NOT match — falls through", () => {
    const ctx = "Inbox overview: 5 threads";
    assert.equal(dockContextBanner(ctx, "email", EN), `Email · ${ctx}`);
});

test("neg/inbox: non-numeric thread count does NOT match — falls through", () => {
    const ctx = "Inbox overview: many threads, 2 unread";
    assert.equal(dockContextBanner(ctx, "email", EN), `Email · ${ctx}`);
});

test("neg/event: 'Selected event' with no closing quote does NOT match — falls through", () => {
    const ctx = "Selected event: Standup";
    assert.equal(dockContextBanner(ctx, "calendar", EN), `Calendar · ${ctx}`);
});

test("neg/meeting: 'Selected meeting' with no closing quote does NOT match — falls through", () => {
    const ctx = "Selected meeting: Board sync";
    assert.equal(dockContextBanner(ctx, "meetings", EN), `Meetings · ${ctx}`);
});

test("neg/meetings-today: non-numeric count does NOT match — falls through", () => {
    const ctx = "Today's meetings (none):";
    assert.equal(dockContextBanner(ctx, "meetings", EN), `Meetings · ${ctx}`);
});

test("neg/files-indexed: extra text after the period breaks the $ anchor — falls through", () => {
    const ctx = "250 files indexed in the knowledge base. Updated now.";
    assert.equal(dockContextBanner(ctx, "files", EN), `Files · ${ctx}`);
});

test("neg/files-indexed: non-numeric count does NOT match — falls through", () => {
    const ctx = "Many files indexed in the knowledge base.";
    assert.equal(dockContextBanner(ctx, "files", EN), `Files · ${ctx}`);
});

test("neg/grading-queue: missing the 'grade drafts' clause does NOT match — falls through", () => {
    const ctx = "30 submissions uploaded.";
    assert.equal(dockContextBanner(ctx, "grading", EN), `Grading · ${ctx}`);
});

test("neg/exams-queue: only two of three clauses present does NOT match — falls through", () => {
    const ctx = "8 exam sources uploaded; 2 published exams.";
    assert.equal(dockContextBanner(ctx, "exams", EN), `Exams · ${ctx}`);
});

test("neg/brain-chunk: missing the (p.N) page marker does NOT match — falls through", () => {
    const ctx = 'Selected knowledge chunk from "Annual Report"';
    assert.equal(dockContextBanner(ctx, "brain", EN), `Brain · ${ctx}`);
});

test("neg/brain-chunk: non-numeric page in (p.N) does NOT match — falls through", () => {
    const ctx = 'Selected knowledge chunk from "Report" (p.iv) text';
    assert.equal(dockContextBanner(ctx, "brain", EN), `Brain · ${ctx}`);
});

test("neg/brain-search: missing closing quote does NOT match — falls through", () => {
    const ctx = 'User is searching the knowledge base for: "open';
    assert.equal(dockContextBanner(ctx, "brain", EN), `Brain · ${ctx}`);
});

// ---------------------------------------------------------------------------
// B. Calendar week summary truncation boundary — original tested 72 (exact)
//    and 100 (>72). Pin the 73-char case = first character actually dropped.
// ---------------------------------------------------------------------------

test("calendar: week summary of exactly 73 chars is truncated to 72 (boundary just over)", () => {
    const s = "q".repeat(73);
    const out = dockContextBanner(`Visible week starting 2026-03-03: ${s}`, "calendar", EN);
    assert.equal(out, `Calendar · Week of 2026-03-03 · ${"q".repeat(72)}`);
});

test("calendar: week summary of 71 chars (just under) is kept intact", () => {
    const s = "r".repeat(71);
    const out = dockContextBanner(`Visible week starting 2026-03-03: ${s}`, "calendar", EN);
    assert.equal(out, `Calendar · Week of 2026-03-03 · ${s}`);
});

test("calendar: week truncation is NOT softened with an ellipsis (hard slice)", () => {
    const s = "t".repeat(80);
    const out = dockContextBanner(`Visible week starting 2026-03-03: ${s}`, "calendar", EN);
    assert.ok(!out.includes("…"), "week summary slice must not append an ellipsis");
});

test("calendar: literal text 'no events' inside a longer summary is NOT the empty-label path", () => {
    // The empty path requires m[2] === "no events" EXACTLY; a longer string is summarized.
    const out = dockContextBanner("Visible week starting 2026-03-03: no events scheduled yet", "calendar", EN);
    assert.equal(out, "Calendar · Week of 2026-03-03 · no events scheduled yet");
});

// ---------------------------------------------------------------------------
// C. Matched-template results are exempt from the 96-char truncation even when
//    the SUBSTITUTED string (not just an extracted subject) is very long.
//    Original only proved this for an extracted email subject.
// ---------------------------------------------------------------------------

test("matched template > 96 chars (brain search) is NOT truncated", () => {
    const query = "Q".repeat(200);
    const out = dockContextBanner(`User is searching the knowledge base for: "${query}"`, "brain", EN);
    assert.equal(out, `Brain · Search: "${query}"`);
    assert.ok(!out.includes("…"));
    assert.ok(out.length > 96);
});

test("matched but EMPTY detail (event with empty subject) yields 'label · ' with no truncation", () => {
    // /^Selected event: "(.+?)"/ needs >=1 char between quotes, so an empty subject does
    // NOT match this pattern; assert it falls through to raw (documents the .+? floor).
    const ctx = 'Selected event: ""';
    assert.equal(dockContextBanner(ctx, "calendar", EN), `Calendar · ${ctx}`);
});

// ---------------------------------------------------------------------------
// D. Whitespace/trim interactions with extraction (trim happens BEFORE match;
//    extracted groups are NOT re-trimmed except where the source calls .trim()).
// ---------------------------------------------------------------------------

test("files: extracted name keeps internal spaces, trims only the edge before the paren", () => {
    const out = dockContextBanner("Selected file: my big report.pdf (5 pages)", "files", EN);
    assert.equal(out, "Files · my big report.pdf");
});

test("email subject: leading/trailing spaces INSIDE the quotes are preserved verbatim (no trim of group)", () => {
    const out = dockContextBanner('Selected email thread: "  spaced  "', "email", EN);
    assert.equal(out, "Email ·   spaced  ");
});

test("inbox: a leading newline before the matching line — only first line considered, no match", () => {
    const ctx = "\nInbox overview: 3 threads, 1 unread";
    // First line is "" (empty) → trims to "" → no match → raw empty detail.
    assert.equal(dockContextBanner(ctx, "email", EN), "Email · ");
});

// ---------------------------------------------------------------------------
// E. Page-label coverage hardening — JA labels for the arms the original only
//    exercised in EN (meetings/files/grading/exams), and the unknown-page
//    fallthrough does not localize.
// ---------------------------------------------------------------------------

test("bilingual: JA meetings label", () => {
    assert.equal(dockContextBanner("plain", "meetings", JA), "会議 · plain");
});

test("bilingual: JA files label", () => {
    assert.equal(dockContextBanner("plain", "files", JA), "ファイル · plain");
});

test("bilingual: JA calendar label", () => {
    assert.equal(dockContextBanner("plain", "calendar", JA), "カレンダー · plain");
});

test("bilingual: JA exams queue substitutes all three tokens", () => {
    const out = dockContextBanner(
        "8 exam sources uploaded; 2 published exams; 1 drafts awaiting approval.",
        "exams",
        JA,
    );
    assert.equal(out, "試験 · ソース 8 · 試験 2 · 下書き 1");
});

test("bilingual: JA meetings-today substitution", () => {
    assert.equal(dockContextBanner("Today's meetings (4): ...", "meetings", JA), "会議 · 本日の会議 4 件");
});

test("bilingual: JA files-indexed substitution", () => {
    assert.equal(dockContextBanner("99 files indexed in the knowledge base.", "files", JA), "ファイル · インデックス済み 99 件");
});

test("bilingual: JA brain-search keeps canonical query, localizes chrome", () => {
    const out = dockContextBanner('User is searching the knowledge base for: "請求書"', "brain", JA);
    assert.equal(out, "ブレイン · 検索: \"請求書\"");
});

test("bilingual: JA week with events summary localizes chrome, keeps summary canonical", () => {
    const out = dockContextBanner("Visible week starting 2026-06-14: 3 件の会議", "calendar", JA);
    assert.equal(out, "カレンダー · 2026-06-14 週 · 3 件の会議");
});

test("page label: unknown page is used verbatim even for a JA-looking string (no localization)", () => {
    assert.equal(dockContextBanner("plain", "設定", JA), "設定 · plain");
});

// ---------------------------------------------------------------------------
// F. Separation / no-leak posture for a pure display function: the banner is
//    derived ONLY from (context, page, messages). It must never surface a
//    foreign-namespace identifier the caller did not put in `context`, and it
//    must not invent tokens. We assert the output is a deterministic function
//    of inputs (idempotent) and contains nothing beyond label + derived detail.
// ---------------------------------------------------------------------------

test("determinism: same inputs produce identical output (idempotent, no hidden state)", () => {
    const ctx = 'Selected email thread: "tenant-corp-0001 confidential"';
    const a = dockContextBanner(ctx, "email", EN);
    const b = dockContextBanner(ctx, "email", EN);
    assert.equal(a, b);
});

test("no-leak: a moat/HMAC-token-looking string is NOT specially handled — passes through as opaque detail, never re-emitted as a token field", () => {
    // The function has no concept of tokens; a token-shaped context is just text.
    const token = "v1.t-corp.YWJjZGVm.9f8e7d6c5b4a";
    const out = dockContextBanner(token, "email", EN);
    // It is treated as raw detail (no pattern matches), truncation rules apply only by length.
    assert.equal(out, `Email · ${token}`);
});

test("no-leak: output for a matched pattern contains ONLY label + template + extracted value, nothing from other catalog keys", () => {
    const out = dockContextBanner("Inbox overview: 2 threads, 1 unread", "email", EN);
    assert.equal(out, "Email · 2 threads · 1 unread");
    // dockContextLabel ("Page context") must NOT appear — proves no stray key bleed.
    assert.ok(!out.includes("Page context"));
});

// ---------------------------------------------------------------------------
// G. Carriage-return / CRLF handling: split("\n") leaves a trailing \r which
//    trim() removes — assert CRLF-delimited context behaves like LF.
// ---------------------------------------------------------------------------

test("CRLF: first line with a trailing carriage return is trimmed before matching", () => {
    const ctx = "Today's meetings (7):\r\nrest";
    assert.equal(dockContextBanner(ctx, "meetings", EN), "Meetings · 7 meetings today");
});

test("CRLF: a no-match line with trailing \\r is trimmed in the raw detail", () => {
    const ctx = "freeform line\r\nsecond";
    assert.equal(dockContextBanner(ctx, "files", EN), "Files · freeform line");
});

// ---------------------------------------------------------------------------
// H. Truncation interaction with multi-byte content: slice(0,93) operates on
//    UTF-16 code units; assert the documented (code-unit) behavior so a silent
//    change to grapheme-aware slicing would be caught.
// ---------------------------------------------------------------------------

test("truncation: 97 JA characters truncate to 93 code units + ellipsis", () => {
    const line = "あ".repeat(97);
    const out = dockContextBanner(line, "brain", EN);
    assert.equal(out, `Brain · ${"あ".repeat(93)}…`);
});

test("truncation: result detail length after over-limit raw line is exactly 94 (93 + ellipsis)", () => {
    const out = dockContextBanner("m".repeat(300), "files", EN);
    const detail = out.slice("Files · ".length);
    assert.equal(detail.length, 94);
});

// ---------------------------------------------------------------------------
// I. Files-selected boundary: a paren immediately after the colon+space leaves
//    an empty name group — [^(]+ requires >=1 char, so it must NOT match.
// ---------------------------------------------------------------------------

test("neg/files-selected: name that begins with a paren does NOT match — falls through to raw", () => {
    // After "Selected file: " the very next char is "(", and [^(]+ needs >=1 non-paren
    // char, so the regex fails to match and the raw line passes through.
    const ctx = "Selected file: (orphan)";
    const out = dockContextBanner(ctx, "files", EN);
    assert.equal(out, `Files · ${ctx}`);
});

test("files-selected: a single non-paren char name is extracted and trimmed", () => {
    const out = dockContextBanner("Selected file: a(b)", "files", EN);
    assert.equal(out, "Files · a");
});

// --- a project page (2026-11-26: the header showed the internal key "project-prj_d0c9d4ae34ba10e4 · Project page: …") ---

const PROJECT_CTX =
    "Project page: Internship applications. 103 items (98 emails, 4 files, 0 meetings, 1 chats).\nProject: Internship applications";
const EN_P = { ...EN, projects: "Projects", dockContextProject: "{name} · {n} items" } as typeof EN;
const JA_P = { ...JA, projects: "プロジェクト", dockContextProject: "{name} · {n} 件" } as typeof JA;

test("project page: the label is Projects and the detail is the project's name and item count, never its key", () => {
    const out = dockContextBanner(PROJECT_CTX, "project-prj_d0c9d4ae34ba10e4", EN_P);
    assert.equal(out, "Projects · Internship applications · 103 items");
    assert.equal(dockContextBanner(PROJECT_CTX, "project-prj_d0c9d4ae34ba10e4", JA_P), "プロジェクト · Internship applications · 103 件");
});

test("project page: a name with a full stop in it is kept whole", () => {
    const ctx = "Project page: Q4. Budget review. 12 items (10 emails, 2 files, 0 meetings, 0 chats).";
    assert.equal(dockContextBanner(ctx, "project-prj_0000000000000001", EN_P), "Projects · Q4. Budget review · 12 items");
});

test("project page: context in another shape still never shows the internal key", () => {
    const out = dockContextBanner("Something else", "project-prj_0000000000000001", EN_P);
    assert.equal(out, "Projects · Something else");
    assert.ok(!out.includes("prj_"));
});
