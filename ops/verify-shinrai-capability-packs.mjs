#!/usr/bin/env node
import { createHash } from "node:crypto";
import { lstatSync, readFileSync } from "node:fs";
import { dirname, isAbsolute, relative, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const DEFAULT_REGISTRY = "deploy/shinrai-design/capability-packs.json";
const PRODUCTS = new Set(["corporate", "education", "factory"]);
const SAFE_ID = /^[a-z][a-z0-9-]{1,80}$/u;
const SAFE_SERVICE_ID = /^[a-z][a-z0-9-]{1,96}$/u;
const SEMVER = /^\d+\.\d+\.\d+(?:[-+][a-z0-9.-]+)?$/u;
const SHA40 = /^[a-f0-9]{40}$/u;
const SHA256 = /^sha256:[a-f0-9]{64}$/u;
const CORE_MODULES = new Set(["projects", "assistant", "settings"]);
const REQUIRED_ISOLATION_KEYS = Object.freeze([
  "data",
  "blob",
  "gbrain",
  "memory",
  "sessions",
  "credentials",
  "tools",
  "approvals",
  "network",
]);

const { MODULES } = await import(
  pathToFileURL(resolve(root, "projects/Shinrai-Design/src/contracts.mjs")).href
);

function readJson(path) {
  return JSON.parse(readFileSync(path, "utf8"));
}

function invariant(condition, message) {
  if (!condition) throw new Error(message);
}

function canonicalJson(value) {
  if (Array.isArray(value)) return `[${value.map(canonicalJson).join(",")}]`;
  if (value && typeof value === "object") {
    return `{${Object.keys(value).sort().map((key) => `${JSON.stringify(key)}:${canonicalJson(value[key])}`).join(",")}}`;
  }
  return JSON.stringify(value);
}

function packDigest(pack) {
  return `sha256:${createHash("sha256").update(canonicalJson(pack)).digest("hex")}`;
}

function assertExistingSourceBoundary(pack) {
  const source = pack.source_boundary;
  invariant(typeof source === "string" && source.length > 0, `${pack.pack_id} requires source_boundary`);
  invariant(!isAbsolute(source), `${pack.pack_id} source_boundary must be repository-relative`);
  const absolute = resolve(root, source);
  const rel = relative(root, absolute);
  invariant(rel && !rel.startsWith("..") && !isAbsolute(rel), `${pack.pack_id} source_boundary escapes repository`);
  let stat;
  try {
    stat = lstatSync(absolute);
  } catch {
    throw new Error(`${pack.pack_id} source_boundary does not exist: ${source}`);
  }
  invariant(!stat.isSymbolicLink(), `${pack.pack_id} source_boundary must not be a symlink`);
  invariant(stat.isDirectory() || stat.isFile(), `${pack.pack_id} source_boundary must be a file or directory`);
}

function unique(values, label) {
  const seen = new Set();
  for (const value of values) {
    invariant(!seen.has(value), `${label} contains duplicate ${value}`);
    seen.add(value);
  }
  return seen;
}

function taskSetForModules(modules) {
  const tasks = new Set();
  for (const moduleId of modules) {
    const contract = MODULES[moduleId];
    for (const task of contract?.tasks ?? []) tasks.add(task);
    for (const task of contract?.optional_tasks ?? []) tasks.add(task);
  }
  return tasks;
}

function validateStringArray(value, label, { nonEmpty = true, pattern = SAFE_SERVICE_ID } = {}) {
  invariant(Array.isArray(value), `${label} must be an array`);
  invariant(!nonEmpty || value.length > 0, `${label} must not be empty`);
  unique(value, label);
  for (const item of value) invariant(typeof item === "string" && pattern.test(item), `${label} contains invalid item ${item}`);
  return value;
}

function validatePack(pack, platform) {
  invariant(pack && typeof pack === "object" && !Array.isArray(pack), "pack must be an object");
  invariant(SAFE_ID.test(pack.pack_id), `invalid pack_id ${pack.pack_id}`);
  invariant(typeof pack.display_name === "string" && /^Shinrai /u.test(pack.display_name), `${pack.pack_id} display_name must be Shinrai-branded`);
  invariant(SEMVER.test(pack.pack_version), `${pack.pack_id} pack_version must be semver`);
  assertExistingSourceBoundary(pack);
  validateStringArray(pack.allowed_products, `${pack.pack_id}.allowed_products`, { pattern: /^[a-z][a-z0-9-]*$/u });
  for (const product of pack.allowed_products) invariant(PRODUCTS.has(product), `${pack.pack_id} allows unknown product ${product}`);

  validateStringArray(pack.modules, `${pack.pack_id}.modules`, { pattern: /^[a-z][a-z0-9_]*$/u });
  for (const moduleId of pack.modules) {
    invariant(moduleId in MODULES, `${pack.pack_id} declares unknown module ${moduleId}`);
    invariant(!CORE_MODULES.has(moduleId), `${pack.pack_id} cannot redeclare core module ${moduleId}`);
  }
  const moduleSurfaces = new Set(pack.modules.map((moduleId) => MODULES[moduleId].surface));
  invariant(moduleSurfaces.size === 1, `${pack.pack_id} modules must share one native UI surface`);

  invariant(pack.ui && typeof pack.ui === "object" && !Array.isArray(pack.ui), `${pack.pack_id} requires ui`);
  invariant(pack.ui.surface === [...moduleSurfaces][0], `${pack.pack_id} UI surface does not match module contract`);
  invariant(pack.ui.theme_contract === platform.theme_contract, `${pack.pack_id} must use ${platform.theme_contract}`);
  invariant(pack.ui.attribution === platform.attribution, `${pack.pack_id} must show ${platform.attribution}`);
  invariant(pack.ui.native_ui_reuse === true, `${pack.pack_id} must preserve native UI instead of placeholder redesign`);

  invariant(pack.domain_api?.service && SAFE_SERVICE_ID.test(pack.domain_api.service), `${pack.pack_id} requires a valid domain_api.service`);
  validateStringArray(pack.domain_api.api_prefixes, `${pack.pack_id}.domain_api.api_prefixes`, { pattern: /^\/[A-Za-z0-9_/:.-]+$/u });
  invariant(pack.domain_api.same_origin_only === true, `${pack.pack_id} domain API must be same-origin`);

  invariant(pack.mcp?.status === "restricted" || pack.mcp?.status === "planned-restricted", `${pack.pack_id} MCP must be restricted`);
  invariant(SAFE_SERVICE_ID.test(pack.mcp.server_id), `${pack.pack_id} requires mcp.server_id`);
  invariant(pack.mcp.credential_access === "none", `${pack.pack_id} MCP cannot access credentials`);
  invariant(pack.mcp.remote_write_access === false, `${pack.pack_id} MCP cannot perform remote writes`);
  invariant(pack.mcp.uncontrolled_web_fetch === false, `${pack.pack_id} MCP cannot perform uncontrolled web fetch`);
  validateStringArray(pack.mcp.tool_authority, `${pack.pack_id}.mcp.tool_authority`, { pattern: /^[a-z][a-z0-9_]*$/u });

  validateStringArray(pack.tasks, `${pack.pack_id}.tasks`, { nonEmpty: false, pattern: /^[a-z][a-z0-9_]*$/u });
  const moduleTasks = taskSetForModules(pack.modules);
  for (const task of pack.tasks) {
    invariant(moduleTasks.has(task), `${pack.pack_id} task ${task} is not admitted by declared modules`);
  }

  for (const field of ["storage", "credential_classes", "network_classes", "approval_actions", "external_effects", "health_checks", "acceptance_journeys", "legal_records"]) {
    validateStringArray(pack[field], `${pack.pack_id}.${field}`, {
      nonEmpty: ["storage", "network_classes", "health_checks", "acceptance_journeys"].includes(field),
      pattern: /^[a-z][a-z0-9_:-]*$/u,
    });
  }
  if (pack.external_effects.length > 0) {
    invariant(pack.approval_actions.length > 0, `${pack.pack_id} external effects require approval_actions`);
    invariant(pack.mcp.draft_only === true, `${pack.pack_id} external-effect MCP must be draft-only`);
  }
  if (pack.credential_classes.length > 0) {
    invariant(pack.network_classes.some((network) => /isolated|connector|identity/u.test(network)), `${pack.pack_id} credentials require isolated or connector network class`);
  }
  if (pack.pack_id === "factory-cad") {
    invariant(pack.fresh_reauthentication === true, "factory-cad requires fresh reauthentication");
    invariant(pack.approval_actions.includes("factory_cad_single_use_execution"), "factory-cad requires one-use approval execution");
    invariant(pack.health_checks.includes("source_requirement_coverage_validation"), "factory-cad requires source requirement coverage validation");
    invariant(pack.acceptance_journeys.includes("reject_uncovered_source_requirement"), "factory-cad must test rejection of uncovered source requirements");
    invariant(pack.semantic_gate?.request_schema === "shinrai.factory.cad-request.v2", "factory-cad requires the v2 semantic request schema");
    invariant(pack.semantic_gate?.complete_requirement_coverage === true, "factory-cad requires complete requirement coverage");
    invariant(pack.semantic_gate?.coverage_ownership === "defining_and_explicit_corroboration", "factory-cad requires unambiguous source-feature ownership");
    invariant(pack.semantic_gate?.normalized_grammar === "typed_ref_tokens_v1", "factory-cad requires typed normalized review grammar");
    invariant(pack.semantic_gate?.source_reads === "nofollow_inode_bound", "factory-cad requires handle-bound nofollow source reads");
    invariant(pack.semantic_gate?.artifact_access === "source_and_kernel_verified", "factory-cad artifacts require current source and kernel verification");
    invariant(pack.semantic_gate?.artifact_integrity === "daemon_only_hmac_sha256", "factory-cad receipts require daemon-only authenticated integrity");
    invariant(pack.semantic_gate?.artifact_namespace === "reserved_04_cad", "factory-cad requires a reserved artifact namespace");
    invariant(pack.semantic_gate?.artifact_storage === "out_of_project_protected_store", "factory-cad artifacts must stay outside the generic project filesystem");
    invariant(pack.semantic_gate?.artifact_serving === "validated_snapshot", "factory-cad artifacts must be served from one validated snapshot");
    invariant(pack.semantic_gate?.generic_mutations === "blocked", "factory-cad must block generic artifact mutations");
    invariant(pack.semantic_gate?.search_exposure === "excluded", "factory-cad artifacts must be excluded from generic search");
    invariant(pack.semantic_gate?.legacy_artifacts === "blocked", "factory-cad must block legacy CAD artifacts");
    invariant(pack.credential_classes.includes("factory_cad_artifact_integrity_key"), "factory-cad requires an independent artifact-integrity credential class");
    invariant(pack.health_checks.includes("cad_artifact_integrity_key_custody"), "factory-cad requires artifact-integrity key custody health");
    invariant(pack.acceptance_journeys.includes("reject_wrong_artifact_integrity_key"), "factory-cad must test wrong artifact-integrity key rejection");
    invariant(pack.acceptance_journeys.includes("reject_artifact_integrity_key_reuse"), "factory-cad must test artifact-integrity key reuse rejection");
    invariant(
      canonicalJson(pack.integrity_key_custody) === canonicalJson({
        host_authority: "root_only",
        host_filesystem: "wsl_ext4",
        host_path: "/var/lib/shinrai/secrets/factory/cad-artifact-hmac-key",
        managed_ancestors: ["/var/lib/shinrai", "/var/lib/shinrai/secrets", "/var/lib/shinrai/secrets/factory"],
        managed_ancestor_mode: "0700",
        host_file_mode: "0400",
        host_file_bytes: 32,
        host_file_links: 1,
        mount_scope: "factory_open_design_only",
        runtime_handoff: "fd3_preload_once",
        preload: "/app/apps/daemon/dist/factory-cad-integrity-bootstrap.js",
        daemon_identity: "uid_gid_1001",
        daemon_capabilities: "none",
        no_new_privileges: true,
        node_options: "absent",
        memory_limit_argv: "--max-old-space-size=768",
        agent_environment: "scrubbed_before_spawn",
        token_reuse: "forbidden",
        backup_owner_policy: "root_service",
        backup_bundle: "immutable_root_only_generation_with_exact_authority_environment_and_four_auth_secrets",
        backup_publication: "atomic_latest_after_restore_validation",
        restore_proof: "all_generation_hmac_artifact_service_ownership_and_secret_custody",
        authority_observability: "no_bytes_or_standalone_digest",
      }),
      "factory-cad requires the exact root-to-FD3 artifact-integrity key custody contract",
    );
    invariant(
      Array.isArray(pack.semantic_gate?.source_binding)
        && pack.semantic_gate.source_binding.join(",") === "project-intake.json,.factory/review-data.json",
      "factory-cad must bind the intake and review artifacts",
    );
    invariant(
      Array.isArray(pack.semantic_gate?.geometry_kinds)
        && pack.semantic_gate.geometry_kinds.join(",") === "sketch_extrude_v2,l_angle_v1",
      "factory-cad must admit only the reviewed v2 geometry kinds",
    );
  }
  return true;
}

function validateProductBundle({ product, bundle, registry, packsById, lock }) {
  invariant(PRODUCTS.has(product), `unknown product bundle ${product}`);
  invariant(bundle.display_name === `SHINRAI ${product[0].toUpperCase()}${product.slice(1)}`, `${product} display_name must use SHINRAI brand`);
  invariant(bundle.build_runtime === registry.platform_contract.build_runtime, `${product} build runtime mismatch`);
  invariant(bundle.model_alias === registry.platform_contract.model_alias, `${product} model alias mismatch`);
  invariant(Array.isArray(bundle.packs) && bundle.packs.length > 0, `${product}.packs must be a non-empty array`);
  const packRefs = [];
  const seenPackRefs = new Set();
  for (const ref of bundle.packs) {
    invariant(ref && typeof ref === "object" && !Array.isArray(ref), `${product}.packs entries must be immutable pack refs`);
    invariant(Object.keys(ref).sort().join(",") === "pack_digest,pack_id", `${product}.packs entries must contain only pack_id and pack_digest`);
    invariant(SAFE_ID.test(ref.pack_id), `${product}.packs contains invalid pack_id`);
    invariant(SHA256.test(ref.pack_digest), `${product}.packs ${ref.pack_id} has invalid pack_digest`);
    invariant(!seenPackRefs.has(ref.pack_id), `${product}.packs contains duplicate ${ref.pack_id}`);
    seenPackRefs.add(ref.pack_id);
    packRefs.push(ref);
  }
  validateStringArray(bundle.forbidden_modules, `${product}.forbidden_modules`, { nonEmpty: false, pattern: /^[a-z][a-z0-9_]*$/u });
  validateStringArray(bundle.acceptance_journeys, `${product}.acceptance_journeys`, { pattern: /^[a-z][a-z0-9_]*$/u });

  const edition = readJson(resolve(root, bundle.edition_manifest));
  const profile = readJson(resolve(root, bundle.agentic_chat_profile));
  const lockedEdition = lock.editions?.[product];
  invariant(lockedEdition?.commit && SHA40.test(lockedEdition.commit), `${product} missing repository lock`);
  invariant(bundle.platform_sha_from_lock === true, `${product} must bind platform SHA through repository lock`);
  invariant(edition.platform_sha === lock.platform.commit, `${product} platform SHA differs from lock`);
  invariant(edition.edition_id === product, `${product} edition_id mismatch`);
  invariant(edition.model_contract.alias === registry.platform_contract.model_alias, `${product} edition model alias mismatch`);
  invariant(edition.model_contract.artifact_digest === registry.platform_contract.model_artifact_digest, `${product} model artifact digest mismatch`);
  invariant(profile.runtime.adapter === "grok-build", `${product} must use Grok Build source adapter`);
  invariant(profile.runtime.transport === "acp", `${product} must use ACP`);
  invariant(profile.runtime.model === registry.platform_contract.model_alias, `${product} profile model mismatch`);
  invariant(profile.runtime.local_only === true, `${product} profile must be local-only`);
  invariant(profile.orchestration?.primary_is_sole_writer === true, `${product} primary must be the sole writer`);
  invariant(profile.orchestration?.max_parallel_reviewers <= 2, `${product} reviewer limit exceeded`);

  const modulesFromPacks = new Set(bundle.core_modules ?? registry.core.modules);
  const admittedTasks = new Set(bundle.core_tasks ?? registry.core.tasks);
  for (const { pack_id: packId, pack_digest: lockedDigest } of packRefs) {
    const pack = packsById.get(packId);
    invariant(pack, `${product} references unknown pack ${packId}`);
    invariant(packDigest(pack) === lockedDigest, `${product} pack ${packId} digest does not match registry`);
    invariant(pack.allowed_products.includes(product), `${product} is not admitted by ${packId}`);
    for (const moduleId of pack.modules) modulesFromPacks.add(moduleId);
    for (const task of pack.tasks) admittedTasks.add(task);
  }
  const enabled = unique(edition.enabled_modules, `${product}.enabled_modules`);
  invariant(enabled.size === modulesFromPacks.size, `${product} module coverage mismatch: edition=${[...enabled].sort().join(",")} packs=${[...modulesFromPacks].sort().join(",")}`);
  for (const moduleId of enabled) invariant(modulesFromPacks.has(moduleId), `${product} enabled module ${moduleId} is not covered by core or pack`);
  for (const moduleId of bundle.forbidden_modules) invariant(!enabled.has(moduleId), `${product} forbidden module ${moduleId} is enabled`);

  const profileTasks = new Set();
  for (const route of profile.skills?.task_routes ?? []) {
    invariant(Array.isArray(route.edition_tasks) && route.edition_tasks.length > 0, `${product} route ${route.task} needs edition_tasks`);
    for (const task of route.edition_tasks) profileTasks.add(task);
  }
  for (const task of Object.keys(edition.task_skills ?? {})) {
    invariant(admittedTasks.has(task), `${product} task ${task} has no admitted pack/core contract`);
    invariant(profileTasks.has(task), `${product} task ${task} has no agentic-chat route`);
  }
  for (const task of admittedTasks) {
    invariant(task in edition.task_skills, `${product} admitted task ${task} missing from edition manifest`);
  }

  invariant(bundle.isolation?.data_namespace === edition.data_namespace, `${product} isolation namespace mismatch`);
  for (const key of REQUIRED_ISOLATION_KEYS) {
    invariant(bundle.isolation?.[key] === "dedicated", `${product} isolation.${key} must be dedicated`);
  }
  return { product, pack_count: bundle.packs.length, task_count: admittedTasks.size, module_count: enabled.size };
}

export function validateCapabilityRegistry(registryPath = resolve(root, DEFAULT_REGISTRY)) {
  const registry = readJson(registryPath);
  const lock = readJson(resolve(root, "deploy/shinrai-design/repositories.lock.json"));
  invariant(registry.schema === "shinrai.capability-pack.registry.v1", "invalid capability registry schema");
  invariant(registry.producer === "SHRISTYVERSE G.K. / Built by Shinrai", "producer identity must remain Shinrai");
  const platform = registry.platform_contract;
  invariant(platform?.design_path === "projects/Shinrai-Design", "platform design path mismatch");
  invariant(platform.build_runtime === "shinrai-build-acp", "build_runtime must be shinrai-build-acp");
  invariant(platform.agent_engine === "Shinrai Build", "agent engine must be Shinrai Build");
  invariant(platform.agent_engine_source === "grok-build", "agent engine source must remain pinned to Grok Build provenance");
  invariant(platform.model_alias === "shinrai-genius", "model alias must be shinrai-genius");
  invariant(SHA256.test(platform.model_artifact_digest), "model artifact digest is invalid");
  invariant(platform.theme_contract === "shinrai-design-theme-v1", "theme contract mismatch");
  invariant(platform.attribution === "Built by Shinrai", "attribution mismatch");
  invariant(Array.isArray(platform.normal_ui_forbidden_terms) && platform.normal_ui_forbidden_terms.includes("Open Design"), "normal UI must forbid Open Design branding");
  invariant(lock.platform?.commit && SHA40.test(lock.platform.commit), "repository lock has no platform commit");

  invariant(registry.core?.mcp?.status === "restricted", "core MCP must be restricted");
  invariant(registry.core.mcp.credential_access === "none", "core MCP cannot access credentials");
  invariant(registry.core.mcp.remote_write_access === false, "core MCP cannot perform remote writes");
  invariant(registry.core.mcp.uncontrolled_web_fetch === false, "core MCP cannot perform uncontrolled web fetch");
  validateStringArray(registry.core.modules, "core.modules", { pattern: /^[a-z][a-z0-9_]*$/u });
  validateStringArray(registry.core.tasks, "core.tasks", { pattern: /^[a-z][a-z0-9_]*$/u });
  for (const moduleId of registry.core.modules) invariant(CORE_MODULES.has(moduleId), `core declares non-core module ${moduleId}`);
  for (const task of registry.core.tasks) invariant(taskSetForModules(registry.core.modules).has(task), `core task ${task} is not admitted by core modules`);

  invariant(Array.isArray(registry.packs) && registry.packs.length > 0, "registry requires packs");
  const packsById = new Map();
  for (const pack of registry.packs) {
    validatePack(pack, platform);
    invariant(!packsById.has(pack.pack_id), `duplicate pack ${pack.pack_id}`);
    packsById.set(pack.pack_id, pack);
  }

  const bundles = registry.product_bundles ?? {};
  invariant(Object.keys(bundles).sort().join(",") === "corporate,education,factory", "product bundles must be exactly corporate,education,factory");
  const summaries = Object.entries(bundles).map(([product, bundle]) =>
    validateProductBundle({ product, bundle, registry, packsById, lock })
  );
  return { pack_count: packsById.size, products: summaries };
}

if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    const summary = validateCapabilityRegistry(process.argv[2] ? resolve(process.argv[2]) : undefined);
    console.log(`[shinrai-capability-packs] PASS: ${summary.pack_count} packs; ${summary.products.map((p) => `${p.product}=${p.pack_count} packs/${p.task_count} tasks/${p.module_count} modules`).join("; ")}`);
  } catch (error) {
    console.error(`[shinrai-capability-packs] FAIL: ${error instanceof Error ? error.message : String(error)}`);
    process.exit(1);
  }
}
