import { execFile as execFileCallback } from "node:child_process";
import { readFile } from "node:fs/promises";
import { promisify } from "node:util";
import { resolve } from "node:path";
import {
  REQUIRED_PRODUCTS,
  canonicalJson,
  sha256,
} from "./legacy-core-retirement.mjs";

export const SOAK_EVIDENCE_SCHEMA = "shinrai.design-soak.v1";
export const DEFAULT_SOAK_EVIDENCE_PATH = "/home/dev/.shinrai/shinrai-design-soak.json";
export const SHINRAI_PUBLIC_URL = "https://shinrai.shristyverse.com";
export const REQUIRED_SOAK_STOPPED_CONTAINERS = Object.freeze(["shinrai-core-fe", "shinrai-core-be", "shinrai-gbrain"]);

const execFile = promisify(execFileCallback);
const SHA = /^[a-f0-9]{40}$/u;
const DIGEST = /^sha256:[a-f0-9]{64}$/u;

function invariant(condition, message) {
  if (!condition) throw new Error(message);
}

function record(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function exactKeys(value, expected, label) {
  invariant(record(value), `${label} must be an object`);
  const actual = Object.keys(value).sort();
  const wanted = [...expected].sort();
  invariant(actual.length === wanted.length && actual.every((key, index) => key === wanted[index]), `${label} fields are invalid`);
}

function sameProducts(value) {
  return Array.isArray(value)
    && value.length === REQUIRED_PRODUCTS.length
    && value.every((product, index) => product === REQUIRED_PRODUCTS[index]);
}

function iso(seconds) {
  return new Date(seconds * 1000).toISOString().replace(".000Z", "Z");
}

export function legacyStoppedAtFromDocker(docker) {
  const times = [];
  for (const name of REQUIRED_SOAK_STOPPED_CONTAINERS) {
    const state = docker?.containers?.[name];
    invariant(state?.present === true && state.running === false, `legacy container is not stopped: ${name}`);
    invariant(Number.isSafeInteger(state.finished_at), `legacy stop timestamp is missing: ${name}`);
    times.push(state.finished_at);
  }
  return Math.max(...times);
}

export function validateReleaseContract(value) {
  exactKeys(value, ["root_sha", "platform_sha", "model_alias", "model_artifact_digest"], "release contract");
  invariant(SHA.test(value.root_sha), "release root SHA is invalid");
  invariant(SHA.test(value.platform_sha), "release platform SHA is invalid");
  invariant(value.model_alias === "shinrai-genius", "release model alias is not shinrai-genius");
  invariant(DIGEST.test(value.model_artifact_digest), "release model artifact digest is invalid");
  return Object.freeze(structuredClone(value));
}

export async function releaseContractFromWorkspace(workspaceRoot, { requireClean = false } = {}) {
  const root = resolve(workspaceRoot);
  const [rootShaResult, repositoriesLockBytes, modelRegistryBytes, statusResult] = await Promise.all([
    execFile("git", ["-C", root, "rev-parse", "HEAD"], { encoding: "utf8", maxBuffer: 1024 * 1024 }),
    readFile(resolve(root, "deploy/shinrai-design/repositories.lock.json"), "utf8"),
    readFile(resolve(root, "deploy/llm-stack/model-registry.json"), "utf8"),
    requireClean
      ? execFile("git", ["-C", root, "status", "--porcelain=v1", "--untracked-files=no"], { encoding: "utf8", maxBuffer: 1024 * 1024 })
      : Promise.resolve({ stdout: "" }),
  ]);
  invariant(statusResult.stdout.trim() === "", "release checkout has tracked or submodule drift");
  let repositoriesLock;
  let modelRegistry;
  try {
    repositoriesLock = JSON.parse(repositoriesLockBytes);
    modelRegistry = JSON.parse(modelRegistryBytes);
  } catch {
    throw new Error("release lock files are not valid JSON");
  }
  return validateReleaseContract({
    root_sha: rootShaResult.stdout.trim(),
    platform_sha: repositoriesLock?.platform?.commit,
    model_alias: modelRegistry?.production?.alias,
    model_artifact_digest: modelRegistry?.production?.artifact_digest,
  });
}

export function buildSoakEvidence({
  release,
  acceptanceTestsHash,
  legacyStoppedAt,
  startedAt = Math.floor(Date.now() / 1000),
  publicUrl = SHINRAI_PUBLIC_URL,
}) {
  const contract = validateReleaseContract(release);
  invariant(DIGEST.test(acceptanceTestsHash), "acceptance tests hash is invalid");
  invariant(Number.isSafeInteger(legacyStoppedAt) && legacyStoppedAt > 0, "legacy stopped time is invalid");
  invariant(Number.isSafeInteger(startedAt) && startedAt >= legacyStoppedAt, "soak cannot start before the legacy runtime stopped");
  invariant(publicUrl === SHINRAI_PUBLIC_URL, "soak public URL is invalid");
  const body = {
    schema: SOAK_EVIDENCE_SCHEMA,
    products: REQUIRED_PRODUCTS,
    public_url: publicUrl,
    ...contract,
    acceptance_tests_hash: acceptanceTestsHash,
    legacy_stopped_at: legacyStoppedAt,
    started_at: startedAt,
    started_at_iso: iso(startedAt),
  };
  return Object.freeze({ ...body, evidence_hash: sha256(canonicalJson(body)) });
}

export function validateSoakEvidence(value, {
  release,
  legacyStoppedAt,
  now = Math.floor(Date.now() / 1000),
} = {}) {
  exactKeys(value, [
    "schema", "products", "public_url", "root_sha", "platform_sha", "model_alias",
    "model_artifact_digest", "acceptance_tests_hash", "legacy_stopped_at", "started_at",
    "started_at_iso", "evidence_hash",
  ], "soak evidence");
  invariant(value.schema === SOAK_EVIDENCE_SCHEMA, "soak evidence schema is unsupported");
  invariant(sameProducts(value.products), "soak products must be exactly corporate,education");
  invariant(value.public_url === SHINRAI_PUBLIC_URL, "soak public URL is invalid");
  const contract = validateReleaseContract({
    root_sha: value.root_sha,
    platform_sha: value.platform_sha,
    model_alias: value.model_alias,
    model_artifact_digest: value.model_artifact_digest,
  });
  const current = validateReleaseContract(release);
  invariant(canonicalJson(contract) === canonicalJson(current), "soak evidence does not bind the current release contract");
  invariant(DIGEST.test(value.acceptance_tests_hash), "soak acceptance tests hash is invalid");
  invariant(Number.isSafeInteger(legacyStoppedAt) && legacyStoppedAt > 0, "legacy stopped time is unavailable");
  invariant(value.legacy_stopped_at === legacyStoppedAt, "soak evidence does not bind the current legacy stop evidence");
  invariant(Number.isSafeInteger(value.started_at) && value.started_at >= legacyStoppedAt, "soak started before the legacy runtime stopped");
  invariant(value.started_at <= now, "soak start time is in the future");
  invariant(value.started_at_iso === iso(value.started_at), "soak start ISO time mismatch");
  const { evidence_hash: supplied, ...body } = value;
  invariant(DIGEST.test(supplied) && supplied === sha256(canonicalJson(body)), "soak evidence hash mismatch");
  return Object.freeze(structuredClone(value));
}
