import assert from "node:assert/strict";
import { generateKeyPairSync, sign } from "node:crypto";
import { lstat, mkdir, mkdtemp, readFile, realpath, rm, symlink, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import test from "node:test";
import { DatabaseSync } from "node:sqlite";
import {
  ACCEPTANCE_AUTHORITY_PATH,
  ACCEPTANCE_AUTHORITY_SCHEMA,
  ACCEPTANCE_SCHEMA,
  MINIMUM_SOAK_SECONDS,
  TARGETS_SCHEMA,
  acceptancePublicKeyId,
  acceptanceSigningBytes,
  buildRetirementInventory,
  canonicalJson,
  sha256,
  snapshotFilesystemResource,
  validateAcceptanceAuthority,
  validateTargetManifest,
  verifyAcceptanceEvidence,
  verifyRetirementReadiness,
  writeExclusiveJson,
} from "../lib/legacy-core-retirement.mjs";
import { buildSoakEvidence } from "../lib/shinrai-design-soak.mjs";
import {
  buildAcceptanceRequest,
  finalizeAcceptanceRequest,
  parseAcceptanceCli,
} from "../ws-legacy-core-retirement-acceptance.mjs";
import { parseRetirementCli } from "../ws-legacy-core-retirement.mjs";

const FILE_CATEGORIES = new Set(["paths", "databases", "credentials"]);
const CATEGORIES = ["paths", "databases", "credentials", "containers", "volumes", "networks"];
const CREATED_AT = 2_000_000_000;
const RELEASE = Object.freeze({
  root_sha: "a".repeat(40),
  platform_sha: "b".repeat(40),
  model_alias: "shinrai-genius",
  model_artifact_digest: sha256("fixture model artifact"),
});

async function temporaryRoot(prefix) {
  return realpath(await mkdtemp(join(tmpdir(), prefix)));
}

function fixtureTargets(root) {
  const host = resolve(root, "host");
  return {
    schema: TARGETS_SCHEMA,
    products: ["corporate", "education"],
    legacy: {
      paths: [
        { product: "corporate", role: "blob_root", path: join(host, "legacy", "corporate", "blobs") },
        { product: "education", role: "gbrain_index", path: join(host, "legacy", "education", "gbrain") },
        { product: "shared", role: "application_source", path: join(host, "legacy", "core", "source") },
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

function fixtureSnapshot(category, target, present = true, salt = "initial") {
  const identity = { ...target };
  const counts = FILE_CATEGORIES.has(category)
    ? { file_count: present ? (category === "paths" ? 3 : 1) : 0, byte_count: present ? 4096 : 0 }
    : {
        object_count: present ? 1 : 0,
        ...(category === "volumes" && Object.hasOwn(target, "mount_path") ? { file_count: present ? 5 : 0 } : {}),
        byte_count: category === "volumes" && Object.hasOwn(target, "mount_path") && present ? 8192 : 0,
      };
  if (category === "databases") counts.row_count = present ? 17 : 0;
  return {
    ...identity,
    present,
    ...counts,
    inventory_hash: sha256(canonicalJson({ category, identity, present, salt, counts })),
  };
}

function fakeAdapter(manifest) {
  const state = new Map();
  const relations = new Map();
  const removed = [];
  let mutation = 0;
  for (const scope of ["legacy", "factory_guard"]) {
    for (const category of CATEGORIES) {
      for (const target of manifest[scope][category]) state.set(resourceKey(category, target), fixtureSnapshot(category, target));
    }
  }
  const api = {
    removed,
    async snapshot(category, target) {
      const snapshot = state.get(resourceKey(category, target));
      assert.ok(snapshot, `missing fake snapshot for ${resourceKey(category, target)}`);
      return structuredClone(snapshot);
    },
    async relationships(category, target) {
      const key = resourceKey(category, target);
      if (relations.has(key)) return structuredClone(relations.get(key));
      return {
        present: state.get(key)?.present === true,
        running: false,
        containers: [],
        networks: [],
        volumes: [],
        paths: [],
      };
    },
    async remove(category, target) {
      removed.push(resourceKey(category, target));
      throw new Error("readiness verification must never call remove");
    },
    setRelationships(category, target, value) {
      relations.set(resourceKey(category, target), structuredClone(value));
    },
    mutate(category, target, changes = {}) {
      const key = resourceKey(category, target);
      const previous = state.get(key);
      assert.ok(previous, `missing fake state for ${key}`);
      mutation += 1;
      state.set(key, {
        ...previous,
        ...changes,
        inventory_hash: sha256(canonicalJson({ previous: previous.inventory_hash, changes, mutation })),
      });
    },
  };
  return api;
}

function acceptanceFor(inventory, { statement: overrides = {}, keyPair = generateKeyPairSync("ed25519") } = {}) {
  const publicKey = keyPair.publicKey.export({ type: "spki", format: "pem" });
  const authority = {
    schema: ACCEPTANCE_AUTHORITY_SCHEMA,
    key_id: acceptancePublicKeyId(publicKey),
    public_key: publicKey,
  };
  const acceptanceTestsHash = sha256("fixture acceptance tests passed");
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
    ...overrides,
  };
  const evidence = {
    schema: ACCEPTANCE_SCHEMA,
    statement,
    statement_hash: sha256(canonicalJson(statement)),
    signature: sign(null, acceptanceSigningBytes(statement), keyPair.privateKey).toString("base64url"),
  };
  return {
    evidence,
    authority,
    publicKey,
    keyPair,
    soak,
    currentRelease: RELEASE,
    legacyStoppedAt,
  };
}

async function scenario(t) {
  const root = await temporaryRoot("shinrai-retirement-test-");
  t.after(() => rm(root, { recursive: true, force: true }));
  const workspaceRoot = join(root, "workspace-protected");
  const targets = fixtureTargets(root);
  const manifest = validateTargetManifest(targets, { workspaceRoot });
  const adapter = fakeAdapter(manifest);
  const inventory = await buildRetirementInventory({ targets, adapter, now: () => CREATED_AT });
  const signed = acceptanceFor(inventory);
  return { root, workspaceRoot, targets, manifest, adapter, inventory, ...signed };
}

function readinessArguments(value, overrides = {}) {
  return {
    targets: value.targets,
    inventory: value.inventory,
    inventoryHash: value.inventory.inventory_hash,
    acceptance: value.evidence,
    acceptanceAuthority: value.authority,
    soakEvidence: value.soak,
    currentRelease: value.currentRelease,
    legacyStoppedAt: value.legacyStoppedAt,
    adapter: value.adapter,
    now: () => value.inventory.created_at + 20,
    ...overrides,
  };
}

function acceptanceArguments(value, signed = value, overrides = {}) {
  return {
    authority: signed.authority,
    inventory: value.inventory,
    targetsHash: value.inventory.targets_hash,
    soakEvidence: signed.soak,
    currentRelease: signed.currentRelease,
    legacyStoppedAt: signed.legacyStoppedAt,
    now: value.inventory.created_at + 20,
    ...overrides,
  };
}

test("CLI exposes inventory and non-destructive readiness verification only", () => {
  const inventory = parseRetirementCli([
    "inventory", "--products", "corporate,education", "--targets", "/tmp/targets.json", "--output", "/tmp/inventory.json",
  ]);
  assert.equal(inventory.command, "inventory");
  const verify = parseRetirementCli([
    "verify",
    "--products", "corporate,education",
    "--targets", "/tmp/targets.json",
    "--inventory", "/tmp/inventory.json",
    "--inventory-hash", `sha256:${"a".repeat(64)}`,
    "--acceptance", "/tmp/acceptance.json",
    "--soak", "/tmp/soak.json",
    "--output", "/tmp/readiness.json",
  ]);
  assert.equal(verify.command, "verify");
  assert.equal(verify.options["--output"], "/tmp/readiness.json");
  assert.throws(() => parseRetirementCli(["inventory", "--products", "education,corporate", "--targets", "x", "--output", "y"]), /exactly corporate,education/u);
  assert.throws(() => parseRetirementCli(["inventory", "--products", "corporate,education", "--targets", "x"]), /options must be exactly/u);
  assert.throws(() => parseRetirementCli(["inventory", "--products", "corporate,education", "--targets", "x", "--output", "y", "--extra", "z"]), /options must be exactly/u);
  assert.throws(() => parseRetirementCli(["inventory", "--products", "corporate,education", "--targets", "x", "--targets", "y", "--output", "z"]), /duplicate/u);
  assert.throws(() => parseRetirementCli([
    "verify", "--products", "corporate,education", "--targets", "x", "--inventory", "i", "--inventory-hash", `sha256:${"a".repeat(64)}`,
    "--acceptance", "a", "--soak", "s", "--output", "r", "--execute", "yes",
  ]), /options must be exactly/u);
  assert.throws(() => parseRetirementCli(["execute", "--products", "corporate,education"]), /inventory\|verify/u);
});

test("founder acceptance handoff emits canonical detached-signature requests and never accepts a stale chain", async (t) => {
  const value = await scenario(t);
  const request = buildAcceptanceRequest({
    targets: value.targets,
    inventory: value.inventory,
    inventoryHash: value.inventory.inventory_hash,
    soakEvidence: value.soak,
    currentRelease: value.currentRelease,
    legacyStoppedAt: value.legacyStoppedAt,
    acceptanceAuthority: value.authority,
    acceptedBy: "founder-shivashish",
    now: value.inventory.created_at + 20,
  });
  assert.equal(request.statement.root_sha, value.currentRelease.root_sha);
  assert.equal(request.statement.soak_evidence_hash, value.soak.evidence_hash);
  assert.equal(request.statement.inventory_hash, value.inventory.inventory_hash);
  const signature = sign(null, acceptanceSigningBytes(request.statement), value.keyPair.privateKey).toString("base64url");
  const evidence = finalizeAcceptanceRequest({
    request,
    signature,
    targets: value.targets,
    inventory: value.inventory,
    inventoryHash: value.inventory.inventory_hash,
    soakEvidence: value.soak,
    currentRelease: value.currentRelease,
    legacyStoppedAt: value.legacyStoppedAt,
    acceptanceAuthority: value.authority,
    now: value.inventory.created_at + 30,
  });
  assert.equal(evidence.statement.accepted_by, "founder-shivashish");

  assert.throws(() => finalizeAcceptanceRequest({
    request,
    signature: `${signature[0] === "A" ? "B" : "A"}${signature.slice(1)}`,
    targets: value.targets,
    inventory: value.inventory,
    inventoryHash: value.inventory.inventory_hash,
    soakEvidence: value.soak,
    currentRelease: value.currentRelease,
    legacyStoppedAt: value.legacyStoppedAt,
    acceptanceAuthority: value.authority,
    now: value.inventory.created_at + 30,
  }), /signature verification failed/u);

  assert.throws(() => buildAcceptanceRequest({
    targets: value.targets,
    inventory: value.inventory,
    inventoryHash: sha256("different inventory"),
    soakEvidence: value.soak,
    currentRelease: value.currentRelease,
    legacyStoppedAt: value.legacyStoppedAt,
    acceptanceAuthority: value.authority,
    acceptedBy: "founder-shivashish",
    now: value.inventory.created_at + 20,
  }), /exact generated inventory hash/u);

  const parsed = parseAcceptanceCli([
    "prepare", "--products", "corporate,education", "--targets", "/tmp/targets.json",
    "--inventory", "/tmp/inventory.json", "--inventory-hash", value.inventory.inventory_hash,
    "--soak", "/tmp/soak.json", "--accepted-by", "founder-shivashish", "--output", "/tmp/request.json",
  ]);
  assert.equal(parsed.command, "prepare");
  assert.throws(() => parseAcceptanceCli([
    "prepare", "--products", "corporate,education", "--targets", "/tmp/targets.json",
    "--inventory", "/tmp/inventory.json", "--inventory-hash", value.inventory.inventory_hash,
    "--soak", "/tmp/soak.json", "--accepted-by", "founder", "--output", "/tmp/request.json",
    "--private-key", "/tmp/founder.pem",
  ]), /options must be exactly/u);
});

test("target manifest is exact, non-empty, product-complete, and allowlisted", async (t) => {
  const root = await temporaryRoot("shinrai-retirement-targets-");
  t.after(() => rm(root, { recursive: true, force: true }));
  const workspaceRoot = join(root, "workspace-protected");
  const targets = fixtureTargets(root);
  const manifest = validateTargetManifest(targets, { workspaceRoot });
  assert.deepEqual(manifest.products, ["corporate", "education"]);

  const extra = structuredClone(targets);
  extra.unexpected = true;
  assert.throws(() => validateTargetManifest(extra, { workspaceRoot }), /fields are invalid/u);
  const empty = structuredClone(targets);
  empty.legacy.volumes = [];
  assert.throws(() => validateTargetManifest(empty, { workspaceRoot }), /cannot be empty/u);
  const oneProduct = structuredClone(targets);
  for (const category of CATEGORIES) oneProduct.legacy[category] = oneProduct.legacy[category].filter((entry) => entry.product !== "education");
  assert.throws(() => validateTargetManifest(oneProduct, { workspaceRoot }), /both Corporate and Education/u);
  const unknownShared = structuredClone(targets);
  unknownShared.legacy.containers.find((entry) => entry.product === "shared").name = "shinrai-unknown-core";
  assert.throws(() => validateTargetManifest(unknownShared, { workspaceRoot }), /not allowlisted/u);
  for (const activeName of ["shinrai-corporate-app", "shinrai-corporate-runtime", "shinrai-education-data"]) {
    const active = structuredClone(targets);
    const product = activeName.includes("education") ? "education" : "corporate";
    active.legacy.containers.find((entry) => entry.product === product).name = activeName;
    assert.throws(() => validateTargetManifest(active, { workspaceRoot }), /not allowlisted/u, activeName);
  }
  const unknownRole = structuredClone(targets);
  unknownRole.legacy.paths[0].role = "anything";
  assert.throws(() => validateTargetManifest(unknownRole, { workspaceRoot }), /role is not allowlisted/u);
});

test("every Factory spelling is rejected from every deletion category", async (t) => {
  const root = await temporaryRoot("shinrai-retirement-factory-injection-");
  t.after(() => rm(root, { recursive: true, force: true }));
  const workspaceRoot = join(root, "workspace-protected");
  const targets = fixtureTargets(root);
  for (const category of CATEGORIES) {
    const injected = structuredClone(targets);
    const target = injected.legacy[category][0];
    if (FILE_CATEGORIES.has(category)) target.path = join(root, "host", "legacy", "corporate", "FaCtOrY-runtime", category);
    else target.name = `shinrai-FaCtOrY-legacy-${category}`;
    assert.throws(() => validateTargetManifest(injected, { workspaceRoot }), /Factory|protected runtime boundary/iu, category);
  }
});

test("Factory guard admits only exact shared runtime dependencies and roles", async (t) => {
  const root = await temporaryRoot("shinrai-retirement-shared-ingress-guard-");
  t.after(() => rm(root, { recursive: true, force: true }));
  const workspaceRoot = join(root, "workspace-protected");
  const targets = fixtureTargets(root);
  targets.factory_guard.containers[0] = { role: "ingress", name: "shinrai-cloudflared" };
  targets.factory_guard.paths[0] = { role: "deploy_surface", path: "/home/dev/projects/shinrai-ws/deploy/ingress/cloudflared-config.yml" };
  targets.factory_guard.credentials[0] = { role: "credential", path: "/home/dev/.shinrai/cloudflared-credentials.json" };
  validateTargetManifest(targets, { workspaceRoot });

  const sharedModel = structuredClone(targets);
  sharedModel.factory_guard.containers[0] = { role: "application", name: "llm-genius" };
  validateTargetManifest(sharedModel, { workspaceRoot });
  const sharedGbrain = structuredClone(targets);
  sharedGbrain.factory_guard.volumes[0] = {
    role: "gbrain_data",
    name: "shinrai-corporate_corporate-gbrain",
    mount_path: "/var/lib/docker/volumes/shinrai-corporate_corporate-gbrain/_data",
  };
  validateTargetManifest(sharedGbrain, { workspaceRoot });

  const wrongContainer = structuredClone(targets);
  wrongContainer.factory_guard.containers[0].name = "shinrai-cloudflared-copy";
  assert.throws(() => validateTargetManifest(wrongContainer, { workspaceRoot }), /exact shared dependency guard/u);
  const wrongRole = structuredClone(sharedModel);
  wrongRole.factory_guard.containers[0].role = "ingress";
  assert.throws(() => validateTargetManifest(wrongRole, { workspaceRoot }), /exact shared dependency guard/u);
  const wrongMount = structuredClone(sharedGbrain);
  wrongMount.factory_guard.volumes[0].mount_path += "-copy";
  assert.throws(() => validateTargetManifest(wrongMount, { workspaceRoot }), /exact shared dependency guard/u);
  const wrongCredential = structuredClone(targets);
  wrongCredential.factory_guard.credentials[0].path = "/home/dev/.shinrai/cloudflared-credentials-copy.json";
  assert.throws(() => validateTargetManifest(wrongCredential, { workspaceRoot }), /exact shared-ingress guard/u);
});

test("legacy paths cannot escape the explicit boundary or enter workspace, model, candidate, or overlapping roots", async (t) => {
  const root = await temporaryRoot("shinrai-retirement-path-guards-");
  t.after(() => rm(root, { recursive: true, force: true }));
  const workspaceRoot = join(root, "workspace-protected");
  const targets = fixtureTargets(root);

  const outsideLegacy = structuredClone(targets);
  outsideLegacy.legacy.paths[0].path = join(root, "host", "corporate", "blobs");
  assert.throws(() => validateTargetManifest(outsideLegacy, { workspaceRoot }), /legacy boundary/u);
  const workspace = structuredClone(targets);
  workspace.legacy.paths[0].path = join(workspaceRoot, "legacy", "corporate", "blobs");
  assert.throws(() => validateTargetManifest(workspace, { workspaceRoot }), /protected workspace or model root/u);
  const model = structuredClone(targets);
  model.legacy.paths[0].path = "/mnt/d/models/legacy/corporate/blobs";
  assert.throws(() => validateTargetManifest(model, { workspaceRoot }), /protected runtime boundary|protected workspace or model root/u);
  const candidate = structuredClone(targets);
  candidate.legacy.paths[0].path = join(root, "host", "legacy", "corporate", "candidate", "blobs");
  assert.throws(() => validateTargetManifest(candidate, { workspaceRoot }), /protected runtime boundary/u);

  const sharedVolumeDatabase = structuredClone(targets);
  sharedVolumeDatabase.legacy.databases[0] = {
    product: "shared",
    role: "database",
    path: "/var/lib/docker/volumes/shinrai-product_be-data/_data/shinrai.db",
  };
  assert.ok(validateTargetManifest(sharedVolumeDatabase, { workspaceRoot }).legacy.databases.some((entry) => (
    entry.product === "shared" && entry.path.endsWith("/shinrai.db")
  )));
  const sharedVolumeDatabaseNearMiss = structuredClone(sharedVolumeDatabase);
  sharedVolumeDatabaseNearMiss.legacy.databases[0].path = "/var/lib/docker/volumes/shinrai-product_be-data/_data/shinrai-copy.db";
  assert.throws(() => validateTargetManifest(sharedVolumeDatabaseNearMiss, { workspaceRoot }), /legacy boundary/u);

  const classifiedNested = structuredClone(targets);
  classifiedNested.legacy.credentials[0].path = join(classifiedNested.legacy.paths[0].path, "credential.key");
  const classifiedManifest = validateTargetManifest(classifiedNested, { workspaceRoot });
  assert.equal(classifiedManifest.legacy.credentials[0].path, classifiedNested.legacy.credentials[0].path);

  const overlap = structuredClone(targets);
  overlap.legacy.credentials[0].path = overlap.legacy.databases[0].path;
  assert.throws(() => validateTargetManifest(overlap, { workspaceRoot }), /deletion targets overlap/u);

  const protectedWorkspace = resolve(import.meta.dirname, "../..");
  const bypass = structuredClone(targets);
  bypass.legacy.paths[0].path = join(protectedWorkspace, "legacy", "corporate", "blobs");
  await assert.rejects(buildRetirementInventory({
    targets: bypass,
    adapter: {},
    workspaceRoot: join(root, "attacker-selected-root"),
  }), /protected workspace or model root/u);
});

test("filesystem inventory emits aggregate counts and hashes, never file names or contents", async (t) => {
  const root = await temporaryRoot("shinrai-retirement-files-");
  t.after(() => rm(root, { recursive: true, force: true }));
  const blobRoot = join(root, "blob-root");
  await mkdir(join(blobRoot, "nested"), { recursive: true });
  await writeFile(join(blobRoot, "private-customer.txt"), "SENSITIVE CUSTOMER CONTENT", "utf8");
  await writeFile(join(blobRoot, "nested", "prompt.txt"), "SENSITIVE PROMPT CONTENT", "utf8");
  const pathSnapshot = await snapshotFilesystemResource("paths", { product: "corporate", role: "blob_root", path: blobRoot });
  assert.equal(pathSnapshot.file_count, 2);
  assert.equal(pathSnapshot.byte_count, Buffer.byteLength("SENSITIVE CUSTOMER CONTENTSENSITIVE PROMPT CONTENT"));
  assert.doesNotMatch(JSON.stringify(pathSnapshot), /private-customer|prompt\.txt|SENSITIVE/u);

  const credentialPath = join(root, "connector-secret.key");
  await writeFile(credentialPath, "TOP SECRET CONNECTOR TOKEN", { mode: 0o600 });
  const credentialSnapshot = await snapshotFilesystemResource("credentials", { product: "corporate", role: "credential", path: credentialPath });
  assert.equal(credentialSnapshot.file_count, 1);
  assert.equal(credentialSnapshot.byte_count, Buffer.byteLength("TOP SECRET CONNECTOR TOKEN"));
  assert.doesNotMatch(JSON.stringify(credentialSnapshot), /TOP SECRET/u);

  const databasePath = join(root, "legacy.sqlite");
  const database = new DatabaseSync(databasePath);
  database.exec("CREATE TABLE first (id INTEGER PRIMARY KEY); CREATE TABLE second (id INTEGER PRIMARY KEY); INSERT INTO first VALUES (1), (2); INSERT INTO second VALUES (1);");
  database.close();
  const databaseSnapshot = await snapshotFilesystemResource("databases", { product: "education", role: "database", path: databasePath });
  assert.equal(databaseSnapshot.row_count, 3);
  assert.ok(databaseSnapshot.byte_count > 0);
  assert.match(databaseSnapshot.inventory_hash, /^sha256:[a-f0-9]{64}$/u);
  assert.doesNotMatch(JSON.stringify(databaseSnapshot), /first|second/u);
});

test("filesystem inventory rejects symlinks and non-file credential surfaces", async (t) => {
  const root = await temporaryRoot("shinrai-retirement-symlink-");
  t.after(() => rm(root, { recursive: true, force: true }));
  const outside = join(root, "outside.txt");
  const tree = join(root, "tree");
  await writeFile(outside, "outside", "utf8");
  await mkdir(tree);
  await symlink(outside, join(tree, "link"));
  await assert.rejects(snapshotFilesystemResource("paths", { product: "corporate", role: "blob_root", path: tree }), /symlink/u);

  const credentialDirectory = join(root, "credential-directory");
  await mkdir(credentialDirectory);
  await writeFile(join(credentialDirectory, "secret"), "secret", "utf8");
  await assert.rejects(snapshotFilesystemResource("credentials", { product: "corporate", role: "credential", path: credentialDirectory }), /one regular file/u);
});

test("filesystem inventory supports internal symlinks only for legacy application-source trees", async (t) => {
  const root = await temporaryRoot("shinrai-retirement-source-symlink-");
  t.after(() => rm(root, { recursive: true, force: true }));
  const source = join(root, "legacy", "core", "source", "hermes-venv");
  await mkdir(join(source, "bin"), { recursive: true });
  await writeFile(join(source, "bin", "python-real"), "PYTHON BYTES", "utf8");
  await symlink("python-real", join(source, "bin", "python"));
  const snapshot = await snapshotFilesystemResource("paths", { product: "shared", role: "application_source", path: source });
  assert.equal(snapshot.file_count, 2);
  assert.equal(snapshot.byte_count, Buffer.byteLength("PYTHON BYTESpython-real"));
  assert.match(snapshot.inventory_hash, /^sha256:[a-f0-9]{64}$/u);
  assert.doesNotMatch(JSON.stringify(snapshot), /python-real|PYTHON BYTES|bin\/python/u);
});

test("inventory contains only resource identities, aggregate counts, and cryptographic hashes", async (t) => {
  const value = await scenario(t);
  assert.deepEqual(Object.keys(value.inventory).sort(), [
    "created_at", "factory", "factory_snapshot_hash", "inventory_hash", "legacy", "legacy_snapshot_hash", "products", "schema", "targets_hash",
  ]);
  for (const scope of ["legacy", "factory"]) {
    for (const category of CATEGORIES) {
      for (const snapshot of value.inventory[scope][category]) {
        const factoryVolume = scope === "factory" && category === "volumes";
        const identity = FILE_CATEGORIES.has(category) ? ["path"] : ["name", ...(factoryVolume ? ["mount_path"] : [])];
        const counts = FILE_CATEGORIES.has(category) ? ["file_count"] : ["object_count", ...(factoryVolume ? ["file_count"] : [])];
        const product = scope === "legacy" ? ["product"] : [];
        const rows = category === "databases" ? ["row_count"] : [];
        assert.deepEqual(Object.keys(snapshot).sort(), [...identity, "role", ...product, "present", ...counts, "byte_count", ...rows, "inventory_hash"].sort());
      }
    }
  }
  assert.doesNotMatch(JSON.stringify(value.inventory), /relations|contents|archive|SENSITIVE|prompt/u);
});

test("inventory fails closed on running legacy containers, Factory relationships, or absent Factory guards", async (t) => {
  const root = await temporaryRoot("shinrai-retirement-relations-");
  t.after(() => rm(root, { recursive: true, force: true }));
  const workspaceRoot = join(root, "workspace-protected");
  const targets = fixtureTargets(root);
  const manifest = validateTargetManifest(targets, { workspaceRoot });
  const legacyContainer = manifest.legacy.containers[0];
  const legacyVolume = manifest.legacy.volumes[0];
  const legacyNetwork = manifest.legacy.networks[0];

  const running = fakeAdapter(manifest);
  running.setRelationships("containers", legacyContainer, { present: true, running: true, containers: [], networks: [], volumes: [], paths: [] });
  await assert.rejects(buildRetirementInventory({ targets, adapter: running }), /must be stopped/u);

  const sharedModelNetwork = fakeAdapter(manifest);
  sharedModelNetwork.setRelationships("containers", legacyContainer, {
    present: true,
    running: false,
    containers: [],
    networks: ["llm-stack-net"],
    volumes: [],
    paths: [],
  });
  const guardedSharedNetworkInventory = await buildRetirementInventory({ targets, adapter: sharedModelNetwork });
  assert.match(guardedSharedNetworkInventory.inventory_hash, /^sha256:[a-f0-9]{64}$/u);

  const attachedNetwork = fakeAdapter(manifest);
  attachedNetwork.setRelationships("networks", legacyNetwork, { present: true, running: false, containers: ["shinrai-factory-app"], networks: [], volumes: [], paths: [] });
  await assert.rejects(buildRetirementInventory({ targets, adapter: attachedNetwork }), /Factory container/u);

  const attachedVolume = fakeAdapter(manifest);
  attachedVolume.setRelationships("volumes", legacyVolume, { present: true, running: false, containers: ["third-party-factory-worker"], networks: [], volumes: [], paths: [] });
  await assert.rejects(buildRetirementInventory({ targets, adapter: attachedVolume }), /Factory container/u);

  const boundPath = fakeAdapter(manifest);
  boundPath.setRelationships("containers", legacyContainer, { present: true, running: false, containers: [], networks: [], volumes: [], paths: [manifest.factory_guard.paths[0].path] });
  await assert.rejects(buildRetirementInventory({ targets, adapter: boundPath }), /Factory path/u);

  const sharedBindTargets = structuredClone(targets);
  sharedBindTargets.factory_guard.paths.push({ role: "blob_root", path: "/mnt/d/models" });
  const sharedBindManifest = validateTargetManifest(sharedBindTargets, { workspaceRoot: join(root, "workspace-protected") });
  const sharedBind = fakeAdapter(sharedBindManifest);
  sharedBind.setRelationships("containers", sharedBindManifest.legacy.containers[0], {
    present: true,
    running: false,
    containers: [],
    networks: [],
    volumes: [],
    paths: ["/mnt/d/models/asr"],
  });
  const sharedBindInventory = await buildRetirementInventory({ targets: sharedBindTargets, adapter: sharedBind });
  assert.match(sharedBindInventory.inventory_hash, /^sha256:[a-f0-9]{64}$/u);

  const absentFactory = fakeAdapter(manifest);
  absentFactory.mutate("containers", manifest.factory_guard.containers[0], { present: false, object_count: 0 });
  await assert.rejects(buildRetirementInventory({ targets, adapter: absentFactory }), /Factory container dependency guard is absent/u);

  const factoryBindOverlap = fakeAdapter(manifest);
  factoryBindOverlap.setRelationships("containers", manifest.factory_guard.containers[0], {
    present: true,
    running: true,
    containers: [],
    networks: [],
    volumes: [],
    paths: [manifest.legacy.paths[0].path],
  });
  await assert.rejects(buildRetirementInventory({ targets, adapter: factoryBindOverlap }), /overlaps a legacy deletion path/u);

  const unguardedFactoryDependency = fakeAdapter(manifest);
  unguardedFactoryDependency.setRelationships("containers", manifest.factory_guard.containers[0], {
    present: true,
    running: true,
    containers: [],
    networks: ["shinrai-factory-unlisted-net"],
    volumes: ["shinrai-factory-unlisted-data"],
    paths: [],
  });
  await assert.rejects(buildRetirementInventory({ targets, adapter: unguardedFactoryDependency }), /dependency is not guarded/u);
});

test("acceptance evidence is Ed25519-signed, hash-bound, and requires a completed 24-hour soak", async (t) => {
  const value = await scenario(t);
  const verified = verifyAcceptanceEvidence(value.evidence, acceptanceArguments(value));
  assert.equal(verified.statement.inventory_hash, value.inventory.inventory_hash);

  const short = acceptanceFor(value.inventory, {
    statement: { soak_started_at: value.inventory.created_at - MINIMUM_SOAK_SECONDS + 1 },
  });
  assert.throws(() => verifyAcceptanceEvidence(short.evidence, acceptanceArguments(value, short)), /exact soak start/u);

  const beforeStop = acceptanceFor(value.inventory, {
    statement: { legacy_stopped_at: value.inventory.created_at - MINIMUM_SOAK_SECONDS + 1 },
  });
  assert.throws(() => verifyAcceptanceEvidence(beforeStop.evidence, acceptanceArguments(value, beforeStop)), /exact legacy stop evidence/u);

  const wrongInventory = acceptanceFor(value.inventory, { statement: { inventory_hash: sha256("wrong inventory") } });
  assert.throws(() => verifyAcceptanceEvidence(wrongInventory.evidence, acceptanceArguments(value, wrongInventory)), /does not bind/u);

  const wrongRelease = acceptanceFor(value.inventory, { statement: { root_sha: "c".repeat(40) } });
  assert.throws(() => verifyAcceptanceEvidence(wrongRelease.evidence, acceptanceArguments(value, wrongRelease)), /exact release SHA/u);

  const wrongSoak = acceptanceFor(value.inventory, { statement: { soak_evidence_hash: sha256("wrong soak") } });
  assert.throws(() => verifyAcceptanceEvidence(wrongSoak.evidence, acceptanceArguments(value, wrongSoak)), /exact soak evidence/u);

  const wrongReport = acceptanceFor(value.inventory, { statement: { acceptance_tests_hash: sha256("wrong acceptance report") } });
  assert.throws(() => verifyAcceptanceEvidence(wrongReport.evidence, acceptanceArguments(value, wrongReport)), /exact acceptance report/u);

  const wrongCompletion = acceptanceFor(value.inventory, { statement: { soak_completed_at: value.inventory.created_at - 1 } });
  assert.throws(() => verifyAcceptanceEvidence(wrongCompletion.evidence, acceptanceArguments(value, wrongCompletion)), /exact 24-hour gate/u);

  assert.throws(() => verifyAcceptanceEvidence(value.evidence, acceptanceArguments(value, value, {
    currentRelease: { ...value.currentRelease, platform_sha: "d".repeat(40) },
  })), /does not bind the current release contract/u);

  const tampered = structuredClone(value.evidence);
  tampered.signature = `${tampered.signature[0] === "A" ? "B" : "A"}${tampered.signature.slice(1)}`;
  assert.throws(() => verifyAcceptanceEvidence(tampered, acceptanceArguments(value)), /signature verification failed/u);

  const untrusted = acceptanceFor(value.inventory);
  assert.throws(() => verifyAcceptanceEvidence(untrusted.evidence, acceptanceArguments(value, value, {
    authority: value.authority,
  })), /not signed by the pinned authority/u);

  const privatePair = generateKeyPairSync("ed25519");
  assert.throws(() => validateAcceptanceAuthority({
    schema: ACCEPTANCE_AUTHORITY_SCHEMA,
    key_id: sha256("not trusted"),
    public_key: privatePair.privateKey.export({ type: "pkcs8", format: "pem" }),
  }), /must not contain private key material/u);
});

test("signed readiness verifies exact inventories and performs no deletion", async (t) => {
  const value = await scenario(t);
  const readiness = await verifyRetirementReadiness(readinessArguments(value));
  assert.equal(readiness.status, "ready_for_manual_retirement");
  assert.equal(readiness.deletion_performed, false);
  assert.equal(readiness.inventory_hash, value.inventory.inventory_hash);
  assert.equal(readiness.factory_verified_hash, value.inventory.factory_snapshot_hash);
  assert.match(readiness.readiness_hash, /^sha256:[a-f0-9]{64}$/u);
  assert.deepEqual(value.adapter.removed, []);
});

test("readiness rejects the wrong inventory hash or signature without deletion", async (t) => {
  const wrongHash = await scenario(t);
  await assert.rejects(verifyRetirementReadiness(readinessArguments(wrongHash, { inventoryHash: sha256("different") })), /exact generated inventory hash/u);
  assert.deepEqual(wrongHash.adapter.removed, []);

  const wrongSignature = await scenario(t);
  const tampered = structuredClone(wrongSignature.evidence);
  tampered.signature = `${tampered.signature[0] === "A" ? "B" : "A"}${tampered.signature.slice(1)}`;
  await assert.rejects(verifyRetirementReadiness(readinessArguments(wrongSignature, { acceptance: tampered })), /signature verification failed/u);
  assert.deepEqual(wrongSignature.adapter.removed, []);
});

test("readiness rejects legacy, Factory database, and Factory volume-content drift", async (t) => {
  const legacy = await scenario(t);
  legacy.adapter.mutate("paths", legacy.manifest.legacy.paths[0], { byte_count: 5000 });
  await assert.rejects(verifyRetirementReadiness(readinessArguments(legacy)), /legacy retirement set inventory changed/u);
  assert.deepEqual(legacy.adapter.removed, []);

  const factoryDatabase = await scenario(t);
  factoryDatabase.adapter.mutate("databases", factoryDatabase.manifest.factory_guard.databases[0], { row_count: 18, byte_count: 5000 });
  await assert.rejects(verifyRetirementReadiness(readinessArguments(factoryDatabase)), /Factory inventory changed/u);
  assert.deepEqual(factoryDatabase.adapter.removed, []);

  const factoryVolume = await scenario(t);
  factoryVolume.adapter.mutate("volumes", factoryVolume.manifest.factory_guard.volumes[0], { file_count: 6, byte_count: 9000 });
  await assert.rejects(verifyRetirementReadiness(readinessArguments(factoryVolume)), /Factory inventory changed/u);
  assert.deepEqual(factoryVolume.adapter.removed, []);
});

test("readiness rechecks live Factory separation and reverse dependencies", async (t) => {
  const value = await scenario(t);
  value.adapter.setRelationships("networks", value.manifest.legacy.networks[0], {
    present: true,
    running: false,
    containers: [value.manifest.factory_guard.containers[0].name],
    networks: [],
    volumes: [],
    paths: [],
  });
  await assert.rejects(verifyRetirementReadiness(readinessArguments(value)), /Factory container/u);
  assert.deepEqual(value.adapter.removed, []);
});

test("exclusive JSON outputs are mode 0600 and cannot be overwritten", async (t) => {
  const root = await temporaryRoot("shinrai-retirement-output-");
  t.after(() => rm(root, { recursive: true, force: true }));
  const output = join(root, "nested", "inventory.json");
  await writeExclusiveJson(output, { inventory_hash: sha256("inventory") });
  const metadata = await lstat(output);
  assert.equal(metadata.mode & 0o777, 0o600);
  assert.deepEqual(JSON.parse(await readFile(output, "utf8")), { inventory_hash: sha256("inventory") });
  await assert.rejects(writeExclusiveJson(output, { replaced: true }), /refusing to overwrite/u);

  const destination = join(root, "real-destination");
  const linkedParent = join(root, "linked-parent");
  await mkdir(destination);
  await symlink(destination, linkedParent);
  await assert.rejects(writeExclusiveJson(join(linkedParent, "outside.json"), { unsafe: true }), /symlink component/u);
});

test("retirement gate contains no executable deletion capability and pins its trust authority", async () => {
  const root = resolve(import.meta.dirname, "../..");
  const [library, cli] = await Promise.all([
    readFile(join(root, "ops", "lib", "legacy-core-retirement.mjs"), "utf8"),
    readFile(join(root, "ops", "ws-legacy-core-retirement.mjs"), "utf8"),
  ]);
  assert.doesNotMatch(`${library}\n${cli}`, /docker\s+(?:system|container|volume|network)\s+prune|rm\s+-rf|(?:execFile|spawn)\(\s*["'](?:tar|restic)["']/iu);
  assert.match(library, /^import \{ execFile as execFileCallback \} from "node:child_process";$/mu);
  assert.doesNotMatch(library, /shell\s*:\s*true/iu);
  assert.doesNotMatch(library, /adapter\.remove|dockerCommand\(category\), "rm"|\brm\(/u);
  assert.doesNotMatch(cli, /\bexecute\b|--execute|receipt/iu);
  assert.match(library, /status: "ready_for_manual_retirement"/u);
  assert.match(library, /deletion_performed: false/u);
  assert.equal(ACCEPTANCE_AUTHORITY_PATH, "/etc/shinrai/legacy-retirement-acceptance-authority.json");
  assert.match(cli, /metadata\.uid === 0 && \(metadata\.mode & 0o022\) === 0/u);
});

test("the WS retirement manifest is exact, Factory-guarded, and accepted by the production validator", async () => {
  const root = resolve(import.meta.dirname, "../..");
  const targets = JSON.parse(await readFile(join(root, "deploy", "shinrai-design", "legacy-retirement-targets.ws.json"), "utf8"));
  const manifest = validateTargetManifest(targets);
  assert.deepEqual(manifest.products, ["corporate", "education"]);
  assert.equal(manifest.legacy.databases.length, 26);
  assert.equal(manifest.factory_guard.containers.length, 37);
  assert.equal(manifest.factory_guard.volumes.length, 24);
  assert.equal(manifest.factory_guard.networks.length, 14);
  assert.ok(manifest.legacy.containers.every((target) => !target.name.toLowerCase().includes("factory")));
});
