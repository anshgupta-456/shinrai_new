#!/usr/bin/env node
import { lstat, readFile, realpath } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const DEFAULT_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const PRODUCTS = ["corporate", "education", "factory"];
const SAFE_RELATIVE = /^[A-Za-z0-9._/-]+$/u;

function invariant(condition, message) {
  if (!condition) throw new Error(message);
}

function exactKeys(value, expected, label) {
  const actual = Object.keys(value ?? {}).sort();
  const wanted = [...expected].sort();
  invariant(
    actual.length === wanted.length && actual.every((key, index) => key === wanted[index]),
    `${label} keys differ`,
  );
}

function sectionKeys(compose, section) {
  const lines = compose.split(/\r?\n/u);
  const start = lines.findIndex((line) => line === `${section}:`);
  invariant(start >= 0, `Compose is missing ${section}`);
  const result = [];
  for (let index = start + 1; index < lines.length; index += 1) {
    const line = lines[index];
    if (/^[A-Za-z0-9_-]+:/u.test(line)) break;
    const match = line.match(/^  ([a-z][a-z0-9-]*):(?:\s.*)?$/u);
    if (match) result.push(match[1]);
  }
  return result;
}

function serviceBlock(compose, service) {
  const lines = compose.split(/\r?\n/u);
  const start = lines.findIndex((line) => line === `  ${service}:`);
  invariant(start >= 0, `Compose is missing service ${service}`);
  let end = lines.length;
  for (let index = start + 1; index < lines.length; index += 1) {
    if (/^(?:  [a-z][a-z0-9-]*:|[A-Za-z0-9_-]+:)/u.test(lines[index])) {
      end = index;
      break;
    }
  }
  return lines.slice(start, end).join("\n");
}

async function confinedRegularFile(root, relativePath, label) {
  invariant(typeof relativePath === "string" && SAFE_RELATIVE.test(relativePath), `${label} path is invalid`);
  invariant(!relativePath.startsWith("/") && !relativePath.split("/").includes(".."), `${label} path escapes the repository`);
  const path = resolve(root, relativePath);
  const [rootReal, pathReal, metadata] = await Promise.all([realpath(root), realpath(path), lstat(path)]);
  invariant(pathReal.startsWith(`${rootReal}/`) && metadata.isFile() && !metadata.isSymbolicLink(), `${label} must be a confined regular file`);
  return path;
}

export async function verifyStandaloneExtraction(root = DEFAULT_ROOT) {
  const manifestPath = await confinedRegularFile(root, "deploy/standalone-extraction/products.json", "standalone manifest");
  const manifest = JSON.parse(await readFile(manifestPath, "utf8"));
  invariant(manifest.schema_version === 1, "unsupported standalone extraction manifest");
  exactKeys(manifest.products, PRODUCTS, "standalone products");
  invariant(manifest.identity?.algorithm === "Ed25519", "standalone identity must use Ed25519");
  invariant(manifest.identity?.maximum_assertion_ttl_seconds === 300, "standalone assertion lifetime must remain five minutes");

  const identityModulePath = await confinedRegularFile(root, manifest.identity.module, "primary identity module");
  const assertionModulePath = await confinedRegularFile(root, manifest.identity.assertion_module, "identity assertion module");
  const [identitySource, assertionSource] = await Promise.all([
    readFile(identityModulePath, "utf8"),
    readFile(assertionModulePath, "utf8"),
  ]);
  invariant(identitySource.includes("class PrimaryIdentityStore"), "standalone extraction must use PrimaryIdentityStore");
  invariant(identitySource.includes('from "node:sqlite"'), "primary identity must remain local SQLite");
  invariant(assertionSource.includes("ed25519"), "identity assertion module must enforce Ed25519");

  const results = [];
  for (const product of PRODUCTS) {
    const declaration = manifest.products[product];
    const composePath = await confinedRegularFile(root, declaration.compose, `${product} Compose`);
    const compose = await readFile(composePath, "utf8");
    const services = sectionKeys(compose, "services");
    const volumes = sectionKeys(compose, "volumes");
    invariant(JSON.stringify(services) === JSON.stringify(declaration.services), `${product} services differ from the extraction manifest`);
    invariant(JSON.stringify(volumes) === JSON.stringify(declaration.domain_volumes), `${product} domain volumes differ from the extraction manifest`);
    invariant(compose.includes("SHINRAI_GATEWAY_ASSERTION_PUBLIC_KEY_FILE"), `${product} does not consume the shared assertion public key`);
    invariant(!/GATEWAY_ASSERTION_PRIVATE|identity_signing_private_key/u.test(compose), `${product} runtime receives identity signing authority`);
    invariant(declaration.domain_volumes.every((volume) => volume.startsWith(`${product}-`)), `${product} domain volume is not product-scoped`);
    for (const sibling of PRODUCTS.filter((candidate) => candidate !== product)) {
      invariant(!services.some((service) => service.includes(sibling)), `${product} services include ${sibling}`);
      invariant(!volumes.some((volume) => volume.includes(sibling)), `${product} volumes include ${sibling}`);
    }
    if (product === "factory") {
      const runtimePath = await confinedRegularFile(root, declaration.standalone_runtime_compose, "Factory standalone runtime Compose");
      const runtime = await readFile(runtimePath, "utf8");
      invariant(runtime.includes("factory-auth-gateway"), "Factory standalone runtime is missing local operator identity");
      invariant(!/\b(?:corporate|education)\b/iu.test(runtime), "Factory standalone runtime references a sibling product");
    }
    results.push({
      product,
      services: services.length,
      domain_volumes: volumes.length,
      assertion_verifier: "public-key-only",
    });
  }

  const drillComposePath = await confinedRegularFile(root, "deploy/standalone-extraction/docker-compose.yml", "extraction drill Compose");
  const drillCompose = await readFile(drillComposePath, "utf8");
  const identityIssuer = serviceBlock(drillCompose, "identity-issuer");
  const productRuntime = serviceBlock(drillCompose, "product-runtime");
  invariant(/product-net:\n    internal: true/u.test(drillCompose), "extraction drill network must be internal");
  invariant(/identity-data:\/var\/lib\/shinrai-identity/u.test(drillCompose), "identity database volume is missing");
  invariant(/product-data:\/var\/lib\/shinrai-product/u.test(drillCompose), "product database volume is missing");
  invariant(!identityIssuer.includes("product-data:/var/lib/shinrai-product"), "identity runtime mounts the product database");
  invariant(!productRuntime.includes("identity-data:/var/lib/shinrai-identity"), "product runtime mounts the identity database");
  return results;
}

const invokedPath = process.argv[1] ? pathToFileURL(resolve(process.argv[1])).href : "";
if (import.meta.url === invokedPath) {
  const results = await verifyStandaloneExtraction();
  console.log(`[standalone-extraction] source contract PASS: ${results.map((entry) => `${entry.product}=${entry.services} services/${entry.domain_volumes} volumes`).join("; ")}`);
}
