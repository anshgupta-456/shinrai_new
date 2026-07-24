import test from "node:test";
import assert from "node:assert/strict";
import { mkdtemp, readFile, rm, stat } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import {
  buildServingContract,
  ensureModelAttestationKeypair,
  signModelRuntimeAttestation
} from "../model-runtime-attestation.mjs";
import {
  MODEL_RUNTIME_ATTESTATION_MAX_TTL_MS,
  verifyModelRuntimeAttestation
} from "../../projects/Shinrai-Design/src/model-runtime-attestation.mjs";

const imageDigest = "a".repeat(64);
const modelDigest = "b".repeat(64);
const weightsDigest = "c".repeat(64);
const projectorDigest = "d".repeat(64);
const containerId = "e".repeat(64);
const imageId = `sha256:${"f".repeat(64)}`;
const now = Date.parse("2026-07-17T02:00:00.000Z");

function registry() {
  return {
    schema_version: 1,
    serving_runtime: {
      image: `ghcr.io/ggml-org/llama.cpp@sha256:${imageDigest}`,
      source_revision: "3ac3c20c968cc6d485d89382f202ec440767875a",
      version: "b9570",
      cuda_architecture: "sm_89"
    },
    production: {
      alias: "shinrai-genius",
      artifact_digest: `sha256:${modelDigest}`,
      weights: { path: "gemma-4/26b.gguf", sha256: weightsDigest },
      projector: { path: "gemma-4/mmproj.gguf", sha256: projectorDigest },
      runtime: {
        context_size: 32768,
        aggregate_context_capacity: 655360,
        per_slot_context_size: 32768,
        parallel: 20,
        continuous_batching: true,
        kv_unified: true,
        cache_type_k: "q8_0",
        cache_type_v: "q4_0",
        gpu_layers: 999,
        flash_attention: true,
        swa_full: false,
        batch: 2048,
        ubatch: 2048,
        cache_reuse: 256,
        image_default_tokens: 280,
        image_max_tokens: 1120,
        temperature: 1,
        top_p: 0.95,
        top_k: 64,
        reasoning_budget: -1,
        jinja: true,
        chat_template_source: "embedded_gguf",
        offline: true,
        web_ui: false,
        threads: 6,
        batch_threads: 6
      }
    }
  };
}

function inspect({ commandSuffix = "", id = containerId } = {}) {
  return [{
    Id: id,
    Image: imageId,
    Name: "/llm-genius",
    State: { Running: true, StartedAt: "2026-07-17T01:59:00.000000000Z", Health: { Status: "healthy" } },
    Config: {
      Image: `ghcr.io/ggml-org/llama.cpp@sha256:${imageDigest}`,
      Cmd: [`-m /models/gemma-4/26b.gguf --mmproj /models/gemma-4/mmproj.gguf --alias shinrai-genius -ngl 999 -fa on -c 32768 -np 20 --cont-batching --kv-unified -ctk q8_0 -ctv q4_0 -b 2048 -ub 2048 --cache-reuse 256 --reasoning-budget -1 --temp 1.0 --top-p 0.95 --top-k 64 --jinja --image-max-tokens 1120 --offline --no-ui --metrics --slots -t 6 -tb 6 --host 0.0.0.0 --port 8080 ${commandSuffix}`]
    },
    Mounts: [{ Type: "bind", Source: "/mnt/d/models", Destination: "/models", RW: false }],
    NetworkSettings: { Networks: { "llm-stack-net": {} } }
  }];
}

function inspectWithStartedAt(startedAt) {
  const value = inspect();
  value[0].State.StartedAt = startedAt;
  return value;
}

test("external attester creates and preserves a matching Ed25519 keypair", async (t) => {
  const root = await mkdtemp(join(tmpdir(), "shinrai-attester-"));
  t.after(async () => rm(root, { recursive: true, force: true }));
  const privateKeyPath = join(root, "private.pem");
  const publicKeyPath = join(root, "public.pem");
  const first = await ensureModelAttestationKeypair({ privateKeyPath, publicKeyPath });
  const second = await ensureModelAttestationKeypair({ privateKeyPath, publicKeyPath });
  assert.equal(first.publicKey.export({ type: "spki", format: "pem" }), second.publicKey.export({ type: "spki", format: "pem" }));
  assert.match(await readFile(publicKeyPath, "utf8"), /BEGIN PUBLIC KEY/);
  assert.doesNotMatch(await readFile(publicKeyPath, "utf8"), /PRIVATE KEY/);
  assert.equal((await stat(privateKeyPath)).mode & 0o777, 0o600);
  assert.equal((await stat(publicKeyPath)).mode & 0o777, 0o444);
});

test("serving contract binds exact healthy image, command, mount, and network", () => {
  const first = buildServingContract({ registry: registry(), inspect: inspect() });
  const changed = buildServingContract({ registry: registry(), inspect: inspect({ id: "9".repeat(64) }) });
  const restarted = buildServingContract({ registry: registry(), inspect: inspectWithStartedAt("2026-07-17T02:03:00.000000000Z") });
  assert.equal(first.identity, `llama.cpp@sha256:${imageDigest}`);
  assert.match(first.servingConfigDigest, /^sha256:[a-f0-9]{64}$/);
  assert.equal(first.servingConfigDigest, changed.servingConfigDigest);
  assert.equal(first.servingConfigDigest, restarted.servingConfigDigest);
  assert.equal(first.containerId, containerId);
  assert.equal(changed.containerId, "9".repeat(64));
  assert.equal(first.imageId, imageId);
  assert.throws(() => buildServingContract({ registry: registry(), inspect: [{ ...inspect()[0], State: { Running: false } }] }), /running and healthy/);
  assert.throws(() => buildServingContract({ registry: registry(), inspect: [{ ...inspect()[0], Mounts: [{ Type: "bind", Source: "/tmp/models", Destination: "/models", RW: false }] }] }), /model mount/);
  for (const commandSuffix of ["--chat-template chatml", "--chat-template-file /tmp/override.jinja", "--no-jinja", "--swa-full", "--no-mmap"]) {
    assert.throws(() => buildServingContract({ registry: registry(), inspect: inspect({ commandSuffix }) }), /exact production allowlist/);
  }
  for (const [from, to, flag] of [
    ["-ngl 999", "-ngl 998", "-ngl"],
    ["-b 2048", "-b 1024", "-b"],
    ["-ub 2048", "-ub 256", "-ub"],
    ["--cache-reuse 256", "--cache-reuse 128", "--cache-reuse"],
    ["-t 6", "-t 5", "-t"],
    ["-tb 6", "-tb 5", "-tb"]
  ]) {
    const drifted = inspect();
    drifted[0].Config.Cmd[0] = drifted[0].Config.Cmd[0].replace(from, to);
    assert.throws(() => buildServingContract({ registry: registry(), inspect: drifted }), /exact production allowlist/, flag);
  }
});

test("serving allowlist binds a registry-pinned external chat template", () => {
  const pinnedRegistry = registry();
  pinnedRegistry.production.runtime.chat_template_source = "pinned_file";
  pinnedRegistry.production.chat_template = {
    path: "gemma-4/templates/chat_template.jinja",
    size: 18683,
    sha256: "1".repeat(64)
  };
  const pinnedInspect = inspect();
  pinnedInspect[0].Config.Cmd[0] = pinnedInspect[0].Config.Cmd[0].replace(
    "--jinja",
    "--jinja --chat-template-file /models/gemma-4/templates/chat_template.jinja"
  );
  const contract = buildServingContract({ registry: pinnedRegistry, inspect: pinnedInspect });
  assert.equal(contract.contract.artifact.chat_template_sha256, "1".repeat(64));
  assert.ok(contract.contract.container.command.includes("--chat-template-file"));

  pinnedInspect[0].Config.Cmd[0] = pinnedInspect[0].Config.Cmd[0].replace(
    "/models/gemma-4/templates/chat_template.jinja",
    "/tmp/untrusted.jinja"
  );
  assert.throws(() => buildServingContract({ registry: pinnedRegistry, inspect: pinnedInspect }), /exact production allowlist/);
});

test("a local TurboQuant image is authoritative only through its immutable image ID", () => {
  const localRegistry = registry();
  localRegistry.serving_runtime = {
    engine: "llama.cpp-turboquant",
    image: "shinrai/llama.cpp-turboquant:f272689",
    image_id: imageId,
    cuda_architecture: "sm_89"
  };
  const localInspect = inspect();
  localInspect[0].Config.Image = "shinrai/llama.cpp-turboquant:f272689";
  const contract = buildServingContract({ registry: localRegistry, inspect: localInspect });
  assert.equal(contract.identity, `llama.cpp-turboquant@${imageId}`);
  localInspect[0].Image = `sha256:${"0".repeat(64)}`;
  assert.throws(() => buildServingContract({ registry: localRegistry, inspect: localInspect }), /immutable image ID differs/);
});

test("signed document verifies only for its exact runtime contract", async (t) => {
  const root = await mkdtemp(join(tmpdir(), "shinrai-runtime-sign-"));
  t.after(async () => rm(root, { recursive: true, force: true }));
  const pair = await ensureModelAttestationKeypair({ privateKeyPath: join(root, "private.pem"), publicKeyPath: join(root, "public.pem") });
  const result = signModelRuntimeAttestation({
    registry: registry(),
    inspect: inspect(),
    endpoint: "http://llm-genius:8080/v1",
    privateKey: pair.privateKey,
    now
  });
  const verified = verifyModelRuntimeAttestation({
    document: result.document,
    verificationKey: pair.publicKey,
    expectedModelAlias: "shinrai-genius",
    expectedModelArtifactDigest: `sha256:${modelDigest}`,
    expectedUpstream: "http://llm-genius:8080/v1/",
    expectedUpstreamIdentity: result.identity,
    expectedServingConfigDigest: result.servingConfigDigest,
    now
  });
  assert.equal(verified.model_artifact_digest, `sha256:${modelDigest}`);
  assert.equal(verified.container_id, containerId);
  assert.equal(verified.image_id, imageId);
  assert.equal(verified.issued_at, "2026-07-17T02:00:00.000Z");
  assert.equal(verified.expires_at, "2026-07-17T02:15:00.000Z");
  assert.throws(() => verifyModelRuntimeAttestation({
    document: result.document,
    verificationKey: pair.publicKey,
    expectedModelAlias: "shinrai-genius",
    expectedModelArtifactDigest: `sha256:${modelDigest}`,
    expectedUpstream: "http://llm-genius:8080/v1",
    expectedUpstreamIdentity: result.identity,
    expectedServingConfigDigest: `sha256:${"0".repeat(64)}`,
    now
  }), /serving configuration mismatch/);
  assert.throws(() => verifyModelRuntimeAttestation({
    document: result.document,
    verificationKey: pair.publicKey,
    expectedModelAlias: "shinrai-genius",
    expectedModelArtifactDigest: `sha256:${modelDigest}`,
    expectedUpstream: "http://llm-genius:8080/v1",
    expectedUpstreamIdentity: result.identity,
    expectedServingConfigDigest: result.servingConfigDigest,
    now: now + MODEL_RUNTIME_ATTESTATION_MAX_TTL_MS
  }), /expired/);
  assert.throws(() => signModelRuntimeAttestation({ registry: registry(), inspect: inspect(), endpoint: "https://api.example.com/v1", privateKey: pair.privateKey, now }), /local-only/);
});
