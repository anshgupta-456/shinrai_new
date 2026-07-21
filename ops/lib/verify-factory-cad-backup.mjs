#!/usr/bin/env node
import assert from "node:assert/strict";
import { createHash, createHmac, timingSafeEqual } from "node:crypto";
import { lstat, readFile, readdir } from "node:fs/promises";
import { join } from "node:path";

const [storeRoot, authorityPath] = process.argv.slice(2);
assert.ok(storeRoot && authorityPath, "usage: verify-factory-cad-backup.mjs STORE_ROOT AUTHORITY_FILE");
const SHA256 = /^[a-f0-9]{64}$/u;
const GENERATION = /^[a-f0-9]{32}$/u;
const SUPPORT_ROOTS = new Set(["locks", "tombstones", "deleted-buckets", "legacy-quarantine"]);
const ARTIFACTS = new Map([
  ["model.step", "step"],
  ["model.stl", "stl"],
  ["model-preview.svg", "staticPreview"],
]);
const REQUIRED_GENERATION_FILES = new Set([...ARTIFACTS.keys(), "verification.json"]);
const AUTH_CONTEXT = "shinrai-factory-cad-verification-v1\0";

function canonical(value) {
  if (Array.isArray(value)) return `[${value.map(canonical).join(",")}]`;
  if (value && typeof value === "object") {
    return `{${Object.keys(value).sort().map((key) => `${JSON.stringify(key)}:${canonical(value[key])}`).join(",")}}`;
  }
  return JSON.stringify(value);
}

async function requireDirectory(path, label) {
  const metadata = await lstat(path);
  assert.ok(metadata.isDirectory() && !metadata.isSymbolicLink(), `${label} must be a non-symlink directory`);
  return metadata;
}

async function requireRegular(path, label) {
  const metadata = await lstat(path);
  assert.ok(metadata.isFile() && !metadata.isSymbolicLink() && metadata.nlink === 1,
    `${label} must be a one-link regular file`);
  assert.ok(metadata.size > 0, `${label} must not be empty`);
  return metadata;
}

async function verifySafeTree(root, bounds = { entries: 100_000, bytes: 10 * 1024 * 1024 * 1024 }) {
  await requireDirectory(root, "CAD support root");
  let entries = 0;
  let bytes = 0;
  for (const entry of await readdir(root, { withFileTypes: true })) {
    const path = join(root, entry.name);
    entries += 1;
    assert.ok(entries <= bounds.entries, "CAD support tree entry bound exceeded");
    if (entry.isDirectory()) {
      const nested = await verifySafeTree(path, { entries: bounds.entries - entries, bytes: bounds.bytes - bytes });
      entries += nested.entries;
      bytes += nested.bytes;
    } else {
      const metadata = await requireRegular(path, "CAD support record");
      bytes += metadata.size;
    }
    assert.ok(entries <= bounds.entries && bytes <= bounds.bytes, "CAD support tree recovery bound exceeded");
  }
  return { entries, bytes };
}

function exactKeys(value, keys, label) {
  assert.ok(value && typeof value === "object" && !Array.isArray(value), `${label} must be an object`);
  assert.deepEqual(Object.keys(value).sort(), [...keys].sort(), `${label} schema is invalid`);
}

function isoTimestamp(value) {
  return typeof value === "string" && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$/u.test(value)
    && Number.isFinite(Date.parse(value));
}

async function verifyTombstones(root) {
  await requireDirectory(root, "CAD tombstone root");
  const entries = await readdir(root, { withFileTypes: true });
  assert.ok(entries.length <= 10_000, "CAD tombstone count bound exceeded");
  for (const entry of entries) {
    assert.ok(entry.isFile() && /^[a-f0-9]{64}\.json$/u.test(entry.name), "CAD tombstone filename is invalid");
    const path = join(root, entry.name);
    await requireRegular(path, "CAD tombstone");
    const value = JSON.parse(await readFile(path, "utf8"));
    exactKeys(value, ["schemaVersion", "status", "projectKey", "deletedAt"], "CAD tombstone");
    assert.equal(value.schemaVersion, 1);
    assert.equal(value.status, "factory_cad_project_deleted");
    assert.equal(value.projectKey, entry.name.slice(0, -5));
    assert.ok(isoTimestamp(value.deletedAt), "CAD tombstone timestamp is invalid");
  }
}

async function verifyLegacyQuarantine(root) {
  await requireDirectory(root, "legacy CAD quarantine root");
  const entries = await readdir(root, { withFileTypes: true });
  assert.ok(entries.length <= 1_001, "legacy CAD quarantine entry bound exceeded");
  if (entries.length === 0) return;
  const receiptEntry = entries.find(({ name }) => name === "latest.json");
  assert.ok(receiptEntry?.isFile(), "legacy CAD quarantine receipt is missing");
  const directories = entries.filter(({ name }) => name !== "latest.json");
  assert.ok(directories.every((entry) => entry.isDirectory()
    && /^[a-f0-9]{64}-[0-9]{13}-[a-f0-9]{32}$/u.test(entry.name)), "legacy CAD quarantine ID is invalid");
  for (const entry of directories) await verifySafeTree(join(root, entry.name));
  const receiptPath = join(root, "latest.json");
  await requireRegular(receiptPath, "legacy CAD quarantine receipt");
  const receipt = JSON.parse(await readFile(receiptPath, "utf8"));
  exactKeys(receipt, ["schemaVersion", "status", "movedAt", "count", "records"], "legacy CAD quarantine receipt");
  assert.equal(receipt.schemaVersion, 1);
  assert.equal(receipt.status, "legacy_project_cad_quarantined_non_serving");
  assert.ok(isoTimestamp(receipt.movedAt), "legacy CAD quarantine timestamp is invalid");
  assert.ok(Array.isArray(receipt.records) && receipt.count === receipt.records.length && receipt.count === directories.length,
    "legacy CAD quarantine count is invalid");
  const directoryNames = new Set(directories.map(({ name }) => name));
  for (const record of receipt.records) {
    exactKeys(record, ["projectKey", "quarantineId"], "legacy CAD quarantine record");
    assert.ok(SHA256.test(record.projectKey) && directoryNames.delete(record.quarantineId),
      "legacy CAD quarantine record is not bound to a stored directory");
    assert.ok(record.quarantineId.startsWith(`${record.projectKey}-`),
      "legacy CAD quarantine record project key mismatch");
  }
  assert.equal(directoryNames.size, 0, "legacy CAD quarantine contains an unrecorded directory");
}

const authorityMetadata = await lstat(authorityPath);
assert.ok(authorityMetadata.isFile() && !authorityMetadata.isSymbolicLink()
  && authorityMetadata.size === 32 && authorityMetadata.nlink === 1
  && (authorityMetadata.mode & 0o777) === 0o400,
"restored CAD authority must be a one-link, mode-0400, 32-byte regular file");
const authority = await readFile(authorityPath);
await requireDirectory(storeRoot, "Factory CAD artifact store");

let projects = 0;
let generations = 0;
let artifactBytes = 0;
try {
  for (const entry of await readdir(storeRoot, { withFileTypes: true })) {
    const base = join(storeRoot, entry.name);
    if (SUPPORT_ROOTS.has(entry.name)) {
      assert.ok(entry.isDirectory(), "CAD support roots must be directories");
      if (entry.name === "locks" || entry.name === "deleted-buckets") {
        await requireDirectory(base, `CAD ${entry.name} root`);
        assert.equal((await readdir(base)).length, 0, `CAD ${entry.name} must be empty in a quiesced snapshot`);
      } else if (entry.name === "tombstones") await verifyTombstones(base);
      else await verifyLegacyQuarantine(base);
      continue;
    }
    assert.ok(entry.isDirectory() && SHA256.test(entry.name), "CAD project bucket has an invalid envelope");
    const projectEntries = await readdir(base, { withFileTypes: true });
    assert.deepEqual(projectEntries.map(({ name }) => name).sort(), ["current.json", "generations"],
      "CAD project bucket must contain only current.json and generations");
    await requireRegular(join(base, "current.json"), "CAD generation pointer");
    const pointer = JSON.parse(await readFile(join(base, "current.json"), "utf8"));
    assert.deepEqual(Object.keys(pointer), ["generation"], "CAD generation pointer schema is invalid");
    assert.ok(GENERATION.test(pointer.generation), "CAD generation pointer is invalid");
    const generationRoot = join(base, "generations");
    await requireDirectory(generationRoot, "CAD generation root");
    const generationEntries = await readdir(generationRoot, { withFileTypes: true });
    assert.ok(generationEntries.some(({ name }) => name === pointer.generation), "current CAD generation is absent");

    for (const generationEntry of generationEntries) {
      assert.ok(generationEntry.isDirectory() && GENERATION.test(generationEntry.name),
        "CAD immutable generation has an invalid directory envelope");
      const generationPath = join(generationRoot, generationEntry.name);
      const files = await readdir(generationPath, { withFileTypes: true });
      assert.deepEqual(files.map(({ name }) => name).sort(), [...REQUIRED_GENERATION_FILES].sort(),
        "CAD immutable generation file inventory is invalid");
      for (const file of files) assert.ok(file.isFile(), "CAD immutable generation contains a non-file entry");

      const verificationPath = join(generationPath, "verification.json");
      await requireRegular(verificationPath, "CAD verification receipt");
      const verification = JSON.parse(await readFile(verificationPath, "utf8"));
      assert.ok(verification && typeof verification === "object" && !Array.isArray(verification),
        "CAD verification receipt must be an object");
      const received = verification.integrityAuthenticatorSha256;
      assert.ok(typeof received === "string" && SHA256.test(received), "CAD verification authenticator is invalid");
      const authenticated = { ...verification };
      delete authenticated.integrityAuthenticatorSha256;
      const expected = createHmac("sha256", authority)
        .update(AUTH_CONTEXT, "utf8")
        .update(canonical(authenticated), "utf8")
        .digest();
      const actual = Buffer.from(received, "hex");
      assert.ok(expected.length === actual.length && timingSafeEqual(expected, actual),
        "CAD verification authenticator does not match the restored authority");
      assert.ok(typeof authenticated.projectId === "string"
        && createHash("sha256").update(authenticated.projectId).digest("hex") === entry.name,
      "CAD project bucket is not bound to its authenticated project ID");
      assert.ok(authenticated.artifactSha256 && typeof authenticated.artifactSha256 === "object",
        "CAD artifact digest inventory is missing");
      for (const [filename, digestKey] of ARTIFACTS) {
        const artifactPath = join(generationPath, filename);
        const metadata = await requireRegular(artifactPath, `CAD artifact ${filename}`);
        const digest = createHash("sha256").update(await readFile(artifactPath)).digest("hex");
        assert.equal(authenticated.artifactSha256[digestKey], digest,
          `CAD artifact ${filename} does not match its authenticated digest`);
        artifactBytes += metadata.size;
      }
      generations += 1;
    }
    projects += 1;
  }
} finally {
  authority.fill(0);
}

process.stdout.write(`${projects}|${generations}|${artifactBytes}\n`);
