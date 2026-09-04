/**
 * sparkAliasEnsure.test.mts — cold-promote gate for Spark-managed OpenAI ports.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import {
    ensureFactoryVlmReady,
    sparkManagedOpenAiUrl,
} from "../../src/lib/sparkAliasEnsure.ts";

function withEnv<T>(patch: Record<string, string | undefined>, fn: () => T): T {
    const keys = Object.keys(patch);
    const saved = new Map(keys.map((k) => [k, process.env[k]]));
    for (const k of keys) {
        if (patch[k] === undefined) delete process.env[k];
        else process.env[k] = patch[k];
    }
    const restore = () => {
        for (const k of keys) {
            const v = saved.get(k);
            if (v === undefined) delete process.env[k];
            else process.env[k] = v;
        }
    };
    let out: T;
    try {
        out = fn();
    } catch (err) {
        restore();
        throw err;
    }
    if (out && typeof (out as { then?: unknown }).then === "function") {
        return (out as unknown as Promise<unknown>).then(
            (v) => {
                restore();
                return v;
            },
            (e) => {
                restore();
                throw e;
            },
        ) as unknown as T;
    }
    restore();
    return out;
}

test("sparkManagedOpenAiUrl detects only the engine port :8083", () => {
    assert.equal(sparkManagedOpenAiUrl("http://host.docker.internal:8083/v1"), true);
    assert.equal(sparkManagedOpenAiUrl("http://127.0.0.1:8009/v1"), false);
    assert.equal(sparkManagedOpenAiUrl(null), false);
});

test("ensure refuses skip when openai URL is :8083 and Spark gateway is unset", async () => {
    const { ok, detail } = await withEnv(
        {
            SHINRAI_SPARK_URL: undefined,
            SHINRAI_SPARK_TOKEN: undefined,
        },
        () => ensureFactoryVlmReady({ openaiUrl: "http://127.0.0.1:8083/v1" }),
    );
    assert.equal(ok, false);
    assert.match(detail, /spark_url_required/);
});

test("ensure still skips for legacy non-Spark OpenAI URLs", async () => {
    const { ok, detail } = await withEnv(
        {
            SHINRAI_SPARK_URL: undefined,
            SHINRAI_SPARK_TOKEN: undefined,
        },
        () => ensureFactoryVlmReady({ openaiUrl: "http://127.0.0.1:8009/v1" }),
    );
    assert.equal(ok, true);
    assert.equal(detail, "spark_ensure_skipped");
});

test("ensure promotes via /v1/generate when alias is bound but not ready", async () => {
    let generateCalls = 0;
    const realFetch = globalThis.fetch;
    let statusRound = 0;
    globalThis.fetch = (async (url: string | URL, init?: RequestInit) => {
        const u = String(url);
        if (u.includes("/v1/status")) {
            statusRound += 1;
            const ready = statusRound > 1;
            return new Response(
                JSON.stringify({
                    aliases: [{ alias: "factory-vlm", digest: "d1", bound: true }],
                    models: [{ digest: "d1", state: ready ? "ready" : "loading", ready }],
                }),
                { status: 200, headers: { "content-type": "application/json" } },
            );
        }
        if (u.includes("/v1/generate") && String(init?.method || "GET").toUpperCase() === "POST") {
            generateCalls += 1;
            return new Response("data: {}\n\n", {
                status: 200,
                headers: { "content-type": "text/event-stream" },
            });
        }
        throw new Error(`unexpected ${u}`);
    }) as typeof fetch;
    try {
        const { ok, detail } = await withEnv(
            {
                SHINRAI_SPARK_URL: "http://127.0.0.1:8900",
                SHINRAI_SPARK_TOKEN: "tok",
                SHINRAI_SPARK_ENSURE_TIMEOUT_MS: "10000",
            },
            () => ensureFactoryVlmReady({ openaiUrl: "http://127.0.0.1:8083/v1" }),
        );
        assert.equal(ok, true);
        assert.match(detail, /factory-vlm_ready/);
        assert.equal(generateCalls, 1);
    } finally {
        globalThis.fetch = realFetch;
    }
});
