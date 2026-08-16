/**
 * silClient.test.mts — P5-M4 SIL HTTP client hermetic tests.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import {
    createSilRun,
    silConfigured,
    SilUnavailable,
} from "../../src/lib/silClient.ts";

test("silConfigured requires base + token", () => {
    assert.equal(silConfigured({}), false);
    assert.equal(silConfigured({ SIL_BASE_URL: "http://x" }), false);
    assert.equal(
        silConfigured({ SIL_BASE_URL: "http://x", SIL_INTEL_TOKEN: "t" }),
        true,
    );
});

test("createSilRun maps happy path via fetch double", async () => {
    const calls: string[] = [];
    const fetchImpl = (async (input: RequestInfo | URL) => {
        const url = String(input);
        calls.push(url);
        if (url.endsWith("/intel/v1/runs")) {
            return new Response(
                JSON.stringify({
                    ok: true,
                    run_id: "run-1",
                    status: "completed",
                    recipe_id: "chat.simple",
                    intent: "chat",
                }),
                { status: 200, headers: { "Content-Type": "application/json" } },
            );
        }
        if (url.includes("/events")) {
            return new Response(
                JSON.stringify({
                    events: [
                        { type: "token", text: "hello " },
                        { type: "token", text: "world" },
                    ],
                }),
                { status: 200, headers: { "Content-Type": "application/json" } },
            );
        }
        return new Response("nope", { status: 404 });
    }) as typeof fetch;

    const result = await createSilRun(
        {
            tenantId: "t1",
            product: "corporate",
            userId: "u1",
            message: "hi",
        },
        { SIL_BASE_URL: "http://sil.test", SIL_INTEL_TOKEN: "secret" },
        fetchImpl,
    );
    assert.equal(result.runId, "run-1");
    assert.equal(result.text, "hello world");
    assert.equal(calls.length, 2);
});

test("createSilRun fail-closed on HTTP error", async () => {
    const fetchImpl = (async () =>
        new Response(JSON.stringify({ ok: false, error: { code: "x", message: "nope" } }), {
            status: 401,
        })) as typeof fetch;

    await assert.rejects(
        () =>
            createSilRun(
                {
                    tenantId: "t1",
                    product: "corporate",
                    userId: "u1",
                    message: "hi",
                },
                { SIL_BASE_URL: "http://sil.test", SIL_INTEL_TOKEN: "secret" },
                fetchImpl,
            ),
        SilUnavailable,
    );
});
