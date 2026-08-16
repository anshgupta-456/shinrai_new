/**
 * Phase 6.6 — Pilot & Production Validation unit tests.
 */
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-p66-"));
const prev = { ...process.env };
process.env.SHINRAI_DB_PATH = join(dir, "core.db");
process.env.SHINRAI_FACTORY_DB_PATH = join(dir, "factory.db");
process.env.SHINRAI_PLATFORM_VALIDATION = "1";
process.env.SHINRAI_PLATFORM_INTEGRATION = "1";
process.env.SHINRAI_PLATFORM_VALIDATION_RESET = "1";
process.env.SHINRAI_MEETING_INTELLIGENCE = "1";
process.env.SHINRAI_FACTORY_INTELLIGENCE = "1";
process.env.SHINRAI_BRAIN_INTELLIGENCE = "1";
process.env.SHINRAI_LOCAL_FIRST = "1";
process.env.SHINRAI_DATA_ROOT = join(dir, "data");
process.env.SUPABASE_JWT_SECRET = "a".repeat(48);
process.env.SHINRAI_MOAT_SECRET = "b".repeat(48);
delete process.env.SHINRAI_WORKSPACE_RUNTIME;
delete process.env.SHINRAI_DEV_RUNTIME;
delete process.env.SHINRAI_DEV_INTELLIGENCE;
delete process.env.SHINRAI_PLUGIN_RUNTIME;
delete process.env.SHINRAI_MARKETPLACE;
delete process.env.SIL_BASE_URL;
delete process.env.SHINRAI_SPARK_URL;

const {
    isPlatformValidationEnabled,
    runPilotValidation,
    runE2EWorkflows,
    runCrossProductValidation,
    runMultiUserValidation,
    runDeploymentValidation,
    runFenceValidation,
} = await import("../../src/lib/platformValidation/index.ts");

const {
    _resetNotificationsForTests,
    _resetActivityForTests,
    _resetRefsForTests,
} = await import("../../src/lib/platformIntegration/index.ts");

const {
    _resetBrainRuntimeForTests,
    _resetBrainReportsForTests,
} = await import("../../src/lib/brainIntelligence/index.ts");

before(() => {
    _resetNotificationsForTests();
    _resetActivityForTests();
    _resetRefsForTests();
    _resetBrainRuntimeForTests();
    _resetBrainReportsForTests();
});

after(() => {
    for (const [k, v] of Object.entries(prev)) {
        if (v === undefined) delete process.env[k];
        else process.env[k] = v;
    }
    try {
        rmSync(dir, { recursive: true, force: true });
    } catch {
        /* */
    }
});

test("flag exact match", () => {
    assert.equal(isPlatformValidationEnabled({ SHINRAI_PLATFORM_VALIDATION: "1" }), true);
    assert.equal(isPlatformValidationEnabled({}), false);
});

test("e2e workflows cover products", async () => {
    const checks = await runE2EWorkflows({
        tenantId: "tenant-p66",
        product: "corporate",
    });
    assert.ok(checks.some((c) => c.id === "e2e.meeting_intelligence" && c.status === "pass"));
    assert.ok(checks.some((c) => c.id === "e2e.factory_intelligence" && c.status === "pass"));
    assert.ok(checks.some((c) => c.id === "e2e.brain_intelligence" && c.status === "pass"));
    assert.ok(checks.some((c) => c.id === "e2e.platform_integration" && c.status === "pass"));
    assert.ok(!checks.some((c) => c.status === "fail"));
});

test("cross-product integration", async () => {
    const checks = await runCrossProductValidation({
        tenantId: "tenant-p66",
        product: "corporate",
    });
    assert.ok(checks.some((c) => c.id === "cross.unified_navigation" && c.status === "pass"));
    assert.ok(checks.some((c) => c.id === "cross.meeting_brain" && c.status === "pass"));
    assert.ok(checks.some((c) => c.id === "cross.factory_brain" && c.status === "pass"));
    assert.ok(checks.some((c) => c.id === "cross.unified_search" && c.status === "pass"));
    assert.ok(!checks.some((c) => c.status === "fail"));
});

test("multi-user isolation", async () => {
    const checks = await runMultiUserValidation({});
    assert.ok(
        checks.some((c) => c.id === "multi.tenant_isolation_notifications" && c.status === "pass"),
    );
    assert.ok(
        checks.some((c) => c.id === "multi.tenant_isolation_references" && c.status === "pass"),
    );
    assert.ok(
        checks.some((c) => c.id === "multi.concurrent_users_workspaces" && c.status === "pass"),
    );
    assert.ok(!checks.some((c) => c.status === "fail"));
});

test("deployment topologies", () => {
    const checks = runDeploymentValidation();
    assert.ok(checks.some((c) => c.id === "deploy.local_workstation" && c.status === "pass"));
    assert.ok(checks.some((c) => c.id === "deploy.config_base" && c.status === "pass"));
    assert.ok(
        checks.some(
            (c) => c.id === "deploy.forbidden.SHINRAI_PLUGIN_RUNTIME" && c.status === "pass",
        ),
    );
    assert.ok(!checks.some((c) => c.status === "fail"));
});

test("architecture fences", () => {
    const checks = runFenceValidation(join(process.cwd(), "src/lib/platformValidation"));
    assert.ok(checks.every((c) => c.status === "pass"));
});

test("full pilot report", async () => {
    const report = await runPilotValidation({
        tenantId: "tenant-p66",
        product: "corporate",
        packageRoot: join(process.cwd(), "src/lib/platformValidation"),
    });
    assert.equal(report.phase, "6.6");
    assert.equal(report.ok, true);
    assert.equal(report.summary.failed, 0);
    assert.ok(report.suites.some((s) => s.suite === "e2e"));
    assert.ok(report.suites.some((s) => s.suite === "cross_product"));
    assert.ok(report.suites.some((s) => s.suite === "multi_user"));
    assert.ok(report.suites.some((s) => s.suite === "deployment"));
    assert.ok(report.suites.some((s) => s.suite === "fence"));
});
