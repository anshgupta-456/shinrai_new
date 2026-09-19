/**
 * Product sidecar probes — env wiring only. Runtime chat/ingest/Factory paths
 * stay on their existing URLs; this module is /health + /platform/health.
 */
import assert from "node:assert/strict";
import test from "node:test";

import { productSidecarHealth } from "../../src/lib/sidecarHealth.ts";

function withFetch(
    handler: (url: string) => { ok: boolean },
    run: (calls: string[]) => Promise<void>,
): Promise<void> {
    const real = globalThis.fetch;
    const calls: string[] = [];
    globalThis.fetch = (async (input: RequestInfo | URL) => {
        const url = String(input);
        calls.push(url);
        const out = handler(url);
        return new Response(out.ok ? "ok" : "down", { status: out.ok ? 200 : 503 });
    }) as typeof fetch;
    return run(calls).finally(() => {
        globalThis.fetch = real;
    });
}

test("unset URLs stay off and do not fetch", async () => {
    await withFetch(
        () => ({ ok: true }),
        async (calls) => {
            const out = await productSidecarHealth({});
            assert.equal(calls.length, 0);
            for (const id of [
                "ocr",
                "asr",
                "hermes",
                "ingest",
                "search",
                "render",
                "compile",
                "hermes-education",
                "hermes-factory",
            ] as const) {
                assert.equal(out[id].configured, false);
                assert.equal(out[id].reachable, false);
            }
        },
    );
});

test("SearXNG probes /healthz after stripping /search", async () => {
    await withFetch(
        () => ({ ok: true }),
        async (calls) => {
            const out = await productSidecarHealth({
                SEARXNG_URL: "http://127.0.0.1:8230/search",
            });
            assert.equal(out.search.configured, true);
            assert.equal(out.search.reachable, true);
            assert.equal(out.search.engine, "searxng");
            assert.deepEqual(calls, ["http://127.0.0.1:8230/healthz"]);
        },
    );
});

test("render and compile strip role endpoints and use /health", async () => {
    await withFetch(
        () => ({ ok: true }),
        async (calls) => {
            await productSidecarHealth({
                FACTORY_RENDER_URL: "http://127.0.0.1:8421/render",
                FACTORY_COMPILE_URL: "http://127.0.0.1:8422/compile",
            });
            assert.ok(calls.includes("http://127.0.0.1:8421/health"));
            assert.ok(calls.includes("http://127.0.0.1:8422/health"));
        },
    );
});

test("education and factory hermes use their runtime env, not corporate", async () => {
    await withFetch(
        () => ({ ok: true }),
        async (calls) => {
            const out = await productSidecarHealth({
                SHINRAI_AGENT_RUNTIME_URL_CORPORATE: "http://127.0.0.1:8801/v1/runs",
                SHINRAI_AGENT_RUNTIME_URL_EDUCATION: "http://127.0.0.1:8802/v1/runs",
                SHINRAI_AGENT_RUNTIME_URL_FACTORY: "http://127.0.0.1:8805/v1/runs",
            });
            assert.equal(out.hermes.engine, "shinrai-hermes");
            assert.equal(out["hermes-education"].engine, "shinrai-hermes-education");
            assert.equal(out["hermes-factory"].engine, "shinrai-hermes-factory");
            assert.ok(calls.includes("http://127.0.0.1:8801/health"));
            assert.ok(calls.includes("http://127.0.0.1:8802/health"));
            assert.ok(calls.includes("http://127.0.0.1:8805/health"));
        },
    );
});

test("OCR accepts either Unlimited-OCR env name", async () => {
    await withFetch(
        () => ({ ok: true }),
        async (calls) => {
            const sil = await productSidecarHealth({
                SIL_PRODUCT_OCR_URL: "http://127.0.0.1:9010/v1/parse",
            });
            assert.equal(sil.ocr.configured, true);
            const unlimited = await productSidecarHealth({
                SHINRAI_UNLIMITED_OCR_URL: "http://shinrai-unlimited-ocr:9010",
            });
            assert.equal(unlimited.ocr.configured, true);
            assert.ok(calls.includes("http://127.0.0.1:9010/health"));
            assert.ok(calls.includes("http://shinrai-unlimited-ocr:9010/health"));
        },
    );
});
