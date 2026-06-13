/**
 * Unit tests for src/lib/dockLauncher.ts — the header↔page dock bridge.
 *
 * Pure, hermetic, deterministic. The ONLY I/O the module touches is the
 * browser `window` global (CustomEvent dispatch), which we mock fully.
 * No network/db/subprocess/fs, no Date.now flakiness.
 *
 * Run:
 *   node --experimental-strip-types --test tests/unit/dockLauncher.test.mts
 */
import { test, beforeEach, afterEach } from "node:test";
import assert from "node:assert/strict";

import {
    DOCK_TOGGLE_EVENT,
    DOCK_OPEN_CHANGED_EVENT,
    toggleAssistantDock,
    isDockPage,
} from "../../src/lib/dockLauncher.ts";

// ---------------------------------------------------------------------------
// window mock — capture every dispatched event without any real browser.
// ---------------------------------------------------------------------------

interface DispatchedRecord {
    type: string;
    detail: unknown;
    isCustomEvent: boolean;
}

let dispatched: DispatchedRecord[];
const originalWindow = (globalThis as Record<string, unknown>).window;
const originalCustomEvent = (globalThis as Record<string, unknown>).CustomEvent;

// A minimal, faithful CustomEvent polyfill so the module's
// `new CustomEvent(...)` works under node:test.
class MockCustomEvent {
    type: string;
    detail: unknown;
    constructor(type: string, init?: { detail?: unknown }) {
        this.type = type;
        this.detail = init?.detail;
    }
}

beforeEach(() => {
    dispatched = [];
    (globalThis as Record<string, unknown>).CustomEvent = MockCustomEvent;
    (globalThis as Record<string, unknown>).window = {
        dispatchEvent(evt: { type: string; detail?: unknown }) {
            dispatched.push({
                type: evt.type,
                detail: evt.detail,
                isCustomEvent: evt instanceof MockCustomEvent,
            });
            return true;
        },
    };
});

afterEach(() => {
    if (originalWindow === undefined) {
        delete (globalThis as Record<string, unknown>).window;
    } else {
        (globalThis as Record<string, unknown>).window = originalWindow;
    }
    if (originalCustomEvent === undefined) {
        delete (globalThis as Record<string, unknown>).CustomEvent;
    } else {
        (globalThis as Record<string, unknown>).CustomEvent = originalCustomEvent;
    }
});

// ---------------------------------------------------------------------------
// Exported event-name constants
// ---------------------------------------------------------------------------

test("DOCK_TOGGLE_EVENT has the canonical namespaced value", () => {
    assert.equal(DOCK_TOGGLE_EVENT, "shinrai:dock-toggle");
});

test("DOCK_OPEN_CHANGED_EVENT has the canonical namespaced value", () => {
    assert.equal(DOCK_OPEN_CHANGED_EVENT, "shinrai:dock-open-changed");
});

test("the two event constants are distinct (no aliasing collision)", () => {
    assert.notEqual(DOCK_TOGGLE_EVENT, DOCK_OPEN_CHANGED_EVENT);
});

test("event constants are strings", () => {
    assert.equal(typeof DOCK_TOGGLE_EVENT, "string");
    assert.equal(typeof DOCK_OPEN_CHANGED_EVENT, "string");
});

// ---------------------------------------------------------------------------
// toggleAssistantDock()
// ---------------------------------------------------------------------------

test("toggleAssistantDock dispatches exactly one event", () => {
    toggleAssistantDock();
    assert.equal(dispatched.length, 1);
});

test("toggleAssistantDock dispatches the DOCK_TOGGLE_EVENT type", () => {
    toggleAssistantDock();
    assert.equal(dispatched[0].type, DOCK_TOGGLE_EVENT);
    assert.equal(dispatched[0].type, "shinrai:dock-toggle");
});

test("toggleAssistantDock dispatches a CustomEvent instance", () => {
    toggleAssistantDock();
    assert.equal(dispatched[0].isCustomEvent, true);
});

test("toggleAssistantDock does NOT dispatch the open-changed event", () => {
    toggleAssistantDock();
    assert.equal(
        dispatched.some((d) => d.type === DOCK_OPEN_CHANGED_EVENT),
        false,
    );
});

test("toggleAssistantDock toggle event carries no detail payload", () => {
    toggleAssistantDock();
    assert.equal(dispatched[0].detail, undefined);
});

test("toggleAssistantDock is idempotent in shape — N calls = N identical events", () => {
    toggleAssistantDock();
    toggleAssistantDock();
    toggleAssistantDock();
    assert.equal(dispatched.length, 3);
    for (const rec of dispatched) {
        assert.equal(rec.type, DOCK_TOGGLE_EVENT);
        assert.equal(rec.isCustomEvent, true);
    }
});

test("toggleAssistantDock returns undefined (no leaked dispatch result)", () => {
    const result = toggleAssistantDock();
    assert.equal(result, undefined);
});

// fail-closed-ish behavior: if window.dispatchEvent throws, the error
// propagates (it does NOT silently swallow). We assert the real contract.
test("toggleAssistantDock propagates dispatchEvent errors (no silent swallow)", () => {
    (globalThis as Record<string, unknown>).window = {
        dispatchEvent() {
            throw new Error("dispatch boom");
        },
    };
    assert.throws(() => toggleAssistantDock(), /dispatch boom/);
});

// ---------------------------------------------------------------------------
// isDockPage(pathname) — returns true when the 2nd path segment is a real
// dock page, false for the chrome pages (assistant/approvals/settings) and
// for too-short / empty paths.
//
// Implementation: pathname.split("/").filter(Boolean)[1]
//   index [0] = first segment (e.g. locale "en"/"ja"), [1] = the page.
// ---------------------------------------------------------------------------

test("isDockPage true for a normal locale-prefixed dock page (EN)", () => {
    assert.equal(isDockPage("/en/email"), true);
});

test("isDockPage true for a normal locale-prefixed dock page (JA segment)", () => {
    // bilingual: a JA-locale path with a dock page in the 2nd slot
    assert.equal(isDockPage("/ja/files"), true);
});

test("isDockPage true for brain/grading/exams/meetings dock pages", () => {
    assert.equal(isDockPage("/en/brain"), true);
    assert.equal(isDockPage("/en/grading"), true);
    assert.equal(isDockPage("/en/exams"), true);
    assert.equal(isDockPage("/en/meetings"), true);
});

test("isDockPage false for chrome page 'assistant'", () => {
    assert.equal(isDockPage("/en/assistant"), false);
});

test("isDockPage false for chrome page 'approvals'", () => {
    assert.equal(isDockPage("/en/approvals"), false);
});

test("isDockPage false for chrome page 'settings'", () => {
    assert.equal(isDockPage("/en/settings"), false);
});

test("isDockPage false when 2nd segment is missing (root locale only)", () => {
    // "/en" -> filter(Boolean) -> ["en"], [1] is undefined -> Boolean(undefined) false
    assert.equal(isDockPage("/en"), false);
});

test("isDockPage false for empty string", () => {
    assert.equal(isDockPage(""), false);
});

test("isDockPage false for root slash only", () => {
    assert.equal(isDockPage("/"), false);
});

test("isDockPage false for a single segment with no leading slash", () => {
    // "en".split("/").filter(Boolean) -> ["en"], [1] undefined
    assert.equal(isDockPage("en"), false);
});

test("isDockPage handles trailing slash without producing an empty segment", () => {
    // filter(Boolean) drops the trailing-empty segment -> ["en","email"]
    assert.equal(isDockPage("/en/email/"), true);
});

test("isDockPage collapses duplicate slashes (filter(Boolean) drops empties)", () => {
    // "//en//email" -> filter -> ["en","email"], [1] = "email"
    assert.equal(isDockPage("//en//email"), true);
});

test("isDockPage uses the SECOND segment, not the first — first-segment chrome name is ignored", () => {
    // "assistant" in the FIRST slot must NOT cause a false; 2nd seg "email" is the page
    assert.equal(isDockPage("/assistant/email"), true);
});

test("isDockPage false when chrome name appears in the SECOND slot regardless of first", () => {
    assert.equal(isDockPage("/anything/settings"), false);
    assert.equal(isDockPage("/foo/approvals"), false);
    assert.equal(isDockPage("/bar/assistant"), false);
});

test("isDockPage true for deep paths (only the 2nd segment matters)", () => {
    // "/en/email/thread/123" -> [1] = "email"
    assert.equal(isDockPage("/en/email/thread/123"), true);
    // even if a deeper segment is a chrome name, only [1] is checked
    assert.equal(isDockPage("/en/email/settings"), true);
});

test("isDockPage exact-match only — substring of chrome name is a dock page", () => {
    // "settings-export" is NOT in the chrome list -> true
    assert.equal(isDockPage("/en/settings-export"), true);
    // "approvalsx" is not exactly "approvals"
    assert.equal(isDockPage("/en/approvalsx"), true);
});

test("isDockPage is case-sensitive (chrome list is lowercase)", () => {
    // "Settings" !== "settings" -> treated as a dock page
    assert.equal(isDockPage("/en/Settings"), true);
    assert.equal(isDockPage("/en/ASSISTANT"), true);
});

test("isDockPage returns a strict boolean primitive (Boolean() wrap)", () => {
    const v = isDockPage("/en/email");
    assert.equal(typeof v, "boolean");
    const f = isDockPage("/en");
    assert.equal(typeof f, "boolean");
});

test("isDockPage false when only a single chrome segment exists at index 0 (no 2nd)", () => {
    // "/settings" -> ["settings"], [1] undefined -> false (not because it's chrome,
    // but because there is no 2nd segment). Documents the index semantics.
    assert.equal(isDockPage("/settings"), false);
});

test("isDockPage handles a query-like raw segment without crashing (no parsing)", () => {
    // The function does not parse query strings; "email?x=1" is a literal segment
    // and is NOT exactly a chrome name -> true.
    assert.equal(isDockPage("/en/email?x=1"), true);
});

test("isDockPage does not depend on window (pure function)", () => {
    delete (globalThis as Record<string, unknown>).window;
    assert.equal(isDockPage("/en/email"), true);
    assert.equal(isDockPage("/en/settings"), false);
});

// ---------------------------------------------------------------------------
// ADVERSARIAL COVERAGE ADDITIONS (gap fill)
// ---------------------------------------------------------------------------

// --- toggleAssistantDock: fail-loud when the browser global is absent ---

test("toggleAssistantDock throws (fail-loud) when window is undefined", () => {
    // SSR / non-browser context: the module references `window` directly,
    // so a missing global must blow up loudly, not silently no-op.
    delete (globalThis as Record<string, unknown>).window;
    assert.throws(() => toggleAssistantDock());
    // dispatched stays empty — nothing was emitted.
    assert.equal(dispatched.length, 0);
});

test("toggleAssistantDock throws (fail-loud) when window.dispatchEvent is missing", () => {
    (globalThis as Record<string, unknown>).window = {}; // window with no dispatchEvent
    assert.throws(() => toggleAssistantDock(), TypeError);
});

test("toggleAssistantDock constructs the CustomEvent with the exact event name (1 arg)", () => {
    // Spy on the constructor to prove the type string passed in is the toggle
    // constant and that NO detail init object is supplied.
    const seen: { type: string; init: unknown }[] = [];
    class SpyCustomEvent extends MockCustomEvent {
        constructor(type: string, init?: { detail?: unknown }) {
            super(type, init);
            seen.push({ type, init });
        }
    }
    (globalThis as Record<string, unknown>).CustomEvent = SpyCustomEvent;
    toggleAssistantDock();
    assert.equal(seen.length, 1);
    assert.equal(seen[0].type, DOCK_TOGGLE_EVENT);
    assert.equal(seen[0].init, undefined); // no init object at all
});

test("toggleAssistantDock event has no own 'detail' key set to a value (truly payload-free)", () => {
    toggleAssistantDock();
    // detail resolves to undefined AND the toggle was emitted exactly once
    assert.equal(dispatched.length, 1);
    assert.equal(dispatched[0].detail, undefined);
    assert.equal(dispatched[0].type, "shinrai:dock-toggle");
});

// --- isDockPage: bilingual (real CJK 2nd segment), the SHINRAI JA/EN invariant ---

test("isDockPage true for a real CJK (JA) page name in the 2nd slot — bilingual invariant", () => {
    // The function is byte/Unicode agnostic: a Japanese page label in slot [1]
    // is not a chrome name → it is a dock page. Proves no latin-only assumption.
    assert.equal(isDockPage("/ja/メール"), true);
    assert.equal(isDockPage("/ja/会議"), true);
});

// --- isDockPage: each chrome name walled in the 2nd slot under a JA locale too ---

test("isDockPage false for each chrome page under a JA locale prefix", () => {
    assert.equal(isDockPage("/ja/assistant"), false);
    assert.equal(isDockPage("/ja/approvals"), false);
    assert.equal(isDockPage("/ja/settings"), false);
});

// --- isDockPage: whitespace-only segment is truthy → treated as a dock page ---

test("isDockPage treats a whitespace-only 2nd segment as a (non-chrome) dock page", () => {
    // filter(Boolean) keeps " " (truthy); it is not in the chrome list → true.
    // Documents that the function does NOT trim/sanitize segments.
    assert.equal(isDockPage("/en/%20"), true); // literal "%20" segment
    assert.equal(isDockPage("/en/ "), true); // literal space segment
});

// --- isDockPage: chrome name with surrounding whitespace is NOT matched (exact) ---

test("isDockPage true when a chrome name has surrounding whitespace (no trim, exact match)", () => {
    assert.equal(isDockPage("/en/ settings"), true);
    assert.equal(isDockPage("/en/settings "), true);
});

// --- isDockPage: chrome name as the ONLY (first) segment with a 2nd dock page ---

test("isDockPage ignores chrome names everywhere except slot [1]", () => {
    // chrome name in slot [0] and slot [2]+, real page in slot [1] → true
    assert.equal(isDockPage("/settings/email/approvals"), true);
    // chrome name in slot [1] wins even when slot [0] is a dock page name
    assert.equal(isDockPage("/email/settings"), false);
});

// --- isDockPage: distinguishes "false because missing" vs "false because chrome" ---

test("isDockPage false-because-missing and false-because-chrome both return false", () => {
    // No 2nd segment → false (missing).
    assert.equal(isDockPage("/en"), false);
    // 2nd segment present but is a chrome name → false (walled).
    assert.equal(isDockPage("/en/approvals"), false);
    // Sanity: a present non-chrome 2nd segment → true.
    assert.equal(isDockPage("/en/inbox"), true);
});

// --- isDockPage: never dispatches / never touches window even when window throws ---

test("isDockPage never invokes window.dispatchEvent (no side effect, no event emitted)", () => {
    (globalThis as Record<string, unknown>).window = {
        dispatchEvent() {
            throw new Error("isDockPage must never dispatch");
        },
    };
    assert.equal(isDockPage("/en/email"), true);
    assert.equal(isDockPage("/en/settings"), false);
    assert.equal(dispatched.length, 0);
});

// --- isDockPage: many-slash and dot segments ---

test("isDockPage collapses many consecutive slashes before slot [1]", () => {
    assert.equal(isDockPage("///en///files"), true);
    assert.equal(isDockPage("///en///settings"), false);
});

test("isDockPage treats '.' / '..' segments as ordinary (non-chrome) — no path normalization", () => {
    // filter(Boolean) keeps "." and ".."; neither is a chrome name.
    assert.equal(isDockPage("/en/."), true);
    assert.equal(isDockPage("/./settings"), false); // [0]=".", [1]="settings" → walled
});
