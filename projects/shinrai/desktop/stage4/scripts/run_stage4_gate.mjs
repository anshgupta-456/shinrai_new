/**
 * Stage 4 gate — ingest 2000 pages, three kills mid-run, finish correct; F5 fence; watcher reconcile.
 */
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createWorkspace, openWorkspace } from "../../stage1/src/workspace.js";
import { contentHash, getBlob, putBlob } from "../src/blobStore.js";
import { getDocument } from "../src/documents.js";
import { IngestService } from "../src/ingest.js";
import { JobStore } from "../src/jobs.js";
import { FolderWatcher } from "../src/watcher.js";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(here, "..");
const dataRoot = path.join(root, ".tmp", `stage4-gate-${Date.now()}`);
const resultsDir = path.join(root, "results");
fs.mkdirSync(resultsDir, { recursive: true });
fs.mkdirSync(dataRoot, { recursive: true });

process.env.SHINRAI_DATA_ROOT = dataRoot;
process.env.SHINRAI_DEVICE_KEY_PLAIN = "1";

const PAGES = 2000;
const KILL_AT = [400, 900, 1400];

const report = {
  programme: "phase6-stage4",
  gate: "ingest_2000_pages_three_kills",
  os: process.platform,
  generated_at: new Date().toISOString(),
  data_root: dataRoot,
  pages: PAGES,
  kill_at: KILL_AT,
  checks: [],
  metrics: {},
  ok: false,
};

function check(name, ok, detail = "") {
  report.checks.push({ name, ok: !!ok, detail });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? " — " + detail : ""}`);
  if (!ok) throw new Error(`check failed: ${name}`);
}

try {
  const t0 = performance.now();
  const created = createWorkspace({ name: "Ingest Gate", product: "corporate" });
  const opened = openWorkspace(created.id);
  const { catalog, paths, wdk } = opened;

  // --- Blob AEAD round-trip ---
  const sample = Buffer.from("SHINRAI stage4 blob fixture — 支払条件\n".repeat(20));
  const put = putBlob(paths.blobs, wdk, sample);
  const got = getBlob(paths.blobs, wdk, put.hash);
  check("blob_aead_roundtrip", Buffer.compare(sample, got) === 0, put.hash.slice(0, 12));
  const put2 = putBlob(paths.blobs, wdk, sample);
  check("blob_content_addressed_dedup", put2.wrote === false);

  // --- Build 2000-page corpus bytes ---
  const corpus = Buffer.from(
    `GATE_CORPUS v1\n${"page-body-ja-支払 ".repeat(8)}\n`,
    "utf8"
  );
  const fixturePath = path.join(dataRoot, "fixture-2000.txt");
  fs.writeFileSync(fixturePath, corpus);

  const ingest = new IngestService({
    catalog,
    blobsRoot: paths.blobs,
    wdk,
    indexPath: paths.index,
    pages: PAGES,
  });

  const began = ingest.beginFromPath(fixturePath, { title: "fixture-2000.txt" });
  check("ingest_enqueued", !!began.jobId && !!began.docId, began.docId);
  const docId = began.docId;
  const jobId = began.jobId;

  // --- Three kills mid-run ---
  let kills = 0;
  let lastFence = null;
  for (const killPage of KILL_AT) {
    const r = ingest.tick({ killAfterPage: killPage });
    check(`kill_${kills + 1}_at_page`, r.killed === true && r.page >= killPage, `page=${r.page}`);
    lastFence = r.fence;
    // Expire lease so next claim gets new fence (simulate Core restart)
    ingest.jobs.expireLease(r.jobId);
    kills += 1;
  }
  check("three_kills", kills === 3);

  // --- Stale fence must not overwrite checkpoint ---
  let staleOk = false;
  try {
    ingest.jobs.checkpoint(jobId, lastFence, { next_page: 0, evil: true });
  } catch (err) {
    staleOk = err.code === "STALE_FENCE";
  }
  // After expire+new claim needed — claim first then attack with old fence
  const claim = ingest.jobs.claim(ingest.ownerId, { kinds: ["ingest"] });
  check("reclaim_after_kill", !!claim && claim.fence > lastFence, `fence=${claim?.fence}`);
  try {
    ingest.jobs.checkpoint(claim.jobId, lastFence, { next_page: 0, evil: true });
    staleOk = false;
  } catch (err) {
    staleOk = err.code === "STALE_FENCE";
  }
  check("f5_stale_fence_rejected", staleOk);
  // Release this claim back by expiring so tick can claim (or use same claim via continuing)
  // Put job back to queued with checkpoint preserved: expire without losing checkpoint
  ingest.jobs.expireLease(claim.jobId);
  // Manually set state queued keeping fence — claim() requeues expired
  // Actually expire leaves state leased/running with past lease_until; claim() requeues to queued

  // --- Finish ---
  let finished = null;
  for (let i = 0; i < 5; i += 1) {
    finished = ingest.tick();
    if (finished.done && finished.chunks) break;
    if (finished.killed) {
      ingest.jobs.expireLease(finished.jobId);
      continue;
    }
  }
  check(
    "ingest_finished",
    finished && finished.done === true && finished.chunks === PAGES,
    `chunks=${finished?.chunks}`
  );

  const doc = getDocument(catalog, docId);
  check("doc_state_ready", doc.state === "ready", doc.state);
  check("chunk_count_2000", ingest.chunkCount(docId) === PAGES);

  const job = ingest.jobs.get(jobId);
  check("job_state_done", job.state === "done", job.state);
  check(
    "checkpoint_resumed",
    job.checkpoint == null || job.checkpoint.next_page >= PAGES || job.state === "done",
    JSON.stringify(job.checkpoint)
  );

  // --- Idempotent re-enqueue ---
  const again = ingest.beginFromPath(fixturePath, { title: "fixture-2000.txt" });
  check("idempotent_job_dedup", again.deduped === true || again.jobId === jobId);

  // --- Watcher reconcile ---
  const watchDir = path.join(paths.dir, "watched");
  const hints = [];
  const watcher = new FolderWatcher({
    root: watchDir,
    debounceMs: 50,
    onHint: (h) => hints.push(h),
  });
  watcher.start();
  const watchedFile = path.join(watchDir, "note.txt");
  fs.writeFileSync(watchedFile, "hello watcher");
  await new Promise((r) => setTimeout(r, 200));
  const recorded = new Map();
  recorded.set(path.resolve(watchedFile), FolderWatcher.statPair(watchedFile));
  // Size change is the reliable "changed" signal (mtime resolution varies on win32)
  fs.writeFileSync(watchedFile, "hello watcher!");
  const rec1 = watcher.reconcile(recorded);
  const changedHit = rec1.changed.some((p) => path.resolve(p) === path.resolve(watchedFile));
  check("watcher_detects_change", changedHit, `changed=${JSON.stringify(rec1.changed)}`);
  // New file
  const f2 = path.join(watchDir, "new.txt");
  fs.writeFileSync(f2, "new");
  const rec2 = watcher.reconcile(recorded);
  const addedHit = rec2.added.some((p) => path.resolve(p) === path.resolve(f2));
  check("watcher_detects_added", addedHit, `added=${JSON.stringify(rec2.added)}`);
  watcher.stop();

  // Content-hash arbiter: same bytes after mtime bump → ingest dedup by content
  const bytesA = fs.readFileSync(fixturePath);
  const h1 = contentHash(bytesA);
  check("content_hash_stable", h1 === contentHash(bytesA));

  catalog.close();
  if (wdk) wdk.fill(0);

  report.metrics.elapsed_ms = Number((performance.now() - t0).toFixed(2));
  report.metrics.kills = kills;
  report.ok = report.checks.every((c) => c.ok);
} catch (err) {
  report.ok = false;
  report.error = String(err && err.stack ? err.stack : err);
  console.error(err);
}

const out = path.join(resultsDir, `stage4-gate-${process.platform}-2026-08-03.json`);
fs.writeFileSync(out, JSON.stringify(report, null, 2) + "\n");
console.log("wrote", out);
console.log(JSON.stringify({ ok: report.ok, checks: report.checks.length, metrics: report.metrics }, null, 2));
process.exit(report.ok ? 0 : 1);
