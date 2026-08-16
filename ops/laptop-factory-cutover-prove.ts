/**
 * Laptop Factory CAD cutover prove — :8420/:8421/:8422 health + /samples.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Run: npx --yes tsx ops/laptop-factory-cutover-prove.ts
 * Or:  node ops/laptop-factory-cutover-prove.mjs  (after build — prefer tsx)
 */
const API = (process.env.SHINRAI_FACTORY_URL || "http://127.0.0.1:8420").replace(/\/+$/, "");
const RENDER = (process.env.FACTORY_RENDER_URL || "http://127.0.0.1:8421").replace(/\/+$/, "");
const COMPILE = (process.env.FACTORY_COMPILE_URL || "http://127.0.0.1:8422").replace(/\/+$/, "");

async function getJson(url: string): Promise<{ ok: boolean; status: number; body: unknown }> {
  try {
    const r = await fetch(url, { signal: AbortSignal.timeout(8_000) });
    const text = await r.text();
    let body: unknown = text;
    try {
      body = JSON.parse(text);
    } catch {
      /* keep text */
    }
    return { ok: r.ok, status: r.status, body };
  } catch (err) {
    return { ok: false, status: 0, body: String(err) };
  }
}

async function main() {
  const checks = [
    ["factory-api", `${API}/health`],
    ["factory-render", `${RENDER}/health`],
    ["factory-compile", `${COMPILE}/health`],
  ] as const;

  let fail = 0;
  for (const [name, url] of checks) {
    const r = await getJson(url);
    if (!r.ok) {
      console.error(`FAIL ${name} ${url} → ${r.status} ${JSON.stringify(r.body)}`);
      fail += 1;
    } else {
      console.log(`OK ${name} ${url}`);
    }
  }

  const samples = await getJson(`${API}/samples`);
  if (!samples.ok) {
    console.error(`FAIL /samples → ${samples.status}`);
    fail += 1;
  } else {
    const body = samples.body as { sample_count?: number; samples?: unknown[] };
    const count =
      typeof body?.sample_count === "number"
        ? body.sample_count
        : Array.isArray(body?.samples)
          ? body.samples.length
          : -1;
    if (count < 0) {
      console.error("FAIL /samples missing sample_count", samples.body);
      fail += 1;
    } else {
      console.log(`OK /samples sample_count=${count}`);
    }
  }

  if (fail) {
    console.error("LAPTOP_FACTORY_CAD_PROVE_FAIL");
    process.exit(1);
  }
  console.log("LAPTOP_FACTORY_CAD_PROVE_OK");
}

void main();
