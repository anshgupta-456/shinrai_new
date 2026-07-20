import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { lstat, mkdir, mkdtemp, readFile, rm, symlink, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import test from "node:test";
import { MINIMUM_SOAK_SECONDS, sha256 } from "../lib/legacy-core-retirement.mjs";
import { buildSoakEvidence } from "../lib/shinrai-design-soak.mjs";
import { analyzeLegacyRetirementPreflight } from "../ws-legacy-core-retirement-preflight.mjs";
import {
  applyLegacyQuarantinePlan,
  CONFIRMATION,
  createLegacyQuarantinePlan,
} from "../ws-legacy-core-quarantine.mjs";

const required = ["shinrai-core-fe", "shinrai-core-be", "shinrai-gbrain"];
const factoryContainers = [
  "shinrai-factory-public-edge",
  "shinrai-factory-open-design-proxy",
  "shinrai-factory-open-design",
  "shinrai-factory-cad-executor",
  "shinrai-factory-evidence-indexer",
  "shinrai-factory-auth-gateway",
  "shinrai-factory-mail-intake",
  "shinrai-factory-gbrain",
  "shinrai-factory-llm-proxy",
];
const factoryVolumes = [
  "shinrai-factory-open-design_factory-auth-data",
  "shinrai-factory-open-design_factory-edge-config",
  "shinrai-factory-open-design_factory-edge-data",
  "shinrai-factory-open-design_factory-gbrain-data",
  "shinrai-factory-open-design_factory-mail-data",
  "shinrai-factory-open-design_factory-open-design-data",
];
const factoryNetworks = [
  "shinrai-factory-edge",
  "shinrai-factory-open-design_factory-ai-net",
  "shinrai-factory-open-design_factory-auth-edge-net",
  "shinrai-factory-open-design_factory-mail-egress",
  "shinrai-factory-open-design_factory-open-design-net",
];
const safeTmpRoot = existsSync("/private/tmp") ? "/private/tmp" : tmpdir();
const release = Object.freeze({
  root_sha: "a".repeat(40),
  platform_sha: "b".repeat(40),
  model_alias: "shinrai-genius",
  model_artifact_digest: `sha256:${"c".repeat(64)}`,
});

function soakEvidence() {
  return buildSoakEvidence({
    release,
    acceptanceTestsHash: sha256("public acceptance passed"),
    legacyStoppedAt: 2_000_000_000,
    startedAt: 2_000_000_000,
  });
}

function preflightOptions() {
  return {
    soakEvidence: soakEvidence(),
    currentRelease: release,
    factoryGuardContainers: factoryContainers,
    factoryGuardVolumes: factoryVolumes,
    factoryGuardNetworks: factoryNetworks,
  };
}

async function temporaryRoot(prefix) {
  return resolve(await mkdtemp(join(safeTmpRoot, prefix)));
}

function dockerFixture(stoppedAt = 2_000_000_000) {
  const containers = {};
  for (const name of required) containers[name] = {
    present: true,
    running: false,
    status: "exited",
    finished_at: stoppedAt,
    started_at: stoppedAt - 3600,
  };
  for (const name of factoryContainers) containers[name] = { present: true, running: true };
  const volumes = {};
  for (const name of factoryVolumes) volumes[name] = { present: true, mountpoint: `/var/lib/docker/volumes/${name}/_data` };
  const networks = {};
  for (const name of factoryNetworks) networks[name] = { present: true };
  return { containers, volumes, networks };
}

async function pathStateFor(paths) {
  const state = {};
  for (const path of paths) {
    const metadata = await lstat(path);
    state[path] = {
      present: true,
      type: metadata.isDirectory() ? "directory" : metadata.isFile() ? "file" : metadata.isSymbolicLink() ? "symlink" : "other",
    };
  }
  return state;
}

test("quarantine plan remains blocked while soak is still active", async (t) => {
  const root = await temporaryRoot("shinrai-quarantine-soak-");
  t.after(() => rm(root, { recursive: true, force: true }));
  const source = join(root, "corporate");
  await mkdir(source);
  const directLegacyPaths = [{ product: "corporate", role: "hermes_home", path: source }];
  const preflight = analyzeLegacyRetirementPreflight({
    now: 2_000_000_000 + MINIMUM_SOAK_SECONDS - 1,
    docker: dockerFixture(),
    pathState: await pathStateFor([source]),
    directLegacyPaths,
    legacyBoundaryRoot: join(root, "legacy"),
    ...preflightOptions(),
  });
  const plan = await createLegacyQuarantinePlan({ preflight });
  assert.equal(plan.status, "blocked");
  assert.match(plan.blockers.join("\n"), /soak is still in progress/u);
  assert.equal(plan.moves.length, 1);
  await assert.rejects(applyLegacyQuarantinePlan({
    plan,
    receiptPath: join(root, "receipt.json"),
    confirm: CONFIRMATION,
  }), /not ready to apply/u);
});

test("quarantine plan marks internal symlinks as requiring symlink-aware final retirement", async (t) => {
  const root = await temporaryRoot("shinrai-quarantine-symlink-");
  t.after(() => rm(root, { recursive: true, force: true }));
  const source = join(root, "hermes-venv");
  await mkdir(join(source, "bin"), { recursive: true });
  await writeFile(join(source, "bin", "python-real"), "python\n");
  await symlink("python-real", join(source, "bin", "python"));
  const directLegacyPaths = [{ product: "shared", role: "application_source", path: source }];
  const preflight = analyzeLegacyRetirementPreflight({
    now: 2_000_000_000 + MINIMUM_SOAK_SECONDS,
    docker: dockerFixture(),
    pathState: await pathStateFor([source]),
    directLegacyPaths,
    legacyBoundaryRoot: join(root, "legacy"),
    ...preflightOptions(),
  });
  const plan = await createLegacyQuarantinePlan({ preflight });
  assert.equal(plan.status, "ready_to_apply");
  assert.equal(plan.moves[0].contains_symlinks, true);
  assert.equal(plan.moves[0].final_retirement_requires_symlink_aware_inventory, true);
});

test("quarantine plan refuses any source or destination with Factory spelling", async (t) => {
  const root = await temporaryRoot("shinrai-quarantine-factory-");
  t.after(() => rm(root, { recursive: true, force: true }));
  const source = join(root, "legacy-factory-leak");
  await mkdir(source);
  const directLegacyPaths = [{ product: "corporate", role: "hermes_home", path: source }];
  const preflight = analyzeLegacyRetirementPreflight({
    now: 2_000_000_000 + MINIMUM_SOAK_SECONDS,
    docker: dockerFixture(),
    pathState: await pathStateFor([source]),
    directLegacyPaths,
    legacyBoundaryRoot: join(root, "legacy"),
    ...preflightOptions(),
  });
  const plan = await createLegacyQuarantinePlan({ preflight });
  assert.equal(plan.status, "blocked");
  assert.match(plan.blockers.join("\n"), /touches Factory spelling/u);
});

test("ready quarantine plan applies by moving exact sources and writing a non-deletion receipt", async (t) => {
  const root = await temporaryRoot("shinrai-quarantine-apply-");
  t.after(() => rm(root, { recursive: true, force: true }));
  const sourceDirectory = join(root, "corporate");
  const sourceFile = join(root, "corporate.pid");
  await mkdir(sourceDirectory);
  await writeFile(join(sourceDirectory, "state.db"), "sqlite-placeholder\n");
  await writeFile(sourceFile, "123\n");
  const directLegacyPaths = [
    { product: "corporate", role: "hermes_home", path: sourceDirectory },
    { product: "corporate", role: "credential", path: sourceFile },
  ];
  const preflight = analyzeLegacyRetirementPreflight({
    now: 2_000_000_000 + MINIMUM_SOAK_SECONDS,
    docker: dockerFixture(),
    pathState: await pathStateFor([sourceDirectory, sourceFile]),
    directLegacyPaths,
    legacyBoundaryRoot: join(root, "legacy"),
    ...preflightOptions(),
  });
  const plan = await createLegacyQuarantinePlan({ preflight });
  assert.equal(plan.status, "ready_to_apply");
  const receiptPath = join(root, "receipt.json");
  const receipt = await applyLegacyQuarantinePlan({ plan, receiptPath, confirm: CONFIRMATION });
  assert.equal(receipt.deletion_performed, false);
  assert.equal(receipt.quarantine_performed, true);
  assert.equal(receipt.moved.length, 2);
  await assert.rejects(lstat(sourceDirectory));
  await assert.rejects(lstat(sourceFile));
  assert.equal(await readFile(join(root, "legacy", "corporate", "hermes_home", root.slice(1), "corporate", "state.db"), "utf8"), "sqlite-placeholder\n");
  assert.equal(await readFile(join(root, "legacy", "corporate", "credential", root.slice(1), "corporate.pid"), "utf8"), "123\n");
  assert.deepEqual(JSON.parse(await readFile(receiptPath, "utf8")).deletion_performed, false);
});
