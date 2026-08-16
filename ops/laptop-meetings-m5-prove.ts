/**
 * M5 Meetings prove — hermetic TranscriptIR + ASR URL doctrine (no Spark ASR swap).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 *   npx --yes tsx ops/laptop-meetings-m5-prove.ts
 */
import { spawnSync } from "node:child_process";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const BE = join(ROOT, "projects", "shinrai", "BE");

type Probe = { name: string; ok: boolean; required: boolean; detail: string };

function runNode(scriptRel: string): { ok: boolean; out: string } {
  const r = spawnSync(process.execPath, ["--experimental-strip-types", scriptRel], {
    cwd: BE,
    encoding: "utf8",
    env: { ...process.env },
  });
  const out = `${r.stdout || ""}${r.stderr || ""}`;
  return { ok: r.status === 0, out };
}

async function probeUrl(url: string): Promise<{ ok: boolean; detail: string }> {
  try {
    const r = await fetch(url, { signal: AbortSignal.timeout(4000) });
    return { ok: r.ok || r.status === 404, detail: `${url} → ${r.status}` };
  } catch (err) {
    return { ok: false, detail: `${url} → ${String(err).slice(0, 120)}` };
  }
}

async function main() {
  const probes: Probe[] = [];
  let hardFail = 0;
  const push = (name: string, ok: boolean, required: boolean, detail: string) => {
    probes.push({ name, ok, required, detail });
    console.log(`${ok ? "OK" : required ? "FAIL" : "DEGRADED"} ${name} — ${detail}`);
    if (!ok && required) hardFail += 1;
  };

  const asr = (process.env.SHINRAI_ASR_URL || "http://127.0.0.1:8211").replace(/\/+$/, "");
  push(
    "asr-url-not-spark",
    !/8900|8910|spark/i.test(asr),
    true,
    `SHINRAI_ASR_URL=${asr} (must stay product ASR, not Spark)`,
  );

  const health = await probeUrl(`${asr}/health`);
  push("asr-health", health.ok, false, health.detail);

  for (const script of [
    "tests/meeting-transcript.smoke.mjs",
    "tests/record-executors.smoke.mjs",
    "tests/local-first-meetings.smoke.mjs",
  ]) {
    const r = runNode(script);
    const last = r.out.trim().split("\n").filter(Boolean).slice(-1)[0] || "";
    push(script.replace("tests/", ""), r.ok, true, last.slice(0, 160));
  }

  console.log("");
  if (hardFail) {
    console.error(`LAPTOP_MEETINGS_M5_PROVE_FAIL hard=${hardFail}`);
    process.exit(1);
  }
  console.log("LAPTOP_MEETINGS_M5_PROVE_OK");
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
