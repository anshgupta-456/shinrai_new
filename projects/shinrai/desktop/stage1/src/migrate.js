import path from "node:path";
import {
  APP_CATALOG_VERSION,
  CATALOG_SCHEMA_VERSION,
  CATALOG_V1_SQL,
  MIGRATIONS,
} from "./schema.js";
import { integrityOk, openCatalog, vacuumInto } from "./stores.js";

export function getSchemaVersion(db) {
  const row = db
    .prepare("SELECT value FROM schema_meta WHERE key = 'catalog_version'")
    .get();
  return row ? Number(row.value) : 0;
}

export function setSchemaVersion(db, version) {
  db.prepare(
    `INSERT INTO schema_meta(key, value) VALUES('catalog_version', ?)
     ON CONFLICT(key) DO UPDATE SET value = excluded.value`
  ).run(String(version));
}

export function initCatalogV1(db) {
  db.exec(CATALOG_V1_SQL);
  setSchemaVersion(db, CATALOG_SCHEMA_VERSION);
}

export function assertInvariants(db) {
  const gaps = db
    .prepare(
      `SELECT chat_id FROM (
         SELECT chat_id, seq, lag(seq) OVER (PARTITION BY chat_id ORDER BY seq) AS prev
         FROM turns
       ) WHERE prev IS NOT NULL AND seq != prev + 1`
    )
    .all();
  if (gaps.length) {
    throw new Error(`invariant: chat sequence gaps: ${JSON.stringify(gaps)}`);
  }
  const orphanEv = db
    .prepare(
      `SELECT e.evidence_id FROM evidence e
       LEFT JOIN documents d ON d.doc_id = e.doc_id
       WHERE d.doc_id IS NULL`
    )
    .all();
  if (orphanEv.length) {
    throw new Error(`invariant: evidence without document: ${JSON.stringify(orphanEv)}`);
  }
  const orphanTurns = db
    .prepare(
      `SELECT t.turn_id FROM turns t
       LEFT JOIN chats c ON c.chat_id = t.chat_id
       WHERE c.chat_id IS NULL`
    )
    .all();
  if (orphanTurns.length) {
    throw new Error(`invariant: turns without chat`);
  }
  return true;
}

/**
 * Forward-only migration per desktop-runtime §5.4.
 * Snapshot (VACUUM INTO) + verify before each step; one transaction per version.
 */
export function migrateCatalogWithKey(db, catalogPath, passphrase, opts = {}) {
  let current = getSchemaVersion(db);
  if (current === 0) {
    initCatalogV1(db);
    current = CATALOG_SCHEMA_VERSION;
  }
  const appVersion = opts.appVersion ?? APP_CATALOG_VERSION;
  if (current > appVersion) {
    const err = new Error(
      `REFUSE: workspace catalog v${current} is newer than app v${appVersion}. Update SHINRAI.`
    );
    err.code = "WORKSPACE_NEWER";
    throw err;
  }
  const snapshots = [];
  while (current < appVersion) {
    const step = MIGRATIONS.find((m) => m.from === current);
    if (!step) throw new Error(`No migration from v${current}`);
    const snapPath = path.join(path.dirname(catalogPath), `catalog.pre-${step.to}.db`);
    vacuumInto(db, snapPath);
    const verify = openCatalog(snapPath, passphrase);
    if (!integrityOk(verify)) {
      verify.close();
      throw new Error(`snapshot integrity failed before migration to v${step.to}`);
    }
    verify.close();
    snapshots.push(snapPath);
    try {
      db.transaction(() => {
        db.exec(step.sql);
        setSchemaVersion(db, step.to);
      })();
    } catch (err) {
      err.code = "MIGRATION_FAILED";
      err.snapshot = snapPath;
      throw err;
    }
    if (!integrityOk(db)) {
      const err = new Error(`integrity_check failed after migration to v${step.to}`);
      err.code = "MIGRATION_INTEGRITY";
      err.snapshot = snapPath;
      throw err;
    }
    assertInvariants(db);
    current = step.to;
  }
  return { version: current, snapshots };
}
