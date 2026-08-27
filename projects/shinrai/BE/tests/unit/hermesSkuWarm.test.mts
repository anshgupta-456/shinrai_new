/**
 * hermesSkuWarm.test.mts — demand-start Hermes SKU mutex (no live H200).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { ensureHermesRuntime, hermesWarmUrl, HermesSkuWarmError } from "../../src/lib/hermesSkuWarm.ts";

test("hermesWarmUrl strips trailing slashes", () => {
    assert.equal(hermesWarmUrl({ SHINRAI_HERMES_WARM_URL: "http://127.0.0.1:8899///" }), "http://127.0.0.1:8899");
});

test("ensureHermesRuntime is a no-op when warm URL is unset", async () => {
    await ensureHermesRuntime("education", {
        SHINRAI_AGENT_RUNTIME_URL_EDUCATION: "http://edu-runtime:9000",
    });
});

test("ensureHermesRuntime does not borrow a sibling SKU URL", async () => {
    const calls: string[] = [];
    const original = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL) => {
        const url = String(input);
        calls.push(url);
        if (url.includes(":8802/health")) return new Response("ok", { status: 200 });
        if (url.includes(":8801/health")) return new Response("no", { status: 503 });
        return new Response("unexpected", { status: 500 });
    }) as typeof fetch;
    try {
        await ensureHermesRuntime("education", {
            SHINRAI_HERMES_WARM_URL: "http://127.0.0.1:8899",
            SHINRAI_SPARK_TOKEN: "tok",
            SHINRAI_AGENT_RUNTIME_URL_EDUCATION: "http://127.0.0.1:8802",
            SHINRAI_AGENT_RUNTIME_URL_CORPORATE: "http://127.0.0.1:8801",
        });
        assert.deepEqual(calls, ["http://127.0.0.1:8802/health"]);
    } finally {
        globalThis.fetch = original;
    }
});

test("ensureHermesRuntime POSTs the requested product then waits for that SKU only", async () => {
    const calls: { url: string; method: string; body: string }[] = [];
    let eduHot = false;
    const original = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = init?.method || "GET";
        const body = typeof init?.body === "string" ? init.body : "";
        calls.push({ url, method, body });
        if (url.endsWith("/v1/runtime/warm") && method === "POST") {
            assert.match(String(init?.headers && (init.headers as Record<string, string>).Authorization), /Bearer tok/);
            assert.equal(JSON.parse(body).product, "factory");
            eduHot = true;
            return new Response(JSON.stringify({ ok: true }), { status: 200 });
        }
        if (url.includes(":8805/health")) {
            return new Response(eduHot ? "ok" : "cold", { status: eduHot ? 200 : 503 });
        }
        if (url.includes(":8801/") || url.includes(":8802/")) {
            throw new Error("must not probe sibling SKUs after a factory warm");
        }
        return new Response("unexpected", { status: 500 });
    }) as typeof fetch;
    try {
        await ensureHermesRuntime("factory", {
            SHINRAI_HERMES_WARM_URL: "http://127.0.0.1:8899",
            SHINRAI_SPARK_TOKEN: "tok",
            SHINRAI_AGENT_RUNTIME_URL_FACTORY: "http://127.0.0.1:8805",
            SHINRAI_AGENT_RUNTIME_URL_CORPORATE: "http://127.0.0.1:8801",
            SHINRAI_AGENT_RUNTIME_URL_EDUCATION: "http://127.0.0.1:8802",
        });
        assert.equal(calls[0]?.url, "http://127.0.0.1:8805/health");
        assert.equal(calls[1]?.url, "http://127.0.0.1:8899/v1/runtime/warm");
        assert.equal(calls[2]?.url, "http://127.0.0.1:8805/health");
    } finally {
        globalThis.fetch = original;
    }
});

test("ensureHermesRuntime fails closed when warm returns 503 (no sibling fallback)", async () => {
    const original = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/health")) return new Response("cold", { status: 503 });
        return new Response(JSON.stringify({ error: "warm_failed" }), { status: 503 });
    }) as typeof fetch;
    try {
        await assert.rejects(
            () =>
                ensureHermesRuntime("education", {
                    SHINRAI_HERMES_WARM_URL: "http://127.0.0.1:8899",
                    SHINRAI_SPARK_TOKEN: "tok",
                    SHINRAI_AGENT_RUNTIME_URL_EDUCATION: "http://127.0.0.1:8802",
                    SHINRAI_AGENT_RUNTIME_URL_CORPORATE: "http://127.0.0.1:8801",
                }),
            (err: unknown) => {
                assert.ok(err instanceof HermesSkuWarmError);
                assert.equal(err.product, "education");
                assert.match(err.message, /503/);
                return true;
            },
        );
    } finally {
        globalThis.fetch = original;
    }
});
