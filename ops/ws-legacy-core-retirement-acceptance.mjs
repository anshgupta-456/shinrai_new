#!/usr/bin/env node
import { constants } from "node:fs";
import { open } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import {
  ACCEPTANCE_SCHEMA,
  MINIMUM_SOAK_SECONDS,
  REQUIRED_PRODUCTS,
  acceptanceSigningBytes,
  canonicalJson,
  sha256,
  validateAcceptanceAuthority,
  validateInventory,
  validateRetirementSoakEvidence,
  validateTargetManifest,
  verifyAcceptanceEvidence,
  writeExclusiveJson,
} from "./lib/legacy-core-retirement.mjs";
import { legacyStoppedAtFromDocker, releaseContractFromWorkspace } from "./lib/shinrai-design-soak.mjs";
import { defaultDockerState } from "./ws-legacy-core-retirement-preflight.mjs";
import { trustedAcceptanceAuthority } from "./ws-legacy-core-retirement.mjs";

export const ACCEPTANCE_REQUEST_SCHEMA = "shinrai.legacy-retirement-acceptance-request.v1";

const WORKSPACE_ROOT = resolve(fileURLToPath(new URL("..", import.meta.url)));
const DIGEST = /^sha256:[a-f0-9]{64}$/u;
const SAFE_ID = /^[A-Za-z0-9][A-Za-z0-9._:@/+~-]{0,255}$/u;

function invariant(condition, message) {
  if (!condition) throw new Error(message);
}

function exactKeys(value, expected, label) {
  invariant(value !== null && typeof value === "object" && !Array.isArray(value), `${label} must be an object`);
  const actual = Object.keys(value).sort();
  const wanted = [...expected].sort();
  invariant(actual.length === wanted.length && actual.every((key, index) => key === wanted[index]), `${label} fields are invalid`);
}

function parseOptions(tokens) {
  invariant(tokens.length % 2 === 0, "every acceptance option requires one explicit value");
  const options = {};
  for (let index = 0; index < tokens.length; index += 2) {
    const key = tokens[index];
    invariant(/^--[a-z][a-z-]*$/u.test(key), `invalid acceptance option: ${key}`);
    invariant(!Object.hasOwn(options, key), `duplicate acceptance option: ${key}`);
    options[key] = tokens[index + 1];
  }
  return options;
}

function exactOptions(options, expected, command) {
  const actual = Object.keys(options).sort();
  const wanted = expected.map((name) => `--${name}`).sort();
  invariant(actual.length === wanted.length && actual.every((key, index) => key === wanted[index]), `${command} options must be exactly: ${wanted.join(", ")}`);
}

export function parseAcceptanceCli(argv) {
  const [command, ...tokens] = argv;
  invariant(command === "prepare" || command === "finalize", "usage: ws-legacy-core-retirement-acceptance.mjs {prepare|finalize} [exact options]");
  const options = parseOptions(tokens);
  const shared = ["products", "targets", "inventory", "inventory-hash", "soak", "output"];
  if (command === "prepare") exactOptions(options, [...shared, "accepted-by"], command);
  else exactOptions(options, [...shared, "request", "signature"], command);
  invariant(options["--products"] === REQUIRED_PRODUCTS.join(","), "--products must be exactly corporate,education");
  invariant(DIGEST.test(options["--inventory-hash"]), "--inventory-hash is invalid");
  for (const key of ["--targets", "--inventory", "--soak", "--output", ...(command === "finalize" ? ["--request", "--signature"] : [])]) {
    invariant(typeof options[key] === "string" && options[key].startsWith("/"), `${key} must be an absolute path`);
  }
  if (command === "prepare") invariant(SAFE_ID.test(options["--accepted-by"]), "--accepted-by is invalid");
  return Object.freeze({ command, options: Object.freeze(options) });
}

async function boundedFile(path, label, maximumBytes = 8 * 1024 * 1024) {
  let handle;
  try {
    handle = await open(path, constants.O_RDONLY | (constants.O_NOFOLLOW ?? 0));
  } catch (error) {
    if (error?.code === "ELOOP") throw new Error(`${label} must not be a symlink`);
    throw error;
  }
  try {
    const metadata = await handle.stat();
    invariant(metadata.isFile() && metadata.size > 0 && metadata.size <= maximumBytes, `${label} size is invalid`);
    return handle.readFile();
  } finally {
    await handle.close();
  }
}

async function jsonFile(path, label) {
  const bytes = await boundedFile(path, label);
  try {
    return JSON.parse(bytes.toString("utf8"));
  } catch {
    throw new Error(`${label} is not valid JSON`);
  }
}

function validateInputs({ targets, inventory: inventoryValue, inventoryHash, soakEvidence, currentRelease, legacyStoppedAt, now }) {
  const manifest = validateTargetManifest(targets);
  const inventory = validateInventory(inventoryValue);
  invariant(inventoryHash === inventory.inventory_hash, "exact generated inventory hash is required");
  invariant(inventory.targets_hash === sha256(canonicalJson(manifest)), "inventory targets differ from the deletion allowlist");
  const soak = validateRetirementSoakEvidence(soakEvidence, {
    release: currentRelease,
    legacyStoppedAt,
    now,
  });
  const completesAt = soak.started_at + MINIMUM_SOAK_SECONDS;
  invariant(completesAt <= now, "founder acceptance cannot be prepared before the exact-release soak completes");
  invariant(completesAt <= inventory.created_at, "retirement inventory must be captured after the exact-release soak completes");
  invariant(inventory.created_at <= now, "retirement inventory time is in the future");
  return Object.freeze({ manifest, inventory, soak, completesAt });
}

export function buildAcceptanceRequest({
  targets,
  inventory,
  inventoryHash,
  soakEvidence,
  currentRelease,
  legacyStoppedAt,
  acceptanceAuthority,
  acceptedBy,
  now = Math.floor(Date.now() / 1000),
}) {
  invariant(Number.isSafeInteger(now) && now > 0, "acceptance request time is invalid");
  invariant(typeof acceptedBy === "string" && SAFE_ID.test(acceptedBy), "acceptance signer identity is invalid");
  const trusted = validateAcceptanceAuthority(acceptanceAuthority);
  const validated = validateInputs({ targets, inventory, inventoryHash, soakEvidence, currentRelease, legacyStoppedAt, now });
  const statement = {
    products: REQUIRED_PRODUCTS,
    inventory_hash: validated.inventory.inventory_hash,
    targets_hash: validated.inventory.targets_hash,
    soak_evidence_hash: validated.soak.evidence_hash,
    public_url: validated.soak.public_url,
    root_sha: validated.soak.root_sha,
    platform_sha: validated.soak.platform_sha,
    model_alias: validated.soak.model_alias,
    model_artifact_digest: validated.soak.model_artifact_digest,
    acceptance_tests_hash: validated.soak.acceptance_tests_hash,
    acceptance_key_id: trusted.key_id,
    legacy_stopped_at: validated.soak.legacy_stopped_at,
    soak_started_at: validated.soak.started_at,
    soak_completed_at: validated.completesAt,
    accepted_at: now,
    accepted_by: acceptedBy,
  };
  const signingBytes = acceptanceSigningBytes(statement);
  const body = {
    schema: ACCEPTANCE_REQUEST_SCHEMA,
    acceptance_schema: ACCEPTANCE_SCHEMA,
    authority_key_id: trusted.key_id,
    created_at: now,
    statement,
    statement_hash: sha256(canonicalJson(statement)),
    signing_payload_base64url: signingBytes.toString("base64url"),
    signing_payload_hash: sha256(signingBytes),
  };
  return Object.freeze({ ...body, request_hash: sha256(canonicalJson(body)) });
}

function validateAcceptanceRequest(value) {
  exactKeys(value, [
    "schema", "acceptance_schema", "authority_key_id", "created_at", "statement", "statement_hash",
    "signing_payload_base64url", "signing_payload_hash", "request_hash",
  ], "retirement acceptance request");
  invariant(value.schema === ACCEPTANCE_REQUEST_SCHEMA && value.acceptance_schema === ACCEPTANCE_SCHEMA, "retirement acceptance request schema is unsupported");
  invariant(DIGEST.test(value.authority_key_id) && DIGEST.test(value.statement_hash) && DIGEST.test(value.signing_payload_hash) && DIGEST.test(value.request_hash), "retirement acceptance request digest is invalid");
  invariant(Number.isSafeInteger(value.created_at) && value.created_at > 0, "retirement acceptance request time is invalid");
  invariant(value.statement?.accepted_at === value.created_at, "retirement acceptance request time does not bind the statement");
  invariant(value.statement?.acceptance_key_id === value.authority_key_id, "retirement acceptance request authority mismatch");
  const signingBytes = acceptanceSigningBytes(value.statement);
  invariant(value.statement_hash === sha256(canonicalJson(value.statement)), "retirement acceptance request statement hash mismatch");
  invariant(value.signing_payload_base64url === signingBytes.toString("base64url") && value.signing_payload_hash === sha256(signingBytes), "retirement acceptance signing payload mismatch");
  const { request_hash: supplied, ...body } = value;
  invariant(supplied === sha256(canonicalJson(body)), "retirement acceptance request hash mismatch");
  return Object.freeze(structuredClone(value));
}

export function finalizeAcceptanceRequest({
  request: requestValue,
  signature,
  targets,
  inventory,
  inventoryHash,
  soakEvidence,
  currentRelease,
  legacyStoppedAt,
  acceptanceAuthority,
  now = Math.floor(Date.now() / 1000),
}) {
  const request = validateAcceptanceRequest(requestValue);
  invariant(typeof signature === "string" && /^[A-Za-z0-9_-]{64,256}$/u.test(signature), "detached founder signature is invalid");
  const trusted = validateAcceptanceAuthority(acceptanceAuthority);
  invariant(request.authority_key_id === trusted.key_id && request.statement.acceptance_key_id === trusted.key_id, "acceptance request does not bind the pinned founder authority");
  const validated = validateInputs({
    targets,
    inventory,
    inventoryHash,
    soakEvidence,
    currentRelease,
    legacyStoppedAt,
    now,
  });
  const evidence = {
    schema: ACCEPTANCE_SCHEMA,
    statement: request.statement,
    statement_hash: request.statement_hash,
    signature,
  };
  return verifyAcceptanceEvidence(evidence, {
    authority: acceptanceAuthority,
    inventory: validated.inventory,
    targetsHash: sha256(canonicalJson(validated.manifest)),
    soakEvidence: validated.soak,
    currentRelease,
    legacyStoppedAt,
    now,
  });
}

export async function main(argv = process.argv.slice(2), {
  workspaceRoot = WORKSPACE_ROOT,
  now = () => Math.floor(Date.now() / 1000),
  dockerState = defaultDockerState,
} = {}) {
  const parsed = parseAcceptanceCli(argv);
  const common = await Promise.all([
    jsonFile(parsed.options["--targets"], "retirement targets"),
    jsonFile(parsed.options["--inventory"], "retirement inventory"),
    jsonFile(parsed.options["--soak"], "retirement soak evidence"),
    releaseContractFromWorkspace(workspaceRoot, { requireClean: true }),
    dockerState(),
    trustedAcceptanceAuthority(),
  ]);
  const [targets, inventory, soakEvidence, currentRelease, docker, acceptanceAuthority] = common;
  const legacyStoppedAt = legacyStoppedAtFromDocker(docker);
  const current = now();
  if (parsed.command === "prepare") {
    const request = buildAcceptanceRequest({
      targets,
      inventory,
      inventoryHash: parsed.options["--inventory-hash"],
      soakEvidence,
      currentRelease,
      legacyStoppedAt,
      acceptanceAuthority,
      acceptedBy: parsed.options["--accepted-by"],
      now: current,
    });
    await writeExclusiveJson(parsed.options["--output"], request);
    process.stdout.write(`${JSON.stringify({ mode: "prepare", output: parsed.options["--output"], request_hash: request.request_hash, statement_hash: request.statement_hash, signing_payload_hash: request.signing_payload_hash, deletion_performed: false })}\n`);
    return request;
  }
  const [request, signatureBytes] = await Promise.all([
    jsonFile(parsed.options["--request"], "retirement acceptance request"),
    boundedFile(parsed.options["--signature"], "detached founder signature", 1024),
  ]);
  const evidence = finalizeAcceptanceRequest({
    request,
    signature: signatureBytes.toString("utf8").trim(),
    targets,
    inventory,
    inventoryHash: parsed.options["--inventory-hash"],
    soakEvidence,
    currentRelease,
    legacyStoppedAt,
    acceptanceAuthority,
    now: current,
  });
  await writeExclusiveJson(parsed.options["--output"], evidence);
  process.stdout.write(`${JSON.stringify({ mode: "finalize", output: parsed.options["--output"], statement_hash: evidence.statement_hash, authority_key_id: evidence.statement.acceptance_key_id, deletion_performed: false })}\n`);
  return evidence;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main().catch((error) => {
    process.stderr.write(`[shinrai-legacy-retirement-acceptance] ERROR: ${error instanceof Error ? error.message : String(error)}\n`);
    process.exitCode = 1;
  });
}
