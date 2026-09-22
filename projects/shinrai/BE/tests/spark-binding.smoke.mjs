/**
 * spark-binding.smoke.mjs — hermetic Core JWT → Spark TokenIdentity binding HTTP prove.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Covers GET /agent/spark/binding + /agent/spark/status without a live Spark GPU.
 * Live gateway + Bearer gate: ops/h200-spark-authed-binding-prove.ts (needs tunnel).
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createRequire } from "node:module";
import { buildApp } from "../src/app.ts";

const require = createRequire(import.meta.url);
const jwt = require("jsonwebtoken");

const dir = mkdtempSync(join(tmpdir(), "shinrai-spark-binding-"));
process.env.SHINRAI_DB_PATH = join(dir, "binding.db");
process.env.SUPABASE_JWT_SECRET = "a".repeat(48);
process.env.SHINRAI_MOAT_SECRET = "b".repeat(48);
process.env.SHINRAI_ALLOW_DEV_LOGIN = "1";
process.env.SHINRAI_SPARK_URL = "http://127.0.0.1:9"; // intentionally dead — status must stay honest
process.env.SHINRAI_SPARK_TOKEN = "default-fallback-token";
process.env.SHINRAI_SPARK_TOKEN_MAP = JSON.stringify({
    "tenant-corp": { token: "map-secret-must-not-leak", spark_tenant: "spark-corp" },
});
delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_EMAIL;
delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE;
delete process.env.SHINRAI_SPARK_REQUIRE_MAP;

const app = buildApp();
const server = app.listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const port = server.address().port;
const base = `http://127.0.0.1:${port}`;

// Mint PRODUCT-SCOPED OPS tokens only: `{ sub: <tenant>, scope: "shinrai:ops:<product>" }`.
// requireAuth (middleware/auth.ts) accepts exactly two shapes — a version-bound
// password token checked against a real user row + membership, or this one. The
// historical `{ sub, tid, prd }` shape is DENIED, and mintAuthToken refuses to
// issue it. With an ops token the ns tenant is the `sub`, so `sub` is the tenant.
function mint(claims) {
    return jwt.sign(claims, process.env.SUPABASE_JWT_SECRET, {
        algorithm: "HS256",
        expiresIn: "1h",
    });
}

async function get(path, token, product = "corporate") {
    const res = await fetch(`${base}${path}`, {
        headers: {
            Authorization: `Bearer ${token}`,
            "x-shinrai-product": product,
            Accept: "application/json",
        },
    });
    const body = await res.json();
    return { status: res.status, body };
}

let failed = 0;
async function check(name, fn) {
    try {
        await fn();
        console.log(`  ✓ ${name}`);
    } catch (err) {
        failed += 1;
        console.error(`  ✗ ${name}`);
        console.error(err);
    }
}

const corpJwt = mint({ sub: "tenant-corp", scope: "shinrai:ops:corporate" });

await check("binding maps tenant → spark without leaking token", async () => {
    const { status, body } = await get("/agent/spark/binding", corpJwt);
    assert.equal(status, 200);
    assert.equal(body.ok, true);
    assert.equal(body.spark_url_configured, true);
    assert.equal(body.binding.source, "map");
    assert.equal(body.binding.spark_tenant, "spark-corp");
    assert.equal(body.binding.token_present, true);
    assert.equal(body.binding.session_id, "core:tenant-corp:corporate:tenant-corp");
    const raw = JSON.stringify(body);
    assert.equal(raw.includes("map-secret-must-not-leak"), false);
    assert.equal(/Bearer\s+\S+/.test(raw), false);
    assert.equal("token" in (body.binding || {}), false);
});

await check("binding unmapped tenant + REQUIRE_MAP → 403", async () => {
    process.env.SHINRAI_SPARK_REQUIRE_MAP = "1";
    const ghost = mint({ sub: "tenant-ghost", scope: "shinrai:ops:corporate" });
    const { status, body } = await get("/agent/spark/binding", ghost);
    assert.equal(status, 403);
    assert.equal(body.error, "spark.identity.unmapped_tenant");
    delete process.env.SHINRAI_SPARK_REQUIRE_MAP;
});

await check("status reports configured + binding; unreachable gateway is honest", async () => {
    const { status, body } = await get("/agent/spark/status", corpJwt);
    assert.equal(status, 200);
    assert.equal(body.spark.configured, true);
    assert.equal(body.spark.reachable, false);
    assert.equal(body.binding.source, "map");
    assert.equal(body.binding.token_present, true);
    assert.equal(JSON.stringify(body).includes("map-secret-must-not-leak"), false);
});

await check("missing auth → 401", async () => {
    const res = await fetch(`${base}/agent/spark/binding`, {
        headers: { "x-shinrai-product": "corporate" },
    });
    assert.equal(res.status, 401);
});

await new Promise((resolve, reject) => {
    server.close((err) => (err ? reject(err) : resolve()));
});
// Windows keeps the SQLite handle briefly after listen close.
await new Promise((r) => setTimeout(r, 100));
try {
    rmSync(dir, { recursive: true, force: true });
} catch {
    // best-effort temp cleanup
}

if (failed) {
    console.error(`\nspark-binding smoke: ${failed} failed`);
    process.exit(1);
}
console.log("\nall spark-binding smoke checks passed");
