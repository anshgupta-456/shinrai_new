import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { catalogSqlCipherKey, loadOrCreateDeviceKey, unwrapWdk, wrapWdk } from "./keys.js";
import {
  assertInvariants,
  getSchemaVersion,
  initCatalogV1,
  migrateCatalogWithKey,
} from "./migrate.js";
import { dataRoot, devicePaths, workspacePaths } from "./paths.js";
import { APP_CATALOG_VERSION, CATALOG_SCHEMA_VERSION } from "./schema.js";
import { openCatalog, openPlain, quickCheckOk } from "./stores.js";
import { ulid } from "./ulid.js";

function writeJson(file, obj) {
  fs.writeFileSync(file, JSON.stringify(obj, null, 2) + "\n", { encoding: "utf8" });
}

function readJson(file) {
  return JSON.parse(fs.readFileSync(file, "utf8"));
}

export function ensureDevice(env = process.env) {
  const root = dataRoot(env);
  const p = devicePaths(root);
  fs.mkdirSync(p.keysDir, { recursive: true, mode: 0o700 });
  fs.mkdirSync(p.logsDir, { recursive: true, mode: 0o700 });
  fs.mkdirSync(p.crashDir, { recursive: true, mode: 0o700 });
  fs.mkdirSync(p.tmpDir, { recursive: true, mode: 0o700 });
  fs.mkdirSync(p.workspacesDir, { recursive: true, mode: 0o700 });
  fs.mkdirSync(p.backupsDir, { recursive: true, mode: 0o700 });

  const deviceKey = loadOrCreateDeviceKey(p.deviceWrapped, env);
  if (!fs.existsSync(p.deviceJson)) {
    writeJson(p.deviceJson, {
      device_id: ulid(),
      install_id: ulid(),
      app_version: "0.1.0-stage1",
      schema: { app: 1, catalog: APP_CATALOG_VERSION },
      created_at: new Date().toISOString(),
      platform: process.platform,
    });
  }
  if (!fs.existsSync(p.recoveryHint)) {
    writeJson(p.recoveryHint, {
      kdf: "argon2id",
      status: "not_issued_until_first_backup",
      created_at: new Date().toISOString(),
    });
  }
  // app.db — registry only (precious, Stage 1: plaintext SQLite; encrypt in later slice)
  if (!fs.existsSync(p.appDb)) {
    const app = openPlain(p.appDb, { precious: true });
    app.exec(`
      CREATE TABLE workspaces (
        workspace_id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        product TEXT NOT NULL,
        created_at TEXT NOT NULL,
        last_opened_at TEXT,
        path TEXT NOT NULL
      );
    `);
    app.close();
  }
  return { root, paths: p, deviceKey, device: readJson(p.deviceJson) };
}

export function createWorkspace({
  name,
  product = "corporate",
  env = process.env,
  seedSchemaVersion = CATALOG_SCHEMA_VERSION,
} = {}) {
  const { root, paths: dp, deviceKey } = ensureDevice(env);
  const id = ulid();
  const wp = workspacePaths(root, id);
  fs.mkdirSync(wp.dir, { recursive: true, mode: 0o700 });
  for (const d of [wp.blobs, wp.vectors, wp.journal, wp.exports, wp.trash]) {
    fs.mkdirSync(d, { recursive: true, mode: 0o700 });
  }

  const wdk = Buffer.from(
    crypto.hkdfSync(
      "sha256",
      crypto.randomBytes(32),
      Buffer.from(id, "utf8"),
      Buffer.from("wdk-v1"),
      32
    )
  );
  fs.writeFileSync(wp.wdkWrapped, wrapWdk(deviceKey, wdk), { mode: 0o600 });
  const passphrase = catalogSqlCipherKey(wdk);

  const catalog = openCatalog(wp.catalog, passphrase);
  initCatalogV1(catalog);
  if (seedSchemaVersion > CATALOG_SCHEMA_VERSION) {
    // For tests that need a mid-version DB — migrate up after init.
    migrateCatalogWithKey(catalog, wp.catalog, passphrase, {
      appVersion: seedSchemaVersion,
    });
  }
  const schemaVer = getSchemaVersion(catalog);
  catalog.close();

  // Derived / disposable — never encrypted, never migrated (drop+rebuild later).
  const index = openPlain(wp.index);
  index.exec(`CREATE TABLE chunks (chunk_id TEXT PRIMARY KEY, doc_id TEXT, text TEXT);`);
  index.close();
  const cache = openPlain(wp.cache);
  cache.exec(`CREATE TABLE kv (k TEXT PRIMARY KEY, v TEXT, expires_at TEXT);`);
  cache.close();

  const now = new Date().toISOString();
  const manifest = {
    id,
    name,
    icon: "folder",
    color: "#2E6F5E",
    product,
    created_at: now,
    last_opened_at: now,
    schema: { catalog: schemaVer, index: 1, cache: 1 },
    embedding: {
      namespace: "bge-m3-1024-v1",
      model: "BAAI/bge-m3",
      dim: 1024,
      state: "current",
    },
    counts: { documents: 0, chunks: 0, chats: 0 },
    flags: { offline_only: false, backup_enabled: true, telemetry: "aggregate" },
    app_version_last_opened: "0.1.0-stage1",
  };
  writeJson(wp.manifest, manifest);

  const app = openPlain(dp.appDb, { precious: true });
  app.prepare(
    `INSERT INTO workspaces(workspace_id, name, product, created_at, last_opened_at, path)
     VALUES (?, ?, ?, ?, ?, ?)`
  ).run(id, name, product, now, now, wp.dir);
  app.close();

  return { id, paths: wp, passphrase, wdk, manifest };
}

export function openWorkspace(workspaceId, env = process.env) {
  const { root, paths: dp, deviceKey } = ensureDevice(env);
  const wp = workspacePaths(root, workspaceId);
  if (!fs.existsSync(wp.manifest)) {
    throw new Error(`workspace not found: ${workspaceId}`);
  }
  const manifest = readJson(wp.manifest);
  const wdk = unwrapWdk(deviceKey, fs.readFileSync(wp.wdkWrapped));
  const passphrase = catalogSqlCipherKey(wdk);
  const catalog = openCatalog(wp.catalog, passphrase);
  if (!quickCheckOk(catalog)) {
    catalog.close();
    throw new Error("catalog quick_check failed");
  }
  const migrated = migrateCatalogWithKey(catalog, wp.catalog, passphrase);
  assertInvariants(catalog);
  manifest.schema.catalog = migrated.version;
  manifest.last_opened_at = new Date().toISOString();
  writeJson(wp.manifest, manifest);

  const app = openPlain(dp.appDb, { precious: true });
  app.prepare(`UPDATE workspaces SET last_opened_at = ? WHERE workspace_id = ?`).run(
    manifest.last_opened_at,
    workspaceId
  );
  app.close();

  return { id: workspaceId, paths: wp, catalog, passphrase, wdk, manifest };
}

export function seedDemoCorpus(catalog, { blobHash }) {
  const now = new Date().toISOString();
  const projectId = ulid();
  const chatId = ulid();
  const docId = ulid();
  const turnUser = ulid();
  const turnAsst = ulid();
  const evidenceId = ulid();

  catalog.prepare(
    `INSERT INTO projects(project_id, name, description, created_at) VALUES (?, ?, ?, ?)`
  ).run(projectId, "Demo", "Stage 1 corpus", now);
  catalog.prepare(
    `INSERT INTO chats(chat_id, project_id, title, created_at, updated_at) VALUES (?, ?, ?, ?, ?)`
  ).run(chatId, projectId, "Kickoff", now, now);
  catalog.prepare(
    `INSERT INTO documents(doc_id, project_id, title, mime, byte_size, blob_hash, source_kind,
      content_hash, state, added_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
  ).run(
    docId,
    projectId,
    "支払条件.pdf",
    "application/pdf",
    128,
    blobHash,
    "upload",
    crypto.createHash("sha256").update("payment due 25th").digest("hex"),
    "ready",
    now
  );
  catalog.prepare(
    `INSERT INTO turns(turn_id, chat_id, seq, role, content, created_at) VALUES (?, ?, ?, ?, ?, ?)`
  ).run(turnUser, chatId, 1, "user", "支払期限は？", now);
  catalog.prepare(
    `INSERT INTO turns(turn_id, chat_id, seq, role, content, created_at) VALUES (?, ?, ?, ?, ?, ?)`
  ).run(turnAsst, chatId, 2, "assistant", "毎月25日です。[1]", now);
  catalog.prepare(
    `INSERT INTO evidence(evidence_id, turn_id, doc_id, quote, created_at) VALUES (?, ?, ?, ?, ?)`
  ).run(evidenceId, turnAsst, docId, "支払期限は毎月25日です。", now);

  return { projectId, chatId, docId, turnUser, turnAsst, evidenceId };
}

export function writeBlob(workspacePathsObj, bytes) {
  const hash = crypto.createHash("sha256").update(bytes).digest("hex");
  const a = hash.slice(0, 2);
  const b = hash.slice(2, 4);
  const dir = path.join(workspacePathsObj.blobs, "sha256", a, b);
  fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
  const file = path.join(dir, hash);
  if (!fs.existsSync(file)) fs.writeFileSync(file, bytes, { mode: 0o600 });
  return hash;
}
