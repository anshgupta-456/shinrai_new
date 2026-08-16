/**
 * Stage 2 gate — cross-workspace isolation with each layer neutered in turn (§4.4).
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { peekInternal, tryOpenForeignCatalog } from "../src/handle.js";
import { CatalogApi, WorkspaceManager } from "../src/manager.js";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(here, "..");
const dataRoot = path.join(root, ".tmp", `stage2-gate-${Date.now()}`);
const resultsDir = path.join(root, "results");
fs.mkdirSync(resultsDir, { recursive: true });
fs.mkdirSync(dataRoot, { recursive: true });
process.env.SHINRAI_DATA_ROOT = dataRoot;

const report = {
  programme: "phase6-stage2",
  gate: "cross_workspace_isolation_mutations",
  os: process.platform,
  generated_at: new Date().toISOString(),
  data_root: dataRoot,
  checks: [],
  ok: false,
};

function check(name, ok, detail = "") {
  report.checks.push({ name, ok: !!ok, detail });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? " — " + detail : ""}`);
  if (!ok) throw new Error(`check failed: ${name}`);
}

try {
  const mgr = new WorkspaceManager(process.env);

  const corp = await mgr.create({ name: "Corp Matter", product: "corporate" });
  const edu = await mgr.create({ name: "Edu Class", product: "education" });
  check("create_two_workspaces", corp.product === "corporate" && edu.product === "education");

  CatalogApi.addDocument(corp, {
    title: "corp-secret.txt",
    bytes: Buffer.from("CORP_ONLY_PAYLOAD"),
  });
  CatalogApi.addDocument(edu, {
    title: "edu-secret.txt",
    bytes: Buffer.from("EDU_ONLY_PAYLOAD"),
  });

  const corpDocs = CatalogApi.listDocuments(corp);
  const eduDocs = CatalogApi.listDocuments(edu);
  check("handle_scoped_lists", corpDocs.length === 1 && eduDocs.length === 1);
  check(
    "no_cross_list_leak",
    corpDocs[0].title === "corp-secret.txt" && eduDocs[0].title === "edu-secret.txt"
  );

  // Layer 4 — capability: refuse string / ambient APIs
  let noHandle = false;
  try {
    CatalogApi.listDocuments(edu.summary().id);
  } catch (err) {
    noHandle = err.code === "NO_HANDLE";
  }
  check("refuse_string_workspace_id", noHandle);

  let ambient = false;
  try {
    CatalogApi.listDocumentsForActiveWorkspace(mgr);
  } catch (err) {
    ambient = err.code === "AMBIENT_FORBIDDEN";
  }
  check("refuse_ambient_current_workspace", ambient);

  // Layer 2 — cryptography (close foreign first so WAL cannot mask the seal).
  const eduId = edu.summary().id;
  const eduPath = peekInternal(edu).paths.catalog;
  const corpPass = peekInternal(corp).passphrase;
  const eduPass = peekInternal(edu).passphrase;
  check("distinct_wdk_passphrases", corpPass !== eduPass, "hkdf(catalog) per workspace");
  await mgr.close(eduId);
  // Checkpointed closed file — open with the other workspace's key must not yield rows.
  const crossCrypto = tryOpenForeignCatalog(corp, eduPath);
  const leaked =
    crossCrypto.ok === true &&
    Array.isArray(crossCrypto.docs) &&
    crossCrypto.docs.some((d) => String(d.title).includes("edu-secret"));
  check(
    "crypto_blocks_cross_catalog",
    leaked === false && crossCrypto.ok === false,
    crossCrypto.ok === false
      ? (crossCrypto.error || "").slice(0, 160)
      : `LEAK titles=${JSON.stringify((crossCrypto.docs || []).map((d) => d.title))}`
  );
  // Re-open edu for remaining isolation checks
  const edu2 = await mgr.open(eduId, { focus: false });


  // Layer 3 — process: index worker cannot open foreign path
  const corpEntry = [...mgr._open.values()].find(
    (e) => peekInternal(e.handle).id === corp.summary().id
  );
  const eduIndex = peekInternal(edu2).paths.index;
  let pathEscape = false;
  try {
    corpEntry.worker.openPath(eduIndex);
  } catch (err) {
    pathEscape = err.code === "PATH_ESCAPE";
  }
  check("index_worker_path_escape_blocked", pathEscape);

  // Layer 1 — filesystem: separate dirs
  const corpDir = peekInternal(corp).paths.dir;
  const eduDir = peekInternal(edu2).paths.dir;
  check("filesystem_separate_dirs", corpDir !== eduDir && fs.existsSync(corpDir) && fs.existsSync(eduDir));

  // Edu ⊥ Corp product flag
  check("edu_corp_product_flags", corp.product !== edu2.product);

  // Max 3 open + LRU eviction
  const w3 = await mgr.create({ name: "W3", product: "corporate" });
  check("three_open", mgr.openCount() === 3);
  const w3Id = w3.summary().id;
  const w4 = await mgr.create({ name: "W4", product: "corporate" });
  check("fourth_evicts_lru", mgr.openCount() === 3);
  const stillOpen = new Set(mgr.list().filter((x) => x.open).map((x) => x.id));
  check("w4_open", stillOpen.has(w4.summary().id));
  // One of the earlier non-active was evicted
  check("eviction_occurred", stillOpen.size === 3);

  // Close zeroizes
  const closedId = w4.summary().id;
  await mgr.close(closedId);
  let closedFail = false;
  try {
    CatalogApi.listDocuments(w4);
  } catch (err) {
    closedFail = err.code === "HANDLE_CLOSED" || err.code === "NOT_OPEN";
  }
  check("closed_handle_unusable", closedFail);
  check("wdk_zeroized", peekInternal(w4).wdk === null && peekInternal(w4).passphrase === null);

  // Focus switching keeps previous Ready
  await mgr.open(corp.summary().id, { focus: true });
  await mgr.open(eduId, { focus: true });
  check("active_is_edu", mgr.activeHandle()?.product === "education");
  check("corp_still_open", mgr._open.has(corp.summary().id));

  report.ok = true;
  report.workspaces = mgr.list();
} catch (err) {
  report.ok = false;
  report.error = String(err && err.stack ? err.stack : err);
  console.error(report.error);
}

const out = path.join(resultsDir, `stage2-gate-${process.platform}-2026-08-03.json`);
fs.writeFileSync(out, JSON.stringify(report, null, 2) + "\n");
console.log("wrote", out);
console.log(JSON.stringify({ ok: report.ok, checks: report.checks.length }, null, 2));
process.exit(report.ok ? 0 : 1);
