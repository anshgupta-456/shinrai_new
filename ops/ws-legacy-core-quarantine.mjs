#!/usr/bin/env node
import { constants } from "node:fs";
import { lstat, mkdir, open, opendir, rename } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { pathToFileURL } from "node:url";
import {
  analyzeLegacyRetirementPreflight,
  defaultDockerState,
  defaultPathState,
  defaultSoakEvidence,
  DEFAULT_DIRECT_LEGACY_PATHS,
  DEFAULT_LEGACY_BOUNDARY_ROOT,
} from "./ws-legacy-core-retirement-preflight.mjs";
import { canonicalJson, sha256, writeExclusiveJson } from "./lib/legacy-core-retirement.mjs";
import { releaseContractFromWorkspace } from "./lib/shinrai-design-soak.mjs";

const PLAN_SCHEMA = "shinrai.legacy-core-quarantine-plan.v1";
const RECEIPT_SCHEMA = "shinrai.legacy-core-quarantine-receipt.v1";
const CONFIRMATION = "QUARANTINE_LEGACY_CORE_PATHS";
const MAX_SCAN_ENTRIES = 500_000;

function invariant(condition, message) {
  if (!condition) throw new Error(message);
}

function parseArgs(argv) {
  const [command, ...tokens] = argv;
  invariant(command === "plan" || command === "apply", `usage: ws-legacy-core-quarantine.mjs plan --output PATH | apply --plan PATH --receipt PATH --confirm ${CONFIRMATION}`);
  invariant(tokens.length % 2 === 0, "every quarantine option requires one value");
  const options = {};
  for (let index = 0; index < tokens.length; index += 2) {
    const key = tokens[index];
    invariant(/^--[a-z][a-z-]*$/u.test(key), `invalid quarantine option: ${key}`);
    invariant(!Object.hasOwn(options, key), `duplicate quarantine option: ${key}`);
    options[key] = tokens[index + 1];
  }
  const actual = Object.keys(options).sort();
  const expected = command === "plan" ? ["--output"] : ["--confirm", "--plan", "--receipt"];
  invariant(actual.length === expected.length && actual.every((key, index) => key === expected[index]), `${command} options must be exactly: ${expected.join(", ")}`);
  if (command === "apply") invariant(options["--confirm"] === CONFIRMATION, `apply requires --confirm ${CONFIRMATION}`);
  for (const key of Object.keys(options).filter((name) => name !== "--confirm")) {
    invariant(typeof options[key] === "string" && options[key].startsWith("/"), `${key} must be an absolute path`);
  }
  return { command, options };
}

function iso(seconds) {
  return Number.isSafeInteger(seconds) ? new Date(seconds * 1000).toISOString().replace(".000Z", "Z") : null;
}

function pathIsInside(parent, child) {
  const parentPath = resolve(parent);
  const childPath = resolve(child);
  return childPath === parentPath || childPath.startsWith(`${parentPath}/`);
}

function pathLooksFactory(path) {
  return resolve(path).split("/").some((segment) => segment.toLowerCase().includes("factory"));
}

function identityFromMetadata(metadata) {
  return Object.freeze({
    dev: metadata.dev,
    ino: metadata.ino,
    mode: metadata.mode,
    uid: metadata.uid,
    gid: metadata.gid,
    size: metadata.size,
    mtime_ms: Math.trunc(metadata.mtimeMs),
    type: metadata.isDirectory() ? "directory" : metadata.isFile() ? "file" : metadata.isSymbolicLink() ? "symlink" : "other",
  });
}

async function lstatIfPresent(path) {
  try {
    return await lstat(path);
  } catch (error) {
    if (error?.code === "ENOENT") return undefined;
    throw error;
  }
}

function sameIdentity(left, right) {
  return ["dev", "ino", "mode", "uid", "gid", "size", "mtime_ms", "type"].every((key) => left?.[key] === right?.[key]);
}

async function scanSymlinks(path, metadata, state = { entries: 0, symlink_count: 0 }) {
  state.entries += 1;
  invariant(state.entries <= MAX_SCAN_ENTRIES, `quarantine scan exceeded ${MAX_SCAN_ENTRIES} entries`);
  if (metadata.isSymbolicLink()) {
    state.symlink_count += 1;
    return state;
  }
  if (!metadata.isDirectory()) return state;
  const directory = await opendir(path);
  try {
    for await (const entry of directory) {
      const childPath = resolve(path, entry.name);
      const childMetadata = await lstat(childPath);
      await scanSymlinks(childPath, childMetadata, state);
    }
  } finally {
    await directory.close().catch(() => {});
  }
  return state;
}

function applyBlockersFor(preflight) {
  return preflight.blockers.filter((blocker) => !blocker.startsWith("legacy file path is outside explicit legacy boundary: "));
}

async function createLegacyQuarantinePlan({
  preflight,
  now = Math.floor(Date.now() / 1000),
  legacyBoundaryRoot = preflight?.legacy_boundary_root ?? DEFAULT_LEGACY_BOUNDARY_ROOT,
} = {}) {
  invariant(preflight?.schema === "shinrai.legacy-retirement-preflight.v1", "preflight report is required");
  const applyBlockers = applyBlockersFor(preflight);
  const moves = [];
  const destinations = new Set();
  const blockers = [...applyBlockers];
  for (const finding of preflight.legacy_paths_requiring_quarantine ?? []) {
    if (!finding.suggested_quarantine_path) continue;
    const source = resolve(finding.path);
    const destination = resolve(finding.suggested_quarantine_path);
    invariant(!destinations.has(destination), `duplicate quarantine destination: ${destination}`);
    destinations.add(destination);
    const sourceMetadata = await lstatIfPresent(source);
    const destinationMetadata = await lstatIfPresent(destination);
    const sourceIdentity = sourceMetadata ? identityFromMetadata(sourceMetadata) : null;
    const scan = sourceMetadata ? await scanSymlinks(source, sourceMetadata) : { entries: 0, symlink_count: 0 };
    const move = {
      product: finding.product,
      role: finding.role,
      source,
      destination,
      source_present: Boolean(sourceMetadata),
      source_identity: sourceIdentity,
      source_entry_count: scan.entries,
      contains_symlinks: scan.symlink_count > 0,
      symlink_count: scan.symlink_count,
      destination_present: Boolean(destinationMetadata),
      final_retirement_requires_symlink_aware_inventory: scan.symlink_count > 0,
    };
    moves.push(move);
    if (!sourceMetadata) blockers.push(`quarantine source disappeared: ${source}`);
    if (sourceIdentity?.type === "symlink") blockers.push(`quarantine source is a symlink: ${source}`);
    if (sourceIdentity && !["directory", "file"].includes(sourceIdentity.type)) blockers.push(`quarantine source type is unsupported: ${source}`);
    if (destinationMetadata) blockers.push(`quarantine destination already exists: ${destination}`);
    if (!pathIsInside(legacyBoundaryRoot, destination)) blockers.push(`quarantine destination escapes legacy boundary: ${destination}`);
    if (pathLooksFactory(source) || pathLooksFactory(destination)) blockers.push(`quarantine move touches Factory spelling: ${source} -> ${destination}`);
  }
  const body = {
    schema: PLAN_SCHEMA,
    generated_at: now,
    generated_at_iso: iso(now),
    status: blockers.length === 0 ? "ready_to_apply" : "blocked",
    deletion_performed: false,
    quarantine_performed: false,
    legacy_boundary_root: legacyBoundaryRoot,
    preflight: {
      status: preflight.status,
      generated_at: preflight.generated_at,
      generated_at_iso: preflight.generated_at_iso,
      soak: preflight.soak,
      blocker_count: preflight.blockers.length,
      apply_blockers: applyBlockers,
    },
    retained_shared_operational_paths: preflight.retained_shared_operational_paths ?? [],
    moves,
    blockers,
  };
  return Object.freeze({ ...body, plan_hash: sha256(canonicalJson(body)) });
}

async function readJsonFile(path, label) {
  let handle;
  try {
    handle = await open(path, constants.O_RDONLY | (constants.O_NOFOLLOW ?? 0));
  } catch (error) {
    if (error?.code === "ELOOP") throw new Error(`${label} must not be a symlink`);
    throw error;
  }
  try {
    const bytes = await handle.readFile("utf8");
    return JSON.parse(bytes);
  } finally {
    await handle.close();
  }
}

function validatePlan(plan) {
  invariant(plan?.schema === PLAN_SCHEMA, "quarantine plan schema is unsupported");
  invariant(plan.status === "ready_to_apply" || plan.status === "blocked", "quarantine plan status is invalid");
  invariant(plan.deletion_performed === false && plan.quarantine_performed === false, "quarantine plan must be non-mutating");
  invariant(Array.isArray(plan.moves), "quarantine plan moves are invalid");
  invariant(Array.isArray(plan.blockers), "quarantine plan blockers are invalid");
  invariant(/^sha256:[a-f0-9]{64}$/u.test(plan.plan_hash), "quarantine plan hash is invalid");
  return plan;
}

function planBodyForHash(plan) {
  const { plan_hash: _planHash, ...body } = plan;
  return body;
}

async function applyLegacyQuarantinePlan({ plan, receiptPath, confirm, now = Math.floor(Date.now() / 1000) }) {
  validatePlan(plan);
  invariant(confirm === CONFIRMATION, `apply requires confirmation ${CONFIRMATION}`);
  invariant(plan.plan_hash === sha256(canonicalJson(planBodyForHash(plan))), "quarantine plan hash mismatch");
  invariant(plan.status === "ready_to_apply" && plan.blockers.length === 0, "quarantine plan is not ready to apply");
  invariant(plan.moves.length > 0, "quarantine plan contains no moves");

  for (const move of plan.moves) {
    invariant(!pathLooksFactory(move.source) && !pathLooksFactory(move.destination), "quarantine move touches Factory spelling");
    invariant(pathIsInside(plan.legacy_boundary_root, move.destination), `quarantine destination escapes legacy boundary: ${move.destination}`);
    const sourceMetadata = await lstatIfPresent(move.source);
    invariant(sourceMetadata, `quarantine source is missing: ${move.source}`);
    const sourceIdentity = identityFromMetadata(sourceMetadata);
    invariant(sameIdentity(sourceIdentity, move.source_identity), `quarantine source changed after plan: ${move.source}`);
    const destinationMetadata = await lstatIfPresent(move.destination);
    invariant(!destinationMetadata, `quarantine destination already exists: ${move.destination}`);
  }

  const moved = [];
  for (const move of plan.moves) {
    await mkdir(dirname(move.destination), { recursive: true, mode: 0o700 });
    const destinationMetadata = await lstatIfPresent(move.destination);
    invariant(!destinationMetadata, `quarantine destination appeared before move: ${move.destination}`);
    await rename(move.source, move.destination);
    moved.push({
      product: move.product,
      role: move.role,
      source: move.source,
      destination: move.destination,
      source_identity: move.source_identity,
      contains_symlinks: move.contains_symlinks,
      final_retirement_requires_symlink_aware_inventory: move.final_retirement_requires_symlink_aware_inventory,
    });
  }

  const body = {
    schema: RECEIPT_SCHEMA,
    generated_at: now,
    generated_at_iso: iso(now),
    deletion_performed: false,
    quarantine_performed: true,
    plan_hash: plan.plan_hash,
    moved,
  };
  const receipt = Object.freeze({ ...body, receipt_hash: sha256(canonicalJson(body)) });
  await writeExclusiveJson(receiptPath, receipt);
  return receipt;
}

export { createLegacyQuarantinePlan, applyLegacyQuarantinePlan, PLAN_SCHEMA, RECEIPT_SCHEMA, CONFIRMATION };

export async function main(argv = process.argv.slice(2)) {
  const { command, options } = parseArgs(argv);
  if (command === "plan") {
    const workspaceRoot = resolve(import.meta.dirname, "..");
    const [docker, pathState, soakEvidence, currentRelease] = await Promise.all([
      defaultDockerState(),
      defaultPathState(),
      defaultSoakEvidence(),
      releaseContractFromWorkspace(workspaceRoot, { requireClean: true }),
    ]);
    const preflight = analyzeLegacyRetirementPreflight({ docker, pathState, soakEvidence, currentRelease });
    const plan = await createLegacyQuarantinePlan({ preflight });
    await writeExclusiveJson(options["--output"], plan);
    process.stdout.write(`${JSON.stringify({
      mode: "plan",
      output: options["--output"],
      status: plan.status,
      blocker_count: plan.blockers.length,
      moves: plan.moves.length,
      symlink_aware_moves: plan.moves.filter((move) => move.contains_symlinks).length,
      plan_hash: plan.plan_hash,
    })}\n`);
    return plan;
  }
  const plan = validatePlan(await readJsonFile(options["--plan"], "quarantine plan"));
  const receipt = await applyLegacyQuarantinePlan({
    plan,
    receiptPath: options["--receipt"],
    confirm: options["--confirm"],
  });
  process.stdout.write(`${JSON.stringify({
    mode: "apply",
    receipt: options["--receipt"],
    moved: receipt.moved.length,
    deletion_performed: false,
    receipt_hash: receipt.receipt_hash,
  })}\n`);
  return receipt;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main().catch((error) => {
    process.stderr.write(`[shinrai-legacy-core-quarantine] ERROR: ${error instanceof Error ? error.message : String(error)}\n`);
    process.exitCode = 1;
  });
}
