/**
 * Phase 6.5 — Platform Integration unit tests.
 */
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, rmSync, readdirSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-p65-"));
const prev = { ...process.env };
process.env.SHINRAI_DB_PATH = join(dir, "core.db");
process.env.SHINRAI_FACTORY_DB_PATH = join(dir, "factory.db");
process.env.SHINRAI_PLATFORM_INTEGRATION = "1";
process.env.SHINRAI_MEETING_INTELLIGENCE = "1";
process.env.SHINRAI_FACTORY_INTELLIGENCE = "1";
process.env.SHINRAI_BRAIN_INTELLIGENCE = "1";
process.env.SHINRAI_LOCAL_FIRST = "1";
process.env.SHINRAI_DATA_ROOT = join(dir, "data");
process.env.SUPABASE_JWT_SECRET = "a".repeat(48);
process.env.SHINRAI_MOAT_SECRET = "b".repeat(48);
delete process.env.SHINRAI_WORKSPACE_RUNTIME;
delete process.env.SHINRAI_DEV_RUNTIME;
delete process.env.SHINRAI_PLUGIN_RUNTIME;
delete process.env.SHINRAI_MARKETPLACE;
delete process.env.SIL_BASE_URL;

const {
    isPlatformIntegrationEnabled,
    buildNavigation,
    listPlatformFlags,
    validateFlagDependencies,
    validatePlatformConfig,
    listDeployProfiles,
    matchDeployProfile,
    unifiedPlatformSearch,
    pushNotification,
    listNotifications,
    markNotificationRead,
    recordActivity,
    listActivity,
    linkCrossProductRef,
    listCrossProductRefs,
    resolvePermissions,
    canAccessModule,
    buildPlatformDashboard,
    buildHealthDashboard,
    runPerformanceProbes,
    runRecoveryValidation,
    runSecurityAudit,
    _resetNotificationsForTests,
    _resetActivityForTests,
    _resetRefsForTests,
    _resetObservabilityForTests,
} = await import("../../src/lib/platformIntegration/index.ts");

const tenant = "tenant-p65";
const product = "corporate";

before(() => {
    _resetNotificationsForTests();
    _resetActivityForTests();
    _resetRefsForTests();
    _resetObservabilityForTests();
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
    assert.equal(isPlatformIntegrationEnabled({ SHINRAI_PLATFORM_INTEGRATION: "1" }), true);
    assert.equal(isPlatformIntegrationEnabled({}), false);
});

test("cross-product navigation chain", () => {
    const nav = buildNavigation();
    assert.deepEqual(
        nav.chain.map((n) => n.id),
        ["developer", "meetings", "factory", "brain"],
    );
    assert.equal(nav.chain.find((n) => n.id === "meetings")?.enabled, true);
    assert.equal(nav.chain.find((n) => n.id === "factory")?.enabled, true);
    assert.equal(nav.chain.find((n) => n.id === "brain")?.enabled, true);
});

test("feature flags + dependency validation", () => {
    const flags = listPlatformFlags();
    assert.ok(flags.some((f) => f.env === "SHINRAI_BRAIN_INTELLIGENCE" && f.enabled));
    const deps = validateFlagDependencies();
    assert.equal(deps.ok, true);
});

test("config validation rejects forbidden programmes", () => {
    const bad = validatePlatformConfig({
        ...process.env,
        SHINRAI_PLUGIN_RUNTIME: "1",
    });
    assert.equal(bad.ok, false);
    assert.ok(bad.issues.some((i) => i.code === "forbidden_programme"));
    const good = validatePlatformConfig();
    assert.equal(good.ok, true);
});

test("deployment profiles", () => {
    const profiles = listDeployProfiles();
    assert.deepEqual(
        profiles.map((p) => p.profile_id).sort(),
        ["development", "enterprise", "single_user"].sort(),
    );
    const matched = matchDeployProfile();
    assert.ok(["development", "single_user", "enterprise", "custom"].includes(matched.profile_id));
});

test("unified search", async () => {
    const out = await unifiedPlatformSearch(tenant, product, "citation", { limit: 20 });
    assert.equal(out.query, "citation");
    assert.ok(out.hits.some((h) => h.module === "omnisearch"));
});

test("notifications + activity", () => {
    const n = pushNotification({
        tenant_id: tenant,
        product,
        module: "meetings",
        title: "Transcript ready",
        body: "Design sync",
    });
    assert.equal(listNotifications(tenant, product).length, 1);
    markNotificationRead(tenant, product, n.notification_id);
    assert.equal(listNotifications(tenant, product, { unread_only: true }).length, 0);
    recordActivity({
        tenant_id: tenant,
        product,
        module: "factory",
        kind: "qa",
        summary: "QA complete",
    });
    assert.ok(listActivity(tenant, product).length >= 1);
});

test("cross-product references", () => {
    const r = linkCrossProductRef({
        tenant_id: tenant,
        product,
        from_module: "meetings",
        to_module: "brain",
        from_id: "evt-1",
        to_id: "doc-1",
        label: "meeting cites doc",
    });
    assert.ok(listCrossProductRefs(tenant, product).some((x) => x.ref_id === r.ref_id));
});

test("permissions", () => {
    const grants = resolvePermissions(product);
    assert.ok(grants.some((g) => g.module === "meetings"));
    assert.ok(grants.some((g) => g.module === "brain"));
    assert.equal(canAccessModule(product, "brain", "search"), true);
    assert.equal(canAccessModule(product, "developer", "run_recipe"), false);
});

test("dashboard + health", async () => {
    const dash = buildPlatformDashboard(tenant, product);
    assert.ok(dash.cards.some((c) => c.id === "platform"));
    const health = await buildHealthDashboard(product);
    assert.ok(health.components.some((c) => c.id === "core"));
    assert.ok(health.components.some((c) => c.id === "spark"));
    assert.ok(health.components.some((c) => c.id === "ocr"));
    assert.ok(health.components.some((c) => c.id === "asr"));
    assert.ok(health.components.some((c) => c.id === "hermes"));
    assert.ok(health.components.some((c) => c.id === "ingest"));
    assert.ok(health.components.some((c) => c.id === "search"));
    assert.ok(health.components.some((c) => c.id === "render"));
    assert.ok(health.components.some((c) => c.id === "compile"));
    assert.ok(health.components.some((c) => c.id === "hermes-education"));
    assert.ok(health.components.some((c) => c.id === "hermes-factory"));
});

test("configured but unreachable sidecars are degraded, not overall error", async () => {
    const env = { ...process.env };
    delete env.SHINRAI_SPARK_URL;
    env.SHINRAI_AGENT_RUNTIME_URL_EDUCATION = "http://127.0.0.1:1";
    env.SHINRAI_AGENT_RUNTIME_URL_FACTORY = "http://127.0.0.1:1";
    const health = await buildHealthDashboard(product, env);
    const edu = health.components.find((c) => c.id === "hermes-education");
    const factory = health.components.find((c) => c.id === "hermes-factory");
    assert.equal(edu?.status, "degraded");
    assert.equal(factory?.status, "degraded");
    assert.equal(health.overall, "degraded");
});

test("performance + recovery + security", () => {
    const perf = runPerformanceProbes();
    assert.equal(perf.ok, true);
    const recovery = runRecoveryValidation();
    assert.equal(recovery.ok, true);
    const security = runSecurityAudit({
        packageRoot: join(process.cwd(), "src/lib/platformIntegration"),
    });
    assert.equal(security.ok, true);
    assert.ok(security.checks.some((c) => c.id === "brain_isolation"));
});

test("architecture fence: no child_process / plugin runtime / WR redesign", () => {
    const root = join(process.cwd(), "src/lib/platformIntegration");
    const offenders = [];
    for (const f of readdirSync(root).filter((x) => x.endsWith(".ts"))) {
        const text = readFileSync(join(root, f), "utf8");
        if (/from\s+['"]node:child_process['"]/.test(text)) offenders.push(f);
        if (/lib\/workspace\/(pipeline|scheduler|toolRuntime)/.test(text)) offenders.push(f);
        if (/DynamicDAG|ExecutionGraph|PluginRuntime/.test(text)) offenders.push(f);
    }
    assert.deepEqual(offenders, []);
});
