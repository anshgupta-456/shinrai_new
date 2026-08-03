import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { backupKey, catalogSqlCipherKey, unwrapWdk, wrapWdk } from "./keys.js";
import { assertInvariants, getSchemaVersion } from "./migrate.js";
import { devicePaths, workspacePaths } from "./paths.js";
import { integrityOk, openCatalog, openPlain, vacuumInto } from "./stores.js";
import { ulid } from "./ulid.js";
import { ensureDevice } from "./workspace.js";

function writeJson(file, obj) {
  fs.writeFileSync(file, JSON.stringify(obj, null, 2) + "\n", "utf8");
}

function readJson(file) {
  return JSON.parse(fs.readFileSync(file, "utf8"));
}

function copyDir(src, dest) {
  fs.mkdirSync(dest, { recursive: true, mode: 0o700 });
  for (const ent of fs.readdirSync(src, { withFileTypes: true })) {
    const s = path.join(src, ent.name);
    const d = path.join(dest, ent.name);
    if (ent.isDirectory()) copyDir(s, d);
    else fs.copyFileSync(s, d);
  }
}

/**
 * Backup precious data only (catalog snapshot + blobs + manifest + wrapped WDK).
 * Derived index/cache/vectors excluded (§3.1 / §21.1).
 */
export function backupWorkspace(workspaceId, env = process.env) {
  const { paths: dp, deviceKey } = ensureDevice(env);
  const wp = workspacePaths(dp.root, workspaceId);
  const manifest = readJson(wp.manifest);
  const wdk = unwrapWdk(deviceKey, fs.readFileSync(wp.wdkWrapped));
  const passphrase = catalogSqlCipherKey(wdk);

  const catalog = openCatalog(wp.catalog, passphrase);
  const staging = path.join(dp.tmpDir, `backup-${workspaceId}-${Date.now()}`);
  fs.mkdirSync(staging, { recursive: true, mode: 0o700 });
  const snap = path.join(staging, "catalog.snapshot.db");
  vacuumInto(catalog, snap);
  const verify = openCatalog(snap, passphrase);
  if (!integrityOk(verify)) {
    verify.close();
    catalog.close();
    throw new Error("backup snapshot integrity_check failed");
  }
  assertInvariants(verify);
  const schemaVersion = getSchemaVersion(verify);
  verify.close();
  catalog.close();

  copyDir(wp.blobs, path.join(staging, "blobs"));
  fs.copyFileSync(wp.manifest, path.join(staging, "workspace.json"));
  fs.copyFileSync(wp.wdkWrapped, path.join(staging, "wdk.wrapped"));

  const backupId = ulid();
  const outDir = path.join(dp.backupsDir, backupId);
  fs.mkdirSync(outDir, { recursive: true, mode: 0o700 });
  copyDir(staging, outDir);

  const catalogBytes = fs.readFileSync(path.join(outDir, "catalog.snapshot.db"));
  const iv = crypto.randomBytes(12);
  const cipher = crypto.createCipheriv("aes-256-gcm", backupKey(wdk), iv);
  const ct = Buffer.concat([cipher.update(catalogBytes), cipher.final()]);
  const tag = cipher.getAuthTag();
  fs.writeFileSync(
    path.join(outDir, "catalog.snapshot.db.aead"),
    Buffer.concat([iv, tag, ct]),
    { mode: 0o600 }
  );

  const meta = {
    kind: "shinrai.workspace.backup",
    version: 1,
    backup_id: backupId,
    source_workspace_id: workspaceId,
    source_name: manifest.name,
    schema_catalog: schemaVersion,
    created_at: new Date().toISOString(),
    includes: ["catalog.snapshot.db", "blobs/", "workspace.json", "wdk.wrapped"],
    excludes: ["index.db", "cache.db", "vectors/"],
    aead: {
      alg: "aes-256-gcm",
      purpose: "backup-v1",
      catalog_file: "catalog.snapshot.db.aead",
    },
  };
  writeJson(path.join(outDir, "backup.json"), meta);
  fs.rmSync(staging, { recursive: true, force: true });
  return { backupId, dir: outDir, meta };
}

/**
 * Restore into a NEW workspace id — never overwrite (§5.5 / §21.1).
 */
export function restoreWorkspaceFromBackup(backupId, { name, env = process.env } = {}) {
  const { paths: dp, deviceKey } = ensureDevice(env);
  const backupDir = path.join(dp.backupsDir, backupId);
  const meta = readJson(path.join(backupDir, "backup.json"));
  const newId = ulid();
  const wp = workspacePaths(dp.root, newId);
  fs.mkdirSync(wp.dir, { recursive: true, mode: 0o700 });
  for (const d of [wp.blobs, wp.vectors, wp.journal, wp.exports, wp.trash]) {
    fs.mkdirSync(d, { recursive: true, mode: 0o700 });
  }

  const oldWrap = fs.readFileSync(path.join(backupDir, "wdk.wrapped"));
  const wdk = unwrapWdk(deviceKey, oldWrap);
  fs.writeFileSync(wp.wdkWrapped, wrapWdk(deviceKey, wdk), { mode: 0o600 });
  const passphrase = catalogSqlCipherKey(wdk);

  fs.copyFileSync(path.join(backupDir, "catalog.snapshot.db"), wp.catalog);
  copyDir(path.join(backupDir, "blobs"), wp.blobs);

  const aead = fs.readFileSync(path.join(backupDir, "catalog.snapshot.db.aead"));
  const iv = aead.subarray(0, 12);
  const tag = aead.subarray(12, 28);
  const ct = aead.subarray(28);
  const decipher = crypto.createDecipheriv("aes-256-gcm", backupKey(wdk), iv);
  decipher.setAuthTag(tag);
  const plain = Buffer.concat([decipher.update(ct), decipher.final()]);
  const snapBytes = fs.readFileSync(path.join(backupDir, "catalog.snapshot.db"));
  if (!plain.equals(snapBytes)) {
    throw new Error("backup AEAD plaintext mismatch");
  }

  const oldManifest = readJson(path.join(backupDir, "workspace.json"));
  const now = new Date().toISOString();
  const manifest = {
    ...oldManifest,
    id: newId,
    name: name || `${oldManifest.name} (restored)`,
    created_at: now,
    last_opened_at: now,
    restored_from_backup_id: backupId,
    restored_from_workspace_id: meta.source_workspace_id,
  };
  writeJson(wp.manifest, manifest);

  const catalog = openCatalog(wp.catalog, passphrase);
  if (!integrityOk(catalog)) {
    catalog.close();
    throw new Error("restored catalog integrity_check failed");
  }
  assertInvariants(catalog);
  const docCount = catalog.prepare(`SELECT COUNT(*) AS n FROM documents`).get().n;
  const chatCount = catalog.prepare(`SELECT COUNT(*) AS n FROM chats`).get().n;
  const turnCount = catalog.prepare(`SELECT COUNT(*) AS n FROM turns`).get().n;
  const evidenceCount = catalog.prepare(`SELECT COUNT(*) AS n FROM evidence`).get().n;
  catalog.close();

  const index = openPlain(wp.index);
  index.exec(`CREATE TABLE chunks (chunk_id TEXT PRIMARY KEY, doc_id TEXT, text TEXT);`);
  index.close();
  const cache = openPlain(wp.cache);
  cache.exec(`CREATE TABLE kv (k TEXT PRIMARY KEY, v TEXT, expires_at TEXT);`);
  cache.close();

  const app = openPlain(dp.appDb, { precious: true });
  app.prepare(
    `INSERT INTO workspaces(workspace_id, name, product, created_at, last_opened_at, path)
     VALUES (?, ?, ?, ?, ?, ?)`
  ).run(newId, manifest.name, manifest.product, now, now, wp.dir);
  app.close();

  return {
    id: newId,
    paths: wp,
    manifest,
    counts: {
      documents: docCount,
      chats: chatCount,
      turns: turnCount,
      evidence: evidenceCount,
    },
    source_workspace_id: meta.source_workspace_id,
    backup_id: backupId,
  };
}
