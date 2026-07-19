#!/usr/bin/env node
/**
 * Product-agent profile registry and bounded review-mesh executor.
 *
 * Every SHINRAI product uses the Shinrai Design Grok Build ACP runtime. The
 * profile declares its model route, bounded review topology, agent definitions,
 * and non-negotiable product boundary policy in one place.
 */
import { lstatSync, readdirSync, readFileSync, realpathSync } from "node:fs";
import { createHash } from "node:crypto";
import { basename, dirname, isAbsolute, join, normalize, relative, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

export const AGENTIC_CHAT_PROFILE_VERSION = 2;
export const SUPPORTED_ADAPTERS = new Set(["grok-build"]);
export const SUPPORTED_TRANSPORTS = new Set(["acp"]);
export const SUPPORTED_TOPOLOGIES = new Set(["persona_handoff", "bounded_review"]);
export const MAX_PARALLEL_REVIEWERS = 2;
export const MAX_REVIEW_REPORT_CHARS = 12_000;
const TASK_ID = /^[a-z][a-z0-9-]{0,47}$/u;
const EDITION_TASK_ID = /^[a-z][a-z0-9_]{0,63}$/u;
const CAPABILITY_ID = /^[a-z][a-z0-9-]{0,47}$/u;
const SHA256_DIGEST = /^sha256:[a-f0-9]{64}$/u;
const MAX_SKILL_PACKAGE_FILES = 1_024;
const MAX_SKILL_PACKAGE_BYTES = 64 * 1024 * 1024;
export const SUPPORTED_REVIEW_TRIGGERS = new Set([
  "assessment",
  "evidence_conflict",
  "external_action",
  "geometry",
  "multi_page",
  "sensitive_data",
]);
const SHINRAI_AGENT_ATTRIBUTION = /built by Shinrai|Built by Shinrai/u;
const LEGACY_PUBLIC_BRANDING = /\bOpen Design\b/u;

function isRecord(value) {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function deepFreeze(value) {
  if (!value || typeof value !== "object" || Object.isFrozen(value)) return value;
  for (const child of Object.values(value)) deepFreeze(child);
  return Object.freeze(value);
}

function immutableInput(value) {
  try {
    return deepFreeze(structuredClone(isRecord(value) ? value : {}));
  } catch {
    throw new Error("agent input must be structured-clone compatible");
  }
}

function asString(value) {
  return typeof value === "string" ? value.trim() : "";
}

function readJson(path) {
  try {
    return JSON.parse(readFileSync(path, "utf8"));
  } catch (error) {
    throw new Error(`cannot read JSON ${path}: ${error instanceof Error ? error.message : String(error)}`);
  }
}

/** SHA-256 of the exact bytes supplied to an agent as SKILL.md instructions. */
export function exactSkillSha256(value) {
  return `sha256:${createHash("sha256").update(value).digest("hex")}`;
}

function lexicalCompare(left, right) {
  return left < right ? -1 : left > right ? 1 : 0;
}

/** Deterministically attest the complete immutable skill package. */
export function inspectSkillPackageSync(skillDirectory) {
  const configuredRoot = resolve(skillDirectory);
  const rootStat = lstatSync(configuredRoot);
  if (rootStat.isSymbolicLink() || !rootStat.isDirectory()) {
    throw new Error(`skill package root must be a real directory: ${configuredRoot}`);
  }
  const root = realpathSync(configuredRoot);
  const files = [];
  const walk = (directory) => {
    for (const entry of readdirSync(directory, { withFileTypes: true }).sort((left, right) => lexicalCompare(left.name, right.name))) {
      const path = join(directory, entry.name);
      const stat = lstatSync(path);
      if (entry.isSymbolicLink() || stat.isSymbolicLink()) throw new Error(`skill package contains a symlink: ${path}`);
      if (entry.isDirectory() && stat.isDirectory()) {
        const resolvedDirectory = realpathSync(path);
        if (relative(root, resolvedDirectory).startsWith("..")) throw new Error(`skill package directory escapes its root: ${path}`);
        walk(resolvedDirectory);
        continue;
      }
      if (!entry.isFile() || !stat.isFile()) throw new Error(`skill package contains a non-regular file: ${path}`);
      files.push(path);
      if (files.length > MAX_SKILL_PACKAGE_FILES) throw new Error(`skill package exceeds ${MAX_SKILL_PACKAGE_FILES} files`);
    }
  };
  walk(root);
  if (files.length === 0) throw new Error("skill package is empty");

  let totalBytes = 0;
  let documentBytes;
  const hash = createHash("sha256");
  for (const path of files.sort((left, right) => lexicalCompare(relative(root, left), relative(root, right)))) {
    const relativePath = relative(root, path).replaceAll("\\", "/");
    const bytes = readFileSync(path);
    totalBytes += bytes.length;
    if (totalBytes > MAX_SKILL_PACKAGE_BYTES) throw new Error(`skill package exceeds ${MAX_SKILL_PACKAGE_BYTES} bytes`);
    hash.update(relativePath);
    hash.update("\0");
    hash.update(bytes);
    hash.update("\0");
    if (relativePath === "SKILL.md") documentBytes = bytes;
  }
  if (!documentBytes) throw new Error("skill package is missing SKILL.md");
  return Object.freeze({
    skill_sha256: exactSkillSha256(documentBytes),
    skill_package_sha256: `sha256:${hash.digest("hex")}`,
  });
}

function isSafeRelativePath(value) {
  if (typeof value !== "string" || !value.trim() || isAbsolute(value)) return false;
  const normalized = normalize(value);
  return normalized !== ".." && !normalized.startsWith(`..${process.platform === "win32" ? "\\" : "/"}`);
}

function skillFrontmatter(body) {
  if (!body.startsWith("---\n")) return null;
  const end = body.indexOf("\n---\n", 4);
  if (end < 0) return null;
  const values = new Map();
  for (const line of body.slice(4, end).split("\n")) {
    const separator = line.indexOf(":");
    if (separator < 1) return null;
    values.set(line.slice(0, separator).trim(), line.slice(separator + 1).trim());
  }
  return values;
}

/** Validate the discoverable package generated by skill-creator. */
export function validateSkillPackage(skillPath) {
  const errors = [];
  let body = "";
  try {
    body = readFileSync(skillPath, "utf8");
  } catch (error) {
    return [`cannot read skill: ${error instanceof Error ? error.message : String(error)}`];
  }
  const metadata = skillFrontmatter(body);
  const expectedName = basename(dirname(skillPath));
  if (!metadata) {
    errors.push("SKILL.md needs YAML frontmatter");
  } else {
    const keys = [...metadata.keys()];
    if (keys.some((key) => !["name", "description"].includes(key)) || keys.length !== 2) {
      errors.push("SKILL.md frontmatter may contain only name and description");
    }
    if (metadata.get("name") !== expectedName) errors.push(`skill name must be ${JSON.stringify(expectedName)}`);
    if (!metadata.get("description") || metadata.get("description").includes("TODO")) {
      errors.push("skill description must be complete");
    }
  }
  if (/\bTODO\b/u.test(body)) errors.push("skill may not contain TODO placeholders");
  if (body.split("\n").length > 500) errors.push("skill must remain below 500 lines");

  let ui = "";
  const uiPath = join(dirname(skillPath), "agents", "openai.yaml");
  try {
    ui = readFileSync(uiPath, "utf8");
  } catch (error) {
    errors.push(`cannot read agents/openai.yaml: ${error instanceof Error ? error.message : String(error)}`);
  }
  for (const field of ["display_name", "short_description", "default_prompt"]) {
    if (!new RegExp(`^  ${field}: "[^"]+"$`, "mu").test(ui)) {
      errors.push(`agents/openai.yaml needs quoted ${field}`);
    }
  }
  if (ui && !ui.includes(`$${expectedName}`)) {
    errors.push(`agents/openai.yaml default_prompt must mention $${expectedName}`);
  }
  return errors;
}

/** Return every schema violation without guessing a safe default. */
export function validateAgenticChatProfile(profile, expectedProduct) {
  const errors = [];
  if (!isRecord(profile)) return ["profile must be an object"];

  if (profile.schema_version !== AGENTIC_CHAT_PROFILE_VERSION) {
    errors.push(`schema_version must be ${AGENTIC_CHAT_PROFILE_VERSION}`);
  }
  if (asString(profile.product) !== expectedProduct) {
    errors.push(`product must be ${JSON.stringify(expectedProduct)}`);
  }

  const runtime = profile.runtime;
  if (!isRecord(runtime)) {
    errors.push("runtime must be an object");
  } else {
    if (!SUPPORTED_ADAPTERS.has(runtime.adapter)) {
      errors.push("runtime.adapter must be grok-build");
    }
    if (!SUPPORTED_TRANSPORTS.has(runtime.transport)) {
      errors.push("runtime.transport must be acp");
    }
    if (runtime.adapter === "grok-build" && runtime.transport !== "acp") {
      errors.push("Grok Build profiles must use acp transport");
    }
    if (runtime.model !== "shinrai-genius") {
      errors.push("runtime.model must be the local shinrai-genius alias");
    }
    if (runtime.local_only !== true) {
      errors.push("runtime.local_only must be true");
    }
    if (!isSafeRelativePath(runtime.agent_definition)) {
      errors.push("runtime.agent_definition must be a safe workspace-relative path");
    }
  }

  const skills = profile.skills;
  if (!isRecord(skills)) {
    errors.push("skills must be an object");
  } else {
    const routes = skills.task_routes;
    if (skills.selection !== "deterministic_explicit") {
      errors.push("skills.selection must be deterministic_explicit");
    }
    if (!TASK_ID.test(asString(skills.default_task))) {
      errors.push("skills.default_task must be a safe task id");
    }
    if (!Array.isArray(routes) || routes.length === 0) {
      errors.push("skills.task_routes must be a non-empty array");
    } else {
      const taskIds = new Set();
      const editionTaskIds = new Set();
      for (const route of routes) {
        if (!isRecord(route)) {
          errors.push("every skill task route must be an object");
          continue;
        }
        const task = asString(route.task);
        if (!TASK_ID.test(task)) errors.push("skill task must be a safe task id");
        if (taskIds.has(task)) errors.push(`skill task ${JSON.stringify(task)} is duplicated`);
        taskIds.add(task);
        if (!isSafeRelativePath(route.skill) || !route.skill.endsWith("/SKILL.md")) {
          errors.push(`skill task ${JSON.stringify(task)} needs a safe SKILL.md path`);
        }
        if (!SHA256_DIGEST.test(asString(route.skill_sha256))) {
          errors.push(`skill task ${JSON.stringify(task)} needs an exact skill_sha256 digest`);
        }
        if (!Array.isArray(route.edition_tasks) || route.edition_tasks.length === 0) {
          errors.push(`skill task ${JSON.stringify(task)} needs edition_tasks`);
        } else if (
          new Set(route.edition_tasks).size !== route.edition_tasks.length
          || route.edition_tasks.some((item) => !EDITION_TASK_ID.test(item))
        ) {
          errors.push(`skill task ${JSON.stringify(task)} edition_tasks must be unique safe manifest task ids`);
        } else {
          for (const editionTask of route.edition_tasks) {
            if (editionTaskIds.has(editionTask)) {
              errors.push(`edition task ${JSON.stringify(editionTask)} is mapped by more than one root task route`);
            }
            editionTaskIds.add(editionTask);
          }
        }
        if (!Array.isArray(route.capabilities) || route.capabilities.length === 0) {
          errors.push(`skill task ${JSON.stringify(task)} needs capabilities`);
        } else if (new Set(route.capabilities).size !== route.capabilities.length || route.capabilities.some((item) => !CAPABILITY_ID.test(item))) {
          errors.push(`skill task ${JSON.stringify(task)} capabilities must be unique safe ids`);
        }
      }
      if (TASK_ID.test(asString(skills.default_task)) && !taskIds.has(skills.default_task)) {
        errors.push("skills.default_task must name a declared task route");
      }
    }
  }

  const boundaries = profile.boundaries;
  if (!isRecord(boundaries)) {
    errors.push("boundaries must be an object");
  } else {
    if (boundaries.external_mcp !== false) {
      errors.push("boundaries.external_mcp must be false");
    }
    for (const field of ["remote_fetch", "web_research"]) {
      if (boundaries[field] !== false && boundaries[field] !== "policy_gated") {
        errors.push(`boundaries.${field} must be false or policy_gated`);
      }
    }
    if (!/^[a-z][a-z0-9-]{2,63}$/u.test(asString(boundaries.approval_authority))) {
      errors.push("boundaries.approval_authority must be a safe product authority id");
    }
  }

  const orchestration = profile.orchestration;
  if (!isRecord(orchestration)) {
    errors.push("orchestration must be an object");
    return errors;
  }
  if (!SUPPORTED_TOPOLOGIES.has(orchestration.topology)) {
    errors.push("orchestration.topology must be persona_handoff or bounded_review");
  }
  if (!/^[a-z][a-z0-9_-]{0,63}$/.test(asString(orchestration.primary_id))) {
    errors.push("orchestration.primary_id must be a safe agent id");
  }
  const maxReviewers = orchestration.max_parallel_reviewers;
  if (!Number.isInteger(maxReviewers) || maxReviewers < 0 || maxReviewers > MAX_PARALLEL_REVIEWERS) {
    errors.push(`orchestration.max_parallel_reviewers must be an integer from 0 to ${MAX_PARALLEL_REVIEWERS}`);
  }
  const reviewers = orchestration.reviewers;
  if (!Array.isArray(reviewers)) {
    errors.push("orchestration.reviewers must be an array");
    return errors;
  }
  if (reviewers.length > MAX_PARALLEL_REVIEWERS) {
    errors.push(`orchestration.reviewers may contain at most ${MAX_PARALLEL_REVIEWERS} roles`);
  }
  if (Number.isInteger(maxReviewers) && reviewers.length > maxReviewers) {
    errors.push("orchestration.reviewers exceeds max_parallel_reviewers");
  }

  const reviewerIds = new Set();
  for (const reviewer of reviewers) {
    if (!isRecord(reviewer)) {
      errors.push("every reviewer must be an object");
      continue;
    }
    const id = asString(reviewer.id);
    if (!/^[a-z][a-z0-9_-]{0,63}$/.test(id)) errors.push("reviewer id must be a safe agent id");
    if (reviewerIds.has(id)) errors.push(`reviewer id ${JSON.stringify(id)} is duplicated`);
    reviewerIds.add(id);
    if (reviewer.read_only !== true) errors.push(`reviewer ${JSON.stringify(id)} must be read_only`);
    if (!isSafeRelativePath(reviewer.definition)) {
      errors.push(`reviewer ${JSON.stringify(id)} definition must be a safe workspace-relative path`);
    }
    if (!Array.isArray(reviewer.triggers) || reviewer.triggers.length === 0) {
      errors.push(`reviewer ${JSON.stringify(id)} needs one or more triggers`);
    } else {
      for (const trigger of reviewer.triggers) {
        if (!SUPPORTED_REVIEW_TRIGGERS.has(trigger)) {
          errors.push(`reviewer ${JSON.stringify(id)} has unsupported trigger ${JSON.stringify(trigger)}`);
        }
      }
    }
  }

  if (orchestration.topology === "bounded_review") {
    if (orchestration.primary_is_sole_writer !== true) {
      errors.push("bounded_review requires primary_is_sole_writer=true");
    }
    if (reviewers.length === 0 || maxReviewers === 0) {
      errors.push("bounded_review requires at least one reviewer");
    }
  }
  if (orchestration.topology === "persona_handoff" && (reviewers.length !== 0 || maxReviewers !== 0)) {
    errors.push("persona_handoff profiles cannot declare parallel reviewers");
  }
  return errors;
}

/** Load and validate all product-owned profiles beneath a workspace root. */
export function loadProductAgentProfiles(root, { product } = {}) {
  const productsRoot = join(resolve(root), "products");
  const productDirs = readdirSync(productsRoot, { withFileTypes: true })
    .filter((entry) => entry.isDirectory())
    .map((entry) => entry.name)
    .sort();
  const entries = [];
  for (const dirName of productDirs) {
    const manifestPath = join(productsRoot, dirName, "product.json");
    const manifest = readJson(manifestPath);
    const productId = asString(manifest.product);
    if (!productId) throw new Error(`${manifestPath}: product must be a non-empty string`);
    if (product && productId !== product) continue;
    const profileRef = manifest.agentic_chat_profile;
    if (!isSafeRelativePath(profileRef)) {
      throw new Error(`${manifestPath}: agentic_chat_profile must be a safe relative path`);
    }
    const productRoot = join(productsRoot, dirName);
    const profilePath = resolve(productRoot, profileRef);
    if (relative(productRoot, profilePath).startsWith("..")) {
      throw new Error(`${manifestPath}: agentic_chat_profile escapes the product root`);
    }
    const profile = readJson(profilePath);
    const errors = validateAgenticChatProfile(profile, productId);
    if (errors.length) throw new Error(`${profilePath}: ${errors.join("; ")}`);
    const definitions = [
      profile.runtime.agent_definition,
      ...profile.orchestration.reviewers.map((reviewer) => reviewer.definition),
    ];
    for (const definition of definitions) {
      const definitionPath = resolve(root, definition);
      if (relative(resolve(root), definitionPath).startsWith("..")) {
        throw new Error(`${profilePath}: agent definition escapes the workspace root`);
      }
      try {
        const definitionBody = readFileSync(definitionPath, "utf8");
        if (!SHINRAI_AGENT_ATTRIBUTION.test(definitionBody)) {
          throw new Error("agent definition must declare built-by-Shinrai attribution");
        }
        if (LEGACY_PUBLIC_BRANDING.test(definitionBody)) {
          throw new Error("agent definition contains forbidden normal-UI branding");
        }
      } catch (error) {
        throw new Error(`${profilePath}: cannot read agent definition ${definition}: ${error instanceof Error ? error.message : String(error)}`);
      }
    }
    for (const route of profile.skills.task_routes) {
      const skillPath = resolve(root, route.skill);
      if (relative(resolve(root), skillPath).startsWith("..")) {
        throw new Error(`${profilePath}: skill escapes the workspace root`);
      }
      const skillErrors = validateSkillPackage(skillPath);
      if (skillErrors.length) {
        throw new Error(`${profilePath}: invalid skill ${route.skill}: ${skillErrors.join("; ")}`);
      }
      const actualSkillSha256 = exactSkillSha256(readFileSync(skillPath));
      if (actualSkillSha256 !== route.skill_sha256) {
        throw new Error(
          `${profilePath}: skill digest mismatch for ${route.skill}: expected ${route.skill_sha256}, got ${actualSkillSha256}`,
        );
      }
    }
    entries.push(Object.freeze({ product: productId, manifestPath, profilePath, manifest, profile }));
  }
  if (product && entries.length === 0) throw new Error(`no product profile found for ${JSON.stringify(product)}`);
  return Object.freeze(entries);
}

/** Resolve one explicit task to exactly one reviewed skill package. */
export function planAgentTask(profile, input) {
  const errors = validateAgenticChatProfile(profile, asString(profile?.product));
  if (errors.length) throw new Error(`invalid agentic profile: ${errors.join("; ")}`);
  const requested = asString(input?.task_id) || profile.skills.default_task;
  const route = profile.skills.task_routes.find((candidate) => candidate.task === requested);
  if (!route) throw new Error(`unsupported task_id ${JSON.stringify(requested)} for ${profile.product}`);
  return Object.freeze({
    task_id: route.task,
    skill_id: basename(dirname(route.skill)),
    skill_path: route.skill,
    skill_sha256: route.skill_sha256,
    edition_tasks: Object.freeze([...route.edition_tasks]),
    capabilities: Object.freeze([...route.capabilities]),
  });
}

/**
 * Enforce the explicit many-edition-tasks-to-one-root-route projection.
 * Edition manifests carry both the exact SKILL.md digest and a separate
 * package digest; only the exact digest may authorize agent instructions.
 */
export function validateEditionTaskSkillParity(profile, edition, expectedProduct = asString(profile?.product)) {
  const errors = [];
  if (!isRecord(edition)) return ["edition manifest must be an object"];
  if (edition.manifest_version !== 2) errors.push("edition manifest_version must be 2");
  if (asString(edition.edition_id) !== expectedProduct) {
    errors.push(`edition_id must be ${JSON.stringify(expectedProduct)}`);
  }
  if (asString(edition.approval_authority) !== asString(profile?.boundaries?.approval_authority)) {
    errors.push("edition approval_authority must equal the root agent profile authority");
  }
  if (!isRecord(edition.task_skills)) {
    errors.push("edition task_skills must be an object");
    return errors;
  }

  const mappedEditionTasks = new Set();
  for (const route of profile?.skills?.task_routes ?? []) {
    const skillId = basename(dirname(route.skill));
    for (const taskId of route.edition_tasks ?? []) {
      if (mappedEditionTasks.has(taskId)) {
        errors.push(`edition task ${JSON.stringify(taskId)} is mapped more than once`);
        continue;
      }
      mappedEditionTasks.add(taskId);
      const binding = edition.task_skills[taskId];
      if (!isRecord(binding)) {
        errors.push(`root task ${JSON.stringify(route.task)} maps missing edition task ${JSON.stringify(taskId)}`);
        continue;
      }
      if (binding.id !== skillId) {
        errors.push(
          `edition task ${JSON.stringify(taskId)} skill id ${JSON.stringify(binding.id)} != root ${JSON.stringify(skillId)}`,
        );
      }
      if (!SHA256_DIGEST.test(asString(binding.skill_sha256))) {
        errors.push(`edition task ${JSON.stringify(taskId)} needs exact skill_sha256`);
      } else if (binding.skill_sha256 !== route.skill_sha256) {
        errors.push(
          `edition task ${JSON.stringify(taskId)} skill_sha256 ${binding.skill_sha256} != root ${route.skill_sha256}`,
        );
      }
      if (!SHA256_DIGEST.test(asString(binding.skill_package_sha256))) {
        errors.push(`edition task ${JSON.stringify(taskId)} needs skill_package_sha256`);
      }
      if (Object.hasOwn(binding, "sha256") || Object.hasOwn(binding, "package_sha256")) {
        errors.push(`edition task ${JSON.stringify(taskId)} uses an ambiguous legacy digest field`);
      }
    }
  }

  for (const taskId of Object.keys(edition.task_skills)) {
    if (!EDITION_TASK_ID.test(taskId)) errors.push(`edition task ${JSON.stringify(taskId)} is not a safe task id`);
    if (!mappedEditionTasks.has(taskId)) {
      errors.push(`edition task ${JSON.stringify(taskId)} has no root task-route projection`);
    }
  }
  return errors;
}

/** Verify root task routes against the edition manifests pinned by the lock. */
export function verifyPinnedEditionTaskSkillParity(root, profiles) {
  const workspace = resolve(root);
  const lockPath = join(workspace, "deploy", "shinrai-design", "repositories.lock.json");
  const lock = readJson(lockPath);
  if (!isRecord(lock.editions)) throw new Error(`${lockPath}: editions must be an object`);

  const summaries = [];
  for (const entry of profiles) {
    const pin = lock.editions[entry.product];
    if (!isRecord(pin) || !isSafeRelativePath(pin.path)) {
      throw new Error(`${lockPath}: missing safe edition pin for ${entry.product}`);
    }
    const editionRoot = resolve(workspace, pin.path);
    if (relative(workspace, editionRoot).startsWith("..")) {
      throw new Error(`${lockPath}: edition pin for ${entry.product} escapes the workspace root`);
    }
    const editionPath = join(editionRoot, "edition.json");
    const edition = readJson(editionPath);
    const parityErrors = validateEditionTaskSkillParity(entry.profile, edition, entry.product);
    if (parityErrors.length) throw new Error(`${editionPath}: ${parityErrors.join("; ")}`);

    const verifiedSkills = new Set();
    for (const route of entry.profile.skills.task_routes) {
      const skillId = basename(dirname(route.skill));
      if (verifiedSkills.has(skillId)) continue;
      verifiedSkills.add(skillId);
      const rootSkillDirectory = dirname(resolve(workspace, route.skill));
      const editionSkillDirectory = resolve(editionRoot, "skills", skillId);
      const editionSkillPath = join(editionSkillDirectory, "SKILL.md");
      if (relative(editionRoot, editionSkillDirectory).startsWith("..")) {
        throw new Error(`${editionPath}: edition skill ${skillId} escapes its repository`);
      }
      let rootInspection;
      let editionInspection;
      try {
        rootInspection = inspectSkillPackageSync(rootSkillDirectory);
        editionInspection = inspectSkillPackageSync(editionSkillDirectory);
      } catch (error) {
        throw new Error(
          `${editionPath}: cannot attest skill ${skillId}: ${error instanceof Error ? error.message : String(error)}`,
        );
      }
      if (rootInspection.skill_sha256 !== route.skill_sha256 || editionInspection.skill_sha256 !== route.skill_sha256) {
        throw new Error(
          `${editionPath}: SKILL.md digest mismatch for ${skillId}: expected ${route.skill_sha256}, root ${rootInspection.skill_sha256}, edition ${editionInspection.skill_sha256}`,
        );
      }
      const mappedBindings = route.edition_tasks.map((taskId) => edition.task_skills[taskId]);
      const expectedPackageDigest = mappedBindings[0]?.skill_package_sha256;
      if (!expectedPackageDigest || mappedBindings.some((binding) => binding.skill_package_sha256 !== expectedPackageDigest)) {
        throw new Error(`${editionPath}: skill ${skillId} has inconsistent package digests across mapped tasks`);
      }
      if (
        rootInspection.skill_package_sha256 !== expectedPackageDigest
        || editionInspection.skill_package_sha256 !== expectedPackageDigest
      ) {
        throw new Error(
          `${editionPath}: package digest mismatch for ${skillId}: expected ${expectedPackageDigest}, root ${rootInspection.skill_package_sha256}, edition ${editionInspection.skill_package_sha256}`,
        );
      }
    }
    summaries.push(Object.freeze({
      product: entry.product,
      editionPath,
      task_count: Object.keys(edition.task_skills).length,
      skill_count: verifiedSkills.size,
    }));
  }
  return Object.freeze(summaries);
}

/**
 * Determine whether evidence warrants parallel read-only review.  This is a
 * deterministic admission gate: no model decides to fan out merely to create
 * the appearance of multi-agent work.
 */
export function planBoundedReview(profile, input) {
  const errors = validateAgenticChatProfile(profile, asString(profile?.product));
  if (errors.length) throw new Error(`invalid agentic profile: ${errors.join("; ")}`);
  const orchestration = profile.orchestration;
  const skill = planAgentTask(profile, input);
  if (orchestration.topology !== "bounded_review") {
    return Object.freeze({ primary_id: orchestration.primary_id, skill, reviewers: Object.freeze([]), reasons: Object.freeze([]) });
  }
  const facts = isRecord(input) ? input : {};
  const reasons = [];
  if (Number(facts.source_pages) > 1) reasons.push("multi_page");
  if (facts.evidence_conflict === true) reasons.push("evidence_conflict");
  if (facts.proposed_geometry === true) reasons.push("geometry");
  if (facts.proposed_action === true) reasons.push("external_action");
  if (facts.sensitive_data === true) reasons.push("sensitive_data");
  if (facts.assessment === true) reasons.push("assessment");
  const selected = orchestration.reviewers
    .filter((reviewer) => reviewer.triggers.some((trigger) => reasons.includes(trigger)))
    .slice(0, orchestration.max_parallel_reviewers)
    .map((reviewer) => Object.freeze({
      id: reviewer.id,
      read_only: true,
      definition: reviewer.definition,
    }));
  return Object.freeze({
    primary_id: orchestration.primary_id,
    skill,
    reviewers: Object.freeze(selected),
    reasons: Object.freeze(reasons),
  });
}

function normaliseReviewReport(result, reviewerId) {
  const report = typeof result === "string" ? result : result?.report;
  if (typeof report !== "string" || !report.trim()) {
    throw new Error(`reviewer ${reviewerId} returned no textual report`);
  }
  return report.trim().slice(0, MAX_REVIEW_REPORT_CHARS);
}

/**
 * Execute the reusable bounded-review topology with an injected agent runner.
 * The runner is the product-scoped ACP adapter. Reviewers run concurrently
 * and can never receive write authority;
 * only the named primary gets the synthesized review packet.
 */
export async function executeBoundedReview({ profile, input, runAgent, root = defaultRoot() }) {
  if (typeof runAgent !== "function") throw new TypeError("runAgent must be a function");
  const plan = planBoundedReview(profile, input);
  const workspace = resolve(root);
  const selectedSkillPath = resolve(workspace, plan.skill.skill_path);
  if (relative(workspace, selectedSkillPath).startsWith("..")) {
    throw new Error("selected skill escapes the workspace root");
  }
  const skillErrors = validateSkillPackage(selectedSkillPath);
  if (skillErrors.length) throw new Error(`selected skill is invalid: ${skillErrors.join("; ")}`);
  const skillBytes = readFileSync(selectedSkillPath);
  const skillSha256 = exactSkillSha256(skillBytes);
  if (skillSha256 !== plan.skill.skill_sha256) {
    throw new Error(`selected skill digest mismatch: expected ${plan.skill.skill_sha256}, got ${skillSha256}`);
  }
  const skillInstructions = skillBytes.toString("utf8");
  const skillBinding = Object.freeze({
    task_id: plan.skill.task_id,
    skill_id: plan.skill.skill_id,
    skill_path: plan.skill.skill_path,
    skill_sha256: skillSha256,
    skill_instructions: skillInstructions,
  });
  const reviewers = await Promise.all(plan.reviewers.map(async (reviewer) => {
    const result = await runAgent(Object.freeze({
      phase: "review",
      product: profile.product,
      agent_id: reviewer.id,
      agent_definition: reviewer.definition,
      ...skillBinding,
      read_only: true,
      can_write: false,
      input: immutableInput(input),
    }));
    return Object.freeze({ agent_id: reviewer.id, report: normaliseReviewReport(result, reviewer.id) });
  }));
  const reconciliation = await runAgent(Object.freeze({
    phase: "reconcile",
    product: profile.product,
    agent_id: plan.primary_id,
    agent_definition: profile.runtime.agent_definition,
    ...skillBinding,
    read_only: false,
    can_write: profile.orchestration.topology === "bounded_review",
    input: immutableInput(input),
    review_reports: deepFreeze(structuredClone(reviewers)),
  }));
  return Object.freeze({
    plan,
    reviewers: Object.freeze(reviewers),
    reconciliation: normaliseReviewReport(reconciliation, plan.primary_id),
  });
}

function usage() {
  return [
    "Usage:",
    "  node ops/agentic-chat-profiles.mjs validate [--root <workspace>] [--product <id>]",
    "  node ops/agentic-chat-profiles.mjs describe --product <id> [--root <workspace>]",
    "  node ops/agentic-chat-profiles.mjs template [--root <workspace>]",
  ].join("\n");
}

function option(args, name) {
  const index = args.indexOf(name);
  if (index === -1) return null;
  const value = args[index + 1];
  if (!value || value.startsWith("--")) throw new Error(`${name} requires a value`);
  return value;
}

function defaultRoot() {
  return resolve(dirname(fileURLToPath(import.meta.url)), "..");
}

export function main(argv = process.argv.slice(2)) {
  const command = argv[0] ?? "validate";
  const root = option(argv, "--root") ?? defaultRoot();
  const product = option(argv, "--product") ?? undefined;
  if (command === "template") {
    process.stdout.write(readFileSync(join(root, "products", "agentic-chat.profile.template.json"), "utf8"));
    return;
  }
  if (command !== "validate" && command !== "describe") throw new Error(usage());
  if (command === "describe" && !product) throw new Error("describe requires --product\n" + usage());
  const profiles = loadProductAgentProfiles(root, { product });
  const parity = verifyPinnedEditionTaskSkillParity(root, profiles);
  if (command === "describe") {
    process.stdout.write(JSON.stringify(profiles[0], null, 2) + "\n");
    return;
  }
  process.stdout.write(
    `[agentic-chat] PASS: ${profiles.map((entry) => entry.product).join(", ")} (${parity.reduce((sum, entry) => sum + entry.task_count, 0)} pinned edition tasks)\n`,
  );
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    main();
  } catch (error) {
    process.stderr.write(`[agentic-chat] FAIL: ${error instanceof Error ? error.message : String(error)}\n`);
    process.exitCode = 1;
  }
}
