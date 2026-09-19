/**
 * Laptop cutover stack prove — health + Core JWT→Spark binding + status.
 * Does not re-run full ingest (see ops/h200-live-ingest-e2e-prove.ts).
 *
 * Prerequisites: tunnel 8900/9010/8211/8209, Core :3001 cutover, GBrain :8210 spark.
 *
 * Usage (repo root):
 *   npx tsx ops/h200-laptop-cutover-prove.ts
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
const BRAIN = (process.env.SHINRAI_BRAIN_URL || "http://127.0.0.1:8210").replace(/\/+$/, "");
const SPARK = (process.env.SHINRAI_SPARK_URL || "http://127.0.0.1:8900").replace(/\/+$/, "");
const TOKEN = (requiredEnv("SHINRAI_SPARK_TOKEN")).trim();
const JWT_SECRET =
  requiredEnv("SUPABASE_JWT_SECRET");

async function get(url: string, headers: Record<string, string> = {}): Promise<{ status: number; text: string }> {
  const res = await fetch(url, { headers, signal: AbortSignal.timeout(30_000) });
  return { status: res.status, text: await res.text() };
}

async function main(): Promise<void> {
  console.log("== laptop cutover preflight ==");
  const sparkNo = await get(`${SPARK}/health/ready`);
  const sparkYes = await get(`${SPARK}/health/ready`, { Authorization: `Bearer ${TOKEN}` });
  console.log(`  spark no-auth http=${sparkNo.status} (want 401)`);
  console.log(`  spark bearer  http=${sparkYes.status} (want 200)`);
  if (sparkNo.status !== 401) throw new Error(`spark expected 401 without Bearer, got ${sparkNo.status}`);
  if (sparkYes.status !== 200) throw new Error(`spark expected 200 with Bearer, got ${sparkYes.status}`);

  for (const [name, url] of [
    ["ingest", "http://127.0.0.1:8209/health"],
    ["gbrain", `${BRAIN}/health`],
    ["core", `${CORE}/health`],
  ] as const) {
    const r = await get(url);
    console.log(`  ${name} http=${r.status}`);
    if (r.status !== 200) throw new Error(`${name} want 200 got ${r.status}`);
  }

  const sessionJwt = jwt.sign(
    { sub: "u-live", tid: "tenant-corp", prd: "corporate" },
    JWT_SECRET,
    { algorithm: "HS256", expiresIn: "1h" },
  );
  const H = {
    Authorization: `Bearer ${sessionJwt}`,
    "x-shinrai-product": "corporate",
    Accept: "application/json",
  };

  console.log("== GET /agent/spark/binding ==");
  const bind = await get(`${CORE}/agent/spark/binding`, H);
  console.log(`  http=${bind.status}`, bind.text.slice(0, 220));
  if (bind.status !== 200) throw new Error(`binding ${bind.status}`);
  if (bind.text.includes(TOKEN) || /Bearer\s+\S+/.test(bind.text)) {
    throw new Error("binding leaked Spark token");
  }
  const bindJson = JSON.parse(bind.text) as {
    ok?: boolean;
    binding?: { source?: string; token_present?: boolean; spark_tenant?: string };
  };
  if (bindJson.ok !== true || bindJson.binding?.token_present !== true) {
    throw new Error(`unexpected binding: ${bind.text}`);
  }

  console.log("== GET /agent/spark/status ==");
  const st = await get(`${CORE}/agent/spark/status`, H);
  console.log(`  http=${st.status}`, st.text.slice(0, 260));
  if (st.status !== 200) throw new Error(`status ${st.status}`);
  const stJson = JSON.parse(st.text) as {
    spark?: { configured?: boolean; reachable?: boolean; live?: boolean };
  };
  if (stJson.spark?.configured !== true) throw new Error("spark not configured on Core");
  if (!stJson.spark?.reachable && !stJson.spark?.live) {
    throw new Error(`spark not reachable/live: ${st.text}`);
  }

  console.log("LAPTOP_CUTOVER_PROVE_OK");
}

main().catch((err) => {
  console.error("LAPTOP_CUTOVER_PROVE_FAIL", err);
  process.exit(1);
});
