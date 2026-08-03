/**
 * spark-client.smoke.mjs — Platform Integration C/D hermetic suite.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Protocol-accurate fake Spark gateway (SSE generate, single embed, passages
 * rerank, ocr, health). Proves SparkClient without importing spark internals.
 *
 * Live gate (optional): set SHINRAI_SPARK_LIVE=1 and SHINRAI_SPARK_URL to a real
 * gateway; then also runs health against live (models may be empty → not live).
 */
import assert from "node:assert/strict";
import http from "node:http";

let failures = 0;
async function check(name, fn) {
    try {
        await fn();
        console.log(`  ✓ ${name}`);
    } catch (err) {
        failures++;
        console.error(`  ✗ ${name}:`, err.message);
    }
}

const last = { auth: "", session_id: "" };

const fake = http.createServer((req, res) => {
    const url = req.url || "/";
    const auth = req.headers.authorization || "";
    last.auth = auth;

    const send = (code, body, headers = {}) => {
        res.writeHead(code, { "Content-Type": "application/json", ...headers });
        res.end(typeof body === "string" ? body : JSON.stringify(body));
    };

    const okAuth =
        !auth ||
        auth === "Bearer test-token" ||
        auth === "Bearer map-token-corp" ||
        auth === "Bearer map-token-edu";

    if (req.method === "GET" && (url === "/health/ready" || url === "/health" || url === "/health/live")) {
        if (auth && !okAuth) {
            send(401, { code: "spark.identity.denied", message: "bad token" });
            return;
        }
        send(200, { status: "ok", components: { gateway: "ok" } });
        return;
    }

    let raw = "";
    req.on("data", (c) => {
        raw += c;
    });
    req.on("end", () => {
        const body = raw ? JSON.parse(raw) : {};
        last.session_id = typeof body.session_id === "string" ? body.session_id : "";

        if (auth && !okAuth) {
            send(401, { code: "spark.identity.denied", message: "bad token" });
            return;
        }

        if (req.method === "POST" && url === "/v1/generate") {
            // Spark always SSE on admit
            res.writeHead(200, { "Content-Type": "text/event-stream" });
            const c1 = {
                request_id: "req-g1",
                sequence: 0,
                text: "hel",
                tokens: 1,
                finish_reason: null,
            };
            const c2 = {
                request_id: "req-g1",
                sequence: 1,
                text: "lo",
                tokens: 2,
                finish_reason: "stop",
            };
            res.write(`data: ${JSON.stringify(c1)}\n\n`);
            res.write(`data: ${JSON.stringify(c2)}\n\n`);
            res.end();
            return;
        }

        if (req.method === "POST" && url === "/v1/embed") {
            assert.equal(typeof body.input, "string");
            send(200, {
                request_id: "req-e1",
                dimensions: 3,
                embeddings: [[0.1, 0.2, 0.3]],
                tokens: 4,
            });
            return;
        }

        if (req.method === "POST" && url === "/v1/rerank") {
            assert.ok(Array.isArray(body.passages) && body.passages.length >= 1);
            send(200, {
                request_id: "req-r1",
                results: body.passages.map((_, index) => ({
                    index,
                    relevance_score: 1 - index * 0.1,
                })),
                tokens: 8,
            });
            return;
        }

        if (req.method === "POST" && url === "/v1/ocr") {
            send(200, { request_id: "req-o1", text: "OCR:" + body.input, tokens: 3 });
            return;
        }

        if (req.method === "POST" && url === "/v1/reject-demo") {
            send(503, {
                code: "spark.request.rejected",
                message: "no_route",
                request_id: "req-x",
            });
            return;
        }

        send(404, { code: "not_found", message: url });
    });
});

await new Promise((r) => fake.listen(0, "127.0.0.1", r));
const port = fake.address().port;
process.env.SHINRAI_SPARK_URL = `http://127.0.0.1:${port}`;
process.env.SHINRAI_SPARK_TOKEN = "test-token";

const client = await import("../src/lib/sparkClient.ts");

await check("configured when URL set", async () => {
    assert.equal(client.sparkConfigured(), true);
});

await check("health report fields", async () => {
    const h = await client.sparkHealthReport();
    assert.equal(h.configured, true);
    assert.equal(h.reachable, true);
    assert.equal(h.live, true);
    assert.ok(typeof h.latency_ms === "number");
    assert.equal(h.authentication, "bearer");
    assert.equal(h.api_surface, "spark.gateway.v1");
    assert.ok(h.supported_endpoints.includes("POST /v1/generate"));
});

await check("generate aggregates SSE", async () => {
    const g = await client.sparkGenerate({ model: "gen", prompt: "hi" });
    assert.equal(g.text, "hello");
    assert.equal(g.finish_reason, "stop");
});

await check("generate stream yields chunks", async () => {
    const chunks = [];
    for await (const c of client.sparkGenerateStream({ model: "gen", prompt: "hi" })) {
        chunks.push(c);
    }
    assert.equal(chunks.length, 2);
    assert.equal(chunks.map((c) => c.text).join(""), "hello");
});

await check("generate cancel via AbortSignal", async () => {
    const ac = new AbortController();
    ac.abort();
    let threw = false;
    try {
        await client.sparkGenerate({ model: "gen", prompt: "hi", signal: ac.signal });
    } catch (err) {
        threw = true;
        assert.ok(err instanceof client.SparkProductError || err instanceof client.SparkUnavailable);
    }
    assert.equal(threw, true);
});

await check("embed one + openai compat batch", async () => {
    const e = await client.sparkEmbed({ model: "emb", input: "α" });
    assert.deepEqual(e.embeddings[0], [0.1, 0.2, 0.3]);
    const oai = await client.sparkEmbedOpenAICompat({ model: "emb", input: ["a", "b"] });
    assert.equal(oai.data.length, 2);
    assert.equal(oai.data[0].index, 0);
});

await check("rerank passages + documents adapter", async () => {
    const r = await client.sparkRerank({ model: "rr", query: "q", passages: ["p0", "p1"] });
    assert.equal(r.results.length, 2);
    const d = await client.sparkRerankDocuments({
        model: "rr",
        query: "q",
        documents: ["d0"],
    });
    assert.equal(d.results[0].index, 0);
});

await check("ocr optional path", async () => {
    const o = await client.sparkOcr({ model: "ocr", input: "page" });
    assert.equal(o.text, "OCR:page");
});

await check("identity map → Bearer + session_id", async () => {
    process.env.SHINRAI_SPARK_TOKEN_MAP = JSON.stringify({
        "tenant-corp": { token: "map-token-corp", spark_tenant: "spark-corp" },
        "tenant-edu": "map-token-edu",
    });
    const bound = client.resolveSparkAuth({
        tenantId: "tenant-corp",
        userId: "u1",
        product: "corporate",
    });
    assert.equal(bound.token, "map-token-corp");
    assert.equal(bound.sparkTenantId, "spark-corp");
    assert.equal(bound.source, "map");
    assert.equal(bound.sessionId, "core:tenant-corp:corporate:u1");

    await client.sparkEmbed({
        model: "emb",
        input: "bound",
        identity: { tenantId: "tenant-corp", userId: "u1", product: "corporate" },
    });
    assert.equal(last.auth, "Bearer map-token-corp");
    assert.equal(last.session_id, "core:tenant-corp:corporate:u1");
});

await check("REQUIRE_MAP fail-closed for unmapped tenant", async () => {
    process.env.SHINRAI_SPARK_TOKEN_MAP = JSON.stringify({
        "tenant-corp": "map-token-corp",
    });
    process.env.SHINRAI_SPARK_REQUIRE_MAP = "1";
    let threw = false;
    try {
        client.resolveSparkAuth({ tenantId: "tenant-ghost", product: "corporate" });
    } catch (err) {
        threw = true;
        assert.ok(err instanceof client.SparkIdentityError);
        assert.equal(err.code, "spark.identity.unmapped_tenant");
    }
    assert.equal(threw, true);
    delete process.env.SHINRAI_SPARK_REQUIRE_MAP;
});

await check("fallback to SHINRAI_SPARK_TOKEN when map miss", async () => {
    process.env.SHINRAI_SPARK_TOKEN_MAP = JSON.stringify({});
    delete process.env.SHINRAI_SPARK_REQUIRE_MAP;
    const bound = client.resolveSparkAuth({ tenantId: "any", product: "education", userId: "stu" });
    assert.equal(bound.source, "default_token");
    assert.equal(bound.token, "test-token");
    assert.equal(bound.sessionId, "core:any:education:stu");
});

await check("coreSparkIdentityFromAuth + describe never leaks token", async () => {
    const identity = client.coreSparkIdentityFromAuth({
        tenantId: "tenant-corp",
        userId: "u42",
        product: "corporate",
    });
    assert.equal(identity.tenantId, "tenant-corp");
    process.env.SHINRAI_SPARK_TOKEN_MAP = JSON.stringify({
        "tenant-corp": { token: "secret-should-not-leak", spark_tenant: "spark-corp" },
    });
    const bound = client.resolveSparkAuth(identity);
    const desc = client.describeSparkBinding(bound);
    assert.equal(desc.source, "map");
    assert.equal(desc.spark_tenant, "spark-corp");
    assert.equal(desc.token_present, true);
    assert.equal(desc.session_id, "core:tenant-corp:corporate:u42");
    assert.equal("token" in desc, false);
    assert.ok(!JSON.stringify(desc).includes("secret-should-not-leak"));
});

await check("error mapping 503 → SparkProductError", async () => {
    // Direct fetch path via internal: hit a 503 by temporarily pointing embed at wrong path
    // Use mapSparkHttpError through a deliberate bad model call against fake reject
    const base = process.env.SHINRAI_SPARK_URL;
    const res = await fetch(`${base}/v1/reject-demo`, {
        method: "POST",
        headers: { Authorization: "Bearer test-token", "Content-Type": "application/json" },
        body: "{}",
    });
    try {
        await client.mapSparkHttpError(res);
        assert.fail("expected throw");
    } catch (err) {
        assert.ok(err instanceof client.SparkProductError);
        assert.equal(err.httpStatus, 503);
        assert.equal(err.sparkCode, "spark.request.rejected");
    }
});

await check("unset URL → not configured", async () => {
    const prev = process.env.SHINRAI_SPARK_URL;
    delete process.env.SHINRAI_SPARK_URL;
    assert.equal(client.sparkConfigured(), false);
    const p = await client.sparkHealthReport();
    assert.equal(p.configured, false);
    assert.equal(p.failure_reason, "SHINRAI_SPARK_URL unset");
    process.env.SHINRAI_SPARK_URL = prev;
});

fake.close();

// Optional live probe (does not require models loaded — records readiness only)
if (process.env.SHINRAI_SPARK_LIVE === "1") {
    const liveUrl = process.env.SHINRAI_SPARK_LIVE_URL || process.env.SHINRAI_SPARK_URL;
    if (!liveUrl || liveUrl.includes(`:${port}`)) {
        console.log("  · SHINRAI_SPARK_LIVE=1 but no distinct LIVE_URL — skip live");
    } else {
        process.env.SHINRAI_SPARK_URL = liveUrl;
        await check("live gateway health report", async () => {
            const h = await client.sparkHealthReport();
            console.log(
                `    live: reachable=${h.reachable} live=${h.live} latency_ms=${h.latency_ms} status=${h.status} err=${h.failure_reason || ""}`,
            );
            assert.equal(h.configured, true);
            assert.equal(h.reachable, true);
        });
    }
}

if (failures) {
    console.error(`spark-client.smoke: ${failures} failed`);
    process.exit(1);
}
console.log("spark-client.smoke: all passed");
