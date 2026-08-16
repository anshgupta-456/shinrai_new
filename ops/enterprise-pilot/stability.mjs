#!/usr/bin/env node
/**
 * enterprise-pilot/stability.mjs — long-run health / SIL ping harness
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Usage:
 *   node ops/enterprise-pilot/stability.mjs --duration-min 15 --interval-sec 30
 *   node ops/enterprise-pilot/stability.mjs --duration-min 480 --interval-sec 60 --out evidence.json
 */
import { writeFileSync, mkdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { performance } from "node:perf_hooks";

function arg(name, fallback) {
  const i = process.argv.indexOf(name);
  if (i >= 0 && process.argv[i + 1]) return process.argv[i + 1];
  return fallback;
}

const durationMin = Number(arg("--duration-min", "15"));
const intervalSec = Number(arg("--interval-sec", "30"));
const outPath = arg("--out", "");

const CORE = process.env.CORE_URL || "http://127.0.0.1:3001";
const FE = process.env.FE_URL || "http://127.0.0.1:3137";
const GBRAIN = process.env.GBRAIN_URL || "http://127.0.0.1:8210";
const SIL = process.env.SIL_URL || "http://127.0.0.1:8700";
const HERMES = process.env.HERMES_URL || "http://127.0.0.1:8801";
const OCR = process.env.OCR_URL || "http://127.0.0.1:9010";
const SIL_TOKEN = (process.env.SIL_INTEL_TOKEN || "").trim();

const targets = [
  { name: "core", url: `${CORE}/health` },
  { name: "fe", url: `${FE}/` },
  { name: "gbrain", url: `${GBRAIN}/health` },
  { name: "sil", url: `${SIL}/health` },
  { name: "hermes", url: `${HERMES}/health` },
  { name: "ocr", url: `${OCR}/health` },
];

async function probe(url) {
  const t0 = performance.now();
  try {
    const res = await fetch(url, { signal: AbortSignal.timeout(8000) });
    return { ok: res.ok, status: res.status, ms: Math.round(performance.now() - t0) };
  } catch (e) {
    return { ok: false, status: 0, ms: Math.round(performance.now() - t0), err: String(e.message || e) };
  }
}

async function silPing() {
  if (!SIL_TOKEN) return { skipped: true };
  try {
    const res = await fetch(`${SIL}/intel/v1/runs`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${SIL_TOKEN}`,
        "Content-Type": "application/json",
        Accept: "application/json",
        "X-Shinrai-Tenant": "t_stability",
        "X-Shinrai-Product": "corporate",
      },
      body: JSON.stringify({
        session: {
          tenant_id: "t_stability",
          product: "corporate",
          user_id: "u_stability",
          auth_scopes: ["chat:write"],
        },
        ingress: {
          message: "stability ping",
          locale: "en",
          attachments: [],
          ui_surface: "chat",
          mode_flags: {},
          budget_hints: {},
        },
      }),
      signal: AbortSignal.timeout(90000),
    });
    const body = await res.json().catch(() => ({}));
    return { skipped: false, ok: res.ok && body.ok !== false, status: res.status, run: body.status || body.run_id };
  } catch (e) {
    return { skipped: false, ok: false, err: String(e.message || e) };
  }
}

function rssMb() {
  const mu = process.memoryUsage();
  return Math.round(mu.rss / (1024 * 1024));
}

const endAt = Date.now() + durationMin * 60_000;
const samples = [];
let round = 0;

console.log(`stability start durationMin=${durationMin} intervalSec=${intervalSec}`);

while (Date.now() < endAt) {
  round += 1;
  const row = { ts: new Date().toISOString(), round, rss_mb: rssMb(), services: {}, sil: null };
  for (const t of targets) {
    row.services[t.name] = await probe(t.url);
  }
  // SIL live ping every 5th round when token present
  if (SIL_TOKEN && round % 5 === 0) {
    row.sil = await silPing();
  }
  samples.push(row);
  const fails = Object.values(row.services).filter((s) => !s.ok).map((s) => s);
  const failNames = Object.entries(row.services)
    .filter(([, s]) => !s.ok)
    .map(([n]) => n);
  console.log(
    `round=${round} rss=${row.rss_mb}MB fails=${failNames.join(",") || "none"} sil=${row.sil ? (row.sil.skipped ? "skip" : row.sil.ok) : "-"}`,
  );
  if (Date.now() + intervalSec * 1000 < endAt) {
    await new Promise((r) => setTimeout(r, intervalSec * 1000));
  } else break;
}

const totalProbes = samples.reduce((n, s) => n + Object.keys(s.services).length, 0);
const failProbes = samples.reduce(
  (n, s) => n + Object.values(s.services).filter((x) => !x.ok).length,
  0,
);
const silSamples = samples.map((s) => s.sil).filter((s) => s && !s.skipped);
const silFail = silSamples.filter((s) => !s.ok).length;
const rss0 = samples[0]?.rss_mb ?? 0;
const rssN = samples[samples.length - 1]?.rss_mb ?? 0;
const rssGrowth = rss0 ? (rssN - rss0) / rss0 : 0;

const report = {
  gate: "enterprise_pilot_stability",
  duration_min: durationMin,
  interval_sec: intervalSec,
  rounds: samples.length,
  total_probes: totalProbes,
  fail_probes: failProbes,
  fail_rate: totalProbes ? failProbes / totalProbes : 1,
  sil_pings: silSamples.length,
  sil_fail: silFail,
  rss_mb_start: rss0,
  rss_mb_end: rssN,
  rss_growth: rssGrowth,
  ok: failProbes / Math.max(totalProbes, 1) <= 0.01 && (silSamples.length === 0 || silFail / silSamples.length <= 0.01) && rssGrowth <= 0.2,
  samples,
};

console.log(JSON.stringify({ ok: report.ok, fail_rate: report.fail_rate, rss_growth: report.rss_growth, rounds: report.rounds }, null, 2));

if (outPath) {
  const abs = resolve(outPath);
  mkdirSync(dirname(abs), { recursive: true });
  writeFileSync(abs, JSON.stringify(report, null, 2));
  console.log(`wrote ${abs}`);
}

process.exit(report.ok ? 0 : 1);
