/**
 * Stage 1 exit gate — restore backup into a NEW workspace id + invariants.
 * Venue: laptop. Uses SHINRAI_DATA_ROOT under ./.tmp so real LOCALAPPDATA is untouched.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { backupWorkspace, restoreWorkspaceFromBackup } from "../src/backup.js";
import {
  assertInvariants,
  getSchemaVersion,
  migrateCatalogWithKey,
} from "../src/migrate.js";
import { openCatalog } from "../src/stores.js";
import { APP_CATALOG_VERSION } from "../src/schema.js";
import {
  createWorkspace,
  ensureDevice,
  openWorkspace,
  seedDemoCorpus,
  writeBlob,
} from "../src/workspace.js";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(here, "..");
const dataRoot = path.join(root, ".tmp", `stage1-gate-${Date.now()}`);
const resultsDir = path.join(root, "results");
fs.mkdirSync(resultsDir, { recursive: true });
fs.mkdirSync(dataRoot, { recursive: true });
process.env.SHINRAI_DATA_ROOT = dataRoot;

const report = {
  programme: "phase6-stage1",
  gate: "restore_into_new_id",
  os: process.platform,
  generated_at: new Date().toISOString(),
  data_root: dataRoot,
  checks: [],
  ok: false,
};

function check(name, ok, detail = "") {
  report.checks.push({ name, ok: !!ok, detail });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? " — " + detail : ""}`);
  if (!ok) {
    throw new Error(`check failed: ${name}`);
  }
}

try {
  ensureDevice();
  const ws = createWorkspace({ name: "Stage1 Demo", product: "corporate" });
  check("create_workspace_layout", fs.existsSync(ws.paths.catalog), ws.id);

  // Explicit v1 → v2 migration before normal open path.
  {
    const cat = openCatalog(ws.paths.catalog, ws.passphrase);
    const before = getSchemaVersion(cat);
    check("created_at_schema_v1", before === 1, `v${before}`);
    const mig = migrateCatalogWithKey(cat, ws.paths.catalog, ws.passphrase, {
      appVersion: APP_CATALOG_VERSION,
    });
    check(
      "forward_migration",
      before === 1 && mig.version === APP_CATALOG_VERSION,
      `v${before}→v${mig.version}`
    );
    const cols = cat.prepare(`PRAGMA table_info(documents)`).all().map((c) => c.name);
    check("migration_adds_notes_column", cols.includes("notes"));
    check(
      "migration_snapshot_kept",
      fs.existsSync(path.join(ws.paths.dir, "catalog.pre-2.db"))
    );
    cat.close();
  }

  const opened = openWorkspace(ws.id);
  const bytes = Buffer.from("支払期限は毎月25日です。SHINRAI_STAGE1_BLOB\n", "utf8");
  const blobHash = writeBlob(ws.paths, bytes);
  const seeded = seedDemoCorpus(opened.catalog, { blobHash });
  opened.manifest.counts = { documents: 1, chunks: 0, chats: 1 };
  fs.writeFileSync(ws.paths.manifest, JSON.stringify(opened.manifest, null, 2) + "\n");
  assertInvariants(opened.catalog);
  check("seed_corpus_invariants", true, `doc=${seeded.docId}`);
  opened.catalog.close();

  let refused = false;
  const probe = openCatalog(ws.paths.catalog, opened.passphrase);
  try {
    migrateCatalogWithKey(probe, ws.paths.catalog, opened.passphrase, { appVersion: 1 });
  } catch (err) {
    refused = err.code === "WORKSPACE_NEWER";
  } finally {
    try {
      probe.close();
    } catch {
      /* ignore */
    }
  }
  check("refuse_newer_workspace", refused);

  const backup = backupWorkspace(ws.id);
  check("backup_precious_only", fs.existsSync(path.join(backup.dir, "catalog.snapshot.db")));
  check("backup_excludes_index", !fs.existsSync(path.join(backup.dir, "index.db")), backup.backupId);

  const restored = restoreWorkspaceFromBackup(backup.backupId, {
    name: "Stage1 Demo (restored)",
  });
  check(
    "restore_new_id",
    restored.id !== ws.id && restored.source_workspace_id === ws.id,
    `${ws.id} → ${restored.id}`
  );
  check("restore_counts", restored.counts.documents === 1 && restored.counts.chats === 1);
  check("restore_turns_evidence", restored.counts.turns === 2 && restored.counts.evidence === 1);

  const blobPath = path.join(
    restored.paths.blobs,
    "sha256",
    blobHash.slice(0, 2),
    blobHash.slice(2, 4),
    blobHash
  );
  check("restore_blob_bytes", fs.existsSync(blobPath) && fs.readFileSync(blobPath).equals(bytes));
  check("original_untouched", fs.existsSync(ws.paths.catalog));

  report.ok = true;
  report.source_workspace_id = ws.id;
  report.restored_workspace_id = restored.id;
  report.backup_id = backup.backupId;
} catch (err) {
  report.ok = false;
  report.error = String(err && err.stack ? err.stack : err);
  console.error(report.error);
}

const out = path.join(resultsDir, `stage1-gate-${process.platform}-2026-08-03.json`);
fs.writeFileSync(out, JSON.stringify(report, null, 2) + "\n");
console.log("wrote", out);
console.log(JSON.stringify({ ok: report.ok, checks: report.checks.length }, null, 2));
process.exit(report.ok ? 0 : 1);
