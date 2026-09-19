/**
 * actions_failsafe.test.mts — connector failure isolation (A3).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * "No connector failure may cascade" is a promise about behaviour under fault,
 * so it is tested under fault. A throwing, rejecting or hanging-then-failing
 * extractor must yield zero Actions from ITS source and leave every other source
 * — and every surface — untouched.
 */
import assert from "node:assert/strict";
import test from "node:test";

import { safeCollect } from "../../src/lib/actions/registry.ts";
import type { ActionCandidate, ActionExtractor, ExtractContext } from "../../src/lib/actions/types.ts";

const CTX: ExtractContext = {
    tenant: "t1",
    product: "corporate",
    nowIso: "2026-08-06T09:00:00.000Z",
};

function candidate(id: string): ActionCandidate {
    return {
        connector: "gmail",
        source: "Gmail",
        source_reference: { kind: "email_thread", id },
        title: "t",
        text: "Can you approve this?",
        owner: "me@corp.com",
        evidence: [{ kind: "message", ref: `msg-${id}` }],
    };
}

function extractor(connector: ActionExtractor["connector"], impl: () => Promise<ActionCandidate[]>): ActionExtractor {
    return { connector, collect: impl };
}

test("a throwing extractor yields zero candidates and an honest failure record", () => {
    return safeCollect(
        extractor("github", async () => {
            throw new Error("github 401 Bad credentials");
        }),
        CTX,
    ).then((r) => {
        assert.deepEqual(r.candidates, []);
        assert.equal(r.failure?.connector, "github");
        assert.match(r.failure!.detail, /401/);
    });
});

test("safeCollect NEVER rejects — that is the whole contract", async () => {
    // If this ever rejects, one dead connector takes down the extraction run.
    await assert.doesNotReject(() =>
        safeCollect(
            extractor("gmail", () => Promise.reject(new Error("network unreachable"))),
            CTX,
        ),
    );
});

test("a synchronous throw inside collect is caught too", async () => {
    const r = await safeCollect(
        {
            connector: "google_calendar",
            collect: (() => {
                throw new Error("corrupt row");
            }) as ActionExtractor["collect"],
        },
        CTX,
    );
    assert.deepEqual(r.candidates, []);
    assert.equal(r.failure?.connector, "google_calendar");
});

test("failure detail is bounded and stripped of newlines — never a stack or a secret", async () => {
    const r = await safeCollect(
        extractor("github", async () => {
            throw new Error(`line one\nline two ${"x".repeat(500)}`);
        }),
        CTX,
    );
    assert.ok(r.failure!.detail.length <= 160);
    assert.ok(!r.failure!.detail.includes("\n"));
});

test("a healthy extractor reports no failure", async () => {
    const r = await safeCollect(
        extractor("gmail", async () => [candidate("th-1")]),
        CTX,
    );
    assert.equal(r.failure, null);
    assert.equal(r.candidates.length, 1);
});

test("one failing connector does not stop the others (the cascade test)", async () => {
    const results = await Promise.all([
        safeCollect(extractor("gmail", async () => [candidate("th-1"), candidate("th-2")]), CTX),
        safeCollect(
            extractor("github", async () => {
                throw new Error("github down");
            }),
            CTX,
        ),
        safeCollect(extractor("google_calendar", async () => [candidate("ev-1")]), CTX),
    ]);
    const candidates = results.flatMap((r) => r.candidates);
    const failures = results.map((r) => r.failure).filter(Boolean);

    // The healthy sources delivered everything they had...
    assert.equal(candidates.length, 3);
    // ...and the dead one is REPORTED rather than silently treated as "no work",
    // so the UI can explain the absence instead of implying an empty inbox.
    assert.equal(failures.length, 1);
    assert.equal(failures[0]?.connector, "github");
});

test("an extractor returning nothing is not an error", async () => {
    const r = await safeCollect(extractor("github", async () => []), CTX);
    assert.deepEqual(r.candidates, []);
    assert.equal(r.failure, null);
});
