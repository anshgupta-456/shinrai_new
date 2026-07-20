import assert from "node:assert/strict";
import { generateKeyPairSync, sign } from "node:crypto";
import { lstat, mkdir, mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import test from "node:test";
import {
  ACCEPTANCE_AUTHORITY_SCHEMA,
  ACCEPTANCE_SCHEMA,
  MINIMUM_SOAK_SECONDS,
  TARGETS_SCHEMA,
  acceptancePublicKeyId,
  acceptanceSigningBytes,
  buildRetirementInventory,
  canonicalJson,
  sha256,
  verifyRetirementReadiness,
} from "../lib/legacy-core-retirement.mjs";
import { buildSoakEvidence } from "../lib/shinrai-design-soak.mjs";
import {
  CONFIRMATION,
  createRealExecutionAdapter,
  executeLegacyRetirement,
} from "../ws-legacy-core-retirement-execute.mjs";

const CATEGORIES = ["paths", "databases", "credentials", "containers", "volumes", "networks"];
const FILE_CATEGORIES = new Set(["paths", "databases", "credentials"]);
const CREATED_AT = 2_000_000_000;
const RELEASE = Object.freeze({
  root_sha: "a".repeat(40),
  platform_sha: "b".repeat(40),
  model_alias: "shinrai-genius",
  model_artifact_digest: sha256("executor fixture model"),
});

async function temporaryRoot(prefix) {
  return resolve(await mkdtemp(join(tmpdir(), prefix)));
}

function targetsFor(root) {
  const host = join(root, "host");
  return {
    schema: TARGETS_SCHEMA,
    products: ["corporate", "education"],
    legacy: {
      paths: [
        { product: "corporate", role: "blob_root", path: join(host, "legacy", "corporate", "blobs") },
        { product: "education", role: "gbrain_index", path: join(host, "legacy", "education", "gbrain") },
        { product: "shared", role: "application_source", path: join(host, "legacy", "core", "hermes-src") },
      ],
      databases: [
        { product: "corporate", role: "database", path: join(host, "legacy", "corporate", "db", "corporate.sqlite") },
        { product: "education", role: "database", path: join(host, "legacy", "education", "db", "education.sqlite") },
      ],
      credentials: [
        { product: "corporate", role: "credential", path: join(host, "legacy", "corporate", "secrets", "connector.key") },
        { product: "education", role: "credential", path: join(host, "legacy", "education", "secrets", "operator.key") },
      ],
      containers: [
        { product: "corporate", role: "hermes", name: "shinrai-corporate-legacy-hermes" },
        { product: "education", role: "hermes", name: "shinrai-education-legacy-hermes" },
        { product: "shared", role: "application", name: "shinrai-core-be" },
      ],
      volumes: [
        { product: "corporate", role: "session_data", name: "shinrai-corporate-legacy-session" },
        { product: "education", role: "session_data", name: "shinrai-education-legacy-session" },
        { product: "shared", role: "application_data", name: "shinrai-product_be-data" },
      ],
      networks: [
        { product: "corporate", role: "application_network", name: "shinrai-corporate-legacy-net" },
        { product: "education", role: "application_network", name: "shinrai-education-legacy-net" },
        { product: "shared", role: "application_network", name: "shinrai-net" },
      ],
    },
    factory_guard: {
      paths: [{ role: "blob_root", path: join(host, "factory", "data") }],
      databases: [{ role: "database", path: join(host, "factory", "database", "factory.sqlite") }],
      credentials: [{ role: "credential", path: join(host, "factory", "credentials", "signer.key") }],
      containers: [{ role: "application", name: "shinrai-factory-app" }],
      volumes: [{ role: "application_data", name: "shinrai-factory-data", mount_path: join(host, "factory", "volumes", "application-data") }],
      networks: [{ role: "application_network", name: "shinrai-factory-net" }],
    },
  };
}

function locator(category, target) {
  return FILE_CATEGORIES.has(category) ? target.path : target.name;
}

function resourceKey(category, target) {
  return `${category}:${locator(category, target)}`;
}

function snapshot(category, target, present = true, salt = "initial") {
  const counts = FILE_CATEGORIES.has(category)
    ? { file_count: present ? 2 : 0, byte_count: present ? 128 : 0 }
    : {
        object_count: present ? 1 : 0,
        ...(category === "volumes" && Object.hasOwn(target, "mount_path") ? { file_count: present ? 2 : 0 } : {}),
        byte_count: category === "volumes" && Object.hasOwn(target, "mount_path") && present ? 256 : 0,
      };
  if (category === "databases") counts.row_count = present ? 7 : 0;
  return {
    ...target,
    present,
    ...counts,
    inventory_hash: sha256(canonicalJson({ category, target, present, salt, counts })),
  };
}

function fakeAdapter(targets) {
  const state = new Map();
  const removed = [];
  let mutation = 0;
  let afterRemove;
  for (const scope of ["legacy", "factory_guard"]) {
    for (const category of CATEGORIES) {
      for (const target of targets[scope][category]) state.set(resourceKey(category, target), snapshot(category, target));
    }
  }
  return {
    removed,
    async snapshot(category, target) {
      const current = state.get(resourceKey(category, target));
      assert.ok(current, `missing fake state for ${resourceKey(category, target)}`);
      return structuredClone(current);
    },
    async relationships(category, target) {
      const current = state.get(resourceKey(category, target));
      return {
        present: current?.present === true,
        running: false,
        containers: [],
        networks: [],
        volumes: [],
        paths: [],
      };
    },
    async remove(category, target) {
      removed.push(resourceKey(category, target));
      const key = resourceKey(category, target);
      const current = state.get(key);
      assert.ok(current, `missing fake state for ${key}`);
      mutation += 1;
      state.set(key, snapshot(category, target, false, `removed-${mutation}`));
      await afterRemove?.({ category, target, removed: removed.length });
    },
    mutate(category, target, changes) {
      const key = resourceKey(category, target);
      const current = state.get(key);
      assert.ok(current, `missing fake state for ${key}`);
      mutation += 1;
      state.set(key, { ...current, ...changes, inventory_hash: sha256(canonicalJson({ current, changes, mutation })) });
    },
    setAfterRemove(callback) {
      afterRemove = callback;
    },
  };
}

function acceptanceFor(inventory, keyPair = generateKeyPairSync("ed25519")) {
  const publicKey = keyPair.publicKey.export({ type: "spki", format: "pem" });
  const authority = {
    schema: ACCEPTANCE_AUTHORITY_SCHEMA,
    key_id: acceptancePublicKeyId(publicKey),
    public_key: publicKey,
  };
  const acceptanceTestsHash = sha256("executor fixture acceptance passed");
  const legacyStoppedAt = inventory.created_at - MINIMUM_SOAK_SECONDS - 60;
  const soak = buildSoakEvidence({
    release: RELEASE,
    acceptanceTestsHash,
    legacyStoppedAt,
    startedAt: inventory.created_at - MINIMUM_SOAK_SECONDS,
  });
  const statement = {
    products: ["corporate", "education"],
    inventory_hash: inventory.inventory_hash,
    targets_hash: inventory.targets_hash,
    soak_evidence_hash: soak.evidence_hash,
    public_url: soak.public_url,
    root_sha: soak.root_sha,
    platform_sha: soak.platform_sha,
    model_alias: soak.model_alias,
    model_artifact_digest: soak.model_artifact_digest,
    acceptance_tests_hash: acceptanceTestsHash,
    acceptance_key_id: authority.key_id,
    legacy_stopped_at: legacyStoppedAt,
    soak_started_at: soak.started_at,
    soak_completed_at: inventory.created_at,
    accepted_at: inventory.created_at + 10,
    accepted_by: "operator-acceptance-1",
  };
  return {
    authority,
    soak,
    currentRelease: RELEASE,
    legacyStoppedAt,
    evidence: {
      schema: ACCEPTANCE_SCHEMA,
      statement,
      statement_hash: sha256(canonicalJson(statement)),
      signature: sign(null, acceptanceSigningBytes(statement), keyPair.privateKey).toString("base64url"),
    },
  };
}

async function scenario(t) {
  const root = await temporaryRoot("shinrai-retirement-execute-");
  t.after(() => rm(root, { recursive: true, force: true }));
  const targets = targetsFor(root);
  const adapter = fakeAdapter(targets);
  const inventory = await buildRetirementInventory({ targets, adapter, now: () => CREATED_AT });
  const signed = acceptanceFor(inventory);
  const readiness = await verifyRetirementReadiness({
    targets,
    inventory,
    inventoryHash: inventory.inventory_hash,
    acceptance: signed.evidence,
    acceptanceAuthority: signed.authority,
    soakEvidence: signed.soak,
    currentRelease: signed.currentRelease,
    legacyStoppedAt: signed.legacyStoppedAt,
    adapter,
    now: () => inventory.created_at + 20,
  });
  return {
    root,
    targets,
    adapter,
    inventory,
    readiness,
    acceptance: signed.evidence,
    authority: signed.authority,
    soak: signed.soak,
    currentRelease: signed.currentRelease,
    legacyStoppedAt: signed.legacyStoppedAt,
  };
}

function executionArguments(value, overrides = {}) {
  return {
    targets: value.targets,
    inventory: value.inventory,
    inventoryHash: value.inventory.inventory_hash,
    acceptance: value.acceptance,
    acceptanceAuthority: value.authority,
    soakEvidence: value.soak,
    currentRelease: value.currentRelease,
    legacyStoppedAt: value.legacyStoppedAt,
    readiness: value.readiness,
    adapter: value.adapter,
    confirm: CONFIRMATION,
    now: () => value.inventory.created_at + 30,
    ...overrides,
  };
}

test("executor requires exact confirmation and does not delete on confirmation failure", async (t) => {
  const value = await scenario(t);
  await assert.rejects(executeLegacyRetirement(executionArguments(value, { confirm: "wrong" })), /requires confirmation/u);
  assert.deepEqual(value.adapter.removed, []);
});

test("real executor removes SQLite database WAL and shared-memory sidecars", async (t) => {
  const root = await temporaryRoot("shinrai-retirement-database-sidecars-");
  t.after(() => rm(root, { recursive: true, force: true }));
  const path = join(root, "legacy", "corporate", "database", "core.sqlite");
  await mkdir(join(root, "legacy", "corporate", "database"), { recursive: true });
  for (const candidate of [path, `${path}-wal`, `${path}-shm`]) await writeFile(candidate, candidate, "utf8");

  const adapter = createRealExecutionAdapter();
  await adapter.remove("databases", { product: "corporate", role: "database", path });
  for (const candidate of [path, `${path}-wal`, `${path}-shm`]) {
    await assert.rejects(lstat(candidate), (error) => error?.code === "ENOENT");
  }
});

test("executor re-verifies readiness, deletes exact legacy resources, and leaves Factory guards present", async (t) => {
  const value = await scenario(t);
  const receipt = await executeLegacyRetirement(executionArguments(value));
  assert.equal(receipt.deletion_performed, true);
  assert.equal(receipt.removed.length, CATEGORIES.reduce((sum, category) => sum + value.targets.legacy[category].length, 0));
  assert.match(receipt.receipt_hash, /^sha256:[a-f0-9]{64}$/u);
  assert.equal(value.adapter.removed.length, receipt.removed.length);
  for (const category of CATEGORIES) {
    for (const target of value.targets.legacy[category]) assert.equal((await value.adapter.snapshot(category, target)).present, false);
    for (const target of value.targets.factory_guard[category]) assert.equal((await value.adapter.snapshot(category, target)).present, true);
  }
});

test("executor rejects mismatched inventory/readiness before any deletion", async (t) => {
  const value = await scenario(t);
  await assert.rejects(executeLegacyRetirement(executionArguments(value, {
    inventoryHash: sha256("wrong inventory"),
  })), /exact generated inventory hash/u);
  assert.deepEqual(value.adapter.removed, []);

  const badReadiness = { ...value.readiness, inventory_hash: sha256("wrong readiness") };
  await assert.rejects(executeLegacyRetirement(executionArguments(value, {
    readiness: badReadiness,
  })), /readiness does not bind/u);
  assert.deepEqual(value.adapter.removed, []);
});

test("executor aborts on live drift during final readiness recheck", async (t) => {
  const value = await scenario(t);
  value.adapter.mutate("paths", value.targets.legacy.paths[0], { byte_count: 999 });
  await assert.rejects(executeLegacyRetirement(executionArguments(value)), /legacy retirement set inventory changed/u);
  assert.deepEqual(value.adapter.removed, []);
});

test("executor rechecks Factory after every removal and stops before the next deletion on Factory drift", async (t) => {
  const value = await scenario(t);
  value.adapter.setAfterRemove(({ removed }) => {
    if (removed === 1) value.adapter.mutate("databases", value.targets.factory_guard.databases[0], { row_count: 8 });
  });
  await assert.rejects(executeLegacyRetirement(executionArguments(value)), /Factory retirement guard inventory changed/u);
  assert.equal(value.adapter.removed.length, 1);
});

test("executor rejects a different release, soak, or readiness chain before any deletion", async (t) => {
  const value = await scenario(t);
  await assert.rejects(executeLegacyRetirement(executionArguments(value, {
    currentRelease: { ...value.currentRelease, root_sha: "c".repeat(40) },
  })), /readiness does not bind the current release SHA/u);
  assert.deepEqual(value.adapter.removed, []);

  const differentSoak = buildSoakEvidence({
    release: value.currentRelease,
    acceptanceTestsHash: sha256("different accepted report"),
    legacyStoppedAt: value.legacyStoppedAt,
    startedAt: value.soak.started_at,
  });
  await assert.rejects(executeLegacyRetirement(executionArguments(value, {
    soakEvidence: differentSoak,
  })), /readiness does not bind the exact soak evidence/u);
  assert.deepEqual(value.adapter.removed, []);

  const staleReadiness = { ...value.readiness, soak_evidence_hash: sha256("stale soak") };
  await assert.rejects(executeLegacyRetirement(executionArguments(value, {
    readiness: staleReadiness,
  })), /readiness does not bind the exact soak evidence/u);
  assert.deepEqual(value.adapter.removed, []);
});
