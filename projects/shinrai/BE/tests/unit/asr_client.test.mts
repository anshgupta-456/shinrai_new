/**
 * asr_client.test.mts — the transcription boundary contract (spec §14).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The promise this module makes to the rest of SHINRAI is that meeting logic
 * never learns which engine answered. So the things worth pinning are:
 *   - engine selection follows configuration, not accident;
 *   - `auto` degrades from Spark to the sidecar rather than losing captions;
 *   - an explicit `spark` choice does NOT silently downgrade;
 *   - whatever an engine returns is normalized to one shape;
 *   - segment times stay absolute and empty text never reaches the caller;
 *   - an unreachable/saturated engine raises AsrUnavailable, not a raw fetch error.
 */
import assert from "node:assert/strict";
import test from "node:test";

import {
    activeAsrEngine,
    AsrUnavailable,
    transcribeWindow,
} from "../../src/lib/asrClient.ts";

const AUDIO = Buffer.alloc(64, 7);

function base() {
    return { tenant: "tenant-corp-0001", product: "corporate", audio: AUDIO };
}

/** Swap global fetch for the duration of one test, recording the URLs hit. */
function withFetch(
    handler: (url: string) => { status: number; body?: unknown },
    run: (calls: string[]) => Promise<void>,
): Promise<void> {
    const real = globalThis.fetch;
    const calls: string[] = [];
    globalThis.fetch = (async (input: RequestInfo | URL) => {
        const url = String(input);
        calls.push(url);
        const out = handler(url);
        return new Response(JSON.stringify(out.body ?? {}), {
            status: out.status,
            headers: { "Content-Type": "application/json" },
        });
    }) as typeof fetch;
    return run(calls).finally(() => {
        globalThis.fetch = real;
    });
}

function resetEnv() {
    delete process.env.SHINRAI_ASR_ENGINE;
    delete process.env.SHINRAI_SPARK_URL;
    delete process.env.SHINRAI_SPARK_TOKEN;
    process.env.SHINRAI_ASR_URL = "http://asr.test:8211";
}

const OK_BODY = {
    language: "en",
    model: "faster-whisper-large-v3-turbo-ct2",
    text: "we should change the architecture",
    segments: [
        { start: 12.1, end: 14.4, text: "we should change the architecture" },
        { start: 14.4, end: 14.5, text: "   " }, // whitespace-only → must be dropped
    ],
};

/* ── engine selection ───────────────────────────────────────────────────── */

test("auto picks the sidecar when Spark is not configured", async () => {
    resetEnv();
    assert.equal(activeAsrEngine(), "sidecar");
    await withFetch(
        () => ({ status: 200, body: OK_BODY }),
        async (calls) => {
            const out = await transcribeWindow({ ...base() });
            assert.equal(out.engine, "sidecar");
            assert.ok(calls[0].includes("/transcribe/window"), calls[0]);
        },
    );
});

test("auto prefers Spark when it is configured", async () => {
    resetEnv();
    process.env.SHINRAI_SPARK_URL = "http://spark.test:9000";
    assert.equal(activeAsrEngine(), "spark");
    await withFetch(
        () => ({ status: 200, body: OK_BODY }),
        async (calls) => {
            const out = await transcribeWindow({ ...base() });
            assert.equal(out.engine, "spark");
            assert.ok(calls[0].includes("spark.test"), calls[0]);
        },
    );
});

test("auto falls back to the sidecar when Spark fails — captions survive", async () => {
    resetEnv();
    process.env.SHINRAI_SPARK_URL = "http://spark.test:9000";
    await withFetch(
        (url) => (url.includes("spark.test") ? { status: 404 } : { status: 200, body: OK_BODY }),
        async (calls) => {
            const out = await transcribeWindow({ ...base() });
            assert.equal(out.engine, "sidecar", "must degrade rather than lose the window");
            assert.equal(calls.length, 2, "spark tried first, then the sidecar");
        },
    );
});

test("an explicit spark choice does NOT silently downgrade", async () => {
    resetEnv();
    process.env.SHINRAI_ASR_ENGINE = "spark";
    process.env.SHINRAI_SPARK_URL = "http://spark.test:9000";
    await withFetch(
        () => ({ status: 500 }),
        async (calls) => {
            await assert.rejects(
                () => transcribeWindow({ ...base() }),
                (err: unknown) => err instanceof AsrUnavailable,
            );
            assert.equal(calls.length, 1, "an explicit engine must not fall back");
        },
    );
});

test("an explicit sidecar choice ignores a configured Spark", async () => {
    resetEnv();
    process.env.SHINRAI_ASR_ENGINE = "sidecar";
    process.env.SHINRAI_SPARK_URL = "http://spark.test:9000";
    assert.equal(activeAsrEngine(), "sidecar");
    await withFetch(
        () => ({ status: 200, body: OK_BODY }),
        async (calls) => {
            await transcribeWindow({ ...base() });
            assert.ok(!calls[0].includes("spark.test"));
        },
    );
});

/* ── normalization: one shape, whatever answered ────────────────────────── */

test("segments are normalized and empty text is dropped", async () => {
    resetEnv();
    await withFetch(
        () => ({ status: 200, body: OK_BODY }),
        async () => {
            const out = await transcribeWindow({ ...base() });
            assert.equal(out.segments.length, 1, "whitespace-only segments must not survive");
            assert.equal(out.segments[0].start, 12.1, "times must stay absolute");
            assert.equal(out.language, "en");
            assert.ok(out.latency_ms >= 0);
        },
    );
});

test("a response with no segments yields an empty result, not a throw", async () => {
    resetEnv();
    await withFetch(
        () => ({ status: 200, body: { language: "en", model: "m" } }),
        async () => {
            const out = await transcribeWindow({ ...base() });
            assert.deepEqual(out.segments, []);
            assert.equal(out.text, "");
        },
    );
});

/* ── failure is typed, never a raw fetch error ──────────────────────────── */

test("a saturated sidecar (503) surfaces as AsrUnavailable", async () => {
    resetEnv();
    await withFetch(
        () => ({ status: 503, body: { error: "capacity" } }),
        async () => {
            await assert.rejects(
                () => transcribeWindow({ ...base() }),
                (err: unknown) => err instanceof AsrUnavailable && /503/.test((err as Error).message),
            );
        },
    );
});

test("an unreachable engine surfaces as AsrUnavailable", async () => {
    resetEnv();
    const real = globalThis.fetch;
    globalThis.fetch = (async () => {
        throw new TypeError("fetch failed");
    }) as typeof fetch;
    try {
        await assert.rejects(
            () => transcribeWindow({ ...base() }),
            (err: unknown) => err instanceof AsrUnavailable,
        );
    } finally {
        globalThis.fetch = real;
    }
});

test("the window offset is sent so the engine can return absolute times", async () => {
    resetEnv();
    const real = globalThis.fetch;
    let seenOffset: unknown = null;
    globalThis.fetch = (async (_u: RequestInfo | URL, init?: RequestInit) => {
        seenOffset = (init?.body as FormData).get("window_start_s");
        return new Response(JSON.stringify(OK_BODY), {
            status: 200,
            headers: { "Content-Type": "application/json" },
        });
    }) as typeof fetch;
    try {
        await transcribeWindow({ ...base(), windowStartS: 42.5 });
        assert.equal(seenOffset, "42.5");
    } finally {
        globalThis.fetch = real;
    }
});
