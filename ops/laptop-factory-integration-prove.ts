/**
 * M4 Factory integration prove — wiring matrix + sample CAD e2e.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Programme M4: Designer → Factory → (Genius/Spark when warm) → Result.
 * Sample jobs use ground-truth IR (no VLM required) → emit → render → compile.
 *
 *   npx --yes tsx ops/laptop-factory-integration-prove.ts
 *   SAMPLE_ID=ja_plate_t10 npx --yes tsx ops/laptop-factory-integration-prove.ts
 */
const FACTORY = (process.env.SHINRAI_FACTORY_URL || "http://127.0.0.1:8420").replace(/\/+$/, "");
const RENDER = (process.env.FACTORY_RENDER_URL || "http://127.0.0.1:8421").replace(/\/+$/, "");
const COMPILE = (process.env.FACTORY_COMPILE_URL || "http://127.0.0.1:8422").replace(/\/+$/, "");
const CORE = (process.env.SHINRAI_CORE_URL || process.env.CORE_URL || "http://127.0.0.1:3001").replace(
  /\/+$/,
  "",
);
const GENIUS = (process.env.SHINRAI_GENIUS_URL || "http://127.0.0.1:8910/v1").replace(/\/+$/, "");
const SPARK = (process.env.SHINRAI_SPARK_URL || "http://127.0.0.1:8900").replace(/\/+$/, "");
const OCR = (process.env.SHINRAI_UNLIMITED_OCR_URL || "http://127.0.0.1:9010").replace(/\/+$/, "");
const QWEN = (process.env.FACTORY_QWEN9B_VL_URL || "http://127.0.0.1:8009/v1").replace(/\/+$/, "");
const SAMPLE_ID = process.env.SAMPLE_ID || "ja_plate_t10";
const TENANT = process.env.SHINRAI_TENANT || "m4-integration";

type Probe = { name: string; ok: boolean; required: boolean; detail: string };

async function get(url: string, init?: RequestInit): Promise<{ ok: boolean; status: number; body: string }> {
  try {
    const r = await fetch(url, { ...init, signal: AbortSignal.timeout(init?.signal ? 120_000 : 12_000) });
    return { ok: r.ok, status: r.status, body: await r.text() };
  } catch (err) {
    return { ok: false, status: 0, body: String(err) };
  }
}

function parseJson(body: string): Record<string, unknown> | null {
  try {
    return JSON.parse(body) as Record<string, unknown>;
  } catch {
    return null;
  }
}

async function main() {
  const probes: Probe[] = [];
  let hardFail = 0;

  const push = (name: string, ok: boolean, required: boolean, detail: string) => {
    probes.push({ name, ok, required, detail });
    const tag = ok ? "OK" : required ? "FAIL" : "DEGRADED";
    console.log(`${tag} ${name} — ${detail}`);
    if (!ok && required) hardFail += 1;
  };

  // ── Required CAD plane ──────────────────────────────────────────────
  for (const [name, url] of [
    ["factory-api", `${FACTORY}/health`],
    ["factory-render", `${RENDER}/health`],
    ["factory-compile", `${COMPILE}/health`],
  ] as const) {
    const r = await get(url);
    push(name, r.ok, true, r.ok ? `${url}` : `${url} → ${r.status} ${r.body.slice(0, 120)}`);
  }

  const health = await get(`${FACTORY}/health`);
  const healthJ = parseJson(health.body) || {};
  if (health.ok) {
    push(
      "factory-genius-env",
      typeof healthJ.genius_url === "string" && String(healthJ.genius_url).length > 0,
      true,
      `genius_url=${healthJ.genius_url}`,
    );
    push(
      "factory-compile-enabled",
      healthJ.compile_enabled === true,
      true,
      `compile_enabled=${healthJ.compile_enabled}`,
    );
  }

  // ── Optional inference / tunnels (Era B) ─────────────────────────────
  const genius = await get(`${GENIUS}/models`);
  push(
    "genius-openai-proxy",
    genius.ok,
    false,
    genius.ok ? GENIUS : `${GENIUS} down — Designer/QA degraded (CAD sample path still works)`,
  );

  const spark = await get(`${SPARK}/health`).then(async (h) =>
    h.ok ? h : await get(`${SPARK}/v1/models`),
  );
  push(
    "spark-gateway",
    spark.ok,
    false,
    spark.ok ? SPARK : `${SPARK} down — embed/rerank via GBrain degraded`,
  );

  const ocr = await get(`${OCR}/health`).then(async (h) =>
    h.ok ? h : await get(`${OCR}/v1/parse`),
  );
  // OCR /parse may 405 on GET — treat connection refusal vs HTTP response
  push(
    "unlimited-ocr",
    ocr.status !== 0,
    false,
    ocr.status !== 0
      ? `${OCR} reachable (status ${ocr.status})`
      : `${OCR} down — PixelRAG/UOCR fail-soft`,
  );

  const qwenBase = QWEN.endsWith("/v1") ? QWEN : `${QWEN}/v1`;
  const qwen = await get(`${qwenBase}/models`);
  push(
    "qwen9b-sidecar",
    qwen.ok,
    false,
    qwen.ok ? qwenBase : `${qwenBase} down — M3 optional-off / fail-soft`,
  );

  const core = await get(`${CORE}/health`);
  push(
    "core-be",
    core.ok,
    false,
    core.ok
      ? `${CORE} up — Core↔Factory proxy live-check next`
      : `${CORE} down — routes/factory.ts defaults SHINRAI_FACTORY_URL→:8420`,
  );

  if (core.ok) {
    // Unauthenticated should not 502 (proxy must resolve); 401/403 OK
    const proxied = await get(`${CORE}/agent/factory/samples`);
    const proxyOk = proxied.status === 401 || proxied.status === 403 || proxied.ok;
    push(
      "core-factory-proxy",
      proxyOk,
      false,
      `GET /agent/factory/samples → ${proxied.status} (401/403/200 = proxy reaches Factory)`,
    );
  }

  // ── Required: sample IR → emit → render → compile e2e ───────────────
  // Sample POST can block until emit/render/compile (~ready); allow 120s.
  const created = await get(`${FACTORY}/samples/${SAMPLE_ID}/job`, {
    method: "POST",
    headers: {
      "X-Shinrai-Tenant": TENANT,
      "X-Shinrai-Product": "factory",
    },
    signal: AbortSignal.timeout(120_000),
  });
  const createdJ = parseJson(created.body);
  if (!created.ok || !createdJ?.id) {
    push("sample-job-create", false, true, `POST /samples/${SAMPLE_ID}/job → ${created.status}`);
  } else {
    const jobId = String(createdJ.id);
    push("sample-job-create", true, true, `job_id=${jobId} initial=${createdJ.status}`);

    let final: Record<string, unknown> | null = null;
    for (let i = 0; i < 40; i += 1) {
      const poll = await get(`${FACTORY}/jobs/${jobId}`, {
        headers: { "X-Shinrai-Tenant": TENANT },
      });
      const j = parseJson(poll.body);
      const st = String(j?.status || "");
      if (st === "ready" || st === "needs_clarify" || st === "failed") {
        final = j;
        break;
      }
      await new Promise((r) => setTimeout(r, 2000));
    }

    const status = String(final?.status || "timeout");
    const ready = status === "ready";
    push(
      "sample-job-ready",
      ready,
      true,
      `status=${status} readiness=${final?.readiness} step=${final?.step_available} dxf=${final?.dxf_available}`,
    );

    if (ready && jobId) {
      const step = await get(`${FACTORY}/jobs/${jobId}/step`, {
        headers: { "X-Shinrai-Tenant": TENANT },
      });
      push("sample-step-artifact", step.ok && step.body.length > 100, true, `STEP bytes≈${step.body.length}`);

      const preview = await get(`${FACTORY}/jobs/${jobId}/preview`, {
        headers: { "X-Shinrai-Tenant": TENANT },
      });
      push(
        "sample-render-preview",
        preview.ok || preview.status === 200,
        false,
        `preview → ${preview.status}`,
      );
    }
  }

  console.log("---");
  console.log(
    JSON.stringify(
      {
        required_failed: hardFail,
        probes: probes.map((p) => ({
          name: p.name,
          ok: p.ok,
          required: p.required,
        })),
      },
      null,
      2,
    ),
  );

  if (hardFail) {
    console.error("LAPTOP_FACTORY_INTEGRATION_PROVE_FAIL");
    process.exit(1);
  }
  console.log("LAPTOP_FACTORY_INTEGRATION_PROVE_OK");
}

void main();
