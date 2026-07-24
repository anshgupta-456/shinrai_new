#!/usr/bin/env node
import { constants } from "node:fs";
import { chmod, lstat, mkdir, open, readFile, rename } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import {
  createHash,
  createPrivateKey,
  createPublicKey,
  generateKeyPairSync,
  sign
} from "node:crypto";
import {
  MODEL_RUNTIME_ATTESTATION_MAX_TTL_MS,
  MODEL_RUNTIME_ATTESTATION_SCHEMA,
  normalizeLocalModelEndpoint,
  runtimeAttestationSigningBytes,
  verifyModelRuntimeAttestation
} from "../projects/Shinrai-Design/src/model-runtime-attestation.mjs";

const DIGEST = /^sha256:[a-f0-9]{64}$/;
const CONTAINER_ID = /^[a-f0-9]{64}$/;
const SHA256 = /^[a-f0-9]{64}$/;
const SAFE_IDENTITY = /^[A-Za-z0-9][A-Za-z0-9._:@/+~-]{2,255}$/;

function invariant(condition, message) {
  if (!condition) throw new Error(message);
}

function isRecord(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function canonicalJson(value) {
  if (Array.isArray(value)) return `[${value.map(canonicalJson).join(",")}]`;
  if (isRecord(value)) {
    return `{${Object.keys(value).sort().map((key) => `${JSON.stringify(key)}:${canonicalJson(value[key])}`).join(",")}}`;
  }
  invariant(value === null || ["string", "boolean"].includes(typeof value)
    || (typeof value === "number" && Number.isFinite(value)), "runtime contract contains a non-canonical value");
  return JSON.stringify(value);
}

function sha256(value) {
  return `sha256:${createHash("sha256").update(value).digest("hex")}`;
}

function parseArgs(argv) {
  const [command, ...rest] = argv;
  invariant(["keys", "attest", "verify"].includes(command), "usage: model-runtime-attestation.mjs {keys|attest|verify} [--name value ...]");
  invariant(rest.length % 2 === 0, "every option requires a value");
  const options = {};
  for (let index = 0; index < rest.length; index += 2) {
    const name = rest[index];
    invariant(/^--[a-z][a-z-]*$/.test(name), `invalid option: ${name}`);
    invariant(!Object.hasOwn(options, name), `duplicate option: ${name}`);
    options[name] = rest[index + 1];
  }
  return { command, options };
}

function exactOptions(options, required) {
  const actual = Object.keys(options).sort();
  const expected = required.map((value) => `--${value}`).sort();
  invariant(actual.length === expected.length && actual.every((value, index) => value === expected[index]),
    `options must be exactly: ${expected.join(", ")}`);
  return Object.fromEntries(required.map((name) => [name.replaceAll("-", "_"), options[`--${name}`]]));
}

async function rejectSymlink(path, label) {
  try {
    const metadata = await lstat(path);
    invariant(!metadata.isSymbolicLink(), `${label} cannot be a symlink`);
  } catch (error) {
    if (error?.code !== "ENOENT") throw error;
  }
}

async function atomicWrite(path, bytes, mode) {
  const target = resolve(path);
  await mkdir(dirname(target), { recursive: true, mode: 0o700 });
  await rejectSymlink(target, "output");
  const temporary = `${target}.tmp-${process.pid}-${Date.now()}`;
  const handle = await open(temporary, constants.O_CREAT | constants.O_EXCL | constants.O_WRONLY, mode);
  try {
    await handle.writeFile(bytes);
    await handle.sync();
  } finally {
    await handle.close();
  }
  await chmod(temporary, mode);
  await rename(temporary, target);
}

function ed25519Private(value) {
  let key;
  try { key = createPrivateKey(value); } catch { throw new Error("model attestation private key is invalid"); }
  invariant(key.type === "private" && key.asymmetricKeyType === "ed25519", "model attestation private key must be Ed25519");
  return key;
}

function ed25519Public(value) {
  invariant(!Buffer.from(value).toString("utf8").includes("PRIVATE KEY"), "model attestation public key cannot contain a private key");
  let key;
  try { key = createPublicKey(value); } catch { throw new Error("model attestation public key is invalid"); }
  invariant(key.type === "public" && key.asymmetricKeyType === "ed25519", "model attestation public key must be Ed25519");
  return key;
}

function pemBytes(key, type) {
  return Buffer.from(key.export({ format: "pem", type }), "utf8");
}

export async function ensureModelAttestationKeypair({ privateKeyPath, publicKeyPath }) {
  invariant(resolve(privateKeyPath) !== resolve(publicKeyPath), "private and public key paths must differ");
  await rejectSymlink(privateKeyPath, "private key");
  await rejectSymlink(publicKeyPath, "public key");
  let privateBytes;
  let publicBytes;
  try {
    [privateBytes, publicBytes] = await Promise.all([readFile(privateKeyPath), readFile(publicKeyPath)]);
  } catch (error) {
    if (error?.code !== "ENOENT") throw error;
    const privateExists = await lstat(privateKeyPath).then(() => true, () => false);
    const publicExists = await lstat(publicKeyPath).then(() => true, () => false);
    invariant(!privateExists && !publicExists, "model attestation keypair is incomplete; refusing to overwrite it");
    const generated = generateKeyPairSync("ed25519");
    privateBytes = pemBytes(generated.privateKey, "pkcs8");
    publicBytes = pemBytes(generated.publicKey, "spki");
    await atomicWrite(privateKeyPath, privateBytes, 0o600);
    await atomicWrite(publicKeyPath, publicBytes, 0o444);
  }
  const privateKey = ed25519Private(privateBytes);
  const publicKey = ed25519Public(publicBytes);
  const derived = pemBytes(createPublicKey(privateKey), "spki");
  invariant(derived.equals(pemBytes(publicKey, "spki")), "model attestation public key does not match the private key");
  await chmod(privateKeyPath, 0o600);
  await chmod(publicKeyPath, 0o444);
  return { privateKey, publicKey };
}

function validateRegistry(registry) {
  invariant(isRecord(registry) && registry.schema_version === 1, "unsupported model registry");
  const serving = registry.serving_runtime;
  const production = registry.production;
  invariant(isRecord(serving) && isRecord(production), "model registry is incomplete");
  invariant(production.alias === "shinrai-genius", "production alias must be shinrai-genius");
  invariant(DIGEST.test(production.artifact_digest), "production artifact digest is invalid");
  const digestPinnedImage = typeof serving.image === "string" && /@sha256:[a-f0-9]{64}$/.test(serving.image);
  const locallyPinnedImage = typeof serving.image === "string"
    && /^[a-z0-9][a-z0-9._/-]*:[A-Za-z0-9._-]+$/.test(serving.image)
    && DIGEST.test(serving.image_id);
  invariant(digestPinnedImage || locallyPinnedImage, "serving image must be digest-pinned or bind an immutable local image ID");
  if (serving.engine !== undefined) {
    invariant(typeof serving.engine === "string" && SAFE_IDENTITY.test(`${serving.engine}@sha256:${"0".repeat(64)}`), "serving engine identity is invalid");
  }
  invariant(SHA256.test(production.weights?.sha256) && SHA256.test(production.projector?.sha256), "production artifact hashes are invalid");
  if (production.runtime?.chat_template_source === "pinned_file") {
    invariant(SHA256.test(production.chat_template?.sha256), "production chat-template hash is invalid");
  }
  return { serving, production };
}

function normalizeInspect(inspect) {
  const container = Array.isArray(inspect) ? inspect[0] : inspect;
  invariant(isRecord(container), "Docker inspect document is invalid");
  invariant(container.Name === "/llm-genius", "attested container must be llm-genius");
  invariant(typeof container.Id === "string" && CONTAINER_ID.test(container.Id), "llm-genius container ID is invalid");
  invariant(typeof container.Image === "string" && DIGEST.test(container.Image), "llm-genius immutable image ID is invalid");
  invariant(container.State?.Running === true && container.State?.Health?.Status === "healthy", "llm-genius must be running and healthy");
  invariant(typeof container.State?.StartedAt === "string" && Number.isFinite(Date.parse(container.State.StartedAt)), "llm-genius start time is invalid");
  invariant(Array.isArray(container.Config?.Cmd) && container.Config.Cmd.length > 0, "llm-genius command is missing");
  invariant(isRecord(container.NetworkSettings?.Networks) && Object.hasOwn(container.NetworkSettings.Networks, "llm-stack-net"), "llm-genius must be attached to llm-stack-net");
  const mount = (container.Mounts ?? []).find((candidate) => candidate.Destination === "/models");
  invariant(mount?.Type === "bind" && mount.Source === "/mnt/d/models" && mount.RW === false, "llm-genius model mount must be /mnt/d/models:/models:ro");
  return { container, mount };
}

function commandTokens(command) {
  return command.flatMap((part) => String(part).trim().split(/\s+/u).filter(Boolean));
}

function runtimeNumber(runtime, key) {
  const value = runtime[key];
  invariant(typeof value === "number" && Number.isFinite(value), `production runtime ${key} is invalid`);
  return value;
}

function decimalToken(value) {
  return Number.isInteger(value) ? value.toFixed(1) : String(value);
}

function modelRelativePath(value, label) {
  invariant(typeof value === "string" && /^[A-Za-z0-9._/-]+$/.test(value), `${label} path is invalid`);
  invariant(!value.startsWith("/") && !value.split("/").some((part) => part === "" || part === "." || part === ".."), `${label} path is invalid`);
  return `/models/${value}`;
}

function expectedProductionCommand(production) {
  const runtime = production.runtime;
  invariant(isRecord(runtime), "production runtime is missing");
  invariant(runtime.kv_unified === true, "production runtime must use unified KV");
  invariant(runtime.continuous_batching === true, "production runtime must use continuous batching");
  invariant(runtime.flash_attention === true, "production runtime must use flash attention");
  invariant(runtime.swa_full === false, "production runtime cannot use full SWA cache");
  invariant(runtime.jinja === true, "production runtime must use Jinja");
  let chatTemplateTokens;
  if (runtime.chat_template_source === "embedded_gguf") {
    invariant(production.chat_template === undefined, "embedded chat-template runtime cannot declare an external template");
    chatTemplateTokens = [];
  } else if (runtime.chat_template_source === "pinned_file") {
    invariant(isRecord(production.chat_template) && SHA256.test(production.chat_template.sha256), "production pinned chat template is invalid");
    chatTemplateTokens = ["--chat-template-file", modelRelativePath(production.chat_template.path, "production chat-template")];
  } else {
    throw new Error("production runtime chat-template source is unsupported");
  }
  invariant(runtime.offline === true && runtime.web_ui === false, "production runtime must be offline with no Web UI");
  return [
    "-m", `/models/${production.weights.path}`,
    "--mmproj", `/models/${production.projector.path}`,
    "--alias", production.alias,
    "-ngl", String(runtimeNumber(runtime, "gpu_layers")),
    "-fa", "on",
    "-c", String(runtimeNumber(runtime, "context_size")),
    "-np", String(runtimeNumber(runtime, "parallel")),
    "--cont-batching",
    "--kv-unified",
    "-ctk", runtime.cache_type_k,
    "-ctv", runtime.cache_type_v,
    "-b", String(runtimeNumber(runtime, "batch")),
    "-ub", String(runtimeNumber(runtime, "ubatch")),
    "--cache-reuse", String(runtimeNumber(runtime, "cache_reuse")),
    "--reasoning-budget", String(runtimeNumber(runtime, "reasoning_budget")),
    "--temp", decimalToken(runtimeNumber(runtime, "temperature")),
    "--top-p", String(runtimeNumber(runtime, "top_p")),
    "--top-k", String(runtimeNumber(runtime, "top_k")),
    "--jinja",
    ...chatTemplateTokens,
    "--image-max-tokens", String(runtimeNumber(runtime, "image_max_tokens")),
    "--offline",
    "--no-ui",
    "--metrics",
    "--slots",
    "-t", String(runtimeNumber(runtime, "threads")),
    "-tb", String(runtimeNumber(runtime, "batch_threads")),
    "--host", "0.0.0.0",
    "--port", "8080"
  ];
}

export function buildServingContract({ registry, inspect }) {
  const { serving, production } = validateRegistry(registry);
  const { container, mount } = normalizeInspect(inspect);
  invariant(container.Config.Image === serving.image, "llm-genius image differs from the model registry");
  const command = container.Config.Cmd.map(String);
  const tokens = commandTokens(command);
  const expectedTokens = expectedProductionCommand(production);
  invariant(tokens.length === expectedTokens.length && tokens.every((token, index) => token === expectedTokens[index]),
    "llm-genius command differs from the exact production allowlist");
  const registryImageDigest = serving.image.match(/@(sha256:[a-f0-9]{64})$/)?.[1];
  const imageDigest = serving.image_id ?? registryImageDigest;
  invariant(imageDigest, "serving image digest is missing");
  if (serving.image_id !== undefined) {
    invariant(container.Image === serving.image_id, "llm-genius immutable image ID differs from the model registry");
  }
  const identity = `${serving.engine ?? "llama.cpp"}@${imageDigest}`;
  invariant(SAFE_IDENTITY.test(identity), "derived model runtime identity is invalid");
  const contract = {
    schema: "shinrai.serving-config.v1",
    artifact: {
      alias: production.alias,
      digest: production.artifact_digest,
      projector_sha256: production.projector.sha256,
      weights_sha256: production.weights.sha256,
      ...(production.chat_template ? {
        chat_template_path: production.chat_template.path,
        chat_template_sha256: production.chat_template.sha256
      } : {})
    },
    container: {
      command: tokens,
      image: container.Config.Image,
      image_id: container.Image,
      model_mount: { destination: mount.Destination, read_only: true, source: mount.Source },
      name: "llm-genius",
      network: "llm-stack-net"
    },
    runtime: production.runtime,
    serving_runtime: serving
  };
  return Object.freeze({
    contract,
    containerId: container.Id,
    imageId: container.Image,
    identity,
    servingConfigDigest: sha256(canonicalJson(contract)),
    modelArtifactDigest: production.artifact_digest
  });
}

export function signModelRuntimeAttestation({ registry, inspect, endpoint, privateKey, now = Date.now() }) {
  const serving = buildServingContract({ registry, inspect });
  const canonicalEndpoint = normalizeLocalModelEndpoint(endpoint);
  invariant(canonicalEndpoint === endpoint, "attested model endpoint must be canonical");
  const issuedAtMilliseconds = now instanceof Date ? now.getTime() : now;
  invariant(Number.isFinite(issuedAtMilliseconds), "model attestation issuance time is invalid");
  const issuedAt = new Date(issuedAtMilliseconds).toISOString();
  const expiresAt = new Date(issuedAtMilliseconds + MODEL_RUNTIME_ATTESTATION_MAX_TTL_MS).toISOString();
  const unsigned = {
    schema: MODEL_RUNTIME_ATTESTATION_SCHEMA,
    statement: {
      container_id: serving.containerId,
      expires_at: expiresAt,
      image_id: serving.imageId,
      issued_at: issuedAt,
      model_alias: "shinrai-genius",
      model_artifact_digest: serving.modelArtifactDigest,
      serving_config_digest: serving.servingConfigDigest,
      upstream_endpoint: canonicalEndpoint,
      upstream_identity: serving.identity
    }
  };
  const document = {
    ...unsigned,
    signature: {
      algorithm: "Ed25519",
      value: sign(null, runtimeAttestationSigningBytes(unsigned), privateKey).toString("base64url")
    }
  };
  return Object.freeze({ ...serving, document });
}

function envQuote(value) {
  invariant(typeof value === "string" && !/[\n\r\0']/.test(value), "environment value is unsafe");
  return `'${value}'`;
}

async function run() {
  const { command, options } = parseArgs(process.argv.slice(2));
  if (command === "keys") {
    const values = exactOptions(options, ["private-key", "public-key"]);
    await ensureModelAttestationKeypair({ privateKeyPath: values.private_key, publicKeyPath: values.public_key });
    return;
  }
  if (command === "verify") {
    const values = exactOptions(options, ["registry", "inspect", "public-key", "endpoint", "attestation"]);
    await Promise.all([
      rejectSymlink(values.public_key, "public key"),
      rejectSymlink(values.attestation, "runtime attestation")
    ]);
    const [registry, inspect, publicBytes, document] = await Promise.all([
      readFile(values.registry, "utf8").then(JSON.parse),
      readFile(values.inspect, "utf8").then(JSON.parse),
      readFile(values.public_key),
      readFile(values.attestation, "utf8").then(JSON.parse)
    ]);
    const serving = buildServingContract({ registry, inspect });
    const verified = verifyModelRuntimeAttestation({
      document,
      verificationKey: ed25519Public(publicBytes),
      expectedModelAlias: "shinrai-genius",
      expectedModelArtifactDigest: serving.modelArtifactDigest,
      expectedUpstream: values.endpoint,
      expectedUpstreamIdentity: serving.identity,
      expectedServingConfigDigest: serving.servingConfigDigest
    });
    invariant(verified.container_id === serving.containerId, "signed container ID differs from live Docker inspect");
    invariant(verified.image_id === serving.imageId, "signed image ID differs from live Docker inspect");
    process.stdout.write(`${JSON.stringify({
      container_id: verified.container_id,
      expires_at: verified.expires_at,
      image_id: verified.image_id,
      serving_config_digest: verified.serving_config_digest
    })}\n`);
    return;
  }
  const values = exactOptions(options, ["registry", "inspect", "private-key", "public-key", "endpoint", "attestation", "env"]);
  const publicDirectory = dirname(resolve(values.attestation));
  invariant(dirname(resolve(values.public_key)) === publicDirectory, "attestation and public key must share the public publication directory");
  invariant(!resolve(values.private_key).startsWith(`${publicDirectory}/`), "private key cannot be stored in the public publication directory");
  const [{ privateKey }, registry, inspect] = await Promise.all([
    ensureModelAttestationKeypair({ privateKeyPath: values.private_key, publicKeyPath: values.public_key }),
    readFile(values.registry, "utf8").then(JSON.parse),
    readFile(values.inspect, "utf8").then(JSON.parse)
  ]);
  const result = signModelRuntimeAttestation({ registry, inspect, endpoint: values.endpoint, privateKey });
  await atomicWrite(values.attestation, `${JSON.stringify(result.document, null, 2)}\n`, 0o444);
  const env = [
    `SHINRAI_GENIUS_UPSTREAM=${envQuote(result.document.statement.upstream_endpoint)}`,
    `SHINRAI_MODEL_UPSTREAM_IDENTITY=${envQuote(result.identity)}`,
    `SHINRAI_SERVING_CONFIG_DIGEST=${envQuote(result.servingConfigDigest)}`,
    `SHINRAI_MODEL_RUNTIME_ATTESTATION_FILE=${envQuote(resolve(values.attestation))}`,
    `SHINRAI_MODEL_ATTESTATION_PUBLIC_KEY_FILE=${envQuote(resolve(values.public_key))}`,
    `SHINRAI_MODEL_ATTESTATION_PUBLIC_DIR=${envQuote(publicDirectory)}`
  ].join("\n");
  await atomicWrite(values.env, `${env}\n`, 0o600);
}

if (import.meta.url === `file://${process.argv[1]}`) {
  run().catch((error) => {
    process.stderr.write(`[model-runtime-attestation] ERROR: ${error.message}\n`);
    process.exitCode = 1;
  });
}
