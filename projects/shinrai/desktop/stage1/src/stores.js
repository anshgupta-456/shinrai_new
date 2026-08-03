import Database from "better-sqlite3-multiple-ciphers";
import fs from "node:fs";

const CATALOG_PRAGMAS = [
  "PRAGMA journal_mode=WAL",
  "PRAGMA synchronous=FULL",
  "PRAGMA foreign_keys=ON",
  "PRAGMA busy_timeout=5000",
  "PRAGMA wal_autocheckpoint=1000",
  "PRAGMA mmap_size=268435456",
  "PRAGMA temp_store=MEMORY",
  "PRAGMA cache_size=-20000",
];

const DERIVED_PRAGMAS = [
  "PRAGMA journal_mode=WAL",
  "PRAGMA synchronous=NORMAL",
  "PRAGMA foreign_keys=ON",
  "PRAGMA busy_timeout=5000",
  "PRAGMA mmap_size=268435456",
];

export function openCatalog(dbPath, passphrase) {
  const db = new Database(dbPath);
  db.pragma("cipher='sqlcipher'");
  db.pragma("legacy=4");
  db.pragma(`key='${passphrase.replace(/'/g, "''")}'`);
  for (const p of CATALOG_PRAGMAS) db.exec(p);
  return db;
}

export function openPlain(dbPath, { precious = false } = {}) {
  const db = new Database(dbPath);
  for (const p of precious ? CATALOG_PRAGMAS : DERIVED_PRAGMAS) db.exec(p);
  return db;
}

export function vacuumInto(db, destPath) {
  if (fs.existsSync(destPath)) fs.unlinkSync(destPath);
  // Online consistent snapshot — never copy live WAL files.
  db.exec(`VACUUM INTO '${destPath.replace(/\\/g, "/").replace(/'/g, "''")}'`);
}

export function integrityOk(db) {
  const row = db.prepare("PRAGMA integrity_check").get();
  const val = row && (row.integrity_check || Object.values(row)[0]);
  return String(val).toLowerCase() === "ok";
}

export function quickCheckOk(db) {
  const row = db.prepare("PRAGMA quick_check").get();
  const val = row && (row.quick_check || Object.values(row)[0]);
  return String(val).toLowerCase() === "ok";
}
