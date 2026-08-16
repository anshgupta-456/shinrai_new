/**
 * Optional Qwen9B sidecar prove (Era B / M3).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 *   npx --yes tsx ops/laptop-qwen9b-sidecar-prove.ts           # require :8009
 *   npx --yes tsx ops/laptop-qwen9b-sidecar-prove.ts --failsoft # Factory OK when Qwen off
 */
const PORT = Number(process.env.QWEN9B_PORT || "8009");
const QWEN = `http://127.0.0.1:${PORT}`;
const FACTORY = (process.env.SHINRAI_FACTORY_URL || "http://127.0.0.1:8420").replace(/\/+$/, "");
const failsoft = process.argv.includes("--failsoft");

async function probe(url: string): Promise<{ ok: boolean; status: number; body: string }> {
  try {
    const r = await fetch(url, { signal: AbortSignal.timeout(8_000) });
    return { ok: r.ok, status: r.status, body: await r.text() };
  } catch (err) {
    return { ok: false, status: 0, body: String(err) };
  }
}

async function main() {
  if (failsoft) {
    const health = await probe(`${FACTORY}/health`);
    if (!health.ok) {
      console.error("FAIL factory /health", health.status, health.body.slice(0, 200));
      console.error("LAPTOP_QWEN9B_FAILSOFT_FAIL");
      process.exit(1);
    }
    console.log("OK factory /health");
    const samples = await probe(`${FACTORY}/samples`);
    if (!samples.ok || !samples.body.includes("sample_count")) {
      console.error("FAIL factory /samples");
      console.error("LAPTOP_QWEN9B_FAILSOFT_FAIL");
      process.exit(1);
    }
    console.log("OK factory /samples (Pipeline A path intact with optional Qwen absent/off)");
    const qwen = await probe(`${QWEN}/v1/models`);
    if (qwen.ok) {
      console.log(`NOTE qwen :${PORT} warm — fail-soft still holds when Factory URLs empty`);
    } else {
      console.log(`OK qwen :${PORT} down (optional sidecar off)`);
    }
    console.log("LAPTOP_QWEN9B_FAILSOFT_OK");
    return;
  }

  const models = await probe(`${QWEN}/v1/models`);
  if (!models.ok) {
    console.error(`FAIL qwen :${PORT}/v1/models`, models.status, models.body.slice(0, 200));
    console.error("LAPTOP_QWEN9B_PROVE_FAIL");
    process.exit(1);
  }
  console.log(`OK qwen :${PORT}/v1/models`);
  console.log("LAPTOP_QWEN9B_PROVE_OK");
}

void main();
