#!/usr/bin/env node
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { request as httpRequest } from "node:http";
import { dirname, isAbsolute, resolve } from "node:path";
import { performance } from "node:perf_hooks";

const PRODUCTS = ["corporate", "education", "factory"];
const inferenceProducts = ["corporate", "education"];
const MAX_RESPONSE_BYTES = 16 * 1024 * 1024;
const RETRYABLE_INFERENCE_STATUSES = new Set([502, 503, 504]);
const invariant = (condition, message) => {
  if (!condition) throw new Error(message);
};
const integer = (value, fallback, minimum, maximum, label) => {
  const resolved = Number(value ?? fallback);
  invariant(Number.isSafeInteger(resolved) && resolved >= minimum && resolved <= maximum, `${label} is invalid`);
  return resolved;
};
const hash = (value) => createHash("sha256").update(value).digest("hex");
const percentile = (values, p) => {
  const sorted = [...values].sort((left, right) => left - right);
  return sorted[Math.max(0, Math.ceil((p / 100) * sorted.length) - 1)];
};
const rounded = (value) => Math.round(value * 100) / 100;

const baseUrl = new URL(process.env.SHINRAI_EXPO_BASE_URL ?? "http://127.0.0.1:3210");
invariant(baseUrl.protocol === "http:" && ["127.0.0.1", "localhost"].includes(baseUrl.hostname), "expo stress endpoint must be loopback HTTP");
const publicHost = process.env.SHINRAI_EXPO_PUBLIC_HOST ?? "shinrai.shristyverse.com";
invariant(/^[A-Za-z0-9.-]+$/u.test(publicHost), "expo public host is invalid");
const email = process.env.SHINRAI_OPERATOR_EMAIL;
const passwordFile = process.env.SHINRAI_OPERATOR_PASSWORD_FILE;
invariant(typeof email === "string" && email.length > 3, "operator email is missing");
invariant(typeof passwordFile === "string" && isAbsolute(passwordFile), "operator password file is missing");
const password = (await readFile(passwordFile, "utf8")).trim();
invariant(password.length >= 11 && password.length <= 1024, "operator password is invalid");
const clients = integer(process.env.SHINRAI_EXPO_CLIENTS, 20, 20, 40, "client count");
const timeoutMs = integer(process.env.SHINRAI_EXPO_TIMEOUT_MS, 600_000, 60_000, 900_000, "timeout");
const output = resolve(process.env.SHINRAI_EXPO_OUTPUT ?? `/tmp/shinrai-expo-stress-${Date.now()}.json`);
invariant(isAbsolute(output), "expo output must be absolute");
const runtimeRootSha = process.env.SHINRAI_EXPO_RUNTIME_ROOT_SHA;
invariant(/^[0-9a-f]{40}$/u.test(runtimeRootSha ?? ""), "runtime root SHA is missing or invalid");
const harnessCommit = execFileSync("git", ["rev-parse", "HEAD^{commit}"], {
  encoding: "utf8",
  stdio: ["ignore", "pipe", "pipe"],
}).trim();
invariant(/^[0-9a-f]{40}$/u.test(harnessCommit), "harness commit is invalid");

function cookies(response) {
  const values = typeof response.headers.getSetCookie === "function"
    ? response.headers.getSetCookie()
    : [response.headers.get("set-cookie")].filter(Boolean);
  return Object.fromEntries(values.map((value) => {
    const pair = value.split(";", 1)[0];
    const index = pair.indexOf("=");
    return [pair.slice(0, index), pair.slice(index + 1)];
  }));
}

async function request(path, { method = "GET", cookie = {}, body, origin, timeout = 60_000 } = {}) {
  const target = new URL(path, baseUrl);
  const encodedBody = body instanceof URLSearchParams
    ? Buffer.from(body.toString())
    : body
      ? Buffer.from(JSON.stringify(body))
      : undefined;
  return await new Promise((resolveRequest, rejectRequest) => {
    const clientRequest = httpRequest(target, {
      method,
      headers: {
        host: publicHost,
        ...(Object.keys(cookie).length > 0
          ? { cookie: Object.entries(cookie).map(([key, value]) => `${key}=${value}`).join("; ") }
          : {}),
        ...(origin ? { origin } : {}),
        ...(body ? { "content-type": body instanceof URLSearchParams ? "application/x-www-form-urlencoded" : "application/json" } : {}),
        ...(encodedBody ? { "content-length": String(encodedBody.length) } : {}),
      },
    }, (incoming) => {
      const chunks = [];
      let size = 0;
      incoming.on("data", (chunk) => {
        size += chunk.length;
        if (size > MAX_RESPONSE_BYTES) {
          incoming.destroy(new Error("response exceeds bounded client limit"));
          return;
        }
        chunks.push(chunk);
      });
      incoming.once("error", rejectRequest);
      incoming.once("end", () => {
        const response = {
          status: incoming.statusCode ?? 0,
          headers: {
            get(name) {
              const value = incoming.headers[String(name).toLowerCase()];
              return Array.isArray(value) ? value.join(", ") : value ?? null;
            },
            getSetCookie() {
              const value = incoming.headers["set-cookie"];
              return Array.isArray(value) ? value : value ? [value] : [];
            },
          },
        };
        resolveRequest({ response, text: Buffer.concat(chunks).toString("utf8") });
      });
    });
    clientRequest.setTimeout(timeout, () => {
      const error = new Error("timeout");
      error.name = "AbortError";
      clientRequest.destroy(error);
    });
    clientRequest.once("error", rejectRequest);
    if (encodedBody) clientRequest.write(encodedBody);
    clientRequest.end();
  });
}

async function worker(clientId, gate) {
  await gate;
  const started = performance.now();
  const login = await request("/auth/login", {
    method: "POST",
    body: new URLSearchParams({ email, password }),
  });
  invariant(login.response.status === 303, `client ${clientId} login returned ${login.response.status}`);
  const platform = cookies(login.response)["__Host-shinrai_platform"];
  invariant(platform, `client ${clientId} did not receive a platform session`);
  const launcher = await request("/launcher", { cookie: { "__Host-shinrai_platform": platform } });
  invariant(launcher.response.status === 200, `client ${clientId} launcher returned ${launcher.response.status}`);

  const assertions = {};
  const active = {};
  for (const product of PRODUCTS) {
    const switched = await request(`/auth/switch/${product}`, {
      method: "POST",
      cookie: { "__Host-shinrai_platform": platform },
    });
    invariant(switched.response.status === 303, `client ${clientId} ${product} switch returned ${switched.response.status}`);
    const issued = cookies(switched.response);
    assertions[product] = issued[`__Host-shinrai_${product}`];
    active[product] = issued["__Host-shinrai_active_product"];
    invariant(assertions[product] && active[product], `client ${clientId} ${product} cookies are incomplete`);
    const route = await request(`/${product}`, {
      cookie: {
        "__Host-shinrai_platform": platform,
        [`__Host-shinrai_${product}`]: assertions[product],
        "__Host-shinrai_active_product": active[product],
      },
    });
    invariant(route.response.status === 200, `client ${clientId} ${product} route returned ${route.response.status}`);
  }

  const factoryApi = await request("/factory/api/projects", {
    origin: `https://${publicHost}`,
    cookie: {
      "__Host-shinrai_platform": platform,
      "__Host-shinrai_factory": assertions.factory,
      "__Host-shinrai_active_product": active.factory,
    },
  });
  invariant(factoryApi.response.status === 200, `client ${clientId} Factory origin gate returned ${factoryApi.response.status}`);

  const inferenceProduct = inferenceProducts[clientId % inferenceProducts.length];
  const productCookies = {
    "__Host-shinrai_platform": platform,
    [`__Host-shinrai_${inferenceProduct}`]: assertions[inferenceProduct],
    "__Host-shinrai_active_product": active[inferenceProduct],
  };
  const projectId = `expo-${inferenceProduct}-${Date.now()}-${String(clientId).padStart(2, "0")}`;
  const created = await request("/api/projects", {
    method: "POST",
    cookie: productCookies,
    body: { id: projectId, name: `Synthetic Expo Worker ${clientId}` },
  });
  invariant([200, 201].includes(created.response.status), `client ${clientId} project creation returned ${created.response.status}`);
  let turn;
  let inferenceAttempts = 0;
  while (inferenceAttempts < 2) {
    inferenceAttempts += 1;
    turn = await request(`/${inferenceProduct}/__shinrai/agent/turn`, {
      method: "POST",
      cookie: productCookies,
      timeout: timeoutMs,
      body: {
        project_id: projectId,
        prompt: `Create a minimal static index.html status card containing the text "Synthetic Expo Worker ${clientId} READY". Return only the exact raw JSON artifact contract required by the loaded skill, with no Markdown fences or surrounding prose. Use no scripts or external assets.`,
      },
    });
    if (turn.response.status === 200 || !RETRYABLE_INFERENCE_STATUSES.has(turn.response.status)) break;
    await new Promise((resolveRetry) => setTimeout(resolveRetry, 1_000));
  }
  invariant(turn.response.status === 200, `client ${clientId} inference returned ${turn.response.status}`);
  const envelope = JSON.parse(turn.text);
  invariant(envelope.schema === "shinrai.agent-response.v1", `client ${clientId} response schema is invalid`);
  invariant(envelope.attribution?.label === "Built by Shinrai", `client ${clientId} response attribution is invalid`);
  invariant(envelope.payload?.artifact && typeof envelope.payload.artifact === "object", `client ${clientId} artifact is missing`);
  return {
    client_id: clientId,
    ok: true,
    inference_product: inferenceProduct,
    project_id: projectId,
    platform_session_sha256: hash(platform),
    assertion_sha256: Object.fromEntries(PRODUCTS.map((product) => [product, hash(assertions[product])])),
    duration_ms: rounded(performance.now() - started),
    switches: 3,
    factory_origin_gate: "pass",
    inference_status: 200,
    inference_attempts: inferenceAttempts,
  };
}

let release;
const gate = new Promise((resolveGate) => { release = resolveGate; });
const tasks = Array.from({ length: clients }, (_, clientId) => worker(clientId, gate)
  .catch((error) => ({
    client_id: clientId,
    ok: false,
    error: error?.name === "AbortError" ? "timeout" : String(error?.message ?? "worker_failed").slice(0, 240),
  })));
const wallStarted = performance.now();
release();
const results = await Promise.all(tasks);
const wallMs = performance.now() - wallStarted;
const successful = results.filter((result) => result.ok);
const slotsResponse = await fetch("http://127.0.0.1:8003/slots");
const slots = slotsResponse.ok ? await slotsResponse.json() : [];
const sessionHashes = successful.map((result) => result.platform_session_sha256);
const projectIds = successful.map((result) => result.project_id);
const productAssertionUniqueness = Object.fromEntries(PRODUCTS.map((product) => [
  product,
  new Set(successful.map((result) => result.assertion_sha256[product])).size,
]));
const report = {
  schema: "shinrai.expo-mode-switch-stress.v1",
  generated_at: new Date().toISOString(),
  runtime_root_sha: runtimeRootSha,
  harness_commit: harnessCommit,
  status: successful.length === clients
    && new Set(sessionHashes).size === clients
    && new Set(projectIds).size === clients
    && Object.values(productAssertionUniqueness).every((count) => count === clients)
    && slots.length === 20
    ? "pass"
    : "fail",
  clients,
  successful: successful.length,
  failed: clients - successful.length,
  mode_switches: successful.reduce((sum, result) => sum + result.switches, 0),
  inference_requests: successful.length,
  inference_attempts: successful.reduce((sum, result) => sum + result.inference_attempts, 0),
  retried_workers: successful.filter((result) => result.inference_attempts > 1).length,
  wall_ms: rounded(wallMs),
  p95_worker_ms: successful.length > 0 ? rounded(percentile(successful.map((result) => result.duration_ms), 95)) : null,
  unique_platform_sessions: new Set(sessionHashes).size,
  unique_projects: new Set(projectIds).size,
  unique_product_assertions: productAssertionUniqueness,
  model_slots: slots.length,
  model_slot_contexts: [...new Set(slots.map((slot) => slot.n_ctx))],
  workers: results,
};
await mkdir(dirname(output), { recursive: true });
await writeFile(output, `${JSON.stringify(report, null, 2)}\n`, { mode: 0o600 });
console.log(`[shinrai-expo] ${report.status.toUpperCase()}: ${successful.length}/${clients} workers; switches=${report.mode_switches}; slots=${report.model_slots}; p95=${report.p95_worker_ms}ms; report=${output}`);
if (report.status !== "pass") process.exitCode = 1;
