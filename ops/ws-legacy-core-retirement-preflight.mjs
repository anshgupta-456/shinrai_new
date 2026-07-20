#!/usr/bin/env node
import { execFile as execFileCallback } from "node:child_process";
import { lstat, readFile } from "node:fs/promises";
import { promisify } from "node:util";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { MINIMUM_SOAK_SECONDS, writeExclusiveJson } from "./lib/legacy-core-retirement.mjs";
import {
  DEFAULT_SOAK_EVIDENCE_PATH,
  releaseContractFromWorkspace,
  validateSoakEvidence,
} from "./lib/shinrai-design-soak.mjs";

const execFile = promisify(execFileCallback);

const DEFAULT_LEGACY_BOUNDARY_ROOT = "/home/dev/.shinrai/legacy";
const DEFAULT_REQUIRED_STOPPED_CONTAINERS = Object.freeze([
  "shinrai-core-fe",
  "shinrai-core-be",
  "shinrai-gbrain",
]);
const DEFAULT_OPTIONAL_RETIRED_CONTAINERS = Object.freeze([
  "shinrai-asr",
  "shinrai-ovis-ocr",
]);
const DEFAULT_FACTORY_GUARD_CONTAINERS = Object.freeze([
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
]);
const DEFAULT_FACTORY_GUARD_VOLUMES = Object.freeze([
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
]);
const DEFAULT_FACTORY_GUARD_NETWORKS = Object.freeze([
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
]);
const DEFAULT_DIRECT_LEGACY_PATHS = Object.freeze([
  { product: "corporate", role: "hermes_home", path: "/home/dev/.shinrai/corporate" },
  { product: "corporate", role: "hermes_home", path: "/home/dev/.shinrai/corporate-fast" },
  { product: "corporate", role: "hermes_home", path: "/home/dev/.shinrai/runtime/corporate" },
  { product: "corporate", role: "hermes_home", path: "/home/dev/.shinrai/runtime/corporate-fast" },
  { product: "corporate", role: "credential", path: "/home/dev/.shinrai/corporate.pid" },
  { product: "corporate", role: "credential", path: "/home/dev/.shinrai/corporate-fast.pid" },
  { product: "corporate", role: "deploy_surface", path: "/home/dev/.shinrai/runtime/corporate.pid" },
  { product: "corporate", role: "deploy_surface", path: "/home/dev/.shinrai/runtime/corporate-fast.pid" },
  { product: "corporate", role: "deploy_surface", path: "/home/dev/.shinrai/logs/corporate.log" },
  { product: "corporate", role: "deploy_surface", path: "/home/dev/.shinrai/logs/corporate-fast.log" },
  { product: "corporate", role: "deploy_surface", path: "/home/dev/.shinrai/runtime/logs/corporate.log" },
  { product: "corporate", role: "deploy_surface", path: "/home/dev/.shinrai/runtime/logs/corporate-fast.log" },
  { product: "education", role: "hermes_home", path: "/home/dev/.shinrai/education" },
  { product: "education", role: "hermes_home", path: "/home/dev/.shinrai/education-fast" },
  { product: "education", role: "hermes_home", path: "/home/dev/.shinrai/runtime/education" },
  { product: "education", role: "hermes_home", path: "/home/dev/.shinrai/runtime/education-fast" },
  { product: "education", role: "credential", path: "/home/dev/.shinrai/education.pid" },
  { product: "education", role: "credential", path: "/home/dev/.shinrai/education-fast.pid" },
  { product: "education", role: "deploy_surface", path: "/home/dev/.shinrai/runtime/education.pid" },
  { product: "education", role: "deploy_surface", path: "/home/dev/.shinrai/runtime/education-fast.pid" },
  { product: "education", role: "deploy_surface", path: "/home/dev/.shinrai/logs/education.log" },
  { product: "education", role: "deploy_surface", path: "/home/dev/.shinrai/logs/education-fast.log" },
  { product: "education", role: "deploy_surface", path: "/home/dev/.shinrai/runtime/logs/education.log" },
  { product: "education", role: "deploy_surface", path: "/home/dev/.shinrai/runtime/logs/education-fast.log" },
  { product: "shared", role: "application_source", path: "/home/dev/.shinrai/hermes-src" },
  { product: "shared", role: "application_source", path: "/home/dev/.shinrai/hermes-venv" },
]);
const DEFAULT_RETAINED_OPERATIONAL_PATHS = Object.freeze([
  {
    role: "operator_env",
    path: "/home/dev/.shinrai/product.env",
    reason: "retained until old Core deploy/restart tooling is retired or rewritten to Shinrai Design candidate envs",
  },
  {
    role: "operator_env_backup",
    path: "/home/dev/.shinrai/product.env.bak",
    reason: "retained as non-candidate operator environment history; not part of product data deletion until reviewed separately",
  },
]);

function invariant(condition, message) {
  if (!condition) throw new Error(message);
}

function parseArgs(tokens) {
  invariant(tokens.length === 0 || tokens.length === 2, "usage: ws-legacy-core-retirement-preflight.mjs [--output PATH]");
  if (tokens.length === 0) return {};
  invariant(tokens[0] === "--output" && typeof tokens[1] === "string" && tokens[1].startsWith("/"), "usage: ws-legacy-core-retirement-preflight.mjs [--output PATH]");
  return { output: tokens[1] };
}

function parseDockerTime(value) {
  if (typeof value !== "string" || value === "" || value.startsWith("0001-")) return null;
  const seconds = Math.floor(Date.parse(value) / 1000);
  return Number.isSafeInteger(seconds) ? seconds : null;
}

function iso(seconds) {
  return Number.isSafeInteger(seconds) ? new Date(seconds * 1000).toISOString().replace(".000Z", "Z") : null;
}

export async function defaultSoakEvidence() {
  try {
    return JSON.parse(await readFile(DEFAULT_SOAK_EVIDENCE_PATH, "utf8"));
  } catch (error) {
    if (error?.code === "ENOENT") return undefined;
    if (error instanceof SyntaxError) throw new Error(`soak evidence is not valid JSON: ${DEFAULT_SOAK_EVIDENCE_PATH}`);
    throw error;
  }
}

function pathIsInside(parent, child) {
  const parentPath = resolve(parent);
  const childPath = resolve(child);
  return childPath === parentPath || childPath.startsWith(`${parentPath}/`);
}

function quarantineTargetFor(entry, legacyBoundaryRoot = DEFAULT_LEGACY_BOUNDARY_ROOT) {
  const bucket = entry.product === "shared" ? "core" : entry.product;
  const shinraiRoot = "/home/dev/.shinrai";
  const source = resolve(entry.path);
  const relativePath = pathIsInside(shinraiRoot, source)
    ? source.slice(`${shinraiRoot}/`.length)
    : source.split("/").filter(Boolean).join("/");
  return `${legacyBoundaryRoot}/${bucket}/${entry.role}/${relativePath}`;
}

async function inspectDocker(category, name) {
  const command = category === "containers" ? "container" : category === "volumes" ? "volume" : "network";
  try {
    const { stdout } = await execFile("docker", [command, "inspect", name], { encoding: "utf8", maxBuffer: 4 * 1024 * 1024 });
    const parsed = JSON.parse(stdout);
    return Array.isArray(parsed) ? parsed[0] : undefined;
  } catch (error) {
    const message = `${error?.stderr ?? ""}\n${error?.message ?? ""}`;
    if (/no such (?:container|volume|network|object)/iu.test(message)) return undefined;
    throw error;
  }
}

async function defaultDockerState() {
  const containers = {};
  for (const name of [...DEFAULT_REQUIRED_STOPPED_CONTAINERS, ...DEFAULT_OPTIONAL_RETIRED_CONTAINERS, ...DEFAULT_FACTORY_GUARD_CONTAINERS]) {
    const inspected = await inspectDocker("containers", name);
    containers[name] = inspected ? {
      present: true,
      running: inspected.State?.Running === true,
      status: inspected.State?.Status ?? "unknown",
      finished_at: parseDockerTime(inspected.State?.FinishedAt),
      started_at: parseDockerTime(inspected.State?.StartedAt),
    } : { present: false, running: false, status: "absent", finished_at: null, started_at: null };
  }
  const volumes = {};
  for (const name of DEFAULT_FACTORY_GUARD_VOLUMES) {
    const inspected = await inspectDocker("volumes", name);
    volumes[name] = inspected ? { present: true, mountpoint: inspected.Mountpoint } : { present: false, mountpoint: null };
  }
  const networks = {};
  for (const name of DEFAULT_FACTORY_GUARD_NETWORKS) {
    const inspected = await inspectDocker("networks", name);
    networks[name] = inspected ? { present: true } : { present: false };
  }
  return { containers, volumes, networks };
}

async function defaultPathState(paths = [...DEFAULT_DIRECT_LEGACY_PATHS, ...DEFAULT_RETAINED_OPERATIONAL_PATHS]) {
  const entries = {};
  for (const entry of paths) {
    try {
      const metadata = await lstat(entry.path);
      entries[entry.path] = {
        present: true,
        type: metadata.isDirectory() ? "directory" : metadata.isFile() ? "file" : metadata.isSymbolicLink() ? "symlink" : "other",
        mode: (metadata.mode & 0o777).toString(8),
        uid: metadata.uid,
        gid: metadata.gid,
      };
    } catch (error) {
      if (error?.code === "ENOENT") entries[entry.path] = { present: false };
      else throw error;
    }
  }
  return entries;
}

function analyzeLegacyRetirementPreflight({
  now = Math.floor(Date.now() / 1000),
  docker,
  pathState,
  legacyBoundaryRoot = DEFAULT_LEGACY_BOUNDARY_ROOT,
  directLegacyPaths = DEFAULT_DIRECT_LEGACY_PATHS,
  retainedOperationalPaths = DEFAULT_RETAINED_OPERATIONAL_PATHS,
  requiredStoppedContainers = DEFAULT_REQUIRED_STOPPED_CONTAINERS,
  factoryGuardContainers = DEFAULT_FACTORY_GUARD_CONTAINERS,
  factoryGuardVolumes = DEFAULT_FACTORY_GUARD_VOLUMES,
  factoryGuardNetworks = DEFAULT_FACTORY_GUARD_NETWORKS,
  soakEvidence,
  currentRelease,
} = {}) {
  invariant(docker?.containers && docker?.volumes && docker?.networks, "docker inspection state is required");
  invariant(pathState && typeof pathState === "object", "path inspection state is required");
  const blockers = [];
  const stopped = [];
  const running = [];
  const missingStopEvidence = [];
  for (const name of requiredStoppedContainers) {
    const state = docker.containers[name] ?? { present: false, running: false, finished_at: null };
    if (state.running) {
      running.push(name);
      blockers.push(`legacy container is still running: ${name}`);
    } else {
      stopped.push(name);
      if (state.present && !Number.isSafeInteger(state.finished_at)) missingStopEvidence.push(name);
    }
  }
  if (missingStopEvidence.length > 0) blockers.push(`legacy stop timestamp is missing for: ${missingStopEvidence.join(",")}`);
  const stopTimes = requiredStoppedContainers
    .map((name) => docker.containers[name]?.finished_at)
    .filter((value) => Number.isSafeInteger(value));
  const legacyStoppedAt = stopTimes.length === requiredStoppedContainers.length ? Math.max(...stopTimes) : null;
  let validatedSoak;
  if (!Number.isSafeInteger(legacyStoppedAt)) blockers.push("24-hour soak cannot start until every required legacy container has stop evidence");
  if (!soakEvidence) {
    blockers.push("exact release soak evidence is missing");
  } else if (!currentRelease) {
    blockers.push("current release contract is unavailable");
  } else if (Number.isSafeInteger(legacyStoppedAt)) {
    try {
      validatedSoak = validateSoakEvidence(soakEvidence, {
        release: currentRelease,
        legacyStoppedAt,
        now,
      });
    } catch (error) {
      blockers.push(`exact release soak evidence is invalid: ${error instanceof Error ? error.message : String(error)}`);
    }
  }
  const soakStartedAt = validatedSoak?.started_at ?? null;
  const soakCompletesAt = Number.isSafeInteger(soakStartedAt) ? soakStartedAt + MINIMUM_SOAK_SECONDS : null;
  const soakRemainingSeconds = Number.isSafeInteger(soakCompletesAt) ? Math.max(0, soakCompletesAt - now) : null;
  if (Number.isSafeInteger(soakStartedAt) && soakRemainingSeconds > 0) blockers.push(`24-hour exact-release soak is still in progress: ${soakRemainingSeconds} seconds remaining`);

  const legacyPathFindings = [];
  const quarantineDestinations = new Set();
  for (const entry of directLegacyPaths) {
    const state = pathState[entry.path] ?? { present: false };
    if (!state.present) continue;
    const alreadyQuarantined = pathIsInside(legacyBoundaryRoot, entry.path);
    const suggested = alreadyQuarantined ? null : quarantineTargetFor(entry, legacyBoundaryRoot);
    if (suggested) {
      invariant(!quarantineDestinations.has(suggested), `quarantine destination collision: ${suggested}`);
      quarantineDestinations.add(suggested);
    }
    const finding = {
      ...entry,
      type: state.type ?? "unknown",
      quarantined: alreadyQuarantined,
      suggested_quarantine_path: suggested,
    };
    legacyPathFindings.push(finding);
    if (!alreadyQuarantined) blockers.push(`legacy file path is outside explicit legacy boundary: ${entry.path}`);
  }

  const retainedOperationalFindings = [];
  for (const entry of retainedOperationalPaths) {
    const state = pathState[entry.path] ?? { present: false };
    if (!state.present) continue;
    retainedOperationalFindings.push({
      ...entry,
      type: state.type ?? "unknown",
    });
  }

  const missingFactory = [];
  for (const name of factoryGuardContainers) if (docker.containers[name]?.present !== true) missingFactory.push(`container:${name}`);
  for (const name of factoryGuardVolumes) if (docker.volumes[name]?.present !== true) missingFactory.push(`volume:${name}`);
  for (const name of factoryGuardNetworks) if (docker.networks[name]?.present !== true) missingFactory.push(`network:${name}`);
  if (missingFactory.length > 0) blockers.push(`Factory guard resources are missing: ${missingFactory.join(",")}`);

  const status = blockers.length === 0 ? "ready_for_retirement_inventory" : "blocked";
  return Object.freeze({
    schema: "shinrai.legacy-retirement-preflight.v1",
    generated_at: now,
    generated_at_iso: iso(now),
    status,
    deletion_performed: false,
    minimum_soak_seconds: MINIMUM_SOAK_SECONDS,
    legacy_boundary_root: legacyBoundaryRoot,
    soak: {
      evidence_hash: validatedSoak?.evidence_hash ?? null,
      root_sha: validatedSoak?.root_sha ?? null,
      platform_sha: validatedSoak?.platform_sha ?? null,
      model_artifact_digest: validatedSoak?.model_artifact_digest ?? null,
      acceptance_tests_hash: validatedSoak?.acceptance_tests_hash ?? null,
      legacy_stopped_at: legacyStoppedAt,
      legacy_stopped_at_iso: iso(legacyStoppedAt),
      started_at: soakStartedAt,
      started_at_iso: iso(soakStartedAt),
      completes_at: soakCompletesAt,
      completes_at_iso: iso(soakCompletesAt),
      remaining_seconds: soakRemainingSeconds,
    },
    legacy_containers: {
      required_stopped: requiredStoppedContainers.map((name) => ({ name, ...(docker.containers[name] ?? { present: false }) })),
      stopped,
      running,
    },
    legacy_paths_requiring_quarantine: legacyPathFindings,
    retained_shared_operational_paths: retainedOperationalFindings,
    factory_guard: {
      containers: factoryGuardContainers.map((name) => ({ name, present: docker.containers[name]?.present === true, running: docker.containers[name]?.running === true })),
      volumes: factoryGuardVolumes.map((name) => ({ name, present: docker.volumes[name]?.present === true, mountpoint: docker.volumes[name]?.mountpoint ?? null })),
      networks: factoryGuardNetworks.map((name) => ({ name, present: docker.networks[name]?.present === true })),
    },
    blockers,
  });
}

export {
  analyzeLegacyRetirementPreflight,
  defaultDockerState,
  defaultPathState,
  quarantineTargetFor,
  DEFAULT_DIRECT_LEGACY_PATHS,
  DEFAULT_LEGACY_BOUNDARY_ROOT,
  DEFAULT_RETAINED_OPERATIONAL_PATHS,
};

export async function main(argv = process.argv.slice(2)) {
  const options = parseArgs(argv);
  const workspaceRoot = resolve(import.meta.dirname, "..");
  const [docker, pathState, soakEvidence, currentRelease] = await Promise.all([
    defaultDockerState(),
    defaultPathState(),
    defaultSoakEvidence(),
    releaseContractFromWorkspace(workspaceRoot, { requireClean: true }),
  ]);
  const report = analyzeLegacyRetirementPreflight({ docker, pathState, soakEvidence, currentRelease });
  if (options.output) await writeExclusiveJson(options.output, report);
  process.stdout.write(`${JSON.stringify(report)}\n`);
  return report;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main().catch((error) => {
    process.stderr.write(`[shinrai-legacy-retirement-preflight] ERROR: ${error instanceof Error ? error.message : String(error)}\n`);
    process.exitCode = 1;
  });
}
