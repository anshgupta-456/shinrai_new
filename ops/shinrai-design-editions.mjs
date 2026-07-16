#!/usr/bin/env node
import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, extname, isAbsolute, join, normalize, relative, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { loadProductAgentProfiles } from "./agentic-chat-profiles.mjs";

export const SHINRAI_DESIGN_SCHEMA_VERSION = 1;
const PRODUCT_ID = /^[a-z][a-z0-9-]{0,31}$/u;
const DISPLAY_NAME = /^SHINRAI [A-Z][A-Za-z0-9 -]{0,63}$/u;
const CAPABILITY = /^[a-z][a-z0-9-]{0,47}$/u;

function readJson(path) {
  try {
    return JSON.parse(readFileSync(path, "utf8"));
  } catch (error) {
    throw new Error(`cannot read JSON ${path}: ${error instanceof Error ? error.message : String(error)}`);
  }
}

function safeRelative(value) {
  if (typeof value !== "string" || !value.trim() || isAbsolute(value)) return false;
  const normalized = normalize(value);
  return normalized !== ".." && !normalized.startsWith(`..${process.platform === "win32" ? "\\" : "/"}`);
}

export function validateEdition(edition, manifest, profile) {
  const errors = [];
  if (!edition || typeof edition !== "object" || Array.isArray(edition)) return ["edition must be an object"];
  if (edition.schema_version !== SHINRAI_DESIGN_SCHEMA_VERSION) errors.push("schema_version must be 1");
  if (edition.platform !== "shinrai-design") errors.push("platform must be shinrai-design");
  if (!PRODUCT_ID.test(edition.product ?? "")) errors.push("product must be a safe product id");
  if (edition.product !== manifest.product) errors.push("edition product must match product.json");
  if (!DISPLAY_NAME.test(edition.display_name ?? "")) errors.push("display_name must be a SHINRAI product name");
  if (edition.display_name !== manifest.display_name) errors.push("edition display_name must match product.json");
  if (edition.route_base !== `/${edition.product}`) errors.push("route_base must equal /<product>");
  if (edition.agentic_chat_profile !== manifest.agentic_chat_profile) {
    errors.push("agentic_chat_profile must match product.json");
  }
  if (!safeRelative(edition.agentic_chat_profile)) errors.push("agentic_chat_profile must be a safe relative path");
  if (edition.approval_authority !== profile.boundaries.approval_authority) {
    errors.push("approval_authority must match the agent profile");
  }
  if (edition.data_namespace !== edition.product) errors.push("data_namespace must equal product");
  if (!Array.isArray(edition.capabilities) || edition.capabilities.length === 0) {
    errors.push("capabilities must be a non-empty array");
  } else {
    const unique = new Set(edition.capabilities);
    if (unique.size !== edition.capabilities.length) errors.push("capabilities must be unique");
    if (edition.capabilities.some((capability) => !CAPABILITY.test(capability))) {
      errors.push("capabilities must contain safe ids");
    }
  }
  const skillCapabilities = new Set(
    profile.skills.task_routes.flatMap((route) => route.capabilities),
  );
  for (const capability of edition.capabilities ?? []) {
    if (!skillCapabilities.has(capability)) {
      errors.push(`capability ${JSON.stringify(capability)} has no agent task skill`);
    }
  }
  for (const capability of skillCapabilities) {
    if (!(edition.capabilities ?? []).includes(capability)) {
      errors.push(`agent task skill declares unknown capability ${JSON.stringify(capability)}`);
    }
  }
  if (!["candidate", "active"].includes(edition.activation)) errors.push("activation must be candidate or active");
  if (!["hermes", "opencode", "none"].includes(edition.compatibility_runtime)) {
    errors.push("compatibility_runtime must be hermes, opencode, or none");
  }
  if (profile.runtime.adapter !== "grok-build" || profile.runtime.transport !== "acp") {
    errors.push("every Shinrai Design edition must use Grok Build over ACP");
  }
  return errors;
}

function walkPublicFiles(root) {
  const files = [];
  for (const entry of readdirSync(root, { withFileTypes: true })) {
    const path = join(root, entry.name);
    if (entry.isDirectory()) files.push(...walkPublicFiles(path));
    else if (entry.isFile() && [".json", ".md"].includes(extname(entry.name))) files.push(path);
  }
  return files;
}

export function validatePublicBranding(root, forbiddenLabels) {
  const roots = [join(root, "products"), join(root, "platforms", "shinrai-design")];
  const extra = [join(root, "docs", "AGENTIC-CHAT-PLATFORM.md"), join(root, "docs", "SHINRAI-DESIGN-PLATFORM.md")];
  const failures = [];
  const files = [...roots.flatMap(walkPublicFiles), ...extra.filter((path) => {
    try { return statSync(path).isFile(); } catch { return false; }
  })].filter((path) => path !== join(root, "platforms", "shinrai-design", "public-brand.json"));
  for (const path of files) {
    const body = readFileSync(path, "utf8");
    for (const label of forbiddenLabels) {
      if (body.toLocaleLowerCase("en-US").includes(label.toLocaleLowerCase("en-US"))) {
        failures.push(`${relative(root, path)} contains forbidden public label ${JSON.stringify(label)}`);
      }
    }
  }
  return failures;
}

export function loadShinraiDesignEditions(root) {
  const workspace = resolve(root);
  const platformRoot = join(workspace, "platforms", "shinrai-design");
  const platform = readJson(join(platformRoot, "platform.json"));
  const brand = readJson(join(platformRoot, "public-brand.json"));
  if (platform.schema_version !== 1 || platform.platform !== "shinrai-design") {
    throw new Error("invalid Shinrai Design platform contract");
  }
  if (platform.display_name !== "Shinrai Design" || brand.platform_name !== "Shinrai Design") {
    throw new Error("public platform name must be Shinrai Design");
  }
  if (platform.skill_root !== "skills" || platform.every_capability_requires_skill !== true) {
    throw new Error("Shinrai Design must require skill coverage for every capability");
  }
  const profiles = loadProductAgentProfiles(workspace);
  const entries = [];
  const routes = new Set();
  const namespaces = new Set();
  for (const entry of profiles) {
    const ref = entry.manifest.design_edition_profile;
    if (entry.manifest.design_platform !== "shinrai-design" || !safeRelative(ref)) {
      throw new Error(`${entry.manifestPath}: invalid Shinrai Design edition reference`);
    }
    const path = resolve(dirname(entry.manifestPath), ref);
    const edition = readJson(path);
    const errors = validateEdition(edition, entry.manifest, entry.profile);
    if (errors.length) throw new Error(`${path}: ${errors.join("; ")}`);
    if (routes.has(edition.route_base)) throw new Error(`${path}: duplicate route_base`);
    if (namespaces.has(edition.data_namespace)) throw new Error(`${path}: duplicate data_namespace`);
    routes.add(edition.route_base);
    namespaces.add(edition.data_namespace);
    entries.push(Object.freeze({ product: entry.product, path, edition, profile: entry.profile }));
  }
  const brandingErrors = validatePublicBranding(workspace, brand.forbidden_public_labels ?? []);
  if (brandingErrors.length) throw new Error(brandingErrors.join("; "));
  return Object.freeze(entries);
}

function defaultRoot() {
  return resolve(dirname(fileURLToPath(import.meta.url)), "..");
}

export function main(argv = process.argv.slice(2)) {
  const command = argv[0] ?? "validate";
  const rootIndex = argv.indexOf("--root");
  const root = rootIndex >= 0 ? argv[rootIndex + 1] : defaultRoot();
  if (!root) throw new Error("--root requires a value");
  if (command === "template") {
    process.stdout.write(readFileSync(join(root, "products", "design-edition.profile.template.json"), "utf8"));
    return;
  }
  const entries = loadShinraiDesignEditions(root);
  if (command === "validate") {
    process.stdout.write(`[shinrai-design] PASS: ${entries.map((entry) => entry.product).join(", ")}\n`);
    return;
  }
  if (command === "describe") {
    process.stdout.write(`${JSON.stringify(entries, null, 2)}\n`);
    return;
  }
  throw new Error("usage: node ops/shinrai-design-editions.mjs validate|describe|template [--root <workspace>]");
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    main();
  } catch (error) {
    process.stderr.write(`[shinrai-design] FAIL: ${error instanceof Error ? error.message : String(error)}\n`);
    process.exitCode = 1;
  }
}
