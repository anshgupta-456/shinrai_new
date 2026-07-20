#!/usr/bin/env node
import { constants } from "node:fs";
import { lstat, open } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import {
  ACCEPTANCE_AUTHORITY_PATH,
  REQUIRED_PRODUCTS,
  buildRetirementInventory,
  createRealRetirementAdapter,
  verifyRetirementReadiness,
  writeExclusiveJson,
} from "./lib/legacy-core-retirement.mjs";
import { legacyStoppedAtFromDocker, releaseContractFromWorkspace } from "./lib/shinrai-design-soak.mjs";
import { defaultDockerState } from "./ws-legacy-core-retirement-preflight.mjs";

const WORKSPACE_ROOT = resolve(fileURLToPath(new URL("..", import.meta.url)));

function invariant(condition, message) {
  if (!condition) throw new Error(message);
}

function exactOptions(options, expected, command) {
  const actual = Object.keys(options).sort();
  const wanted = expected.map((name) => `--${name}`).sort();
  invariant(actual.length === wanted.length && actual.every((name, index) => name === wanted[index]), `${command} options must be exactly: ${wanted.join(", ")}`);
}

function optionsFrom(tokens) {
  invariant(tokens.length % 2 === 0, "every retirement option requires one explicit value");
  const options = {};
  for (let index = 0; index < tokens.length; index += 2) {
    const name = tokens[index];
    invariant(/^--[a-z][a-z-]*$/u.test(name), `invalid retirement option: ${name}`);
    invariant(!Object.hasOwn(options, name), `duplicate retirement option: ${name}`);
    options[name] = tokens[index + 1];
  }
  return options;
}

export function parseRetirementCli(argv) {
  const [command, ...tokens] = argv;
  invariant(command === "inventory" || command === "verify", "usage: ws-legacy-core-retirement.mjs {inventory|verify} [exact options]");
  const options = optionsFrom(tokens);
  if (command === "inventory") exactOptions(options, ["products", "targets", "output"], command);
  else exactOptions(options, [
    "products", "targets", "inventory", "inventory-hash", "acceptance", "soak", "output",
  ], command);
  invariant(options["--products"] === REQUIRED_PRODUCTS.join(","), "--products must be exactly corporate,education");
  return Object.freeze({ command, options: Object.freeze(options) });
}

async function boundedRegularFile(path, label, maximumBytes) {
  let handle;
  try {
    handle = await open(path, constants.O_RDONLY | (constants.O_NOFOLLOW ?? 0));
  } catch (error) {
    if (error?.code === "ELOOP") throw new Error(`${label} must not be a symlink`);
    throw error;
  }
  try {
    const metadata = await handle.stat();
    invariant(metadata.isFile() && metadata.size > 0 && metadata.size <= maximumBytes, `${label} file size is invalid`);
    const bytes = Buffer.alloc(metadata.size);
    let offset = 0;
    while (offset < bytes.length) {
      const result = await handle.read(bytes, offset, bytes.length - offset, offset);
      invariant(result.bytesRead > 0, `${label} changed while it was read`);
      offset += result.bytesRead;
    }
    const after = await handle.stat();
    invariant(after.size === metadata.size, `${label} changed while it was read`);
    return bytes;
  } finally {
    await handle.close();
  }
}

async function jsonFile(path, label) {
  const bytes = await boundedRegularFile(path, label, 4 * 1024 * 1024);
  let value;
  try { value = JSON.parse(bytes.toString("utf8")); } catch { throw new Error(`${label} is not valid JSON`); }
  return value;
}

export async function trustedAcceptanceAuthority() {
  let current = dirname(ACCEPTANCE_AUTHORITY_PATH);
  while (true) {
    const metadata = await lstat(current);
    invariant(!metadata.isSymbolicLink() && metadata.isDirectory(), `acceptance authority parent is unsafe: ${current}`);
    invariant(metadata.uid === 0 && (metadata.mode & 0o022) === 0, `acceptance authority parent is not root-controlled: ${current}`);
    const parent = dirname(current);
    if (parent === current) break;
    current = parent;
  }
  const metadata = await lstat(ACCEPTANCE_AUTHORITY_PATH);
  invariant(!metadata.isSymbolicLink() && metadata.isFile(), "acceptance authority must be one regular file");
  invariant(metadata.uid === 0 && (metadata.mode & 0o022) === 0 && metadata.nlink === 1, "acceptance authority file is not root-controlled");
  return jsonFile(ACCEPTANCE_AUTHORITY_PATH, "retirement acceptance authority");
}

export async function main(argv = process.argv.slice(2), { adapter = createRealRetirementAdapter() } = {}) {
  const parsed = parseRetirementCli(argv);
  const targets = await jsonFile(parsed.options["--targets"], "retirement targets");
  if (parsed.command === "inventory") {
    const inventory = await buildRetirementInventory({ targets, adapter });
    await writeExclusiveJson(parsed.options["--output"], inventory);
    process.stdout.write(`${JSON.stringify({
      mode: "inventory",
      products: REQUIRED_PRODUCTS,
      output: parsed.options["--output"],
      inventory_hash: inventory.inventory_hash,
      legacy_snapshot_hash: inventory.legacy_snapshot_hash,
      factory_snapshot_hash: inventory.factory_snapshot_hash,
    })}\n`);
    return inventory;
  }

  const [inventory, acceptance, soakEvidence, authority, currentRelease, docker] = await Promise.all([
    jsonFile(parsed.options["--inventory"], "retirement inventory"),
    jsonFile(parsed.options["--acceptance"], "retirement acceptance evidence"),
    jsonFile(parsed.options["--soak"], "retirement soak evidence"),
    trustedAcceptanceAuthority(),
    releaseContractFromWorkspace(WORKSPACE_ROOT, { requireClean: true }),
    defaultDockerState(),
  ]);
  const legacyStoppedAt = legacyStoppedAtFromDocker(docker);
  const readiness = await verifyRetirementReadiness({
    targets,
    inventory,
    inventoryHash: parsed.options["--inventory-hash"],
    acceptance,
    acceptanceAuthority: authority,
    soakEvidence,
    currentRelease,
    legacyStoppedAt,
    adapter,
  });
  await writeExclusiveJson(parsed.options["--output"], readiness);
  process.stdout.write(`${JSON.stringify({
    mode: "verify",
    products: REQUIRED_PRODUCTS,
    output: parsed.options["--output"],
    readiness_hash: readiness.readiness_hash,
    factory_verified_hash: readiness.factory_verified_hash,
    deletion_performed: false,
  })}\n`);
  return readiness;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main().catch((error) => {
    process.stderr.write(`[shinrai-legacy-retirement] ERROR: ${error instanceof Error ? error.message : String(error)}\n`);
    process.exitCode = 1;
  });
}
