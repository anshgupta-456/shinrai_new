/**
 * Electron Main harness — Core utilityProcess + keyBroker mint boot.
 * Run: npm run gate:electron-core  (uses stage0 electron install)
 */
const { app, utilityProcess, MessageChannelMain } = require("electron");
const { writeFileSync, mkdirSync, mkdtempSync, rmSync } = require("node:fs");
const { join } = require("node:path");
const { tmpdir } = require("node:os");
const { pathToFileURL } = require("node:url");

const here = __dirname;
const root = join(here, "..");
const resultsDir = join(root, "results");
mkdirSync(resultsDir, { recursive: true });

function finish(report) {
  const day = new Date().toISOString().slice(0, 10);
  const out = join(resultsDir, `stage7-electron-core-${process.platform}-${day}.json`);
  writeFileSync(out, JSON.stringify(report, null, 2) + "\n");
  console.log(JSON.stringify(report, null, 2));
  console.log("wrote", out);
  app.exit(report.ok ? 0 : 1);
}

app.whenReady().then(async () => {
  const report = {
    programme: "phase6-stage7",
    gate: "electron_utilityProcess_core_mint",
    os: process.platform,
    electron: process.versions.electron,
    generated_at: new Date().toISOString(),
    checks: [],
    ok: false,
  };
  const check = (name, ok, detail = "") => {
    report.checks.push({ name, ok: !!ok, detail });
    console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? " — " + detail : ""}`);
    if (!ok) throw new Error(`check failed: ${name}`);
  };

  const dataRoot = mkdtempSync(join(tmpdir(), "shinrai-s7-e-core-"));
  process.env.SHINRAI_DATA_ROOT = dataRoot;
  process.env.SHINRAI_DEVICE_KEY_PLAIN = "1";

  try {
    const brokerMod = await import(pathToFileURL(join(root, "src/keyBroker.js")).href);
    const launchMod = await import(pathToFileURL(join(root, "src/coreLauncher.js")).href);

    // Seed keys only — no better-sqlite3 (Node ABI ≠ Electron ABI).
    const seeded = brokerMod.seedWorkspaceForBroker({
      name: "Electron Core",
      product: "corporate",
      env: process.env,
    });

    const core = await launchMod.spawnCoreWithBrokeredEnv({
      workspaceId: seeded.id,
      env: process.env,
      mode: "electron",
      electronApi: { utilityProcess, MessageChannelMain },
    });

    check("mode_electron", core.mode === "electron");
    check(
      "ready_external_handler",
      core.ready.external === true &&
        core.ready.installed === true &&
        core.ready.hasHandler === true,
      JSON.stringify(core.ready)
    );
    check("ready_transport_parentPort", core.ready.transport === "parentPort");

    const pong = await core.ping();
    check("ping", pong.type === "pong" && pong.ok === true);

    const mintRes = await core.mint({ tenant: seeded.id, product: "corporate" });
    check(
      "mint_sole_signer",
      mintRes.core_sign_refused === true &&
        mintRes.minted === true &&
        mintRes.verify_ok === true,
      JSON.stringify(mintRes)
    );

    await core.shutdown();
    report.ok = report.checks.every((c) => c.ok);
    report.metrics = { check_count: report.checks.length };
    finish(report);
  } catch (err) {
    report.ok = false;
    report.error = String(err && err.stack ? err.stack : err);
    finish(report);
  } finally {
    try {
      rmSync(dataRoot, { recursive: true, force: true });
    } catch {
      /* ignore */
    }
  }
});
