#!/usr/bin/env node
import { constants } from "node:fs";
import { open } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { MINIMUM_SOAK_SECONDS, writeExclusiveJson } from "./lib/legacy-core-retirement.mjs";
import {
  DEFAULT_SOAK_EVIDENCE_PATH,
  buildSoakEvidence,
  releaseContractFromWorkspace,
  validateSoakEvidence,
} from "./lib/shinrai-design-soak.mjs";
import { defaultDockerState } from "./ws-legacy-core-retirement-preflight.mjs";

const WORKSPACE_ROOT = resolve(fileURLToPath(new URL("..", import.meta.url)));
const REQUIRED_STOPPED_CONTAINERS = Object.freeze(["shinrai-core-fe", "shinrai-core-be", "shinrai-gbrain"]);
const DIGEST = /^sha256:[a-f0-9]{64}$/u;

function invariant(condition, message) {
  if (!condition) throw new Error(message);
}

function parseArgs(argv) {
  const [command, ...tokens] = argv;
  invariant(command === "start" || command === "status", "usage: ws-shinrai-design-soak.mjs start --acceptance-tests-hash SHA [--output PATH] | status [--input PATH]");
  invariant(tokens.length % 2 === 0, "every soak option requires one value");
  const options = {};
  for (let index = 0; index < tokens.length; index += 2) {
    const key = tokens[index];
    invariant(/^--[a-z][a-z-]*$/u.test(key) && !Object.hasOwn(options, key), `invalid or duplicate soak option: ${key}`);
    options[key] = tokens[index + 1];
  }
  const actual = Object.keys(options).sort();
  const expected = command === "start"
    ? ["--acceptance-tests-hash", ...(Object.hasOwn(options, "--output") ? ["--output"] : [])].sort()
    : [...(Object.hasOwn(options, "--input") ? ["--input"] : [])];
  invariant(actual.length === expected.length && actual.every((key, index) => key === expected[index]), `invalid ${command} soak options`);
  if (command === "start") invariant(DIGEST.test(options["--acceptance-tests-hash"]), "--acceptance-tests-hash is invalid");
  for (const key of ["--output", "--input"]) {
    if (Object.hasOwn(options, key)) invariant(options[key].startsWith("/"), `${key} must be an absolute path`);
  }
  return { command, options };
}

async function jsonFile(path) {
  let handle;
  try {
    handle = await open(path, constants.O_RDONLY | (constants.O_NOFOLLOW ?? 0));
    const metadata = await handle.stat();
    invariant(metadata.isFile() && metadata.size > 0 && metadata.size <= 1024 * 1024, "soak evidence file size is invalid");
    return JSON.parse(await handle.readFile("utf8"));
  } finally {
    await handle?.close();
  }
}

function legacyStoppedAt(docker) {
  const times = [];
  for (const name of REQUIRED_STOPPED_CONTAINERS) {
    const state = docker.containers[name];
    invariant(state?.present === true && state.running === false, `legacy container is not stopped: ${name}`);
    invariant(Number.isSafeInteger(state.finished_at), `legacy stop timestamp is missing: ${name}`);
    times.push(state.finished_at);
  }
  return Math.max(...times);
}

export async function main(argv = process.argv.slice(2), {
  workspaceRoot = WORKSPACE_ROOT,
  now = () => Math.floor(Date.now() / 1000),
  dockerState = defaultDockerState,
} = {}) {
  const parsed = parseArgs(argv);
  const [release, docker] = await Promise.all([releaseContractFromWorkspace(workspaceRoot), dockerState()]);
  const stoppedAt = legacyStoppedAt(docker);
  if (parsed.command === "start") {
    const output = parsed.options["--output"] ?? DEFAULT_SOAK_EVIDENCE_PATH;
    const evidence = buildSoakEvidence({
      release,
      acceptanceTestsHash: parsed.options["--acceptance-tests-hash"],
      legacyStoppedAt: stoppedAt,
      startedAt: now(),
    });
    await writeExclusiveJson(output, evidence);
    process.stdout.write(`${JSON.stringify({ mode: "start", output, ...evidence, remaining_seconds: MINIMUM_SOAK_SECONDS })}\n`);
    return evidence;
  }
  const input = parsed.options["--input"] ?? DEFAULT_SOAK_EVIDENCE_PATH;
  const current = now();
  const evidence = validateSoakEvidence(await jsonFile(input), { release, legacyStoppedAt: stoppedAt, now: current });
  const completesAt = evidence.started_at + MINIMUM_SOAK_SECONDS;
  const remaining = Math.max(0, completesAt - current);
  const status = remaining === 0 ? "complete" : "soaking";
  process.stdout.write(`${JSON.stringify({ mode: "status", input, status, evidence_hash: evidence.evidence_hash, root_sha: evidence.root_sha, platform_sha: evidence.platform_sha, model_artifact_digest: evidence.model_artifact_digest, started_at: evidence.started_at, started_at_iso: evidence.started_at_iso, completes_at: completesAt, completes_at_iso: new Date(completesAt * 1000).toISOString().replace(".000Z", "Z"), remaining_seconds: remaining })}\n`);
  return { evidence, status, remaining_seconds: remaining };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main().catch((error) => {
    process.stderr.write(`[shinrai-design-soak] ERROR: ${error instanceof Error ? error.message : String(error)}\n`);
    process.exitCode = 1;
  });
}
