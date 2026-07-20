#!/usr/bin/env node
import { execFile as execFileCallback } from "node:child_process";
import { constants } from "node:fs";
import { lstat, open, opendir, readlink, rmdir, unlink } from "node:fs/promises";
import { promisify } from "node:util";
import { resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import {
  READINESS_SCHEMA,
  REQUIRED_PRODUCTS,
  canonicalJson,
  createRealRetirementAdapter,
  sha256,
  validateInventory,
  validateTargetManifest,
  verifyFactoryRetirementGuard,
  verifyPostRetirementState,
  verifyRetirementReadiness,
  writeExclusiveJson,
} from "./lib/legacy-core-retirement.mjs";
import { legacyStoppedAtFromDocker, releaseContractFromWorkspace } from "./lib/shinrai-design-soak.mjs";
import { defaultDockerState } from "./ws-legacy-core-retirement-preflight.mjs";
import { trustedAcceptanceAuthority } from "./ws-legacy-core-retirement.mjs";

const execFile = promisify(execFileCallback);
const WORKSPACE_ROOT = resolve(fileURLToPath(new URL("..", import.meta.url)));
const RECEIPT_SCHEMA = "shinrai.legacy-core-retirement-delete-receipt.v2";
const CONFIRMATION = "DELETE_LEGACY_CORPORATE_EDUCATION";
const FILE_CATEGORIES = new Set(["paths", "databases", "credentials"]);
const DELETE_ORDER = Object.freeze(["containers", "credentials", "databases", "paths", "volumes", "networks"]);

function invariant(condition, message) {
  if (!condition) throw new Error(message);
}

function exactKeys(value, expected, label) {
  invariant(value !== null && typeof value === "object" && !Array.isArray(value), `${label} must be an object`);
  const actual = Object.keys(value).sort();
  const wanted = [...expected].sort();
  invariant(actual.length === wanted.length && actual.every((key, index) => key === wanted[index]), `${label} fields are invalid`);
}

function parseArgs(argv) {
  const [command, ...tokens] = argv;
  invariant(command === "execute", `usage: ws-legacy-core-retirement-execute.mjs execute --products corporate,education --targets PATH --inventory PATH --inventory-hash SHA --soak PATH --acceptance PATH --readiness PATH --output PATH --confirm ${CONFIRMATION}`);
  invariant(tokens.length % 2 === 0, "every retirement execute option requires one value");
  const options = {};
  for (let index = 0; index < tokens.length; index += 2) {
    const key = tokens[index];
    invariant(/^--[a-z][a-z-]*$/u.test(key), `invalid retirement execute option: ${key}`);
    invariant(!Object.hasOwn(options, key), `duplicate retirement execute option: ${key}`);
    options[key] = tokens[index + 1];
  }
  const expected = ["--acceptance", "--confirm", "--inventory", "--inventory-hash", "--output", "--products", "--readiness", "--soak", "--targets"];
  const actual = Object.keys(options).sort();
  invariant(actual.length === expected.length && actual.every((key, index) => key === expected[index]), `execute options must be exactly: ${expected.join(", ")}`);
  invariant(options["--products"] === REQUIRED_PRODUCTS.join(","), "--products must be exactly corporate,education");
  invariant(options["--confirm"] === CONFIRMATION, `execute requires --confirm ${CONFIRMATION}`);
  invariant(/^sha256:[a-f0-9]{64}$/u.test(options["--inventory-hash"]), "--inventory-hash is invalid");
  for (const key of ["--targets", "--inventory", "--soak", "--acceptance", "--readiness", "--output"]) {
    invariant(typeof options[key] === "string" && options[key].startsWith("/"), `${key} must be an absolute path`);
  }
  return options;
}

async function jsonFile(path, label) {
  let handle;
  try {
    handle = await open(path, constants.O_RDONLY | (constants.O_NOFOLLOW ?? 0));
  } catch (error) {
    if (error?.code === "ELOOP") throw new Error(`${label} must not be a symlink`);
    throw error;
  }
  try {
    const metadata = await handle.stat();
    invariant(metadata.isFile() && metadata.size > 0 && metadata.size <= 8 * 1024 * 1024, `${label} size is invalid`);
    return JSON.parse(await handle.readFile("utf8"));
  } finally {
    await handle.close();
  }
}

function iso(seconds) {
  return Number.isSafeInteger(seconds) ? new Date(seconds * 1000).toISOString().replace(".000Z", "Z") : null;
}

function pathsLookFactory(value) {
  return JSON.stringify(value).toLowerCase().includes("factory");
}

function validateReadinessArtifact(readiness, { inventory, targetsHash, acceptance, soakEvidence, currentRelease }) {
  exactKeys(readiness, [
    "schema", "products", "status", "deletion_performed", "verified_at", "inventory_hash", "targets_hash",
    "acceptance_statement_hash", "soak_evidence_hash", "public_url", "root_sha", "platform_sha", "model_alias",
    "model_artifact_digest", "acceptance_tests_hash", "legacy_verified_hash", "factory_verified_hash", "readiness_hash",
  ], "retirement readiness");
  invariant(readiness?.schema === READINESS_SCHEMA, "readiness schema is unsupported");
  invariant(readiness.status === "ready_for_manual_retirement", "readiness is not ready for manual retirement");
  invariant(readiness.deletion_performed === false, "readiness must be pre-deletion");
  invariant(Array.isArray(readiness.products) && readiness.products.join(",") === REQUIRED_PRODUCTS.join(","), "readiness products are invalid");
  invariant(readiness.inventory_hash === inventory.inventory_hash, "readiness does not bind the exact inventory");
  invariant(readiness.targets_hash === targetsHash, "readiness does not bind the exact targets");
  invariant(readiness.acceptance_statement_hash === acceptance.statement_hash, "readiness does not bind the exact signed acceptance");
  invariant(readiness.soak_evidence_hash === soakEvidence.evidence_hash, "readiness does not bind the exact soak evidence");
  invariant(readiness.public_url === soakEvidence.public_url, "readiness does not bind the accepted public URL");
  invariant(readiness.root_sha === currentRelease.root_sha && readiness.platform_sha === currentRelease.platform_sha, "readiness does not bind the current release SHA");
  invariant(readiness.model_alias === currentRelease.model_alias && readiness.model_artifact_digest === currentRelease.model_artifact_digest, "readiness does not bind the current model contract");
  invariant(readiness.acceptance_tests_hash === soakEvidence.acceptance_tests_hash, "readiness does not bind the exact acceptance report");
  invariant(Number.isSafeInteger(readiness.verified_at) && readiness.verified_at >= acceptance.statement.accepted_at, "readiness verification time is invalid");
  invariant(readiness.legacy_verified_hash === inventory.legacy_snapshot_hash, "readiness legacy snapshot hash mismatch");
  invariant(readiness.factory_verified_hash === inventory.factory_snapshot_hash, "readiness Factory snapshot hash mismatch");
  const { readiness_hash: supplied, ...body } = readiness;
  invariant(/^sha256:[a-f0-9]{64}$/u.test(supplied) && supplied === sha256(canonicalJson(body)), "readiness hash mismatch");
  return readiness;
}

async function removeTreeNoFollow(path) {
  let metadata;
  try { metadata = await lstat(path); } catch (error) {
    if (error?.code === "ENOENT") return false;
    throw error;
  }
  if (metadata.isSymbolicLink()) {
    await readlink(path);
    await unlink(path);
    return true;
  }
  if (metadata.isFile()) {
    await unlink(path);
    return true;
  }
  invariant(metadata.isDirectory(), `refusing to remove non-regular path: ${path}`);
  const directory = await opendir(path);
  try {
    for await (const entry of directory) await removeTreeNoFollow(`${path}/${entry.name}`);
  } finally {
    await directory.close().catch(() => {});
  }
  await rmdir(path);
  return true;
}

async function removeFilesystemResource(category, path) {
  if (category !== "databases") return removeTreeNoFollow(path);
  let removed = false;
  for (const candidate of [path, `${path}-wal`, `${path}-shm`]) {
    removed = await removeTreeNoFollow(candidate) || removed;
  }
  return removed;
}

async function dockerRemove(category, name) {
  const command = category === "containers" ? "container" : category === "volumes" ? "volume" : "network";
  const args = [command, "rm", name];
  if (category === "containers") args.splice(2, 0, "--force");
  try {
    await execFile("docker", args, { encoding: "utf8", maxBuffer: 1024 * 1024 });
    return true;
  } catch (error) {
    const message = `${error?.stderr ?? ""}\n${error?.message ?? ""}`;
    if (/no such (?:container|volume|network|object)|not found/iu.test(message)) return false;
    throw error;
  }
}

function createRealExecutionAdapter() {
  const base = createRealRetirementAdapter();
  return Object.freeze({
    ...base,
    async remove(category, target) {
      if (FILE_CATEGORIES.has(category)) return removeFilesystemResource(category, target.path);
      return dockerRemove(category, target.name);
    },
  });
}

async function executeLegacyRetirement({
  targets,
  inventory: inventoryValue,
  inventoryHash,
  acceptance,
  acceptanceAuthority,
  soakEvidence,
  currentRelease,
  legacyStoppedAt,
  readiness,
  adapter,
  confirm,
  now = () => Math.floor(Date.now() / 1000),
} = {}) {
  invariant(confirm === CONFIRMATION, `execute requires confirmation ${CONFIRMATION}`);
  const manifest = validateTargetManifest(targets);
  invariant(!pathsLookFactory(manifest.legacy), "legacy deletion manifest contains Factory spelling");
  const inventory = validateInventory(inventoryValue);
  invariant(inventoryHash === inventory.inventory_hash, "exact generated inventory hash is required");
  const targetsHash = sha256(canonicalJson(manifest));
  invariant(inventory.targets_hash === targetsHash, "inventory targets differ from the deletion allowlist");
  validateReadinessArtifact(readiness, { inventory, targetsHash, acceptance, soakEvidence, currentRelease });
  invariant(adapter && typeof adapter.snapshot === "function" && typeof adapter.relationships === "function" && typeof adapter.remove === "function", "retirement execution adapter is invalid");

  const freshReadiness = await verifyRetirementReadiness({
    targets,
    inventory,
    inventoryHash,
    acceptance,
    acceptanceAuthority,
    soakEvidence,
    currentRelease,
    legacyStoppedAt,
    adapter,
    now,
  });

  const removed = [];
  for (const category of DELETE_ORDER) {
    for (const target of manifest.legacy[category]) {
      invariant(!pathsLookFactory(target), `refusing to remove Factory-like target: ${target.path ?? target.name}`);
      await verifyFactoryRetirementGuard({ targets: manifest, inventory, adapter });
      await adapter.remove(category, target);
      const after = await adapter.snapshot(category, target);
      invariant(after.present === false, `retired resource still present after deletion: ${target.path ?? target.name}`);
      await verifyFactoryRetirementGuard({ targets: manifest, inventory, adapter });
      removed.push({
        category,
        product: target.product,
        role: target.role,
        locator: target.path ?? target.name,
      });
    }
  }

  const postRetirement = await verifyPostRetirementState({ targets, inventory, adapter });
  const deletedAt = now();
  const body = {
    schema: RECEIPT_SCHEMA,
    products: REQUIRED_PRODUCTS,
    deletion_performed: true,
    deleted_at: deletedAt,
    deleted_at_iso: iso(deletedAt),
    inventory_hash: inventory.inventory_hash,
    acceptance_statement_hash: acceptance.statement_hash,
    soak_evidence_hash: soakEvidence.evidence_hash,
    public_url: soakEvidence.public_url,
    root_sha: currentRelease.root_sha,
    platform_sha: currentRelease.platform_sha,
    model_alias: currentRelease.model_alias,
    model_artifact_digest: currentRelease.model_artifact_digest,
    acceptance_tests_hash: soakEvidence.acceptance_tests_hash,
    readiness_hash: readiness.readiness_hash,
    fresh_readiness_hash: freshReadiness.readiness_hash,
    legacy_absent_hash: postRetirement.legacy_absent_hash,
    factory_unchanged_hash: postRetirement.factory_unchanged_hash,
    removed,
  };
  return Object.freeze({ ...body, receipt_hash: sha256(canonicalJson(body)) });
}

export { executeLegacyRetirement, createRealExecutionAdapter, RECEIPT_SCHEMA, CONFIRMATION };

export async function main(argv = process.argv.slice(2)) {
  const options = parseArgs(argv);
  const [targets, inventory, soakEvidence, acceptance, readiness, acceptanceAuthority, currentRelease, docker] = await Promise.all([
    jsonFile(options["--targets"], "retirement targets"),
    jsonFile(options["--inventory"], "retirement inventory"),
    jsonFile(options["--soak"], "retirement soak evidence"),
    jsonFile(options["--acceptance"], "retirement acceptance"),
    jsonFile(options["--readiness"], "retirement readiness"),
    trustedAcceptanceAuthority(),
    releaseContractFromWorkspace(WORKSPACE_ROOT, { requireClean: true }),
    defaultDockerState(),
  ]);
  const legacyStoppedAt = legacyStoppedAtFromDocker(docker);
  const receipt = await executeLegacyRetirement({
    targets,
    inventory,
    inventoryHash: options["--inventory-hash"],
    acceptance,
    acceptanceAuthority,
    soakEvidence,
    currentRelease,
    legacyStoppedAt,
    readiness,
    adapter: createRealExecutionAdapter(),
    confirm: options["--confirm"],
  });
  await writeExclusiveJson(options["--output"], receipt);
  process.stdout.write(`${JSON.stringify({
    mode: "execute",
    products: REQUIRED_PRODUCTS,
    output: options["--output"],
    deletion_performed: true,
    removed: receipt.removed.length,
    receipt_hash: receipt.receipt_hash,
  })}\n`);
  return receipt;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main().catch((error) => {
    process.stderr.write(`[shinrai-legacy-retirement-execute] ERROR: ${error instanceof Error ? error.message : String(error)}\n`);
    process.exitCode = 1;
  });
}
