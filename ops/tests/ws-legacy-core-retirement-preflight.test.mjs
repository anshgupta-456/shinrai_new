import assert from "node:assert/strict";
import test from "node:test";
import { MINIMUM_SOAK_SECONDS, sha256 } from "../lib/legacy-core-retirement.mjs";
import { buildSoakEvidence } from "../lib/shinrai-design-soak.mjs";
import { analyzeLegacyRetirementPreflight } from "../ws-legacy-core-retirement-preflight.mjs";

const required = ["shinrai-core-fe", "shinrai-core-be", "shinrai-gbrain"];
const factoryContainers = [
  "llm-embed",
  "llm-genius",
  "llm-rerank",
  "shinrai-cloudflared",
  "shinrai-corporate-agent-runner-1",
  "shinrai-corporate-approval-executor-1",
  "shinrai-corporate-communications-1",
  "shinrai-corporate-edition-1",
  "shinrai-corporate-gbrain-1",
  "shinrai-corporate-ingest-1",
  "shinrai-corporate-meeting-1",
  "shinrai-corporate-model-proxy-1",
  "shinrai-design-candidate-edge-1",
  "shinrai-design-candidate-factory-platform-edge-candidate-1",
  "shinrai-design-candidate-identity-device-broker-1",
  "shinrai-design-candidate-identity-seed-1",
  "shinrai-design-candidate-portal-1",
  "shinrai-education-agent-runner-1",
  "shinrai-education-approval-executor-1",
  "shinrai-education-assessment-1",
  "shinrai-education-edition-1",
  "shinrai-education-gbrain-1",
  "shinrai-education-ingest-1",
  "shinrai-education-model-proxy-1",
  "shinrai-factory-public-edge",
  "shinrai-factory-open-design-proxy",
  "shinrai-factory-open-design",
  "shinrai-factory-cad-executor",
  "shinrai-factory-evidence-indexer",
  "shinrai-factory-auth-gateway",
  "shinrai-factory-mail-intake",
  "shinrai-factory-embed",
  "shinrai-factory-gbrain",
  "shinrai-factory-llm",
  "shinrai-factory-llm-proxy",
  "shinrai-factory-rerank",
  "shinrai-ingress-origin-compat",
];
const factoryVolumes = [
  "shinrai-corporate_corporate-approvals",
  "shinrai-corporate_corporate-blobs",
  "shinrai-corporate_corporate-communications",
  "shinrai-corporate_corporate-data",
  "shinrai-corporate_corporate-gbrain",
  "shinrai-corporate_corporate-grok-home",
  "shinrai-corporate_corporate-meeting",
  "shinrai-corporate_corporate-memory",
  "shinrai-corporate_corporate-sessions",
  "shinrai-design-candidate_shinrai-corporate-auth-candidate",
  "shinrai-design-candidate_shinrai-education-auth-candidate",
  "shinrai-design-candidate_shinrai-factory-auth-candidate",
  "shinrai-design-candidate_shinrai-identity-candidate",
  "shinrai-education_education-approvals",
  "shinrai-education_education-assessment",
  "shinrai-education_education-blobs",
  "shinrai-education_education-data",
  "shinrai-education_education-gbrain",
  "shinrai-education_education-grok-home",
  "shinrai-education_education-memory",
  "shinrai-education_education-sessions",
  "shinrai-factory-open-design_factory-auth-data",
  "shinrai-factory-open-design_factory-edge-config",
  "shinrai-factory-open-design_factory-edge-data",
  "shinrai-factory-open-design_factory-gbrain-data",
  "shinrai-factory-open-design_factory-mail-data",
  "shinrai-factory-open-design_factory-open-design-data",
];
const factoryNetworks = [
  "llm-stack-net",
  "shinrai-corporate-connectors-candidate",
  "shinrai-corporate_corporate-approval-net",
  "shinrai-corporate_corporate-net",
  "shinrai-edge-candidate",
  "shinrai-education_education-approval-net",
  "shinrai-education_education-net",
  "shinrai-factory-edge",
  "shinrai-factory-open-design_factory-ai-net",
  "shinrai-factory-open-design_factory-auth-edge-net",
  "shinrai-factory-open-design_factory-mail-egress",
  "shinrai-factory-open-design_factory-open-design-net",
  "shinrai-meeting-identity-net",
  "shinrai-platform-identity-net",
];

const release = Object.freeze({
  root_sha: "a".repeat(40),
  platform_sha: "b".repeat(40),
  model_alias: "shinrai-genius",
  model_artifact_digest: `sha256:${"c".repeat(64)}`,
});

function soakFor({ startedAt = 2_000_000_000, legacyStoppedAt = 2_000_000_000, currentRelease = release } = {}) {
  return buildSoakEvidence({
    release: currentRelease,
    acceptanceTestsHash: sha256("public acceptance passed"),
    legacyStoppedAt,
    startedAt,
  });
}

function dockerFixture({ stoppedAt = 2_000_000_000, runningLegacy = "", missingFactory = "" } = {}) {
  const containers = {};
  for (const name of required) containers[name] = {
    present: true,
    running: name === runningLegacy,
    status: name === runningLegacy ? "running" : "exited",
    finished_at: name === runningLegacy ? null : stoppedAt,
    started_at: stoppedAt - 3600,
  };
  for (const name of factoryContainers) containers[name] = {
    present: missingFactory === `container:${name}` ? false : true,
    running: missingFactory === `container:${name}` ? false : true,
  };
  const volumes = {};
  for (const name of factoryVolumes) volumes[name] = {
    present: missingFactory === `volume:${name}` ? false : true,
    mountpoint: `/var/lib/docker/volumes/${name}/_data`,
  };
  const networks = {};
  for (const name of factoryNetworks) networks[name] = { present: missingFactory === `network:${name}` ? false : true };
  return { containers, volumes, networks };
}

test("preflight is ready only after soak, Factory guard, and legacy-boundary quarantine are complete", () => {
  const directLegacyPaths = [
    { product: "corporate", role: "hermes_home", path: "/home/dev/.shinrai/legacy/corporate/hermes_home/corporate" },
    { product: "education", role: "hermes_home", path: "/home/dev/.shinrai/legacy/education/hermes_home/education" },
  ];
  const pathState = Object.fromEntries(directLegacyPaths.map((entry) => [entry.path, { present: true, type: "directory" }]));
  const report = analyzeLegacyRetirementPreflight({
    now: 2_000_000_000 + MINIMUM_SOAK_SECONDS,
    docker: dockerFixture(),
    pathState,
    directLegacyPaths,
    soakEvidence: soakFor(),
    currentRelease: release,
  });
  assert.equal(report.status, "ready_for_retirement_inventory");
  assert.equal(report.deletion_performed, false);
  assert.deepEqual(report.blockers, []);
});

test("preflight blocks running old Core containers and missing stop evidence", () => {
  const directLegacyPaths = [];
  const running = analyzeLegacyRetirementPreflight({
    now: 2_000_000_000 + MINIMUM_SOAK_SECONDS,
    docker: dockerFixture({ runningLegacy: "shinrai-core-be" }),
    pathState: {},
    directLegacyPaths,
    soakEvidence: soakFor(),
    currentRelease: release,
  });
  assert.equal(running.status, "blocked");
  assert.match(running.blockers.join("\n"), /legacy container is still running: shinrai-core-be/u);
  assert.match(running.blockers.join("\n"), /soak cannot start until every required legacy container has stop evidence/u);
});

test("preflight blocks before the 24-hour soak completes", () => {
  const report = analyzeLegacyRetirementPreflight({
    now: 2_000_000_000 + MINIMUM_SOAK_SECONDS - 1,
    docker: dockerFixture(),
    pathState: {},
    directLegacyPaths: [],
    soakEvidence: soakFor(),
    currentRelease: release,
  });
  assert.equal(report.status, "blocked");
  assert.equal(report.soak.remaining_seconds, 1);
  assert.match(report.blockers.join("\n"), /soak is still in progress/u);
});

test("preflight blocks old Hermes/Core paths outside the explicit legacy boundary", () => {
  const directLegacyPaths = [
    { product: "corporate", role: "hermes_home", path: "/home/dev/.shinrai/corporate" },
    { product: "corporate", role: "deploy_surface", path: "/home/dev/.shinrai/runtime/logs/corporate.log" },
    { product: "corporate", role: "deploy_surface", path: "/home/dev/.shinrai/logs/corporate.log" },
  ];
  const report = analyzeLegacyRetirementPreflight({
    now: 2_000_000_000 + MINIMUM_SOAK_SECONDS,
    docker: dockerFixture(),
    pathState: {
      "/home/dev/.shinrai/corporate": { present: true, type: "directory" },
      "/home/dev/.shinrai/runtime/logs/corporate.log": { present: true, type: "file" },
      "/home/dev/.shinrai/logs/corporate.log": { present: true, type: "file" },
    },
    directLegacyPaths,
    soakEvidence: soakFor(),
    currentRelease: release,
  });
  assert.equal(report.status, "blocked");
  assert.match(report.blockers.join("\n"), /outside explicit legacy boundary/u);
  assert.equal(report.legacy_paths_requiring_quarantine[0].suggested_quarantine_path, "/home/dev/.shinrai/legacy/corporate/hermes_home/corporate");
  assert.equal(report.legacy_paths_requiring_quarantine[1].suggested_quarantine_path, "/home/dev/.shinrai/legacy/corporate/deploy_surface/runtime/logs/corporate.log");
  assert.equal(report.legacy_paths_requiring_quarantine[2].suggested_quarantine_path, "/home/dev/.shinrai/legacy/corporate/deploy_surface/logs/corporate.log");
});

test("preflight blocks if any Factory guard resource is absent", () => {
  const missing = "volume:shinrai-factory-open-design_factory-gbrain-data";
  const report = analyzeLegacyRetirementPreflight({
    now: 2_000_000_000 + MINIMUM_SOAK_SECONDS,
    docker: dockerFixture({ missingFactory: missing }),
    pathState: {},
    directLegacyPaths: [],
    soakEvidence: soakFor(),
    currentRelease: release,
  });
  assert.equal(report.status, "blocked");
  assert.match(report.blockers.join("\n"), /Factory guard resources are missing/u);
  assert.match(report.blockers.join("\n"), /shinrai-factory-open-design_factory-gbrain-data/u);
});

test("preflight reports retained shared operator env files without blocking quarantine", () => {
  const retainedOperationalPaths = [
    { role: "operator_env", path: "/home/dev/.shinrai/product.env", reason: "still used by operator tooling" },
  ];
  const report = analyzeLegacyRetirementPreflight({
    now: 2_000_000_000 + MINIMUM_SOAK_SECONDS,
    docker: dockerFixture(),
    pathState: { "/home/dev/.shinrai/product.env": { present: true, type: "file" } },
    directLegacyPaths: [],
    retainedOperationalPaths,
    soakEvidence: soakFor(),
    currentRelease: release,
  });
  assert.equal(report.status, "ready_for_retirement_inventory");
  assert.deepEqual(report.legacy_paths_requiring_quarantine, []);
  assert.equal(report.retained_shared_operational_paths.length, 1);
  assert.equal(report.retained_shared_operational_paths[0].path, "/home/dev/.shinrai/product.env");
});

test("preflight rejects missing, stale, or tampered exact-release soak evidence", () => {
  const common = {
    now: 2_000_000_000 + MINIMUM_SOAK_SECONDS,
    docker: dockerFixture(),
    pathState: {},
    directLegacyPaths: [],
    currentRelease: release,
  };
  const missing = analyzeLegacyRetirementPreflight(common);
  assert.equal(missing.status, "blocked");
  assert.match(missing.blockers.join("\n"), /exact release soak evidence is missing/u);

  const stale = analyzeLegacyRetirementPreflight({
    ...common,
    soakEvidence: soakFor({ currentRelease: { ...release, root_sha: "d".repeat(40) } }),
  });
  assert.equal(stale.status, "blocked");
  assert.match(stale.blockers.join("\n"), /does not bind the current release contract/u);

  const tamperedEvidence = structuredClone(soakFor());
  tamperedEvidence.acceptance_tests_hash = sha256("tampered acceptance");
  const tampered = analyzeLegacyRetirementPreflight({ ...common, soakEvidence: tamperedEvidence });
  assert.equal(tampered.status, "blocked");
  assert.match(tampered.blockers.join("\n"), /soak evidence .*mismatch/u);
});
