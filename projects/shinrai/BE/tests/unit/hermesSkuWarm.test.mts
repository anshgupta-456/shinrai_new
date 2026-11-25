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

// Live 2026-11-06: 12 of 60 Assistant turns failed with 503 "agent_runtime_unavailable" / "hermes sku warm unreachable".
// The local runtime was up but busy finishing the previous run, so its /health missed the 2.5 s budget; the turn then
// went to the warm service (a retired machine's tunnel) and failed. A slow answer is a busy runtime, not a cold one.
const WARM_ENV = {
    SHINRAI_HERMES_WARM_URL: "http://127.0.0.1:8899",
    SHINRAI_SPARK_TOKEN: "tok",
    SHINRAI_AGENT_RUNTIME_URL_CORPORATE: "http://127.0.0.1:8801",
};
const timeout = () => Promise.reject(new DOMException("The operation was aborted due to timeout", "TimeoutError"));
const refused = () => Promise.reject(new TypeError("fetch failed"));

async function withFetch(handler: (url: string, method: string) => Promise<Response>, fn: () => Promise<void>) {
    const original = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => handler(String(input), init?.method || "GET")) as typeof fetch;
    try {
        await fn();
    } finally {
        globalThis.fetch = original;
    }
}

test("a runtime whose /health is slow once is looked at again, and the turn goes on without warming", async () => {
    const calls: string[] = [];
    let probes = 0;
    await withFetch(async (url, method) => {
        calls.push(`${method} ${url}`);
        if (url.endsWith("/health")) return ++probes === 1 ? timeout() : new Response("ok", { status: 200 });
        throw new Error("must not warm a busy runtime");
    }, () => ensureHermesRuntime("corporate", WARM_ENV));
    assert.deepEqual(calls, ["GET http://127.0.0.1:8801/health", "GET http://127.0.0.1:8801/health"]);
});

test("a runtime that stays slow is still running: the turn goes on, nothing is warmed", async () => {
    let warmed = false;
    await withFetch(async (url) => {
        if (url.endsWith("/health")) return timeout();
        warmed = true;
        return new Response("{}", { status: 200 });
    }, () => ensureHermesRuntime("corporate", WARM_ENV));
    assert.equal(warmed, false);
});

test("when the warm service cannot be reached but the runtime answers, the turn goes on", async () => {
    let probes = 0;
    await withFetch(async (url) => {
        if (url.endsWith("/health")) return ++probes === 1 ? new Response("cold", { status: 503 }) : new Response("ok", { status: 200 });
        return refused();
    }, () => ensureHermesRuntime("corporate", WARM_ENV));
});

test("a runtime that is down and a warm service that cannot be reached still fail closed", async () => {
    await withFetch(async () => refused(), async () => {
        await assert.rejects(() => ensureHermesRuntime("corporate", WARM_ENV), (e: unknown) => e instanceof HermesSkuWarmError && /unreachable/.test(e.message));
    });
});
