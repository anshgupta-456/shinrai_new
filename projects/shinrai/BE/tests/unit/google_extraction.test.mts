/**
 * google_extraction.test.mts — unit tests for src/lib/google/extraction.ts
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * extraction.ts is the email→calendar SUGGESTION lane (P9·4). It NEVER
 * auto-applies (sacred invariant #1): `validCandidate` (the deterministic judge)
 * checks a model-proposed candidate, and `mintCalendarSuggestion` turns a
 * genuine one into ONE pending calendar_create_event draft that only a human
 * approval can land. No model reads the mail on this path: it runs from the
 * sync poller with nobody present, on mail anyone can send (it used to start a
 * full-toolset agent turn in the user's voice). triage.ts calls it only when
 * SHINRAI_EXTRACTION_ENABLED=1.
 *
 * Invariants under test:
 *   #1 MOAT — the draft is signed by Core under SHINRAI_MOAT_SECRET and stored
 *      byte-intact as a PENDING approval; it invites nobody. No secret (or one
 *      too short) → null and nothing stored.
 *   #3 Edu⟂Corp ns separation — Corporate only (the one product whose agent may
 *      draft a calendar event at all); Education gets nothing in either
 *      namespace, and one tenant never sees another's draft.
 *   #5 Fail-soft — every refusal returns null and never throws.
 *   Provenance — the dock-calendar note is in the assistant's voice, bilingual;
 *      a sender that is not a plain address is never written into it.
 *   Bilingual JA/EN — JA titles/locations round-trip byte-intact through the
 *      judge and into the signed draft.
 *
 * Hermetic & deterministic:
 *   - DB is an in-process SQLite `:memory:` (SHINRAI_DB_PATH pinned BEFORE the
 *     lazy singleton constructs) — no fs writes, no network, no subprocess.
 *   - `validCandidate` is pure; every test passes an explicit `now` so there is
 *     zero Date.now() flakiness.
 *   - Each test uses a UNIQUE tenant id → no cross-test bleed on the shared
 *     process-wide DB singleton.
 */

import { test } from "node:test";
import assert from "node:assert/strict";

// ── Pin a hermetic environment BEFORE any source module (and its lazy
//    singletons) load. Order matters: these must be set before the dynamic
//    imports below. ──────────────────────────────────────────────────────────
process.env.SHINRAI_DB_PATH = ":memory:";
process.env.SHINRAI_LOCAL_FIRST = "0";
delete process.env.SHINRAI_ALLOW_DEV_LOGIN; // no bcrypt dev-login seeding
// The moat secret is set per test (withSecret below); Core signs, not an external minter.
delete process.env.SHINRAI_MOAT_SECRET;
delete process.env.SHINRAI_MOAT_MINT_EXTERNAL;

const { getDb } = await import("../../src/db/shinraiDb.ts");
const { validCandidate, mintCalendarSuggestion } = await import("../../src/lib/google/extraction.ts");
const { verifiedDraftBody } = await import("../../src/lib/moat.ts");

type Product = "corporate" | "education";

let tenantCounter = 0;
/** A fresh tenant id per test → no cross-test bleed on the shared singleton. */
function freshTenant(): string {
    tenantCounter += 1;
    return `tenant-ext-${tenantCounter}`;
}

/** A fixed reference "now" used everywhere so candidate-window math is stable. */
const NOW = new Date("2026-06-14T00:00:00.000Z");
const DAY = 86_400_000;

/** ISO string for `NOW + offsetMs`. */
function at(offsetMs: number): string {
    return new Date(NOW.getTime() + offsetMs).toISOString();
}

/** Read the dock-calendar transcript for (tenant, product). */
function dockTurns(tenantId: string, product: Product) {
    return getDb().open(tenantId, product).listTurns("dock-calendar");
}

/** Run an async fn with console.warn silenced (the fail-soft path warns). */
async function withSilencedWarn<T>(fn: () => Promise<T>): Promise<T> {
    const original = console.warn;
    console.warn = () => {};
    try {
        return await fn();
    } finally {
        console.warn = original;
    }
}

// ════════════════════════════════════════════════════════════════════════════
//  validCandidate — the deterministic judge. Pure: full branch coverage.
// ════════════════════════════════════════════════════════════════════════════

test("validCandidate: happy path returns a normalized EventCandidate", () => {
    const out = validCandidate(
        { title: "Sprint review", starts_at: at(7 * DAY), ends_at: at(7 * DAY + 3600_000) },
        NOW,
    );
    assert.deepEqual(out, {
        title: "Sprint review",
        starts_at: at(7 * DAY),
        ends_at: at(7 * DAY + 3600_000),
    });
});

test("validCandidate: happy path with location is preserved", () => {
    const out = validCandidate(
        { title: "Lunch", starts_at: at(DAY), ends_at: at(DAY + 1800_000), location: "Room 5F" },
        NOW,
    );
    assert.equal(out?.location, "Room 5F");
});

test("validCandidate: title is trimmed", () => {
    const out = validCandidate(
        { title: "   Padded title   ", starts_at: at(DAY), ends_at: at(DAY + 3600_000) },
        NOW,
    );
    assert.equal(out?.title, "Padded title");
});

test("validCandidate: title is capped at 200 chars (after trim)", () => {
    const long = "x".repeat(500);
    const out = validCandidate(
        { title: long, starts_at: at(DAY), ends_at: at(DAY + 3600_000) },
        NOW,
    );
    assert.equal(out?.title.length, 200);
});

test("validCandidate: location is capped at 200 chars", () => {
    const longLoc = "L".repeat(500);
    const out = validCandidate(
        { title: "T", starts_at: at(DAY), ends_at: at(DAY + 3600_000), location: longLoc },
        NOW,
    );
    assert.equal(out?.location?.length, 200);
});

test("validCandidate: bilingual JA title round-trips byte-intact", () => {
    const ja = "四半期の予算会議";
    const out = validCandidate(
        { title: ja, starts_at: at(2 * DAY), ends_at: at(2 * DAY + 3600_000), location: "東京本社 会議室A" },
        NOW,
    );
    assert.equal(out?.title, ja);
    assert.equal(out?.location, "東京本社 会議室A");
});

// ── null / non-object inputs ──────────────────────────────────────────────────
test("validCandidate: null → null", () => {
    assert.equal(validCandidate(null, NOW), null);
});
test("validCandidate: undefined → null", () => {
    assert.equal(validCandidate(undefined, NOW), null);
});
test("validCandidate: a string primitive → null", () => {
    assert.equal(validCandidate("not an object", NOW), null);
});
test("validCandidate: a number primitive → null", () => {
    assert.equal(validCandidate(42, NOW), null);
});
test("validCandidate: an array is rejected (no title) → null", () => {
    // typeof [] === "object" so it passes the first guard, but has no string title.
    assert.equal(validCandidate(["x"], NOW), null);
});

// ── title branch ─────────────────────────────────────────────────────────────
test("validCandidate: missing title → null", () => {
    assert.equal(validCandidate({ starts_at: at(DAY), ends_at: at(DAY + 3600_000) }, NOW), null);
});
test("validCandidate: non-string title → null", () => {
    assert.equal(
        validCandidate({ title: 123, starts_at: at(DAY), ends_at: at(DAY + 3600_000) }, NOW),
        null,
    );
});
test("validCandidate: empty title → null", () => {
    assert.equal(
        validCandidate({ title: "", starts_at: at(DAY), ends_at: at(DAY + 3600_000) }, NOW),
        null,
    );
});
test("validCandidate: whitespace-only title → null", () => {
    assert.equal(
        validCandidate({ title: "   \t\n  ", starts_at: at(DAY), ends_at: at(DAY + 3600_000) }, NOW),
        null,
    );
});

// ── starts_at / ends_at type branch ──────────────────────────────────────────
test("validCandidate: missing starts_at → null", () => {
    assert.equal(validCandidate({ title: "T", ends_at: at(DAY) }, NOW), null);
});
test("validCandidate: missing ends_at → null", () => {
    assert.equal(validCandidate({ title: "T", starts_at: at(DAY) }, NOW), null);
});
test("validCandidate: non-string starts_at → null", () => {
    assert.equal(
        validCandidate({ title: "T", starts_at: 1000, ends_at: at(DAY + 3600_000) }, NOW),
        null,
    );
});
test("validCandidate: non-string ends_at → null", () => {
    assert.equal(
        validCandidate({ title: "T", starts_at: at(DAY), ends_at: 2000 }, NOW),
        null,
    );
});

// ── unparseable dates ────────────────────────────────────────────────────────
test("validCandidate: unparseable starts_at → null", () => {
    assert.equal(
        validCandidate({ title: "T", starts_at: "not-a-date", ends_at: at(DAY + 3600_000) }, NOW),
        null,
    );
});
test("validCandidate: unparseable ends_at → null", () => {
    assert.equal(
        validCandidate({ title: "T", starts_at: at(DAY), ends_at: "garbage" }, NOW),
        null,
    );
});

// ── duration branch ──────────────────────────────────────────────────────────
test("validCandidate: zero duration (starts == ends) → null", () => {
    assert.equal(
        validCandidate({ title: "T", starts_at: at(DAY), ends_at: at(DAY) }, NOW),
        null,
    );
});
test("validCandidate: negative duration (ends before starts) → null", () => {
    assert.equal(
        validCandidate({ title: "T", starts_at: at(DAY + 3600_000), ends_at: at(DAY) }, NOW),
        null,
    );
});
test("validCandidate: duration of exactly 8h is accepted (boundary, <=)", () => {
    const out = validCandidate(
        { title: "All-hands", starts_at: at(DAY), ends_at: at(DAY + 8 * 3600_000) },
        NOW,
    );
    assert.ok(out, "exactly 8h is within the cap");
});
test("validCandidate: duration just over 8h → null", () => {
    assert.equal(
        validCandidate({ title: "T", starts_at: at(DAY), ends_at: at(DAY + 8 * 3600_000 + 1) }, NOW),
        null,
    );
});

// ── plausible-window branch ──────────────────────────────────────────────────
test("validCandidate: start exactly 24h in the past is accepted (boundary)", () => {
    // starts === now - 86400_000 → NOT < lower bound, so accepted.
    const out = validCandidate(
        { title: "Yesterday-edge", starts_at: at(-DAY), ends_at: at(-DAY + 3600_000) },
        NOW,
    );
    assert.ok(out, "start == now-24h is the inclusive lower edge");
});
test("validCandidate: start more than 24h in the past → null", () => {
    assert.equal(
        validCandidate({ title: "T", starts_at: at(-DAY - 1000), ends_at: at(-DAY + 3600_000) }, NOW),
        null,
    );
});
test("validCandidate: start exactly 370 days out is accepted (boundary)", () => {
    const out = validCandidate(
        { title: "Far-edge", starts_at: at(370 * DAY), ends_at: at(370 * DAY + 3600_000) },
        NOW,
    );
    assert.ok(out, "start == now+370d is the inclusive upper edge");
});
test("validCandidate: start beyond 370 days out → null", () => {
    assert.equal(
        validCandidate(
            { title: "T", starts_at: at(370 * DAY + 1000), ends_at: at(370 * DAY + 3600_000) },
            NOW,
        ),
        null,
    );
});

// ── location branch nuances ──────────────────────────────────────────────────
test("validCandidate: non-string location is dropped (no location key)", () => {
    const out = validCandidate(
        { title: "T", starts_at: at(DAY), ends_at: at(DAY + 3600_000), location: 12345 },
        NOW,
    );
    assert.ok(out);
    assert.equal(Object.prototype.hasOwnProperty.call(out, "location"), false);
});
test("validCandidate: empty-string location is dropped (falsy)", () => {
    const out = validCandidate(
        { title: "T", starts_at: at(DAY), ends_at: at(DAY + 3600_000), location: "" },
        NOW,
    );
    assert.ok(out);
    assert.equal(Object.prototype.hasOwnProperty.call(out, "location"), false);
});

// ── default `now` argument (uses real clock; assert robustly, not on Date.now) ─
test("validCandidate: uses real `now` by default for a clearly-valid near-future event", () => {
    // A 1h event one hour from the actual current time is inside the window for
    // ANY real clock value → deterministic regardless of when the test runs.
    const start = new Date(Date.now() + 3600_000).toISOString();
    const end = new Date(Date.now() + 7200_000).toISOString();
    const out = validCandidate({ title: "Default-now", starts_at: start, ends_at: end });
    assert.ok(out, "an event 1h–2h from real now must validate with the default clock");
});

test("validCandidate: extra/unknown fields are ignored (only the 4 known keys survive)", () => {
    const out = validCandidate(
        {
            title: "T",
            starts_at: at(DAY),
            ends_at: at(DAY + 3600_000),
            attendees: ["a@b.com"],
            __proto__: { polluted: true },
        },
        NOW,
    );
    assert.ok(out);
    assert.deepEqual(Object.keys(out).sort(), ["ends_at", "starts_at", "title"]);
});

// ════════════════════════════════════════════════════════════════════════════
//  mintCalendarSuggestion — the deterministic draft (REAL signer, REAL store).
// ════════════════════════════════════════════════════════════════════════════

const SECRET = "extraction-test-moat-secret-".padEnd(48, "x");

/** Run `fn` with SHINRAI_MOAT_SECRET set to `secret` (unset when undefined), restored after. */
function withSecret<T>(secret: string | undefined, fn: () => T): T {
    const prev = process.env.SHINRAI_MOAT_SECRET;
    if (secret === undefined) delete process.env.SHINRAI_MOAT_SECRET;
    else process.env.SHINRAI_MOAT_SECRET = secret;
    try {
        return fn();
    } finally {
        if (prev === undefined) delete process.env.SHINRAI_MOAT_SECRET;
        else process.env.SHINRAI_MOAT_SECRET = prev;
    }
}

const SOURCE = { thread_id: "th-kickoff", subject: "会議のご案内", sender: "tanaka@example.co.jp" };

test("mintCalendarSuggestion: Corporate + moat secret → ONE pending calendar_create_event draft that invites nobody", () => {
    const tenant = freshTenant();
    const candidate = validCandidate(
        { title: "予算会議", starts_at: at(4 * DAY), ends_at: at(4 * DAY + 3600_000), location: "東京本社 会議室A" },
        NOW,
    )!;
    const signed = withSecret(SECRET, () => mintCalendarSuggestion(tenant, "corporate", SOURCE, candidate));
    assert.ok(signed, "a draft is minted");
    const drafts = getDb().open(tenant, "corporate").listDrafts("pending");
    assert.equal(drafts.length, 1);
    assert.equal(drafts[0]!.draft_id, signed.draft_id);
    assert.equal(drafts[0]!.action_kind, "calendar_create_event");
    assert.equal(drafts[0]!.title, "New event: 予算会議");
    const body = verifiedDraftBody(drafts[0]!.token, { secret: SECRET });
    assert.ok(body, "the stored token verifies under the moat secret");
    assert.equal(body.attendees, "", "approving it invites nobody");
    assert.equal(body.attach_meet, "false");
    assert.equal(body.title, "予算会議", "the JA title round-trips byte-intact");
    assert.equal(body.location, "東京本社 会議室A");
    assert.equal(body.starts_at, at(4 * DAY));
    assert.equal(body.ends_at, at(4 * DAY + 3600_000));
    assert.match(body.notes, /thread th-kickoff/);
    assert.match(body.notes, /tanaka@example\.co\.jp/);
    assert.match(body.notes, /件名「会議のご案内」/, "the notes are bilingual and name the source");
    assert.equal(verifiedDraftBody(drafts[0]!.token, { secret: "y".repeat(48) }), null, "another secret does not verify it");
});

test("mintCalendarSuggestion: ONE dock-calendar note, in the assistant's voice, bilingual, under the ✦ calendar chat", () => {
    const tenant = freshTenant();
    const candidate = validCandidate({ title: "Sync", starts_at: at(DAY), ends_at: at(DAY + 3600_000) }, NOW)!;
    withSecret(SECRET, () => mintCalendarSuggestion(tenant, "corporate", SOURCE, candidate));
    const turns = dockTurns(tenant, "corporate");
    assert.equal(turns.length, 1, "exactly one provenance note");
    assert.equal(turns[0]!.role, "assistant", "never stored in the user's voice");
    assert.equal(turns[0]!.persona, "calendar");
    assert.match(turns[0]!.content, /Approvals/);
    assert.match(turns[0]!.content, /承認/);
    assert.match(turns[0]!.content, /tanaka@example\.co\.jp/);
    assert.equal(getDb().open(tenant, "corporate").getChat("dock-calendar")?.title, "✦ calendar");
});

test("mintCalendarSuggestion: Education → null, and nothing is stored in either namespace", () => {
    const tenant = freshTenant();
    const candidate = validCandidate({ title: "Seminar", starts_at: at(DAY), ends_at: at(DAY + 3600_000) }, NOW)!;
    assert.equal(withSecret(SECRET, () => mintCalendarSuggestion(tenant, "education", SOURCE, candidate)), null);
    for (const product of ["education", "corporate"] as const) {
        assert.equal(getDb().open(tenant, product).listDrafts("pending").length, 0, `${product}: no draft`);
        assert.equal(dockTurns(tenant, product).length, 0, `${product}: no note`);
    }
});

test("mintCalendarSuggestion: no moat secret → null, nothing stored", () => {
    const tenant = freshTenant();
    const candidate = validCandidate({ title: "Kickoff", starts_at: at(3 * DAY), ends_at: at(3 * DAY + 3600_000) }, NOW)!;
    assert.equal(withSecret(undefined, () => mintCalendarSuggestion(tenant, "corporate", SOURCE, candidate)), null);
    assert.equal(getDb().open(tenant, "corporate").listDrafts("pending").length, 0);
    assert.equal(dockTurns(tenant, "corporate").length, 0);
});

test("mintCalendarSuggestion: a moat secret that is too short → null (warns, never throws), nothing stored", async () => {
    const tenant = freshTenant();
    const candidate = validCandidate({ title: "Kickoff", starts_at: at(3 * DAY), ends_at: at(3 * DAY + 3600_000) }, NOW)!;
    const signed = await withSilencedWarn(async () =>
        withSecret("too-short", () => mintCalendarSuggestion(tenant, "corporate", SOURCE, candidate)),
    );
    assert.equal(signed, null);
    assert.equal(getDb().open(tenant, "corporate").listDrafts("pending").length, 0);
    assert.equal(dockTurns(tenant, "corporate").length, 0);
});

test("mintCalendarSuggestion: separation — one tenant's draft is invisible to another tenant", () => {
    const a = freshTenant();
    const b = freshTenant();
    const candidate = validCandidate({ title: "T", starts_at: at(DAY), ends_at: at(DAY + 3600_000) }, NOW)!;
    withSecret(SECRET, () => mintCalendarSuggestion(a, "corporate", SOURCE, candidate));
    assert.equal(getDb().open(a, "corporate").listDrafts("pending").length, 1);
    assert.equal(getDb().open(b, "corporate").listDrafts("pending").length, 0);
    assert.equal(dockTurns(b, "corporate").length, 0);
});

test("mintCalendarSuggestion: a sender that is not a plain address is never written into the draft or the note", () => {
    const tenant = freshTenant();
    const candidate = validCandidate({ title: "T", starts_at: at(DAY), ends_at: at(DAY + 3600_000) }, NOW)!;
    const source = { ...SOURCE, sender: 'x" onclick=alert(1) <a@b.example>' };
    withSecret(SECRET, () => mintCalendarSuggestion(tenant, "corporate", source, candidate));
    const [draft] = getDb().open(tenant, "corporate").listDrafts("pending");
    const body = verifiedDraftBody(draft!.token, { secret: SECRET });
    assert.ok(body);
    assert.match(body.notes, /an unknown sender/);
    assert.ok(!body.notes.includes("onclick") && !draft!.summary.includes("onclick"));
    assert.ok(!dockTurns(tenant, "corporate")[0]!.content.includes("onclick"));
});

// ════════════════════════════════════════════════════════════════════════════
//  validCandidate — ADVERSARIAL GAP-FILL (critic pass): boundary no-ops,
//  short-circuit branches, parse leniency, and the asymmetric location rules.
// ════════════════════════════════════════════════════════════════════════════

test("validCandidate: title of exactly 200 chars survives un-truncated (cap is <=, slice no-op)", () => {
    const exact = "z".repeat(200);
    const out = validCandidate(
        { title: exact, starts_at: at(DAY), ends_at: at(DAY + 3600_000) },
        NOW,
    );
    assert.equal(out?.title, exact, "exactly-200 title is the inclusive cap edge");
    assert.equal(out?.title.length, 200);
});

test("validCandidate: title trims FIRST then caps — padded 250-char body → 200", () => {
    // Leading/trailing whitespace is stripped, then the body is sliced to 200.
    const out = validCandidate(
        { title: "  " + "y".repeat(250) + "  ", starts_at: at(DAY), ends_at: at(DAY + 3600_000) },
        NOW,
    );
    assert.equal(out?.title.length, 200, "trim-then-slice yields exactly 200");
    assert.equal(out?.title.startsWith("y"), true, "no leading whitespace survived");
    assert.equal(out?.title.endsWith("y"), true, "no trailing whitespace survived");
});

test("validCandidate: location of exactly 200 chars survives un-truncated (cap no-op)", () => {
    const exact = "L".repeat(200);
    const out = validCandidate(
        { title: "T", starts_at: at(DAY), ends_at: at(DAY + 3600_000), location: exact },
        NOW,
    );
    assert.equal(out?.location, exact);
    assert.equal(out?.location?.length, 200);
});

test("validCandidate: whitespace-only location is PRESERVED (only empty string is dropped — asymmetry vs title)", () => {
    // Unlike `title` (which is trim()ed before the empty check), `location` is
    // only dropped when falsy. A non-empty whitespace string is truthy → kept
    // verbatim (NOT trimmed). This pins the real, asymmetric behavior.
    const out = validCandidate(
        { title: "T", starts_at: at(DAY), ends_at: at(DAY + 3600_000), location: "   " },
        NOW,
    );
    assert.ok(out);
    assert.equal(Object.prototype.hasOwnProperty.call(out, "location"), true, "whitespace location is kept");
    assert.equal(out?.location, "   ", "location is NOT trimmed (verbatim)");
});

test("validCandidate: null location is dropped (typeof null === 'object', not 'string')", () => {
    const out = validCandidate(
        { title: "T", starts_at: at(DAY), ends_at: at(DAY + 3600_000), location: null },
        NOW,
    );
    assert.ok(out);
    assert.equal(Object.prototype.hasOwnProperty.call(out, "location"), false);
});

test("validCandidate: empty-string starts_at → null (Date.parse('') is NaN)", () => {
    assert.equal(
        validCandidate({ title: "T", starts_at: "", ends_at: at(DAY) }, NOW),
        null,
    );
});

test("validCandidate: empty-string ends_at → null (Date.parse('') is NaN)", () => {
    assert.equal(
        validCandidate({ title: "T", starts_at: at(DAY), ends_at: "" }, NOW),
        null,
    );
});

test("validCandidate: minimal positive duration of 1ms is accepted (> 0 lower edge)", () => {
    const out = validCandidate(
        { title: "Blip", starts_at: at(DAY), ends_at: at(DAY + 1) },
        NOW,
    );
    assert.ok(out, "1ms is the inclusive lower edge of the positive-duration rule");
});

test("validCandidate: a non-ISO but Date.parse-able string is accepted and stored verbatim", () => {
    // Date.parse is lenient (accepts 'YYYY-MM-DD'); the module preserves the raw
    // input strings (it does not normalize them) — the agent re-parses downstream.
    const out = validCandidate(
        { title: "Date-only", starts_at: "2026-12-01", ends_at: "2026-12-01T01:00:00Z" },
        NOW,
    );
    assert.ok(out, "a parseable date-only string validates");
    assert.equal(out?.starts_at, "2026-12-01", "raw start string is stored verbatim, not normalized");
    assert.equal(out?.ends_at, "2026-12-01T01:00:00Z", "raw end string is stored verbatim");
});

test("validCandidate: boolean primitive → null (typeof !== 'object')", () => {
    assert.equal(validCandidate(true, NOW), null);
});

test("validCandidate: a function value → null (typeof 'function', not 'object')", () => {
    assert.equal(validCandidate(() => ({ title: "x" }), NOW), null);
});

test("validCandidate: title that is whitespace AFTER a leading non-space is kept (only fully-blank is rejected)", () => {
    // 'a ' trims to 'a' (non-empty) → accepted; pins the trim().length check.
    const out = validCandidate(
        { title: "a ", starts_at: at(DAY), ends_at: at(DAY + 3600_000) },
        NOW,
    );
    assert.equal(out?.title, "a");
});

test("validCandidate: the returned object is a fresh literal (no aliasing of the input object)", () => {
    const input: Record<string, unknown> = {
        title: "Aliased?",
        starts_at: at(DAY),
        ends_at: at(DAY + 3600_000),
        secret: "must-not-survive",
    };
    const out = validCandidate(input, NOW);
    assert.ok(out);
    assert.notEqual(out, input, "output must not be the same reference as input");
    assert.equal(Object.prototype.hasOwnProperty.call(out, "secret"), false, "extra keys never copied through");
});
