/**
 * Stage 3.4 — contextual prefix (retrieval_text only).
 * Default OFF. Fail-soft. Never mutates cited content.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import {
    attachContextualPrefixes,
    contextualPrefixEnabled,
    sanitizeRetrievalPrefix,
} from "../../src/lib/contextualPrefix.ts";
import type { LlmMessage } from "../../src/lib/llm.ts";

const CHUNK = {
    index: 0,
    content: "Cash from Operations    340.1",
    section_path: "Cash Flow Statement",
};

test("sanitizeRetrievalPrefix collapses whitespace and caps length", () => {
    assert.equal(sanitizeRetrievalPrefix("  hello\n\nworld  "), "hello world");
    assert.equal(sanitizeRetrievalPrefix("   "), undefined);
    assert.equal(sanitizeRetrievalPrefix(12), undefined);
    const long = "x".repeat(500);
    assert.equal(sanitizeRetrievalPrefix(long)?.length, 400);
});

test("gate is off unless the env value is exactly 1", () => {
    assert.equal(contextualPrefixEnabled(undefined), false);
    assert.equal(contextualPrefixEnabled(""), false);
    assert.equal(contextualPrefixEnabled("0"), false);
    assert.equal(contextualPrefixEnabled("1"), true);
});

test("gate off skips the model and leaves chunks unchanged", async () => {
    let called = 0;
    const out = await attachContextualPrefixes([CHUNK], { issuer: "VanArsdel Ltd." }, {
        enabled: false,
        fastlaneUrl: "http://127.0.0.1:9",
        complete: async () => {
            called += 1;
            return "should not run";
        },
    });
    assert.equal(called, 0);
    assert.deepEqual(out, [CHUNK]);
    assert.ok(!("retrieval_prefix" in out[0]));
});

test("no fastlane skips even when the gate is on", async () => {
    let called = 0;
    const out = await attachContextualPrefixes([CHUNK], undefined, {
        enabled: true,
        fastlaneUrl: null,
        complete: async () => {
            called += 1;
            return "nope";
        },
    });
    assert.equal(called, 0);
    assert.deepEqual(out, [CHUNK]);
});

test("gate on attaches a sanitized prefix and never rewrites content", async () => {
    const out = await attachContextualPrefixes(
        [CHUNK],
        { issuer: "VanArsdel Ltd.", period: { fy: 2023, quarter: "Q2" } },
        {
            enabled: true,
            fastlaneUrl: "http://127.0.0.1:9",
            complete: async (messages: LlmMessage[]) => {
                const user = messages.find((m) => m.role === "user")?.content ?? "";
                assert.match(user, /VanArsdel Ltd/);
                assert.match(user, /Cash Flow Statement/);
                assert.match(user, /340\.1/);
                return "  This row is VanArsdel Ltd FY2023 Q2 cash flow.\n";
            },
        },
    );
    assert.equal(out[0].content, CHUNK.content);
    assert.equal(out[0].retrieval_prefix, "This row is VanArsdel Ltd FY2023 Q2 cash flow.");
});

test("model throw is fail-soft — chunk indexes without a prefix", async () => {
    const out = await attachContextualPrefixes([CHUNK], undefined, {
        enabled: true,
        fastlaneUrl: "http://127.0.0.1:9",
        complete: async () => {
            throw new Error("fastlane down");
        },
    });
    assert.equal(out[0].content, CHUNK.content);
    assert.ok(!("retrieval_prefix" in out[0]));
});
