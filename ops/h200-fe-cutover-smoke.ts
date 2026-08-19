/**
 * FE-facing cutover smoke — Core surfaces the product frontend uses under Spark cutover.
 * Does not start Next.js (:3137). Proves BE contracts FE rewrites/proxy to:
 *   GET  /health
 *   GET  /agent/spark/binding + /agent/spark/status
 *   GET  /agent/chats
 *   POST /agent/brain/search  (GBrain via Spark embed when cutover is live)
 *
 * Prerequisites: tunnel + Core :3001 cutover + GBrain :8210 spark.
 *
 * Usage (repo root):
 *   npx tsx ops/h200-fe-cutover-smoke.ts
 */
import { createRequire } from "node:module";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = fileURLToPath(new URL("..", import.meta.url));
const BE_ROOT = join(ROOT, "projects/shinrai/BE");
const require = createRequire(join(BE_ROOT, "package.json"));
const jwt = require("jsonwebtoken");

/** Read a required secret from the environment. Fail-closed: these scripts used to
 *  carry a literal fallback, which is how a live JWT signing secret reached the repo.
 *  A missing value is now a startup error, never a silent default. */
function requiredEnv(name: string): string {
  const v = (process.env[name] ?? "").trim();
  if (!v) throw new Error(`${name} is required (set it in the environment; no default exists)`);
  return v;
}


const CORE = (process.env.SHINRAI_CORE_URL || "http://127.0.0.1:3001").replace(/\/+$/, "");
const JWT_SECRET =
  requiredEnv("SUPABASE_JWT_SECRET");
const TOKEN = (requiredEnv("SHINRAI_SPARK_TOKEN")).trim();

async function req(
  method: string,
  path: string,
  headers: Record<string, string> = {},
  body?: unknown,
): Promise<{ status: number; text: string; json?: unknown }> {
  const res = await fetch(`${CORE}${path}`, {
    method,
    headers: {
      Accept: "application/json",
      ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
      ...headers,
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(60_000),
  });
  const text = await res.text();
  let json: unknown;
  try {
    json = JSON.parse(text);
  } catch {
    /* not JSON */
  }
  return { status: res.status, text, json };
}

async function main(): Promise<void> {
  console.log("== FE cutover smoke ==");
  console.log(`  core=${CORE}`);

  const health = await req("GET", "/health");
  console.log(`  GET /health → ${health.status}`);
  if (health.status !== 200) throw new Error(`health ${health.status}`);

  const sessionJwt = jwt.sign(
    { sub: "u-live", tid: "tenant-corp", prd: "corporate" },
    JWT_SECRET,
    { algorithm: "HS256", expiresIn: "1h" },
  );
  const H = {
    Authorization: `Bearer ${sessionJwt}`,
    "x-shinrai-product": "corporate",
  };

  const bind = await req("GET", "/agent/spark/binding", H);
  console.log(`  GET /agent/spark/binding → ${bind.status}`);
  if (bind.status !== 200) throw new Error(`binding ${bind.status}`);
  if (bind.text.includes(TOKEN) || /Bearer\s+\S+/.test(bind.text)) {
    throw new Error("binding leaked Spark token");
  }
  const bindObj = bind.json as { ok?: boolean; binding?: { token_present?: boolean } };
  if (bindObj?.ok !== true || bindObj.binding?.token_present !== true) {
    throw new Error(`binding unexpected: ${bind.text.slice(0, 300)}`);
  }

  const st = await req("GET", "/agent/spark/status", H);
  console.log(`  GET /agent/spark/status → ${st.status}`);
  if (st.status !== 200) throw new Error(`status ${st.status}`);
  const stObj = st.json as { spark?: { configured?: boolean; live?: boolean; reachable?: boolean } };
  if (stObj?.spark?.configured !== true) throw new Error("spark not configured");
  if (!stObj.spark?.live && !stObj.spark?.reachable) {
    throw new Error(`spark not live/reachable: ${st.text.slice(0, 300)}`);
  }

  const chats = await req("GET", "/agent/chats", H);
  console.log(`  GET /agent/chats → ${chats.status}`);
  // 200 list or empty; 401 would mean JWT mismatch with Core secret
  if (chats.status !== 200) throw new Error(`chats ${chats.status}: ${chats.text.slice(0, 200)}`);

  const brain = await req("POST", "/agent/brain/search", H, {
    query: "live ingest E2E payment deadline",
  });
  console.log(`  POST /agent/brain/search → ${brain.status}`);
  if (brain.status !== 200) {
    throw new Error(`brain/search ${brain.status}: ${brain.text.slice(0, 300)}`);
  }
  const brainObj = brain.json as { dense_used?: boolean; results?: unknown[]; hits?: unknown[] };
  // GBrain may return results[] or hits[]; dense_used proves Spark embed path when indexed.
  if (brainObj && typeof brainObj === "object") {
    const dense = brainObj.dense_used;
    console.log(`  brain dense_used=${dense === undefined ? "(absent)" : dense}`);
  }

  console.log("FE_CUTOVER_SMOKE_OK");
}

main().catch((err) => {
  console.error("FE_CUTOVER_SMOKE_FAIL", err);
  process.exit(1);
});
