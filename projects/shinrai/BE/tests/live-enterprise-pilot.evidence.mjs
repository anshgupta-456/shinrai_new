/**
 * Live Enterprise Pilot — evidence capture against frozen Phase 6.6 harness.
 * NO Plugin Runtime. NO Marketplace. NO architecture changes.
 * Writes JSON report under docs/architecture/sdk/pilot-evidence/ (or cwd arg).
 */
import { mkdtempSync, mkdirSync, writeFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { performance } from "node:perf_hooks";

const __dirname = dirname(fileURLToPath(import.meta.url));
const outDir =
    process.argv[2] ||
    join(__dirname, "../../../../docs/architecture/sdk/pilot-evidence");

const dir = mkdtempSync(join(tmpdir(), "shinrai-live-pilot-"));
const tBoot = performance.now();

process.env.SHINRAI_DB_PATH = join(dir, "core.db");
process.env.SHINRAI_FACTORY_DB_PATH = join(dir, "factory.db");
process.env.SUPABASE_JWT_SECRET = "a".repeat(48);
process.env.SHINRAI_MOAT_SECRET = "b".repeat(48);
process.env.SHINRAI_ALLOW_DEV_LOGIN = "1";
process.env.SHINRAI_PLATFORM_VALIDATION = "1";
process.env.SHINRAI_PLATFORM_INTEGRATION = "1";
process.env.SHINRAI_PLATFORM_VALIDATION_RESET = "1";
process.env.SHINRAI_MEETING_INTELLIGENCE = "1";
process.env.SHINRAI_FACTORY_INTELLIGENCE = "1";
process.env.SHINRAI_BRAIN_INTELLIGENCE = "1";
process.env.SHINRAI_WORKSPACE_RUNTIME = "1";
process.env.SHINRAI_DEV_RUNTIME = "1";
process.env.SHINRAI_DEV_INTELLIGENCE = "1";
process.env.SHINRAI_DESKTOP_EXPERIENCE = "1";
process.env.SHINRAI_EXTENSION_SDK = "1";
process.env.SHINRAI_LOCAL_FIRST = "1";
process.env.SHINRAI_DATA_ROOT = join(dir, "data");
delete process.env.SHINRAI_PLUGIN_RUNTIME;
delete process.env.SHINRAI_MARKETPLACE;
delete process.env.SHINRAI_PLANNER;
delete process.env.SHINRAI_EXECUTION_GRAPH;
delete process.env.SHINRAI_ENTERPRISE_EXTENSIONS;
delete process.env.SIL_BASE_URL;
delete process.env.SHINRAI_SPARK_URL;

const mem0 = process.memoryUsage();
const { runPilotValidation } = await import("../src/lib/platformValidation/index.ts");
const { buildSdkManifest, assertNoExtensionExecution, assertNoInternalLeak } =
    await import("../src/lib/extensionSdk/index.ts");
const { validatePlatformConfig } = await import("../src/lib/platformIntegration/config.ts");
const { flagSummary } = await import("../src/lib/platformIntegration/flags.ts");

const t0 = performance.now();
const report = await runPilotValidation({
    tenantId: "tenant-live-pilot",
    product: "corporate",
    packageRoot: join(process.cwd(), "src/lib/platformValidation"),
});
const t1 = performance.now();

// Second pass: enterprise-like (local-first off)
const envEnt = {
    ...process.env,
    SHINRAI_LOCAL_FIRST: "0",
    SHINRAI_SPARK_REQUIRE_MAP: "1",
    SHINRAI_WORKSPACE_RUNTIME: "0",
    SHINRAI_SPARK_URL: "http://127.0.0.1:9",
    SHINRAI_BRAIN_URL: "http://127.0.0.1:9",
};
delete envEnt.SHINRAI_DATA_ROOT;
const { runDeploymentValidation } = await import("../src/lib/platformValidation/index.ts");
const deployEnt = runDeploymentValidation(envEnt);

const cfg = validatePlatformConfig(process.env);
const manifest = buildSdkManifest();
const leak = assertNoInternalLeak();
const ext = assertNoExtensionExecution();
const mem1 = process.memoryUsage();

const latencies = [];
for (const s of report.suites) {
    for (const c of s.checks) {
        if (typeof c.latency_ms === "number") {
            latencies.push({ id: c.id, latency_ms: c.latency_ms });
        }
    }
}

const evidence = {
    programme: "live_enterprise_pilot",
    captured_at: new Date().toISOString(),
    host: {
        platform: process.platform,
        node: process.version,
        cwd: process.cwd(),
    },
    live_probes: {
        note: "Filled by outer runner / report — this harness is hermetic enterprise-flag simulation",
    },
    flags: flagSummary(process.env),
    forbidden_programmes_off: {
        SHINRAI_PLUGIN_RUNTIME: process.env.SHINRAI_PLUGIN_RUNTIME !== "1",
        SHINRAI_MARKETPLACE: process.env.SHINRAI_MARKETPLACE !== "1",
    },
    config_ok: cfg.ok,
    config_issues: cfg.issues,
    pilot_report: report,
    enterprise_topology_checks: deployEnt,
    sdk_integrity: {
        no_internal_leak: leak.ok,
        no_extension_execution: ext.ok,
        plugin_runtime: manifest.plugin_runtime,
        marketplace: manifest.marketplace,
    },
    performance: {
        harness_startup_ms: Math.round(t0 - tBoot),
        full_pilot_wall_ms: Math.round(t1 - t0),
        rss_bytes_before: mem0.rss,
        rss_bytes_after: mem1.rss,
        heap_used_after: mem1.heapUsed,
        check_latencies_ms: latencies,
        max_check_latency_ms: latencies.reduce((m, x) => Math.max(m, x.latency_ms), 0),
        avg_check_latency_ms:
            latencies.length === 0
                ? null
                : Math.round(
                      latencies.reduce((s, x) => s + x.latency_ms, 0) / latencies.length,
                  ),
    },
    recovery_posture: {
        auto_resume_inference: false,
        note: "WR doctrine: boot recovery never auto-resumes inference (SoR / checklist)",
    },
};

mkdirSync(outDir, { recursive: true });
const outPath = join(outDir, `enterprise-pilot-evidence-${Date.now()}.json`);
writeFileSync(outPath, JSON.stringify(evidence, null, 2));
console.log(JSON.stringify({ ok: report.ok, outPath, summary: report.summary, performance: evidence.performance }, null, 2));

try {
    rmSync(dir, { recursive: true, force: true });
} catch {
    /* */
}

if (!report.ok) process.exit(1);
