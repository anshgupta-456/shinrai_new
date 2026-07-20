import { createHash, createPublicKey, verify } from "node:crypto";
import { execFile as execFileCallback } from "node:child_process";
import { constants, createReadStream } from "node:fs";
import { lstat, mkdir, open, readdir, readlink } from "node:fs/promises";
import { promisify } from "node:util";
import { dirname, isAbsolute, relative, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { DatabaseSync } from "node:sqlite";

export const TARGETS_SCHEMA = "shinrai.legacy-retirement-targets.v1";
export const INVENTORY_SCHEMA = "shinrai.legacy-retirement-inventory.v1";
export const ACCEPTANCE_SCHEMA = "shinrai.legacy-retirement-acceptance.v2";
export const ACCEPTANCE_AUTHORITY_SCHEMA = "shinrai.legacy-retirement-acceptance-authority.v1";
export const READINESS_SCHEMA = "shinrai.legacy-retirement-readiness.v2";
export const ACCEPTANCE_AUTHORITY_PATH = "/etc/shinrai/legacy-retirement-acceptance-authority.json";
export const REQUIRED_PRODUCTS = Object.freeze(["corporate", "education"]);
export const MINIMUM_SOAK_SECONDS = 24 * 60 * 60;

const execFile = promisify(execFileCallback);
const WORKSPACE_ROOT = resolve(fileURLToPath(new URL("../..", import.meta.url)));
const CATEGORIES = Object.freeze(["paths", "databases", "credentials", "containers", "volumes", "networks"]);
const FILE_CATEGORIES = new Set(["paths", "databases", "credentials"]);
const DIGEST = /^sha256:[a-f0-9]{64}$/u;
const GIT_SHA = /^[a-f0-9]{40}$/u;
const SHINRAI_PUBLIC_URL = "https://shinrai.shristyverse.com";
const SAFE_NAME = /^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$/u;
const SAFE_ID = /^[A-Za-z0-9][A-Za-z0-9._:@/+~-]{0,255}$/u;
const LEGACY_FILE_ROLES = Object.freeze({
  paths: new Set(["blob_root", "gbrain_index", "hermes_home", "application_source", "deploy_surface"]),
  databases: new Set(["database"]),
  credentials: new Set(["credential"]),
});
const LEGACY_DOCKER_ROLES = Object.freeze({
  containers: new Set(["application", "gbrain", "hermes", "ingest", "ingress"]),
  volumes: new Set(["application_data", "gbrain_data", "session_data"]),
  networks: new Set(["application_network"]),
});
const SHARED_DOCKER_ALLOWLIST = Object.freeze({
  containers: new Set(["shinrai-asr", "shinrai-core-be", "shinrai-core-fe", "shinrai-gbrain", "shinrai-cloudflared", "shinrai-ovis-ocr"]),
  volumes: new Set(["shinrai-product_be-data", "shinrai-product_gbrain-data"]),
  networks: new Set(["shinrai-net"]),
});
const SHARED_LEGACY_DATABASE_PATH = /^\/var\/lib\/docker\/volumes\/shinrai-product_(?:be-data\/_data\/shinrai\.db|gbrain-data\/_data\/ns-[a-f0-9]{32}\.db)$/u;
const SHARED_FACTORY_GUARD_FILES = Object.freeze({
  paths: new Set([
    "/home/dev/.shinrai/identity-ed25519-public.pem",
    "/home/dev/.shinrai/model-attestation/public",
    "/home/dev/projects/shinrai-ws/deploy/ingress/Caddyfile.origin-compat",
    "/home/dev/projects/shinrai-ws/deploy/ingress/cloudflared-config.yml",
    "/home/dev/projects/shinrai-ws/deploy/shinrai-design/Caddyfile.candidate",
    "/home/dev/projects/shinrai-ws/projects/Shinrai-Corporate/agents",
    "/home/dev/projects/shinrai-ws/projects/Shinrai-Corporate/edition.json",
    "/home/dev/projects/shinrai-ws/projects/Shinrai-Corporate/skills",
    "/home/dev/projects/shinrai-ws/projects/Shinrai-Education/agents",
    "/home/dev/projects/shinrai-ws/projects/Shinrai-Education/edition.json",
    "/home/dev/projects/shinrai-ws/projects/Shinrai-Education/skills",
    "/mnt/d/models",
  ]),
  credentials: new Set([
    "/home/dev/.shinrai/cloudflared-credentials.json",
    "/home/dev/.shinrai/identity-ed25519-private.pem",
    "/home/dev/.shinrai/shinrai-design-secrets/corporate/approval-execution-private.pem",
    "/home/dev/.shinrai/shinrai-design-secrets/corporate/approval-execution-public.pem",
    "/home/dev/.shinrai/shinrai-design-secrets/corporate/approval-key",
    "/home/dev/.shinrai/shinrai-design-secrets/corporate/connector-credential-key",
    "/home/dev/.shinrai/shinrai-design-secrets/corporate/genius-upstream-token",
    "/home/dev/.shinrai/shinrai-design-secrets/corporate/meeting-draft-private.pem",
    "/home/dev/.shinrai/shinrai-design-secrets/corporate/meeting-draft-public.pem",
    "/home/dev/.shinrai/shinrai-design-secrets/corporate/model-proxy-token",
    "/home/dev/.shinrai/shinrai-design-secrets/education/approval-execution-token",
    "/home/dev/.shinrai/shinrai-design-secrets/education/approval-key.base64",
    "/home/dev/.shinrai/shinrai-design-secrets/education/genius-upstream-token",
    "/home/dev/.shinrai/shinrai-design-secrets/education/model-proxy-token",
    "/home/dev/.shinrai/shinrai-design-secrets/operator-password",
  ]),
});
const SHARED_FACTORY_GUARD_CONTAINERS = new Map([
  ["llm-embed", "application"],
  ["llm-genius", "application"],
  ["llm-rerank", "application"],
  ["shinrai-cloudflared", "ingress"],
  ["shinrai-corporate-agent-runner-1", "application"],
  ["shinrai-corporate-approval-executor-1", "application"],
  ["shinrai-corporate-communications-1", "application"],
  ["shinrai-corporate-edition-1", "application"],
  ["shinrai-corporate-gbrain-1", "gbrain"],
  ["shinrai-corporate-ingest-1", "ingest"],
  ["shinrai-corporate-meeting-1", "application"],
  ["shinrai-corporate-model-proxy-1", "application"],
  ["shinrai-design-candidate-edge-1", "ingress"],
  ["shinrai-design-candidate-identity-device-broker-1", "application"],
  ["shinrai-design-candidate-identity-seed-1", "application"],
  ["shinrai-design-candidate-portal-1", "application"],
  ["shinrai-education-agent-runner-1", "application"],
  ["shinrai-education-approval-executor-1", "application"],
  ["shinrai-education-assessment-1", "application"],
  ["shinrai-education-edition-1", "application"],
  ["shinrai-education-gbrain-1", "gbrain"],
  ["shinrai-education-ingest-1", "ingest"],
  ["shinrai-education-model-proxy-1", "application"],
  ["shinrai-ingress-origin-compat", "ingress"],
]);
const SHARED_FACTORY_GUARD_NETWORKS = new Set([
  "llm-stack-net",
  "shinrai-corporate-connectors-candidate",
  "shinrai-corporate_corporate-approval-net",
  "shinrai-corporate_corporate-net",
  "shinrai-edge-candidate",
  "shinrai-education_education-approval-net",
  "shinrai-education_education-net",
  "shinrai-meeting-identity-net",
  "shinrai-platform-identity-net",
]);
const SHARED_FACTORY_GUARD_VOLUMES = new Map([
  ["shinrai-corporate_corporate-approvals", Object.freeze({ role: "application_data", mount_path: "/var/lib/docker/volumes/shinrai-corporate_corporate-approvals/_data" })],
  ["shinrai-corporate_corporate-blobs", Object.freeze({ role: "application_data", mount_path: "/var/lib/docker/volumes/shinrai-corporate_corporate-blobs/_data" })],
  ["shinrai-corporate_corporate-communications", Object.freeze({ role: "application_data", mount_path: "/var/lib/docker/volumes/shinrai-corporate_corporate-communications/_data" })],
  ["shinrai-corporate_corporate-data", Object.freeze({ role: "application_data", mount_path: "/var/lib/docker/volumes/shinrai-corporate_corporate-data/_data" })],
  ["shinrai-corporate_corporate-gbrain", Object.freeze({ role: "gbrain_data", mount_path: "/var/lib/docker/volumes/shinrai-corporate_corporate-gbrain/_data" })],
  ["shinrai-corporate_corporate-grok-home", Object.freeze({ role: "session_data", mount_path: "/var/lib/docker/volumes/shinrai-corporate_corporate-grok-home/_data" })],
  ["shinrai-corporate_corporate-meeting", Object.freeze({ role: "application_data", mount_path: "/var/lib/docker/volumes/shinrai-corporate_corporate-meeting/_data" })],
  ["shinrai-corporate_corporate-memory", Object.freeze({ role: "application_data", mount_path: "/var/lib/docker/volumes/shinrai-corporate_corporate-memory/_data" })],
  ["shinrai-corporate_corporate-sessions", Object.freeze({ role: "session_data", mount_path: "/var/lib/docker/volumes/shinrai-corporate_corporate-sessions/_data" })],
  ["shinrai-design-candidate_shinrai-corporate-auth-candidate", Object.freeze({ role: "session_data", mount_path: "/var/lib/docker/volumes/shinrai-design-candidate_shinrai-corporate-auth-candidate/_data" })],
  ["shinrai-design-candidate_shinrai-education-auth-candidate", Object.freeze({ role: "session_data", mount_path: "/var/lib/docker/volumes/shinrai-design-candidate_shinrai-education-auth-candidate/_data" })],
  ["shinrai-design-candidate_shinrai-factory-auth-candidate", Object.freeze({ role: "session_data", mount_path: "/var/lib/docker/volumes/shinrai-design-candidate_shinrai-factory-auth-candidate/_data" })],
  ["shinrai-design-candidate_shinrai-identity-candidate", Object.freeze({ role: "session_data", mount_path: "/var/lib/docker/volumes/shinrai-design-candidate_shinrai-identity-candidate/_data" })],
  ["shinrai-education_education-approvals", Object.freeze({ role: "application_data", mount_path: "/var/lib/docker/volumes/shinrai-education_education-approvals/_data" })],
  ["shinrai-education_education-assessment", Object.freeze({ role: "application_data", mount_path: "/var/lib/docker/volumes/shinrai-education_education-assessment/_data" })],
  ["shinrai-education_education-blobs", Object.freeze({ role: "application_data", mount_path: "/var/lib/docker/volumes/shinrai-education_education-blobs/_data" })],
  ["shinrai-education_education-data", Object.freeze({ role: "application_data", mount_path: "/var/lib/docker/volumes/shinrai-education_education-data/_data" })],
  ["shinrai-education_education-gbrain", Object.freeze({ role: "gbrain_data", mount_path: "/var/lib/docker/volumes/shinrai-education_education-gbrain/_data" })],
  ["shinrai-education_education-grok-home", Object.freeze({ role: "session_data", mount_path: "/var/lib/docker/volumes/shinrai-education_education-grok-home/_data" })],
  ["shinrai-education_education-memory", Object.freeze({ role: "application_data", mount_path: "/var/lib/docker/volumes/shinrai-education_education-memory/_data" })],
  ["shinrai-education_education-sessions", Object.freeze({ role: "session_data", mount_path: "/var/lib/docker/volumes/shinrai-education_education-sessions/_data" })],
]);
const FORBIDDEN_FILE_SEGMENTS = new Set(["factory", "models", "candidate", "exclusive-gpu-models"]);

function invariant(condition, message) {
  if (!condition) throw new Error(message);
}

function record(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value) && Object.getPrototypeOf(value) === Object.prototype;
}

function exactKeys(value, expected, label) {
  invariant(record(value), `${label} must be an object`);
  const actual = Object.keys(value).sort();
  const wanted = [...expected].sort();
  invariant(actual.length === wanted.length && actual.every((key, index) => key === wanted[index]), `${label} fields are invalid`);
}

export function canonicalJson(value) {
  if (Array.isArray(value)) return `[${value.map(canonicalJson).join(",")}]`;
  if (record(value)) return `{${Object.keys(value).sort().map((key) => `${JSON.stringify(key)}:${canonicalJson(value[key])}`).join(",")}}`;
  invariant(value === null || typeof value === "string" || typeof value === "boolean" || (typeof value === "number" && Number.isFinite(value)), "document contains a non-canonical value");
  return JSON.stringify(value);
}

export function sha256(value) {
  return `sha256:${createHash("sha256").update(value).digest("hex")}`;
}

function sameProducts(value) {
  return Array.isArray(value) && value.length === REQUIRED_PRODUCTS.length && value.every((product, index) => product === REQUIRED_PRODUCTS[index]);
}

function pathContains(parent, child) {
  const relation = relative(parent, child);
  return relation === "" || (!relation.startsWith(`..${sep}`) && relation !== "..");
}

function pathsOverlap(left, right) {
  return pathContains(left, right) || pathContains(right, left);
}

function pathSegments(path) {
  return resolve(path).split(sep).filter(Boolean).map((segment) => segment.toLowerCase());
}

function protectedRoots(workspaceRoot) {
  return [
    workspaceRoot,
    "/mnt/d/models",
    "/mnt/e/ai/models-archive",
    "/mnt/f/models",
  ].map((path) => resolve(path));
}

function normalizeFileTarget(entry, category, { workspaceRoot, factory = false }) {
  exactKeys(entry, factory ? ["path", "role"] : ["path", "product", "role"], `${factory ? "Factory" : "legacy"} ${category} target`);
  invariant(typeof entry.path === "string" && isAbsolute(entry.path) && resolve(entry.path) === entry.path, `${category} path must be absolute and canonical`);
  invariant(LEGACY_FILE_ROLES[category].has(entry.role), `${category} role is not allowlisted`);
  const segments = pathSegments(entry.path);
  if (factory) {
    const sharedIngressGuard = SHARED_FACTORY_GUARD_FILES[category]?.has(entry.path) === true;
    invariant(sharedIngressGuard || segments.some((segment) => segment.includes("factory")), `Factory ${category} path must contain a Factory boundary or exact shared-ingress guard`);
    return Object.freeze({ path: entry.path, role: entry.role });
  }
  invariant(["corporate", "education", "shared"].includes(entry.product), `${category} product is invalid`);
  const sharedVolumeDatabase = category === "databases"
    && entry.product === "shared"
    && SHARED_LEGACY_DATABASE_PATH.test(entry.path);
  if (!sharedVolumeDatabase) {
    invariant(segments.includes("legacy"), `${category} path must be inside an explicit legacy boundary`);
    invariant(entry.product === "shared" ? segments.includes("core") : segments.includes(entry.product), `${category} path does not match its product boundary`);
  }
  invariant(!segments.some((segment) => FORBIDDEN_FILE_SEGMENTS.has(segment) || segment.includes("factory")), `${category} path enters a protected runtime boundary`);
  for (const root of protectedRoots(workspaceRoot)) invariant(!pathsOverlap(resolve(entry.path), root), `${category} path overlaps a protected workspace or model root`);
  return Object.freeze({ path: entry.path, product: entry.product, role: entry.role });
}

function productDockerName(name, product) {
  const lowered = name.toLowerCase();
  const tokens = lowered.split(/[._-]+/u);
  return tokens[0] === "shinrai"
    && tokens.includes(product)
    && tokens.includes("legacy");
}

function normalizeDockerTarget(entry, category, { factory = false }) {
  const factoryFields = category === "volumes" ? ["name", "role", "mount_path"] : ["name", "role"];
  exactKeys(entry, factory ? factoryFields : ["name", "product", "role"], `${factory ? "Factory" : "legacy"} ${category} target`);
  invariant(typeof entry.name === "string" && SAFE_NAME.test(entry.name), `${category} name is invalid`);
  invariant(LEGACY_DOCKER_ROLES[category].has(entry.role), `${category} role is not allowlisted`);
  if (factory) {
    const sharedDependencyGuard = (category === "containers"
      && SHARED_FACTORY_GUARD_CONTAINERS.get(entry.name) === entry.role)
      || (category === "networks"
        && entry.role === "application_network"
        && SHARED_FACTORY_GUARD_NETWORKS.has(entry.name))
      || (category === "volumes"
        && SHARED_FACTORY_GUARD_VOLUMES.get(entry.name)?.role === entry.role
        && SHARED_FACTORY_GUARD_VOLUMES.get(entry.name)?.mount_path === entry.mount_path);
    invariant(sharedDependencyGuard || entry.name.toLowerCase().includes("factory"), `Factory ${category} name must contain Factory or be an exact shared dependency guard`);
    if (category === "volumes") {
      invariant(typeof entry.mount_path === "string" && isAbsolute(entry.mount_path) && resolve(entry.mount_path) === entry.mount_path, "Factory volume mount_path must be absolute and canonical");
      invariant(sharedDependencyGuard || pathSegments(entry.mount_path).some((segment) => segment.includes("factory")), "Factory volume mount_path must contain a Factory boundary or exact shared dependency guard");
      return Object.freeze({ name: entry.name, role: entry.role, mount_path: entry.mount_path });
    }
    return Object.freeze({ name: entry.name, role: entry.role });
  }
  invariant(["corporate", "education", "shared"].includes(entry.product), `${category} product is invalid`);
  invariant(!entry.name.toLowerCase().includes("factory"), `${category} deletion set contains Factory`);
  if (entry.product === "shared") invariant(SHARED_DOCKER_ALLOWLIST[category].has(entry.name), `${category} shared resource is not allowlisted`);
  else invariant(productDockerName(entry.name, entry.product), `${category} product resource is not allowlisted`);
  return Object.freeze({ name: entry.name, product: entry.product, role: entry.role });
}

function sortedTargets(values, category) {
  const locator = FILE_CATEGORIES.has(category) ? "path" : "name";
  return [...values].sort((left, right) => left[locator].localeCompare(right[locator], "en"));
}

function assertNoDuplicatesOrOverlaps(legacy, factoryGuard) {
  for (const category of CATEGORIES) {
    const locator = FILE_CATEGORIES.has(category) ? "path" : "name";
    const legacyValues = legacy[category].map((entry) => entry[locator]);
    const factoryValues = factoryGuard[category].map((entry) => entry[locator]);
    invariant(new Set(legacyValues).size === legacyValues.length, `legacy ${category} contains duplicates`);
    invariant(new Set(factoryValues).size === factoryValues.length, `Factory ${category} contains duplicates`);
    for (const value of legacyValues) {
      invariant(!value.toLowerCase().includes("factory"), `legacy ${category} deletion set contains Factory`);
      invariant(!factoryValues.includes(value), `legacy ${category} overlaps Factory`);
    }
  }
  const legacyFiles = [
    ...legacy.paths.map((entry) => ({ ...entry, category: "paths" })),
    ...legacy.databases.map((entry) => ({ ...entry, category: "databases" })),
    ...legacy.credentials.map((entry) => ({ ...entry, category: "credentials" })),
  ];
  const factoryFiles = [
    ...factoryGuard.paths,
    ...factoryGuard.databases,
    ...factoryGuard.credentials,
    ...factoryGuard.volumes.map((entry) => ({ path: entry.mount_path })),
  ];
  for (let left = 0; left < legacyFiles.length; left += 1) {
    for (let right = left + 1; right < legacyFiles.length; right += 1) {
      const leftTarget = legacyFiles[left];
      const rightTarget = legacyFiles[right];
      if (pathsOverlap(leftTarget.path, rightTarget.path)) {
        const classifiedChild = (parent, child) => parent.category === "paths"
          && child.category !== "paths"
          && parent.product === child.product
          && parent.path !== child.path
          && pathContains(parent.path, child.path);
        invariant(
          classifiedChild(leftTarget, rightTarget) || classifiedChild(rightTarget, leftTarget),
          "legacy file deletion targets overlap",
        );
      }
    }
    for (const factory of factoryFiles) invariant(!pathsOverlap(legacyFiles[left].path, factory.path), "legacy file deletion target overlaps Factory");
  }
}

export function validateTargetManifest(value, { workspaceRoot = WORKSPACE_ROOT } = {}) {
  exactKeys(value, ["schema", "products", "legacy", "factory_guard"], "retirement targets");
  invariant(value.schema === TARGETS_SCHEMA, "retirement targets schema is unsupported");
  invariant(sameProducts(value.products), "products must be exactly corporate,education in that order");
  exactKeys(value.legacy, CATEGORIES, "legacy resource set");
  exactKeys(value.factory_guard, CATEGORIES, "Factory guard set");
  const legacy = {};
  const factoryGuard = {};
  for (const category of CATEGORIES) {
    invariant(Array.isArray(value.legacy[category]) && value.legacy[category].length > 0, `legacy ${category} allowlist cannot be empty`);
    invariant(Array.isArray(value.factory_guard[category]) && value.factory_guard[category].length > 0, `Factory ${category} guard cannot be empty`);
    legacy[category] = sortedTargets(value.legacy[category].map((entry) => FILE_CATEGORIES.has(category)
      ? normalizeFileTarget(entry, category, { workspaceRoot })
      : normalizeDockerTarget(entry, category, {})), category);
    factoryGuard[category] = sortedTargets(value.factory_guard[category].map((entry) => FILE_CATEGORIES.has(category)
      ? normalizeFileTarget(entry, category, { workspaceRoot, factory: true })
      : normalizeDockerTarget(entry, category, { factory: true })), category);
  }
  const declaredProducts = new Set(CATEGORIES.flatMap((category) => legacy[category].map((entry) => entry.product)));
  invariant(declaredProducts.has("corporate") && declaredProducts.has("education"), "legacy allowlist must contain both Corporate and Education resources");
  assertNoDuplicatesOrOverlaps(legacy, factoryGuard);
  return Object.freeze({
    schema: TARGETS_SCHEMA,
    products: REQUIRED_PRODUCTS,
    legacy: Object.freeze(legacy),
    factory_guard: Object.freeze(factoryGuard),
  });
}

function hashFileEntries(entries) {
  return sha256(canonicalJson(entries.map((entry) => ({ path: entry.path, bytes: entry.bytes, sha256: entry.sha256 }))));
}

async function regularFileDigest(path) {
  const digest = createHash("sha256");
  let bytes = 0;
  await new Promise((completed, rejected) => {
    const stream = createReadStream(path);
    stream.on("data", (chunk) => {
      bytes += chunk.length;
      if (!Number.isSafeInteger(bytes)) stream.destroy(new Error("inventory byte count exceeds the safe integer range"));
      else digest.update(chunk);
    });
    stream.on("error", rejected);
    stream.on("end", completed);
  });
  return { bytes, sha256: `sha256:${digest.digest("hex")}` };
}

async function assertNoSymlinkComponents(path) {
  const chain = [];
  let current = resolve(path);
  while (true) {
    chain.push(current);
    const parent = dirname(current);
    if (parent === current) break;
    current = parent;
  }
  for (const component of chain.reverse()) {
    let metadata;
    try { metadata = await lstat(component); } catch (error) {
      if (error?.code === "ENOENT") continue;
      throw error;
    }
    invariant(!metadata.isSymbolicLink(), `inventory path has a symlink component: ${component}`);
  }
}

async function symlinkDigest(path) {
  const target = await readlink(path);
  const bytes = Buffer.byteLength(target, "utf8");
  return {
    bytes,
    sha256: sha256(`symlink:${target}`),
  };
}

async function walkFiles(root, { allowSymlinks = false } = {}) {
  await assertNoSymlinkComponents(root);
  let metadata;
  try { metadata = await lstat(root); } catch (error) {
    if (error?.code === "ENOENT") return { present: false, entries: [] };
    throw error;
  }
  invariant(!metadata.isSymbolicLink(), `inventory path cannot be a symlink: ${root}`);
  const entries = [];
  const visit = async (path, relativePath) => {
    const current = await lstat(path);
    if (current.isSymbolicLink()) {
      invariant(allowSymlinks, `inventory path contains a symlink: ${path}`);
      const digest = await symlinkDigest(path);
      entries.push({ path: relativePath || ".", ...digest });
      return;
    }
    if (current.isDirectory()) {
      const children = await readdir(path, { withFileTypes: true });
      children.sort((left, right) => left.name.localeCompare(right.name, "en"));
      for (const child of children) await visit(resolve(path, child.name), relativePath ? `${relativePath}/${child.name}` : child.name);
      return;
    }
    invariant(current.isFile(), `inventory path contains a non-regular entry: ${path}`);
    const digest = await regularFileDigest(path);
    entries.push({ path: relativePath || ".", ...digest });
  };
  await visit(root, "");
  return { present: true, entries };
}

function aggregateFileSnapshot(target, walked) {
  const byteCount = walked.entries.reduce((sum, entry) => sum + entry.bytes, 0);
  invariant(Number.isSafeInteger(byteCount), "inventory byte count exceeds the safe integer range");
  return Object.freeze({
    ...target,
    present: walked.present,
    file_count: walked.entries.length,
    byte_count: byteCount,
    inventory_hash: hashFileEntries(walked.entries),
  });
}

function quoteSqliteIdentifier(value) {
  return `"${String(value).replaceAll('"', '""')}"`;
}

function sqliteRowCount(path) {
  const database = new DatabaseSync(path, { readOnly: true });
  try {
    database.exec("BEGIN");
    const tables = database.prepare("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name").all();
    let count = 0;
    for (const table of tables) {
      const row = database.prepare(`SELECT COUNT(*) AS count FROM ${quoteSqliteIdentifier(table.name)}`).get();
      invariant(Number.isSafeInteger(row.count) && row.count >= 0, "database row count is invalid");
      count += row.count;
      invariant(Number.isSafeInteger(count), "database row count exceeds the safe integer range");
    }
    database.exec("ROLLBACK");
    return count;
  } finally {
    if (database.isTransaction) database.exec("ROLLBACK");
    database.close();
  }
}

export async function snapshotFilesystemResource(category, target) {
  invariant(FILE_CATEGORIES.has(category), "filesystem snapshot category is invalid");
  if (category !== "databases") {
    const allowSymlinks = category === "paths" && target.role === "application_source";
    const walked = await walkFiles(target.path, { allowSymlinks });
    if (category === "credentials" && walked.present) {
      invariant(walked.entries.length === 1 && walked.entries[0].path === ".", "credential inventory entry must be one regular file");
    }
    return aggregateFileSnapshot(target, walked);
  }
  const sidecars = [target.path, `${target.path}-wal`, `${target.path}-shm`];
  const entries = [];
  let basePresent = false;
  let anyPresent = false;
  for (const path of sidecars) {
    const walked = await walkFiles(path);
    if (!walked.present) continue;
    anyPresent = true;
    basePresent = path === target.path || basePresent;
    invariant(walked.entries.length === 1 && walked.entries[0].path === ".", "database inventory entry must be a regular file");
    entries.push({ ...walked.entries[0], path: path === target.path ? "." : path.slice(target.path.length) });
  }
  const snapshot = aggregateFileSnapshot(target, { present: anyPresent, entries });
  return Object.freeze({ ...snapshot, row_count: basePresent ? sqliteRowCount(target.path) : 0 });
}

function dockerCommand(category) {
  if (category === "containers") return "container";
  if (category === "volumes") return "volume";
  if (category === "networks") return "network";
  throw new Error("Docker inventory category is invalid");
}

async function dockerInspect(category, name) {
  try {
    const result = await execFile("docker", [dockerCommand(category), "inspect", name], { encoding: "utf8", maxBuffer: 4 * 1024 * 1024 });
    const parsed = JSON.parse(result.stdout);
    invariant(Array.isArray(parsed) && parsed.length === 1 && record(parsed[0]), `Docker ${category} inspect returned an invalid document`);
    return parsed[0];
  } catch (error) {
    const message = `${error?.stderr ?? ""}\n${error?.message ?? ""}`;
    if (/no such (?:container|volume|network|object)/iu.test(message)) return undefined;
    throw error;
  }
}

function normalizedDockerDescriptor(category, inspected) {
  if (category === "containers") return {
    id: inspected.Id,
    image: inspected.Config?.Image,
    name: String(inspected.Name ?? "").replace(/^\//u, ""),
    running: inspected.State?.Running === true,
    networks: Object.keys(inspected.NetworkSettings?.Networks ?? {}).sort(),
    volumes: (inspected.Mounts ?? []).filter((mount) => mount.Type === "volume").map((mount) => mount.Name).filter(Boolean).sort(),
    paths: (inspected.Mounts ?? []).filter((mount) => mount.Type === "bind").map((mount) => mount.Source).filter(Boolean).sort(),
  };
  if (category === "volumes") return {
    driver: inspected.Driver,
    mountpoint: inspected.Mountpoint,
    name: inspected.Name,
  };
  return {
    driver: inspected.Driver,
    id: inspected.Id,
    internal: inspected.Internal === true,
    name: inspected.Name,
  };
}

async function snapshotDockerResource(category, target) {
  const inspected = await dockerInspect(category, target.name);
  if (!inspected) return Object.freeze({
    ...target,
    present: false,
    object_count: 0,
    ...(category === "volumes" && Object.hasOwn(target, "mount_path") ? { file_count: 0 } : {}),
    byte_count: 0,
    inventory_hash: sha256(canonicalJson({ present: false })),
  });
  const descriptor = normalizedDockerDescriptor(category, inspected);
  invariant(descriptor.name === target.name, `Docker ${category} inspect identity changed`);
  if (category === "volumes" && Object.hasOwn(target, "mount_path")) {
    invariant(descriptor.mountpoint === target.mount_path, "Factory volume mountpoint differs from its guarded mount_path");
    const walked = await walkFiles(target.mount_path);
    invariant(walked.present, "Factory volume mount_path is absent");
    const byteCount = walked.entries.reduce((sum, entry) => sum + entry.bytes, 0);
    invariant(Number.isSafeInteger(byteCount), "Factory volume byte count exceeds the safe integer range");
    const contentHash = hashFileEntries(walked.entries);
    return Object.freeze({
      ...target,
      present: true,
      object_count: 1,
      file_count: walked.entries.length,
      byte_count: byteCount,
      inventory_hash: sha256(canonicalJson({ descriptor, content_hash: contentHash, file_count: walked.entries.length, byte_count: byteCount })),
    });
  }
  return Object.freeze({
    ...target,
    present: true,
    object_count: 1,
    byte_count: 0,
    inventory_hash: sha256(canonicalJson(descriptor)),
  });
}

async function dockerRelationships(category, target) {
  const inspected = await dockerInspect(category, target.name);
  if (!inspected) return { present: false, running: false, containers: [], networks: [], volumes: [], paths: [] };
  const descriptor = normalizedDockerDescriptor(category, inspected);
  let volumeContainers = [];
  if (category === "volumes") {
    const result = await execFile("docker", ["container", "ls", "--all", "--filter", `volume=${target.name}`, "--format", "{{.Names}}"], {
      encoding: "utf8",
      maxBuffer: 1024 * 1024,
    });
    volumeContainers = result.stdout.split(/\r?\n/u).map((name) => name.trim()).filter(Boolean).sort();
  }
  return {
    present: true,
    running: category === "containers" && descriptor.running,
    containers: category === "networks"
      ? Object.values(inspected.Containers ?? {}).map((container) => container.Name).filter(Boolean).sort()
      : volumeContainers,
    networks: category === "containers" ? descriptor.networks : [],
    volumes: category === "containers" ? descriptor.volumes : [],
    paths: category === "containers" ? descriptor.paths : [],
  };
}

export function createRealRetirementAdapter() {
  return Object.freeze({
    snapshot: (category, target) => FILE_CATEGORIES.has(category)
      ? snapshotFilesystemResource(category, target)
      : snapshotDockerResource(category, target),
    relationships: dockerRelationships,
  });
}

function validateSnapshot(snapshot, category, target) {
  invariant(record(snapshot), `${category} inventory snapshot is invalid`);
  const locator = FILE_CATEGORIES.has(category) ? "path" : "name";
  invariant(snapshot[locator] === target[locator] && snapshot.role === target.role, `${category} inventory identity changed`);
  if (Object.hasOwn(target, "product")) invariant(snapshot.product === target.product, `${category} inventory product changed`);
  if (Object.hasOwn(target, "mount_path")) invariant(snapshot.mount_path === target.mount_path, `${category} inventory mount_path changed`);
  invariant(typeof snapshot.present === "boolean" && DIGEST.test(snapshot.inventory_hash), `${category} inventory attestation is invalid`);
  invariant(Number.isSafeInteger(snapshot.byte_count) && snapshot.byte_count >= 0, `${category} inventory byte count is invalid`);
  if (FILE_CATEGORIES.has(category)) invariant(Number.isSafeInteger(snapshot.file_count) && snapshot.file_count >= 0, `${category} inventory file count is invalid`);
  else invariant(Number.isSafeInteger(snapshot.object_count) && snapshot.object_count >= 0 && snapshot.object_count <= 1, `${category} inventory object count is invalid`);
  if (category === "volumes" && Object.hasOwn(target, "mount_path")) invariant(Number.isSafeInteger(snapshot.file_count) && snapshot.file_count >= 0, "Factory volume inventory file count is invalid");
  if (category === "databases") invariant(Number.isSafeInteger(snapshot.row_count) && snapshot.row_count >= 0, "database inventory row count is invalid");
  return Object.freeze(structuredClone(snapshot));
}

export async function snapshotResourceSet(specification, adapter) {
  const result = {};
  for (const category of CATEGORIES) {
    result[category] = [];
    for (const target of specification[category]) result[category].push(validateSnapshot(await adapter.snapshot(category, target), category, target));
    result[category] = Object.freeze(result[category]);
  }
  return Object.freeze(result);
}

export function snapshotDigest(snapshot) {
  return sha256(canonicalJson(snapshot));
}

function factoryLocatorSets(factoryGuard) {
  return {
    containers: new Set(factoryGuard.containers.map((entry) => entry.name)),
    volumes: new Set(factoryGuard.volumes.map((entry) => entry.name)),
    networks: new Set(factoryGuard.networks.map((entry) => entry.name)),
    paths: [
      ...factoryGuard.paths,
      ...factoryGuard.databases,
      ...factoryGuard.credentials,
      ...factoryGuard.volumes.map((entry) => ({ path: entry.mount_path })),
    ].map((entry) => entry.path),
  };
}

function factoryRelationship(value, exactNames) {
  return typeof value === "string" && (value.toLowerCase().includes("factory") || exactNames.has(value));
}

function validateRelationships(relations, category) {
  invariant(record(relations) && typeof relations.present === "boolean", `${category} relationship inventory is invalid`);
  invariant(typeof relations.running === "boolean", `${category} relationship running state is invalid`);
  for (const field of ["containers", "networks", "volumes", "paths"]) {
    invariant(Array.isArray(relations[field]) && relations[field].every((entry) => typeof entry === "string"), `${category} relationship ${field} are invalid`);
  }
  return relations;
}

async function assertLegacyStoppedAndSeparated(manifest, adapter) {
  const factory = factoryLocatorSets(manifest.factory_guard);
  const legacyNetworks = new Set(manifest.legacy.networks.map((entry) => entry.name));
  for (const category of ["containers", "volumes", "networks"]) {
    for (const target of manifest.legacy[category]) {
      const relations = validateRelationships(await adapter.relationships(category, target), category);
      if (!relations.present) continue;
      if (category === "containers") invariant(relations.running === false, `legacy container must be stopped before inventory: ${target.name}`);
      for (const name of relations.containers ?? []) invariant(!factoryRelationship(name, factory.containers), `${category} resource is connected to a Factory container`);
      for (const name of relations.networks ?? []) {
        const sharedGuardReference = SHARED_FACTORY_GUARD_NETWORKS.has(name) && !legacyNetworks.has(name);
        invariant(sharedGuardReference || !factoryRelationship(name, factory.networks), `${category} resource is connected to a Factory network`);
      }
      for (const name of relations.volumes ?? []) invariant(!factoryRelationship(name, factory.volumes), `${category} resource is connected to a Factory volume`);
      for (const path of relations.paths ?? []) {
        const resolvedPath = resolve(path);
        const overlappingFactoryPath = factory.paths.find((factoryPath) => pathsOverlap(resolvedPath, factoryPath));
        const sharedBindReference = category === "containers"
          && overlappingFactoryPath !== undefined
          && SHARED_FACTORY_GUARD_FILES.paths.has(overlappingFactoryPath);
        invariant(
          sharedBindReference || (!path.toLowerCase().includes("factory") && overlappingFactoryPath === undefined),
          `${category} resource is connected to a Factory path`,
        );
      }
    }
  }
}

async function assertFactoryDependenciesCovered(manifest, adapter) {
  const factory = factoryLocatorSets(manifest.factory_guard);
  const legacyVolumes = new Set(manifest.legacy.volumes.map((entry) => entry.name));
  const legacyNetworks = new Set(manifest.legacy.networks.map((entry) => entry.name));
  const legacyPaths = [...manifest.legacy.paths, ...manifest.legacy.databases, ...manifest.legacy.credentials].map((entry) => entry.path);
  for (const target of manifest.factory_guard.containers) {
    const relations = validateRelationships(await adapter.relationships("containers", target), "Factory containers");
    invariant(relations.present, `Factory container dependency guard is absent: ${target.name}`);
    for (const name of relations.volumes) {
      invariant(!legacyVolumes.has(name), "Factory container uses a legacy deletion volume");
      invariant(factory.volumes.has(name), `Factory container volume dependency is not guarded: ${name}`);
    }
    for (const name of relations.networks) {
      invariant(!legacyNetworks.has(name), "Factory container uses a legacy deletion network");
      invariant(factory.networks.has(name), `Factory container network dependency is not guarded: ${name}`);
    }
    for (const path of relations.paths) {
      invariant(isAbsolute(path), "Factory container bind dependency must be absolute");
      const canonical = resolve(path);
      invariant(!legacyPaths.some((legacyPath) => pathsOverlap(canonical, legacyPath)), "Factory container bind dependency overlaps a legacy deletion path");
      invariant(factory.paths.some((guardPath) => pathContains(guardPath, canonical)), `Factory container bind dependency is not guarded: ${canonical}`);
    }
  }
  for (const category of ["volumes", "networks"]) {
    for (const target of manifest.factory_guard[category]) {
      const relations = validateRelationships(await adapter.relationships(category, target), `Factory ${category}`);
      invariant(relations.present, `Factory ${category} dependency guard is absent: ${target.name}`);
      for (const name of relations.containers) invariant(factory.containers.has(name), `Factory ${category} is used by an unguarded container: ${name}`);
    }
  }
}

function assertFactoryPresent(factorySnapshot) {
  for (const category of CATEGORIES) {
    for (const resource of factorySnapshot[category]) invariant(resource.present, `Factory ${category} guard resource is absent: ${resource.path ?? resource.name}`);
  }
}

export async function buildRetirementInventory({ targets, adapter, now = () => Math.floor(Date.now() / 1000) }) {
  const manifest = validateTargetManifest(targets);
  invariant(adapter && typeof adapter.snapshot === "function" && typeof adapter.relationships === "function", "retirement inventory adapter is invalid");
  await assertLegacyStoppedAndSeparated(manifest, adapter);
  await assertFactoryDependenciesCovered(manifest, adapter);
  const [legacy, factory] = await Promise.all([
    snapshotResourceSet(manifest.legacy, adapter),
    snapshotResourceSet(manifest.factory_guard, adapter),
  ]);
  assertFactoryPresent(factory);
  const body = {
    schema: INVENTORY_SCHEMA,
    products: REQUIRED_PRODUCTS,
    created_at: now(),
    targets_hash: sha256(canonicalJson(manifest)),
    legacy,
    factory,
    legacy_snapshot_hash: snapshotDigest(legacy),
    factory_snapshot_hash: snapshotDigest(factory),
  };
  invariant(Number.isSafeInteger(body.created_at) && body.created_at > 0, "inventory creation time is invalid");
  return Object.freeze({ ...body, inventory_hash: sha256(canonicalJson(body)) });
}

export function validateInventory(value) {
  exactKeys(value, ["schema", "products", "created_at", "targets_hash", "legacy", "factory", "legacy_snapshot_hash", "factory_snapshot_hash", "inventory_hash"], "retirement inventory");
  invariant(value.schema === INVENTORY_SCHEMA && sameProducts(value.products), "retirement inventory identity is invalid");
  invariant(Number.isSafeInteger(value.created_at) && value.created_at > 0, "retirement inventory time is invalid");
  for (const digest of [value.targets_hash, value.legacy_snapshot_hash, value.factory_snapshot_hash, value.inventory_hash]) invariant(DIGEST.test(digest), "retirement inventory digest is invalid");
  invariant(value.legacy_snapshot_hash === snapshotDigest(value.legacy), "legacy snapshot hash mismatch");
  invariant(value.factory_snapshot_hash === snapshotDigest(value.factory), "Factory snapshot hash mismatch");
  const { inventory_hash: supplied, ...body } = value;
  invariant(supplied === sha256(canonicalJson(body)), "retirement inventory hash mismatch");
  return Object.freeze(structuredClone(value));
}

export function acceptanceSigningBytes(statement) {
  return Buffer.from(canonicalJson({ schema: ACCEPTANCE_SCHEMA, statement }), "utf8");
}

function asEd25519PublicKey(publicKey) {
  invariant(publicKey?.type !== "private", "acceptance public key must not contain private key material");
  if (typeof publicKey === "string" || Buffer.isBuffer(publicKey)) invariant(!/PRIVATE KEY/u.test(String(publicKey)), "acceptance public key must not contain private key material");
  let key;
  try { key = publicKey?.type === "public" ? publicKey : createPublicKey(publicKey); } catch { throw new Error("acceptance public key is invalid"); }
  invariant(key.type === "public" && key.asymmetricKeyType === "ed25519", "acceptance public key must be Ed25519");
  return key;
}

export function acceptancePublicKeyId(publicKey) {
  const key = asEd25519PublicKey(publicKey);
  return sha256(key.export({ type: "spki", format: "der" }));
}

export function validateAcceptanceAuthority(value) {
  exactKeys(value, ["schema", "key_id", "public_key"], "retirement acceptance authority");
  invariant(value.schema === ACCEPTANCE_AUTHORITY_SCHEMA, "retirement acceptance authority schema is unsupported");
  invariant(typeof value.public_key === "string" && value.public_key.length <= 16 * 1024, "retirement acceptance authority public key is invalid");
  invariant(DIGEST.test(value.key_id), "retirement acceptance authority key_id is invalid");
  const publicKey = asEd25519PublicKey(value.public_key);
  invariant(value.key_id === acceptancePublicKeyId(publicKey), "retirement acceptance authority key_id mismatch");
  return Object.freeze({ key_id: value.key_id, public_key: value.public_key, key: publicKey });
}

function validateRetirementRelease(value) {
  exactKeys(value, ["root_sha", "platform_sha", "model_alias", "model_artifact_digest"], "retirement release contract");
  invariant(GIT_SHA.test(value.root_sha), "retirement release root SHA is invalid");
  invariant(GIT_SHA.test(value.platform_sha), "retirement release platform SHA is invalid");
  invariant(value.model_alias === "shinrai-genius", "retirement release model alias is invalid");
  invariant(DIGEST.test(value.model_artifact_digest), "retirement release model artifact digest is invalid");
  return Object.freeze(structuredClone(value));
}

export function validateRetirementSoakEvidence(value, {
  release,
  legacyStoppedAt,
  now = Math.floor(Date.now() / 1000),
}) {
  exactKeys(value, [
    "schema", "products", "public_url", "root_sha", "platform_sha", "model_alias",
    "model_artifact_digest", "acceptance_tests_hash", "legacy_stopped_at", "started_at",
    "started_at_iso", "evidence_hash",
  ], "retirement soak evidence");
  invariant(value.schema === "shinrai.design-soak.v1", "retirement soak evidence schema is unsupported");
  invariant(sameProducts(value.products), "retirement soak products must be exactly corporate,education");
  invariant(value.public_url === SHINRAI_PUBLIC_URL, "retirement soak public URL is invalid");
  const currentRelease = validateRetirementRelease(release);
  const evidenceRelease = validateRetirementRelease({
    root_sha: value.root_sha,
    platform_sha: value.platform_sha,
    model_alias: value.model_alias,
    model_artifact_digest: value.model_artifact_digest,
  });
  invariant(canonicalJson(evidenceRelease) === canonicalJson(currentRelease), "retirement soak does not bind the current release contract");
  invariant(DIGEST.test(value.acceptance_tests_hash), "retirement soak acceptance tests hash is invalid");
  invariant(Number.isSafeInteger(legacyStoppedAt) && legacyStoppedAt > 0, "current legacy stop evidence is unavailable");
  invariant(value.legacy_stopped_at === legacyStoppedAt, "retirement soak does not bind the current legacy stop evidence");
  invariant(Number.isSafeInteger(value.started_at) && value.started_at >= legacyStoppedAt && value.started_at <= now, "retirement soak start time is invalid");
  invariant(value.started_at_iso === new Date(value.started_at * 1000).toISOString().replace(".000Z", "Z"), "retirement soak start ISO time mismatch");
  const { evidence_hash: supplied, ...body } = value;
  invariant(DIGEST.test(supplied) && supplied === sha256(canonicalJson(body)), "retirement soak evidence hash mismatch");
  return Object.freeze(structuredClone(value));
}

export function verifyAcceptanceEvidence(value, {
  authority,
  inventory,
  targetsHash,
  soakEvidence,
  currentRelease,
  legacyStoppedAt,
  now = Math.floor(Date.now() / 1000),
}) {
  const trusted = validateAcceptanceAuthority(authority);
  const soak = validateRetirementSoakEvidence(soakEvidence, {
    release: currentRelease,
    legacyStoppedAt,
    now,
  });
  exactKeys(value, ["schema", "statement", "statement_hash", "signature"], "retirement acceptance evidence");
  invariant(value.schema === ACCEPTANCE_SCHEMA, "retirement acceptance schema is unsupported");
  exactKeys(value.statement, [
    "products", "inventory_hash", "targets_hash", "soak_evidence_hash", "public_url", "root_sha", "platform_sha",
    "model_alias", "model_artifact_digest", "acceptance_tests_hash", "acceptance_key_id", "legacy_stopped_at",
    "soak_started_at", "soak_completed_at", "accepted_at", "accepted_by",
  ], "retirement acceptance statement");
  const statement = value.statement;
  invariant(sameProducts(statement.products), "acceptance products must be exactly corporate,education");
  for (const digest of [statement.inventory_hash, statement.targets_hash, statement.soak_evidence_hash, statement.model_artifact_digest, statement.acceptance_tests_hash, statement.acceptance_key_id, value.statement_hash]) invariant(DIGEST.test(digest), "acceptance digest is invalid");
  invariant(GIT_SHA.test(statement.root_sha) && GIT_SHA.test(statement.platform_sha), "acceptance release SHA is invalid");
  invariant(statement.acceptance_key_id === trusted.key_id, "acceptance evidence was not signed by the pinned authority");
  invariant(statement.inventory_hash === inventory.inventory_hash && statement.targets_hash === targetsHash, "acceptance evidence does not bind the exact inventory and targets");
  invariant(statement.soak_evidence_hash === soak.evidence_hash, "acceptance evidence does not bind the exact soak evidence");
  invariant(statement.public_url === soak.public_url, "acceptance evidence does not bind the accepted public URL");
  invariant(statement.root_sha === soak.root_sha && statement.platform_sha === soak.platform_sha, "acceptance evidence does not bind the exact release SHA");
  invariant(statement.model_alias === soak.model_alias && statement.model_artifact_digest === soak.model_artifact_digest, "acceptance evidence does not bind the exact model contract");
  invariant(statement.acceptance_tests_hash === soak.acceptance_tests_hash, "acceptance evidence does not bind the exact acceptance report");
  for (const field of ["legacy_stopped_at", "soak_started_at", "soak_completed_at", "accepted_at"]) invariant(Number.isSafeInteger(statement[field]) && statement[field] > 0, `acceptance ${field} is invalid`);
  invariant(statement.legacy_stopped_at === soak.legacy_stopped_at, "acceptance evidence does not bind the exact legacy stop evidence");
  invariant(statement.soak_started_at === soak.started_at, "acceptance evidence does not bind the exact soak start");
  invariant(statement.soak_completed_at === soak.started_at + MINIMUM_SOAK_SECONDS, "acceptance soak completion does not match the exact 24-hour gate");
  invariant(statement.soak_completed_at <= inventory.created_at, "inventory was captured before the soak completed");
  invariant(statement.accepted_at >= inventory.created_at && statement.accepted_at <= now, "acceptance time is invalid");
  invariant(typeof statement.accepted_by === "string" && SAFE_ID.test(statement.accepted_by), "acceptance signer identity is invalid");
  invariant(value.statement_hash === sha256(canonicalJson(statement)), "acceptance statement hash mismatch");
  invariant(typeof value.signature === "string" && /^[A-Za-z0-9_-]{64,256}$/u.test(value.signature), "acceptance signature is invalid");
  invariant(verify(null, acceptanceSigningBytes(statement), trusted.key, Buffer.from(value.signature, "base64url")), "acceptance signature verification failed");
  return Object.freeze(structuredClone(value));
}

function exactSnapshot(left, right, label) {
  invariant(canonicalJson(left) === canonicalJson(right), `${label} inventory changed after approval`);
}

export async function verifyPostRetirementState({ targets, inventory: inventoryValue, adapter }) {
  const manifest = validateTargetManifest(targets);
  const inventory = validateInventory(inventoryValue);
  invariant(adapter && typeof adapter.snapshot === "function" && typeof adapter.relationships === "function", "post-retirement adapter is invalid");
  const [legacy, factoryGuard] = await Promise.all([
    snapshotResourceSet(manifest.legacy, adapter),
    verifyFactoryRetirementGuard({ targets: manifest, inventory, adapter }),
  ]);
  for (const category of CATEGORIES) {
    for (const resource of legacy[category]) invariant(resource.present === false, `retired resource is still present: ${resource.path ?? resource.name}`);
  }
  return Object.freeze({
    legacy_absent_hash: snapshotDigest(legacy),
    factory_unchanged_hash: factoryGuard.factory_unchanged_hash,
  });
}

export async function verifyFactoryRetirementGuard({ targets, inventory: inventoryValue, adapter }) {
  const manifest = validateTargetManifest(targets);
  const inventory = validateInventory(inventoryValue);
  invariant(adapter && typeof adapter.snapshot === "function" && typeof adapter.relationships === "function", "Factory retirement guard adapter is invalid");
  await assertFactoryDependenciesCovered(manifest, adapter);
  const factory = await snapshotResourceSet(manifest.factory_guard, adapter);
  assertFactoryPresent(factory);
  exactSnapshot(factory, inventory.factory, "Factory retirement guard");
  return Object.freeze({ factory_unchanged_hash: snapshotDigest(factory) });
}

export async function verifyRetirementReadiness({
  targets,
  inventory: inventoryValue,
  inventoryHash,
  acceptance,
  acceptanceAuthority,
  soakEvidence,
  currentRelease,
  legacyStoppedAt,
  adapter,
  now = () => Math.floor(Date.now() / 1000),
}) {
  const manifest = validateTargetManifest(targets);
  const inventory = validateInventory(inventoryValue);
  invariant(inventoryHash === inventory.inventory_hash && DIGEST.test(inventoryHash), "exact generated inventory hash is required");
  invariant(inventory.targets_hash === sha256(canonicalJson(manifest)), "inventory targets differ from the deletion allowlist");
  const verifiedAcceptance = verifyAcceptanceEvidence(acceptance, {
    authority: acceptanceAuthority,
    inventory,
    targetsHash: inventory.targets_hash,
    soakEvidence,
    currentRelease,
    legacyStoppedAt,
    now: now(),
  });
  invariant(adapter && typeof adapter.snapshot === "function" && typeof adapter.relationships === "function", "retirement readiness adapter is invalid");
  await assertLegacyStoppedAndSeparated(manifest, adapter);
  await assertFactoryDependenciesCovered(manifest, adapter);
  const [legacyVerified, factoryVerified] = await Promise.all([
    snapshotResourceSet(manifest.legacy, adapter),
    snapshotResourceSet(manifest.factory_guard, adapter),
  ]);
  assertFactoryPresent(factoryVerified);
  exactSnapshot(legacyVerified, inventory.legacy, "legacy retirement set");
  exactSnapshot(factoryVerified, inventory.factory, "Factory");
  await assertLegacyStoppedAndSeparated(manifest, adapter);
  await assertFactoryDependenciesCovered(manifest, adapter);
  const [legacyFinal, factoryFinal] = await Promise.all([
    snapshotResourceSet(manifest.legacy, adapter),
    snapshotResourceSet(manifest.factory_guard, adapter),
  ]);
  exactSnapshot(legacyFinal, legacyVerified, "legacy retirement readiness");
  exactSnapshot(factoryFinal, factoryVerified, "Factory readiness");
  const verifiedAt = now();
  const body = {
    schema: READINESS_SCHEMA,
    products: REQUIRED_PRODUCTS,
    status: "ready_for_manual_retirement",
    deletion_performed: false,
    verified_at: verifiedAt,
    inventory_hash: inventory.inventory_hash,
    targets_hash: inventory.targets_hash,
    acceptance_statement_hash: verifiedAcceptance.statement_hash,
    soak_evidence_hash: verifiedAcceptance.statement.soak_evidence_hash,
    public_url: verifiedAcceptance.statement.public_url,
    root_sha: verifiedAcceptance.statement.root_sha,
    platform_sha: verifiedAcceptance.statement.platform_sha,
    model_alias: verifiedAcceptance.statement.model_alias,
    model_artifact_digest: verifiedAcceptance.statement.model_artifact_digest,
    acceptance_tests_hash: verifiedAcceptance.statement.acceptance_tests_hash,
    legacy_verified_hash: snapshotDigest(legacyFinal),
    factory_verified_hash: snapshotDigest(factoryFinal),
  };
  invariant(Number.isSafeInteger(verifiedAt) && verifiedAt >= acceptance.statement.accepted_at, "retirement readiness time is invalid");
  return Object.freeze({ ...body, readiness_hash: sha256(canonicalJson(body)) });
}

export async function createExclusiveJsonWriter(path) {
  const target = resolve(path);
  await mkdir(dirname(target), { recursive: true, mode: 0o700 });
  await assertNoSymlinkComponents(dirname(target));
  let handle;
  try {
    handle = await open(target, constants.O_CREAT | constants.O_EXCL | constants.O_WRONLY | (constants.O_NOFOLLOW ?? 0), 0o600);
  } catch (error) {
    if (error?.code === "EEXIST" || error?.code === "ELOOP") throw new Error(`refusing to overwrite existing output: ${target}`);
    throw error;
  }
  let closed = false;
  return Object.freeze({
    path: target,
    async write(value) {
      invariant(!closed, "exclusive JSON writer is already closed");
      try {
        await handle.writeFile(`${JSON.stringify(value, null, 2)}\n`, "utf8");
        await handle.sync();
      } finally {
        await handle.close();
        closed = true;
      }
    },
    async close() {
      if (closed) return;
      await handle.close();
      closed = true;
    },
  });
}

export async function writeExclusiveJson(path, value) {
  const writer = await createExclusiveJsonWriter(path);
  try {
    await writer.write(value);
  } catch (error) {
    await writer.close();
    throw error;
  }
}
