/**
 * Live Core JWT → Spark binding prove (ephemeral Core on :3011 + H200 tunnel).
 *
 * Prerequisites:
 *   - SSH tunnel: localhost:8900 → H200 Spark (ops/h200-spark-laptop-tunnel.sh)
 *   - Spark B1 with H200_SPARK_TOKEN_IDENTITY=1 (ops/h200-spark-b1-bringup.sh default)
 *
 * Usage (from projects/shinrai/BE):
 *   npx tsx ../../../../ops/h200-spark-authed-binding-prove.ts
 * Or from repo root via:
 *   node --import tsx ops/h200-spark-authed-binding-prove.ts
 *
 * Does not touch the developer's long-lived :3001 process.
 */
import { createServer } from "node:http";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { createRequire } from "node:module";

const BE_ROOT = fileURLToPath(new URL("../projects/shinrai/BE/", import.meta.url));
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


const SPARK = (process.env.SHINRAI_SPARK_URL || "http://127.0.0.1:8900").replace(/\/+$/, "");
const TOKEN = (requiredEnv("SHINRAI_SPARK_TOKEN")).trim();
const JWT_SECRET = "change-me-jwt-secret-min-32-chars-long!!";
const MOAT = "change-me-moat-secret-32bytes-minimum!!";
const PORT = Number(process.env.SHINRAI_AUTHED_PROVE_PORT || 3011);

async function sparkProbe(path: string, body: unknown, withAuth: boolean): Promise<number> {
    const headers: Record<string, string> = {
        "Content-Type": "application/json",
        Accept: "application/json",
    };
    if (withAuth) headers.Authorization = `Bearer ${TOKEN}`;
    const res = await fetch(`${SPARK}${path}`, {
        method: "POST",
        headers,
        body: JSON.stringify(body),
        signal: AbortSignal.timeout(60_000),
    });
    return res.status;
}

async function main(): Promise<void> {
    console.log("== Spark token gate ==");
    const noAuth = await sparkProbe("/v1/embed", {
        model: "embed",
        input: "authed prove",
        workload_class: "interactive",
    }, false);
    const withAuth = await sparkProbe("/v1/embed", {
        model: "embed",
        input: "authed prove",
        workload_class: "interactive",
    }, true);
    console.log(`  embed no-auth http=${noAuth} (want 401)`);
    console.log(`  embed bearer  http=${withAuth} (want 200)`);
    if (noAuth !== 401) throw new Error(`expected 401 without Bearer, got ${noAuth}`);
    if (withAuth !== 200) throw new Error(`expected 200 with Bearer, got ${withAuth}`);

    console.log("== ephemeral Core :%d ==", PORT);
    const dataDir = mkdtempSync(join(tmpdir(), "shinrai-authed-prove-"));
    const dbPath = join(dataDir, "shinrai.db");
    process.chdir(BE_ROOT);
    process.env.PORT = String(PORT);
    process.env.SHINRAI_DB_PATH = dbPath;
    process.env.SUPABASE_JWT_SECRET = JWT_SECRET;
    process.env.SHINRAI_MOAT_SECRET = MOAT;
    process.env.SHINRAI_ALLOW_DEV_LOGIN = "1";
    process.env.SHINRAI_SPARK_URL = SPARK;
    process.env.SHINRAI_SPARK_TOKEN = TOKEN;
    process.env.SHINRAI_SPARK_TOKEN_MAP = JSON.stringify({
        "tenant-corp": { token: TOKEN, spark_tenant: "dev-tenant" },
    });
    process.env.SHINRAI_SPARK_EMBED_MODEL = "embed";
    // Avoid operator bootstrap requiring a password file.
    delete process.env.SHINRAI_OPERATOR_EMAIL;
    delete process.env.SHINRAI_OPERATOR_PASSWORD_FILE;

    const { buildApp } = await import(pathToFileURL(join(BE_ROOT, "src/app.ts")).href);
    const app = buildApp();
    const server = createServer(app);
    await new Promise<void>((resolve, reject) => {
        server.listen(PORT, "127.0.0.1", () => resolve());
        server.on("error", reject);
    });

    try {
        const sessionJwt = jwt.sign(
            { sub: "tenant-corp", tid: "tenant-corp", prd: "corporate" },
            JWT_SECRET,
            { algorithm: "HS256", expiresIn: "1h" },
        );

        console.log("== GET /agent/spark/binding ==");
        const bindRes = await fetch(`http://127.0.0.1:${PORT}/agent/spark/binding`, {
            headers: {
                Authorization: `Bearer ${sessionJwt}`,
                "x-shinrai-product": "corporate",
                Accept: "application/json",
            },
            signal: AbortSignal.timeout(15_000),
        });
        const bindBody = (await bindRes.json()) as Record<string, unknown>;
        const bindText = JSON.stringify(bindBody);
        console.log(`  http=${bindRes.status}`, bindText.slice(0, 240));
        if (bindRes.status !== 200 || bindBody.ok !== true) {
            throw new Error(`binding failed: ${bindRes.status} ${bindText}`);
        }
        if (bindText.includes(TOKEN) || /Bearer\s+\S+/.test(bindText)) {
            throw new Error("binding response leaked Spark token");
        }
        const binding = bindBody.binding as Record<string, unknown>;
        if (binding?.token_present !== true || binding?.source !== "map") {
            throw new Error(`unexpected binding shape: ${JSON.stringify(binding)}`);
        }

        console.log("== GET /agent/spark/status ==");
        const stRes = await fetch(`http://127.0.0.1:${PORT}/agent/spark/status`, {
            headers: {
                Authorization: `Bearer ${sessionJwt}`,
                "x-shinrai-product": "corporate",
                Accept: "application/json",
            },
            signal: AbortSignal.timeout(30_000),
        });
        const stBody = (await stRes.json()) as Record<string, unknown>;
        console.log(`  http=${stRes.status}`, JSON.stringify(stBody).slice(0, 280));
        if (stRes.status !== 200) throw new Error(`status failed: ${stRes.status}`);
        const spark = stBody.spark as Record<string, unknown>;
        if (!spark?.reachable && !spark?.live && spark?.configured !== true) {
            // configured must be true; reachable/live depend on tunnel
            throw new Error(`spark status unexpected: ${JSON.stringify(spark)}`);
        }
        if (spark?.configured !== true) {
            throw new Error("SHINRAI_SPARK_URL not seen by ephemeral Core");
        }

        writeFileSync(
            join(dataDir, "evidence.json"),
            JSON.stringify(
                {
                    ok: true,
                    spark_no_auth: noAuth,
                    spark_bearer: withAuth,
                    binding: bindBody,
                    status_configured: spark.configured,
                    status_reachable: spark.reachable ?? spark.live,
                },
                null,
                2,
            ),
        );
        console.log("AUTHED_BINDING_LIVE_OK");
    } finally {
        await new Promise<void>((resolve) => server.close(() => resolve()));
        try {
            rmSync(dataDir, { recursive: true, force: true });
        } catch {
            /* ignore */
        }
    }
}

main().catch((err) => {
    console.error("AUTHED_BINDING_LIVE_FAIL", err);
    process.exit(1);
});
