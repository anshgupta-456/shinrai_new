/**
 * Local-server vertical slice gate — laptop stores state; server does OCR+embed.
 *
 * Hermetic (default): stubs for Unlimited-OCR + Spark embed (1024-d).
 * Live: set SIL_PRODUCT_OCR_URL + SHINRAI_SPARK_URL.
 *
 * Never calls Spark POST /v1/ocr.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createWorkspace, openWorkspace } from "../../stage1/src/workspace.js";
import { IngestService } from "../src/ingest.js";
import { SPARK_EMBED_DIM, sparkEmbed, sparkRerank } from "../src/sparkEmbed.js";
import { RetrievalRuntime } from "../../stage5/src/retrieve.js";
import { topologySnapshot } from "../../stage9/src/inferenceTopology.js";
import { REMOTE_SERVER_IDS } from "../../stage9/src/remoteServers.js";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(here, "..");
const dataRoot = path.join(root, ".tmp", `slice-gate-${Date.now()}`);
const resultsDir = path.join(root, "results");
const fixturesDir = path.join(root, "fixtures");
fs.mkdirSync(resultsDir, { recursive: true });
fs.mkdirSync(dataRoot, { recursive: true });
fs.mkdirSync(fixturesDir, { recursive: true });

process.env.SHINRAI_DATA_ROOT = dataRoot;
process.env.SHINRAI_DEVICE_KEY_PLAIN = "1";
process.env.SHINRAI_SERVER_COMPUTE = "1";
// Ensure hermetic stubs unless live URLs already set by operator
const liveOcr = !!(process.env.SIL_PRODUCT_OCR_URL || "").trim();
const liveSpark = !!(process.env.SHINRAI_SPARK_URL || "").trim();

const report = {
  programme: "platform-local-server-slice",
  gate: "ingest_ocr_embed_local_store",
  os: process.platform,
  generated_at: new Date().toISOString(),
  data_root: dataRoot,
  live_ocr: liveOcr,
  live_spark: liveSpark,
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
  const fixturePath = path.join(fixturesDir, "slice-payment.txt");
  if (!fs.existsSync(fixturePath)) {
    fs.writeFileSync(
      fixturePath,
      [
        "# Payment terms",
        "",
        "支払期限は毎月25日です。",
        "The payment due date is the 25th of each month.",
        "Revenue recognition follows quarterly close.",
      ].join("\n"),
      "utf8"
    );
  }

  const topo = topologySnapshot();
  check(
    "topology_b1_max_llm_one",
    topo.server_max_llm_residents === 1 || topo.server_topology_path === null,
    `max=${topo.server_max_llm_residents}`
  );
  check(
    "topology_product_ocr_not_spark_v1",
    !topo.product_ocr_not_spark_v1 || String(topo.product_ocr_not_spark_v1).includes("/v1/ocr")
  );
  check(
    "remote_mcp_includes_doc_parse",
    REMOTE_SERVER_IDS.includes("spark-doc-parse")
  );

  const created = createWorkspace({ name: "Slice Gate", product: "corporate" });
  const ws = openWorkspace(created.id);
  const { catalog, wdk, paths } = ws;
  const indexPath = paths.index;
  const vectorsDir = paths.vectors;

  const ingest = new IngestService({
    catalog,
    blobsRoot: paths.blobs,
    wdk,
    indexPath,
    serverCompute: true,
  });

  const begun = ingest.beginFromPath(fixturePath, { title: "slice-payment.txt" });
  check("begin_local_blob", !!begun.docId && !begun.deduped);

  let result = await ingest.tickAsync();
  while (result && result.killed) {
    result = await ingest.tickAsync();
  }
  check("ingest_done", result?.done === true, JSON.stringify(result?.extract || {}));
  check("server_compute_flag", result?.server_compute === true);
  check(
    "extract_not_spark_ocr",
    result?.extract?.not_spark_ocr === true,
    `backend=${result?.extract?.backend}`
  );
  check(
    "extract_never_spark_v1_ocr",
    result?.extract?.backend !== "spark_ocr" &&
      !String(result?.extract?.backend || "").includes("v1/ocr")
  );
  check("chunks_written", (result?.chunks || 0) >= 1, `n=${result?.chunks}`);
  check(
    "vectors_dim_1024",
    result?.vectors_dim === SPARK_EMBED_DIM,
    `dim=${result?.vectors_dim}`
  );
  check("vectors_file_local", !!result?.vectors_path && fs.existsSync(result.vectors_path));

  const blobSha = path.join(paths.blobs, "sha256");
  check("local_blob_tree", fs.existsSync(blobSha) && fs.readdirSync(blobSha).length > 0);

  // BM25 offline (Spark not required for lexical half)
  const { openPlain } = await import("../../stage1/src/stores.js");
  const idx = openPlain(indexPath);
  const rows = idx
    .prepare(
      `SELECT chunk_id, doc_id, chunk_index, content, page_start, bbox_json FROM chunks ORDER BY chunk_index`
    )
    .all();
  idx.close();

  const retrieveIndex = path.join(paths.dir, "retrieve-index.db");
  const retrieveVectors = path.join(paths.dir, "retrieve-vectors");
  const rt2 = new RetrievalRuntime({
    indexPath: retrieveIndex,
    vectorsDir: retrieveVectors,
    dim: SPARK_EMBED_DIM,
    embedFn: async (texts) => sparkEmbed(texts, { forceStub: !liveSpark }),
    rerankFn: async (q, passages) => sparkRerank(q, passages, { forceStub: !liveSpark }),
  });
  for (const r of rows) {
    await rt2.indexChunk({
      chunkId: r.chunk_id,
      docId: r.doc_id,
      chunkIndex: r.chunk_index,
      content: r.content,
      page: r.page_start,
      bbox: r.bbox_json ? JSON.parse(r.bbox_json) : null,
    });
  }
  rt2.finalizeIndex();

  const offline = await rt2.retrieve("支払期限", { topK: 5, offline: true, quality: false });
  check(
    "offline_bm25_hits",
    offline.results.some((h) => /支払|25/.test(h.content || "")),
    offline.results.map((h) => (h.content || "").slice(0, 40)).join("|")
  );

  const online = await rt2.retrieve("payment due date", {
    topK: 5,
    offline: false,
    quality: false,
    rerank: true,
  });
  check("online_retrieve_ok", online.results.length >= 1);
  check(
    "embed_backend_not_hash64",
    online.embed_backend !== "hashEmbed_hermetic" || !liveSpark,
    online.embed_backend
  );
  check("dense_rows_1024", rt2.dense.dim === SPARK_EMBED_DIM && rt2.dense.rows === rows.length);

  await rt2.close();
  catalog.close();
  report.ok = report.checks.every((c) => c.ok);
  report.metrics.check_count = report.checks.length;
  report.metrics.pass_count = report.checks.filter((c) => c.ok).length;
  report.metrics.chunks = result?.chunks;
  report.metrics.vectors_dim = result?.vectors_dim;
  report.metrics.extract_backend = result?.extract?.backend;
  report.metrics.embed_backend = result?.embed?.backend;

  const out = path.join(
    resultsDir,
    `local-server-slice-${process.platform}-${new Date().toISOString().slice(0, 10)}.json`
  );
  fs.writeFileSync(out, JSON.stringify(report, null, 2) + "\n");
  console.log(`\nOK=${report.ok}  ${report.metrics.pass_count}/${report.metrics.check_count}  → ${out}`);
  process.exit(report.ok ? 0 : 1);
} catch (err) {
  report.ok = false;
  report.error = String(err?.stack || err);
  const out = path.join(
    resultsDir,
    `local-server-slice-${process.platform}-${new Date().toISOString().slice(0, 10)}.json`
  );
  fs.writeFileSync(out, JSON.stringify(report, null, 2) + "\n");
  console.error(err);
  process.exit(1);
}
