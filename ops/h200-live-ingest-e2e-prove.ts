/**
 * Live Core → H200 ingest sidecar → local GBrain → Spark embed prove.
 * Prerequisites: laptop tunnel (8900/9010/8211/8209), Core :3001, GBrain :8210
 * with SHINRAI_EMBED_BACKEND=spark pointed at tunneled Spark.
 *
 * Usage (repo root):
 *   npx tsx ops/h200-live-ingest-e2e-prove.ts
 */
import { createRequire } from "node:module";
import { writeFileSync, mkdirSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = fileURLToPath(new URL("..", import.meta.url));
const BE_ROOT = join(ROOT, "projects/shinrai/BE");
const require = createRequire(join(BE_ROOT, "package.json"));
const jwt = require("jsonwebtoken");

const CORE = (process.env.SHINRAI_CORE_URL || "http://127.0.0.1:3001").replace(/\/+$/, "");
const BRAIN = (process.env.SHINRAI_BRAIN_URL || "http://127.0.0.1:8210").replace(/\/+$/, "");
const JWT_SECRET = requiredEnv("SUPABASE_JWT_SECRET");
const TOKEN = requiredEnv("SHINRAI_SPARK_TOKEN");

/** Read a required secret from the environment. Fail-closed: these scripts used to
 *  carry a literal fallback, which is how a live JWT signing secret reached the repo.
 *  A missing value is now a startup error, never a silent default. */
function requiredEnv(name: string): string {
  const v = (process.env[name] ?? "").trim();
  if (!v) throw new Error(`${name} is required (set it in the environment; no default exists)`);
  return v;
}

const PHRASE = `live-ingest-e2e-${Date.now()}-ζ`;

async function main(): Promise<void> {
  console.log("== preflight ==");
  for (const [name, url, auth] of [
    ["spark", "http://127.0.0.1:8900/health/ready", true],
    ["ingest", "http://127.0.0.1:8209/health", false],
    ["gbrain", `${BRAIN}/health`, false],
    ["core", `${CORE}/health`, false],
  ] as const) {
    const headers: Record<string, string> = {};
    if (auth) headers.Authorization = `Bearer ${TOKEN}`;
    const res = await fetch(url, { headers, signal: AbortSignal.timeout(15_000) });
    console.log(`  ${name} http=${res.status}`);
    if (!res.ok && !(name === "spark" && res.status === 401)) {
      // spark with auth should be 200
    }
    if (name === "spark" && auth && res.status !== 200) {
      throw new Error(`spark ready want 200 got ${res.status}`);
    }
    if (name !== "spark" && res.status !== 200) {
      throw new Error(`${name} want 200 got ${res.status}`);
    }
  }

  const sessionJwt = jwt.sign(
    { sub: "u-live", tid: "tenant-corp", prd: "corporate" },
    JWT_SECRET,
    { algorithm: "HS256", expiresIn: "1h" },
  );

  const body = Buffer.from(
    `SHINRAI live ingest E2E.\nPayment deadline phrase: ${PHRASE}\n`,
    "utf8",
  );
  const q = new URLSearchParams({ filename: "live-ingest-e2e.txt", kind: "doc" });

  console.log("== POST /agent/ingest ==");
  const ingestRes = await fetch(`${CORE}/agent/ingest?${q}`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${sessionJwt}`,
      "x-shinrai-product": "corporate",
      "content-type": "application/octet-stream",
    },
    body,
    signal: AbortSignal.timeout(180_000),
  });
  const ingestText = await ingestRes.text();
  let ingestJson: Record<string, unknown>;
  try {
    ingestJson = JSON.parse(ingestText) as Record<string, unknown>;
  } catch {
    throw new Error(`ingest non-JSON ${ingestRes.status}: ${ingestText.slice(0, 300)}`);
  }
  console.log(`  http=${ingestRes.status}`, JSON.stringify(ingestJson).slice(0, 280));
  if (ingestRes.status !== 201) {
    throw new Error(`ingest want 201 got ${ingestRes.status}`);
  }
  const chunksIndexed = Number(ingestJson.chunks_indexed || 0);
  if (chunksIndexed < 1) {
    throw new Error(`chunks_indexed=${chunksIndexed} — GBrain/Spark path failed`);
  }
  const file = ingestJson.file as Record<string, unknown> | undefined;
  const fileId = String(file?.file_id || "");
  if (!fileId) throw new Error("missing file_id");

  console.log("== GBrain /search ==");
  const searchRes = await fetch(`${BRAIN}/search`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      tenant_id: "tenant-corp",
      product: "corporate",
      query: PHRASE,
      top_k: 5,
    }),
    signal: AbortSignal.timeout(60_000),
  });
  const searchJson = (await searchRes.json()) as {
    dense_used?: boolean;
    results?: Array<{ content?: string; document_id?: string }>;
  };
  console.log(
    `  http=${searchRes.status} dense=${searchJson.dense_used} hits=${searchJson.results?.length ?? 0}`,
  );
  if (searchRes.status !== 200) throw new Error(`search ${searchRes.status}`);
  if (!searchJson.dense_used) throw new Error("dense_used=false — Spark embed path not used");
  const hit = (searchJson.results || []).some(
    (r) => (r.content || "").includes(PHRASE) || r.document_id === fileId,
  );
  if (!hit) {
    throw new Error(`search missed phrase/doc; sample=${JSON.stringify(searchJson.results?.[0])}`);
  }

  const outDir = join(ROOT, "docs/implementation/evidence");
  mkdirSync(outDir, { recursive: true });
  const evidencePath = join(outDir, "live-ingest-e2e-h200-2026-08-04.json");
  writeFileSync(
    evidencePath,
    JSON.stringify(
      {
        ok: true,
        generated_at: new Date().toISOString(),
        phrase: PHRASE,
        file_id: fileId,
        chunks_indexed: chunksIndexed,
        dense_used: searchJson.dense_used,
        core: CORE,
        brain: BRAIN,
      },
      null,
      2,
    ),
  );
  console.log("LIVE_INGEST_E2E_OK", evidencePath);
}

main().catch((err) => {
  console.error("LIVE_INGEST_E2E_FAIL", err);
  process.exit(1);
});
