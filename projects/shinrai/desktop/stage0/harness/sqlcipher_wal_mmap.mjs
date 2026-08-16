/**
 * Q1 — SQLCipher (multiple-ciphers) + WAL + mmap via better-sqlite3 (Core path).
 * Matches desktop-runtime §5: better-sqlite3 in Core for catalog.db.
 */
import Database from "better-sqlite3-multiple-ciphers";
import { mkdtempSync, rmSync, writeFileSync, mkdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const outDir = join(here, "..", "results");
mkdirSync(outDir, { recursive: true });

function run() {
  const report = {
    id: "Q1",
    os: process.platform,
    driver: "better-sqlite3-multiple-ciphers",
    status: "fail",
    detail: "",
  };
  const dir = mkdtempSync(join(tmpdir(), "shinrai-s0-q1-"));
  const dbPath = join(dir, "probe.db");
  try {
    const db = new Database(dbPath);
    db.pragma("cipher='sqlcipher'");
    db.pragma("legacy=4");
    db.pragma("key='stage0-probe-key-not-for-prod'");
    const mode = db.pragma("journal_mode=WAL", { simple: true });
    db.pragma("mmap_size=268435456");
    db.exec("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)");
    db.prepare("INSERT INTO t (v) VALUES (?)").run("shinrai-stage0");
    db.pragma("wal_checkpoint(FULL)");
    const row = db.prepare("SELECT v FROM t").get();
    db.close();

    // Wrong key must fail to read plaintext.
    let sealed = false;
    try {
      const bad = new Database(dbPath);
      bad.pragma("cipher='sqlcipher'");
      bad.pragma("legacy=4");
      bad.pragma("key='wrong-key'");
      bad.prepare("SELECT v FROM t").get();
      bad.close();
    } catch {
      sealed = true;
    }

    const ok =
      String(mode).toUpperCase() === "WAL" &&
      row &&
      row.v === "shinrai-stage0" &&
      sealed;
    report.status = ok ? "pass" : "fail";
    report.detail = `journal_mode=${mode} row=${JSON.stringify(row)} sealed=${sealed}`;
    report.db_path = dbPath;
  } catch (err) {
    report.status = "fail";
    report.detail = String(err && err.message ? err.message : err);
  } finally {
    try {
      rmSync(dir, { recursive: true, force: true });
    } catch {
      /* ignore */
    }
  }
  return report;
}

const report = run();
const out = join(outDir, `q1-node-${Date.now()}.json`);
writeFileSync(out, JSON.stringify(report, null, 2) + "\n");
console.log(JSON.stringify(report, null, 2));
console.log("wrote", out);
process.exit(report.status === "pass" ? 0 : 1);
