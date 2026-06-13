// Hermetic unit tests for src/lib/assistantSuggestions.ts
//
// The source's ONLY import is `import type { Messages, Product } from "@/lib/i18n"`,
// which `--experimental-strip-types` erases at runtime — so importing the source
// drags in NO React/Next/CSS/i18n module and touches NO network/db/fs/subprocess.
// We still register the project's `_alias-hook.mjs` for defense-in-depth: any stray
// `@/` runtime resolution maps to an empty module. Everything here is pure,
// deterministic, and offline.
//
// Run:
//   node --experimental-strip-types --test tests/unit/assistantSuggestions.test.mts
//
// SHINRAI invariants exercised:
//  - bilingual JA/EN: starterSuggestions copies labels/prompts verbatim from the
//    locale `Messages` bundle — no translation/mutation, identifiers stay canonical.
//  - fail-closed-on-bad-input: normalizeSuggestions never throws and never fabricates
//    content from non-conforming input; it returns [] rather than leaking garbage.

import { test } from "node:test";
import assert from "node:assert/strict";
import { register } from "node:module";
import { pathToFileURL } from "node:url";

// Register the alias hook so any stray @/ runtime import resolves hermetically.
// (The source's @/ import is type-only and already erased, but this is belt-and-suspenders.)
register("./_alias-hook.mjs", pathToFileURL(import.meta.dirname + "/"));

const {
    starterSuggestions,
    normalizeSuggestions,
}: typeof import("../../src/lib/assistantSuggestions.ts") = await import(
    "../../src/lib/assistantSuggestions.ts"
);

// --- Hermetic locale fixtures -------------------------------------------------
// Minimal stand-ins for the 12 hero keys the source actually reads. Values are
// deliberately distinct (incl. a JA bundle) so we can prove the exact key→field wiring.

const EN = {
    heroCorp1: "Summarize my latest emails",
    heroCorp1Prompt: "Summarize my latest emails for me, prioritising the urgent ones.",
    heroCorp2: "Draft a reply",
    heroCorp2Prompt: "Draft a reply to the most recent email in my inbox.",
    heroCorp3: "What's on my calendar",
    heroCorp3Prompt: "What's on my calendar this week?",
    heroEdu1: "Grade the latest submission",
    heroEdu1Prompt: "Grade the latest submission against the rubric.",
    heroEdu2: "Author an exam",
    heroEdu2Prompt: "Author a 10-question exam on the chapter.",
    heroEdu3: "Summarize student progress",
    heroEdu3Prompt: "Summarize the class's progress this term.",
} as const;

const JA = {
    heroCorp1: "最新のメールを要約して",
    heroCorp1Prompt: "緊急のものを優先して、最新のメールを要約してください。",
    heroCorp2: "返信を作成して",
    heroCorp2Prompt: "受信トレイの最新のメールへの返信を作成してください。",
    heroCorp3: "今週の予定は？",
    heroCorp3Prompt: "今週のカレンダーには何がありますか？",
    heroEdu1: "最新の答案を採点して",
    heroEdu1Prompt: "ルーブリックに照らして最新の答案を採点してください。",
    heroEdu2: "試験を作成して",
    heroEdu2Prompt: "章に関する10問の試験を作成してください。",
    heroEdu3: "生徒の進捗を要約して",
    heroEdu3Prompt: "今学期のクラスの進捗を要約してください。",
} as const;

// The source only reads the 12 hero keys; cast through unknown to satisfy the
// (erased-at-runtime) Messages type without enumerating the full bundle.
const enMessages = EN as unknown as Parameters<typeof starterSuggestions>[1];
const jaMessages = JA as unknown as Parameters<typeof starterSuggestions>[1];

// =============================================================================
// starterSuggestions
// =============================================================================

test("starterSuggestions(corporate, EN) returns the 3 corp hero pairs in order", () => {
    const out = starterSuggestions("corporate", enMessages);
    assert.deepEqual(out, [
        { label: EN.heroCorp1, prompt: EN.heroCorp1Prompt },
        { label: EN.heroCorp2, prompt: EN.heroCorp2Prompt },
        { label: EN.heroCorp3, prompt: EN.heroCorp3Prompt },
    ]);
});

test("starterSuggestions(education, EN) returns the 3 edu hero pairs in order", () => {
    const out = starterSuggestions("education", enMessages);
    assert.deepEqual(out, [
        { label: EN.heroEdu1, prompt: EN.heroEdu1Prompt },
        { label: EN.heroEdu2, prompt: EN.heroEdu2Prompt },
        { label: EN.heroEdu3, prompt: EN.heroEdu3Prompt },
    ]);
});

test("starterSuggestions always returns exactly 3 suggestions per product", () => {
    assert.equal(starterSuggestions("corporate", enMessages).length, 3);
    assert.equal(starterSuggestions("education", enMessages).length, 3);
});

test("starterSuggestions: corporate vs education are disjoint (Edu⟂Corp surface separation)", () => {
    const corp = starterSuggestions("corporate", enMessages);
    const edu = starterSuggestions("education", enMessages);
    const corpLabels = new Set(corp.map((s) => s.label));
    for (const e of edu) {
        assert.ok(
            !corpLabels.has(e.label),
            `edu label leaked into corp set: ${e.label}`,
        );
    }
    // No corp prompt may surface in the education starter set, and vice-versa.
    const corpPrompts = new Set(corp.map((s) => s.prompt));
    for (const e of edu) {
        assert.ok(!corpPrompts.has(e.prompt), `edu prompt collided with corp: ${e.prompt}`);
    }
});

test("starterSuggestions: any non-'education' product falls through to the corporate branch", () => {
    // Branch coverage: the function gates ONLY on === "education"; anything else
    // (including an out-of-union value) takes the corporate path. Documents that
    // behaviour and guards against an accidental flip of the condition.
    const corp = starterSuggestions("corporate", enMessages);
    const bogus = starterSuggestions(
        "corporate-ish" as unknown as Parameters<typeof starterSuggestions>[0],
        enMessages,
    );
    assert.deepEqual(bogus, corp);
});

test("starterSuggestions is bilingual: JA bundle yields JA copy verbatim, no translation/mutation", () => {
    const out = starterSuggestions("corporate", jaMessages);
    assert.deepEqual(out, [
        { label: JA.heroCorp1, prompt: JA.heroCorp1Prompt },
        { label: JA.heroCorp2, prompt: JA.heroCorp2Prompt },
        { label: JA.heroCorp3, prompt: JA.heroCorp3Prompt },
    ]);
    // Labels are copied byte-for-byte (identifiers/content stay canonical).
    assert.equal(out[0].label, "最新のメールを要約して");
});

test("starterSuggestions copies references straight from the bundle (no extra fields)", () => {
    const out = starterSuggestions("education", enMessages);
    for (const s of out) {
        assert.deepEqual(Object.keys(s).sort(), ["label", "prompt"]);
    }
});

test("starterSuggestions does not mutate the passed messages bundle", () => {
    const snapshot = JSON.stringify(EN);
    starterSuggestions("corporate", enMessages);
    starterSuggestions("education", enMessages);
    assert.equal(JSON.stringify(EN), snapshot);
});

test("starterSuggestions returns fresh arrays on each call (no shared mutable state)", () => {
    const a = starterSuggestions("corporate", enMessages);
    const b = starterSuggestions("corporate", enMessages);
    assert.notEqual(a, b, "should be a new array each call");
    assert.deepEqual(a, b, "but value-equal");
});

// =============================================================================
// normalizeSuggestions — happy paths
// =============================================================================

test("normalizeSuggestions: array of strings → {label, prompt} with both = trimmed string", () => {
    const out = normalizeSuggestions(["  hello  ", "world"]);
    assert.deepEqual(out, [
        { label: "hello", prompt: "hello" },
        { label: "world", prompt: "world" },
    ]);
});

test("normalizeSuggestions: object with label+prompt is preserved (both trimmed)", () => {
    const out = normalizeSuggestions([{ label: "  L  ", prompt: "  P  " }]);
    assert.deepEqual(out, [{ label: "L", prompt: "P" }]);
});

test("normalizeSuggestions: object with label but no prompt → prompt defaults to label", () => {
    const out = normalizeSuggestions([{ label: "OnlyLabel" }]);
    assert.deepEqual(out, [{ label: "OnlyLabel", prompt: "OnlyLabel" }]);
});

test("normalizeSuggestions: object with empty/whitespace prompt → prompt falls back to label", () => {
    const out = normalizeSuggestions([{ label: "L", prompt: "   " }]);
    assert.deepEqual(out, [{ label: "L", prompt: "L" }]);
});

test("normalizeSuggestions: JA strings are trimmed and preserved verbatim (bilingual)", () => {
    const out = normalizeSuggestions(["　全角空白テスト　".replace(/　/g, " ").trim()]);
    // also test real JA content
    const out2 = normalizeSuggestions(["  議事録を作成  "]);
    assert.deepEqual(out2, [{ label: "議事録を作成", prompt: "議事録を作成" }]);
    assert.equal(out[0].label, "全角空白テスト");
});

test("normalizeSuggestions: mixed string + object entries both normalize", () => {
    const out = normalizeSuggestions(["str", { label: "obj", prompt: "p" }]);
    assert.deepEqual(out, [
        { label: "str", prompt: "str" },
        { label: "obj", prompt: "p" },
    ]);
});

// =============================================================================
// normalizeSuggestions — caps & ordering (the >= 3 break)
// =============================================================================

test("normalizeSuggestions caps output at 3 even with more valid items", () => {
    const out = normalizeSuggestions(["a", "b", "c", "d", "e"]);
    assert.equal(out.length, 3);
    assert.deepEqual(out.map((s) => s.label), ["a", "b", "c"]);
});

test("normalizeSuggestions: exactly 3 valid items are all kept", () => {
    const out = normalizeSuggestions(["a", "b", "c"]);
    assert.equal(out.length, 3);
});

test("normalizeSuggestions: skipped invalid items do NOT count toward the cap of 3", () => {
    // The break is `if (out.length >= 3) break;` checked AFTER each push, so invalid
    // items between valid ones are simply skipped; we still collect up to 3 valid ones.
    const out = normalizeSuggestions([
        "a",
        "",          // skipped (empty string)
        null,        // skipped
        { label: "b" },
        42,          // skipped (number)
        { label: "c" },
        "d",         // would be 4th — must be cut
    ]);
    assert.deepEqual(out.map((s) => s.label), ["a", "b", "c"]);
    assert.equal(out.length, 3);
});

// =============================================================================
// normalizeSuggestions — edge / fail-closed / boundary inputs
// =============================================================================

test("normalizeSuggestions: non-array input returns [] (fail-closed, never throws)", () => {
    for (const bad of [undefined, null, 0, 1, "string", true, false, {}, NaN, Symbol("x")]) {
        assert.deepEqual(normalizeSuggestions(bad as unknown), [], `failed for ${String(bad)}`);
    }
});

test("normalizeSuggestions: empty array returns []", () => {
    assert.deepEqual(normalizeSuggestions([]), []);
});

test("normalizeSuggestions: empty / whitespace-only strings are dropped", () => {
    assert.deepEqual(normalizeSuggestions(["", "   ", "\t", "\n"]), []);
});

test("normalizeSuggestions: object with empty/whitespace label is dropped", () => {
    assert.deepEqual(normalizeSuggestions([{ label: "" }, { label: "   " }]), []);
});

test("normalizeSuggestions: object with non-string label is dropped", () => {
    assert.deepEqual(
        normalizeSuggestions([{ label: 123 }, { label: null }, { label: {} }, { prompt: "p" }]),
        [],
    );
});

test("normalizeSuggestions: null / non-object / primitive items are skipped", () => {
    const out = normalizeSuggestions([null, undefined, 7, true, ["nested"], "keep"]);
    assert.deepEqual(out, [{ label: "keep", prompt: "keep" }]);
});

test("normalizeSuggestions: arrays-as-items are skipped (typeof object but no string label)", () => {
    // An array is typeof "object" and truthy, but .label is undefined → dropped.
    assert.deepEqual(normalizeSuggestions([["x", "y"]]), []);
});

test("normalizeSuggestions: object with non-string prompt falls back to label", () => {
    const out = normalizeSuggestions([
        { label: "L1", prompt: 99 },
        { label: "L2", prompt: null },
        { label: "L3", prompt: {} },
    ]);
    assert.deepEqual(out, [
        { label: "L1", prompt: "L1" },
        { label: "L2", prompt: "L2" },
        { label: "L3", prompt: "L3" },
    ]);
});

test("normalizeSuggestions: extra properties on objects are ignored (no leakage)", () => {
    const out = normalizeSuggestions([
        { label: "L", prompt: "P", danger: "drop-me", token: "secret" } as unknown,
    ]);
    assert.deepEqual(out, [{ label: "L", prompt: "P" }]);
    assert.deepEqual(Object.keys(out[0]).sort(), ["label", "prompt"]);
});

test("normalizeSuggestions: does not mutate input items", () => {
    const item = { label: "  L  ", prompt: "  P  " };
    const before = JSON.stringify(item);
    normalizeSuggestions([item]);
    assert.equal(JSON.stringify(item), before);
});

test("normalizeSuggestions: an all-invalid array returns [] (never throws, never fabricates)", () => {
    const out = normalizeSuggestions([null, 1, "", { label: 1 }, { nope: true }, []]);
    assert.deepEqual(out, []);
});

test("normalizeSuggestions: string entries trim leading/trailing whitespace on BOTH fields", () => {
    const out = normalizeSuggestions(["  spaced  "]);
    assert.equal(out[0].label, "spaced");
    assert.equal(out[0].prompt, "spaced");
});

test("normalizeSuggestions: object label is trimmed and used as prompt fallback after trim", () => {
    const out = normalizeSuggestions([{ label: "  trimmed-label  " }]);
    assert.deepEqual(out, [{ label: "trimmed-label", prompt: "trimmed-label" }]);
});

// =============================================================================
// ADVERSARIAL COVERAGE — gaps found by the critic
// =============================================================================

// --- starterSuggestions: the === "education" gate, all non-edu fall-throughs ---

test("starterSuggestions: undefined / null / empty-string product all fall through to corporate", () => {
    // The source gates ONLY on `product === "education"`. Any other value — including
    // nullish or empty — must take the corporate branch (not throw, not return edu).
    const corp = starterSuggestions("corporate", enMessages);
    for (const p of [undefined, null, ""]) {
        const out = starterSuggestions(
            p as unknown as Parameters<typeof starterSuggestions>[0],
            enMessages,
        );
        assert.deepEqual(out, corp, `product=${String(p)} should yield the corporate set`);
    }
});

test("starterSuggestions: a near-miss 'Education' (wrong case) is NOT education (strict ===)", () => {
    // Guards against an accidental case-insensitive comparison sneaking in: only the
    // exact lowercase token routes to the edu surface — anything else is corporate.
    const corp = starterSuggestions("corporate", enMessages);
    const out = starterSuggestions(
        "Education" as unknown as Parameters<typeof starterSuggestions>[0],
        enMessages,
    );
    assert.deepEqual(out, corp);
});

test("starterSuggestions: education set is internally distinct (3 unique labels, 3 unique prompts)", () => {
    const edu = starterSuggestions("education", enMessages);
    assert.equal(new Set(edu.map((s) => s.label)).size, 3);
    assert.equal(new Set(edu.map((s) => s.prompt)).size, 3);
});

test("starterSuggestions: JA education branch also yields JA copy verbatim (bilingual, both products)", () => {
    const out = starterSuggestions("education", jaMessages);
    assert.deepEqual(out, [
        { label: JA.heroEdu1, prompt: JA.heroEdu1Prompt },
        { label: JA.heroEdu2, prompt: JA.heroEdu2Prompt },
        { label: JA.heroEdu3, prompt: JA.heroEdu3Prompt },
    ]);
});

// --- normalizeSuggestions: prototype / boxed-primitive adversaries ---

test("normalizeSuggestions: boxed String object is dropped (typeof object, no string .label)", () => {
    // `new String("x")` is typeof "object" and truthy, but `.label` is undefined →
    // it must NOT be misread as a string entry nor as a labelled object.
    assert.deepEqual(normalizeSuggestions([new String("x") as unknown]), []);
});

test("normalizeSuggestions: boxed Number/Boolean objects are dropped", () => {
    assert.deepEqual(
        normalizeSuggestions([new Number(5) as unknown, new Boolean(true) as unknown]),
        [],
    );
});

test("normalizeSuggestions: null-prototype object with a valid label is accepted", () => {
    // `item && typeof item === "object"` must not depend on Object.prototype; a
    // prototype-less bag with a string label is a legitimate suggestion.
    const o = Object.create(null) as Record<string, unknown>;
    o.label = "  np  ";
    o.prompt = "  pp  ";
    assert.deepEqual(normalizeSuggestions([o]), [{ label: "np", prompt: "pp" }]);
});

// --- normalizeSuggestions: the break truly stops iteration at the cap ---

test("normalizeSuggestions: items beyond the cap of 3 are never inspected (break stops the loop)", () => {
    // A 4th element whose `.label` getter throws would explode IF the loop kept going.
    // Because the cap is reached after 3 valid pushes and the break fires, item 4 is
    // never touched — proving the short-circuit, not just the output length.
    let inspected = false;
    const trap = {
        get label() {
            inspected = true;
            throw new Error("4th item must never be inspected");
        },
    };
    const out = normalizeSuggestions(["a", "b", "c", trap as unknown]);
    assert.deepEqual(out.map((s) => s.label), ["a", "b", "c"]);
    assert.equal(inspected, false, "the post-cap item was inspected — break did not fire");
});

// --- normalizeSuggestions: literal "" prompt (distinct from whitespace) ---

test("normalizeSuggestions: literal empty-string prompt falls back to label (prompt || label)", () => {
    // "".trim() === "" is falsy, so `prompt || label` selects the label. Distinct from
    // the whitespace case already covered, exercising the empty-after-trim path directly.
    assert.deepEqual(normalizeSuggestions([{ label: "L", prompt: "" }]), [
        { label: "L", prompt: "L" },
    ]);
});

// --- normalizeSuggestions: internal whitespace is preserved, only edges trimmed ---

test("normalizeSuggestions: internal whitespace is preserved (trim touches only the ends)", () => {
    const out = normalizeSuggestions(["  a   b  ", { label: "  x  y  ", prompt: "  p   q  " }]);
    assert.deepEqual(out, [
        { label: "a   b", prompt: "a   b" },
        { label: "x  y", prompt: "p   q" },
    ]);
});

// --- normalizeSuggestions: JA full-width-space handling (String.trim strips U+3000) ---

test("normalizeSuggestions: JA full-width spaces (U+3000) are trimmed at the ends, kept internally", () => {
    // ECMAScript String.prototype.trim strips U+3000 (IDEOGRAPHIC SPACE) as whitespace.
    const out = normalizeSuggestions(["　議事録　を作成　"]);
    assert.deepEqual(out, [
        { label: "議事録　を作成", prompt: "議事録　を作成" },
    ]);
});

test("normalizeSuggestions: a string of only full-width spaces is dropped (U+3000 is whitespace)", () => {
    assert.deepEqual(normalizeSuggestions(["　　　"]), []);
});

// --- normalizeSuggestions: ordering preserved when objects interleave at the cap ---

test("normalizeSuggestions: ordering of mixed string/object entries is preserved up to the cap", () => {
    const out = normalizeSuggestions([
        { label: "one", prompt: "P1" },
        "two",
        { label: "three" },
        "four", // 4th valid — must be cut
    ]);
    assert.deepEqual(out, [
        { label: "one", prompt: "P1" },
        { label: "two", prompt: "two" },
        { label: "three", prompt: "three" },
    ]);
});

// --- normalizeSuggestions: a throwing getter on .label is NOT swallowed (documented limit) ---

test("normalizeSuggestions: a hostile throwing .label getter PROPAGATES (no internal try/catch)", () => {
    // Pinning the ACTUAL behavior: the function's fail-closed guarantee covers malformed
    // DATA (returns []), but it does NOT wrap property access in try/catch — a hostile
    // accessor that throws will surface. This documents the boundary; it is not a claim
    // that such input is safe. (Inputs are model/agent JSON, where getters cannot occur.)
    const hostile = {
        get label(): string {
            throw new Error("hostile-getter");
        },
    };
    assert.throws(() => normalizeSuggestions([hostile as unknown]), /hostile-getter/);
});

test("normalizeSuggestions: a throwing .prompt getter (valid label) also propagates", () => {
    const hostile = {
        label: "ok",
        get prompt(): string {
            throw new Error("hostile-prompt-getter");
        },
    };
    assert.throws(() => normalizeSuggestions([hostile as unknown]), /hostile-prompt-getter/);
});

// --- normalizeSuggestions: no leakage of a sensitive-looking `prompt` when label is bad ---

test("normalizeSuggestions: object with a token-like prompt but invalid label is dropped (no leak)", () => {
    // A foreign/hostile payload that carries a secret in `prompt` but no usable label
    // must be dropped entirely — nothing from it surfaces (HMAC/no-secret-leak posture).
    const out = normalizeSuggestions([
        { prompt: "hmac-token-do-not-leak" },
        { label: "", prompt: "another-secret" },
        { label: 7, prompt: "yet-another" },
    ]);
    assert.deepEqual(out, []);
    const flat = JSON.stringify(out);
    assert.ok(!flat.includes("secret") && !flat.includes("token"), "no sensitive field leaked");
});

// --- normalizeSuggestions: large input is still capped and never throws ---

test("normalizeSuggestions: a very large valid array is still capped at 3", () => {
    const big = Array.from({ length: 10_000 }, (_, i) => `item-${i}`);
    const out = normalizeSuggestions(big);
    assert.equal(out.length, 3);
    assert.deepEqual(out.map((s) => s.label), ["item-0", "item-1", "item-2"]);
});

// --- normalizeSuggestions: input array reference is not mutated ---

test("normalizeSuggestions: does not mutate the input array (length/contents unchanged)", () => {
    const input: unknown[] = ["a", { label: "b" }, "", null];
    const before = JSON.stringify(input);
    normalizeSuggestions(input);
    assert.equal(input.length, 4);
    assert.equal(JSON.stringify(input), before);
});
