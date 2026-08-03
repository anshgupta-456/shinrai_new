/**
 * Stage 5 gate — Sudachi golden parity · BM25/FTS · RRF hybrid · 500k binary latency <20ms.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { benchBinaryScan500k } from "../src/dense.js";
import { rrfFuse, RRF_K, W_DENSE, W_BM25 } from "../src/rrf.js";
import { RetrievalRuntime } from "../src/retrieve.js";
import { parityAgainstGolden } from "../src/sudachi.js";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(here, "..");
const dataRoot = path.join(root, ".tmp", `stage5-gate-${Date.now()}`);
const resultsDir = path.join(root, "results");
fs.mkdirSync(resultsDir, { recursive: true });
fs.mkdirSync(dataRoot, { recursive: true });

const golden = path.resolve(root, "../stage0/fixtures/ja_tokens.jsonl");
const LATENCY_MS = 20;

const report = {
  programme: "phase6-stage5",
  gate: "retrieval_sudachi_fts_rrf_500k",
  os: process.platform,
  generated_at: new Date().toISOString(),
  data_root: dataRoot,
  budgets: { dense_500k_ms: LATENCY_MS, rrf_k: RRF_K, w_dense: W_DENSE, w_bm25: W_BM25 },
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
  // --- Sudachi = Stage 0 golden ---
  check("golden_fixture_present", fs.existsSync(golden), golden);
  const parity = await parityAgainstGolden(golden);
  check(
    "sudachi_mode_c_matches_golden",
    parity.ok,
    `n=${parity.n} mismatches=${parity.mismatches.length}`
  );

  // --- RRF constants ---
  check("rrf_k_60", RRF_K === 60);
  check("rrf_weights", W_DENSE === 0.7 && W_BM25 === 0.3);
  const fused = rrfFuse(
    [
      { id: "a", rank: 0 },
      { id: "b", rank: 1 },
    ],
    [
      { id: "b", rank: 0 },
      { id: "c", rank: 1 },
    ]
  );
  check("rrf_b_ranks_first", fused[0].id === "b", fused.map((x) => x.id).join(","));

  // --- Index + retrieve JA corpus ---
  const indexPath = path.join(dataRoot, "index.db");
  const vectorsDir = path.join(dataRoot, "vectors");
  const rt = new RetrievalRuntime({ indexPath, vectorsDir, dim: 64 });

  const docs = [
    {
      docId: "doc-pay",
      chunks: [
        "支払期限は毎月25日です。契約書第4条を参照。",
        "振込先はみずほ銀行です。",
      ],
    },
    {
      docId: "doc-meet",
      chunks: [
        "本日の会議資料を確認してください。",
        "信頼は製品の中心です。",
      ],
    },
    {
      docId: "doc-en",
      chunks: [
        "The quarterly revenue grew by twelve percent.",
        "Shipping SLA is two business days.",
      ],
    },
  ];

  let n = 0;
  for (const d of docs) {
    for (let i = 0; i < d.chunks.length; i += 1) {
      await rt.indexChunk({
        chunkId: `${d.docId}-${i}`,
        docId: d.docId,
        chunkIndex: i,
        content: d.chunks[i],
        projectId: d.docId.startsWith("doc-pay") ? "finance" : "general",
      });
      n += 1;
    }
  }
  rt.finalizeIndex();
  check("indexed_chunks", n === 6, `n=${n}`);

  const ja = await rt.retrieve("支払期限はいつですか", { topK: 5 });
  check(
    "ja_bm25_hits_payment",
    ja.results.some((r) => r.id === "doc-pay-0"),
    ja.results.map((r) => r.id).join(",")
  );
  check(
    "ja_top_is_payment",
    ja.results[0]?.id === "doc-pay-0" || ja.results[0]?.doc_id === "doc-pay",
    `top=${ja.results[0]?.id}`
  );
  check(
    "local_retrieve_under_20ms",
    ja.timings.total_local_ms < LATENCY_MS,
    `${ja.timings.total_local_ms.toFixed(2)}ms`
  );
  report.metrics.ja_retrieve_ms = Number(ja.timings.total_local_ms.toFixed(2));

  const scoped = await rt.retrieve("支払 in:finance", { topK: 5 });
  check(
    "project_prefilter",
    scoped.results.every((r) => !r.doc_id || r.doc_id === "doc-pay") &&
      scoped.results.length >= 1,
    scoped.results.map((r) => r.id).join(",")
  );

  const en = await rt.retrieve("quarterly revenue growth", { topK: 3 });
  check(
    "en_retrieval",
    en.results.some((r) => r.id === "doc-en-0"),
    en.results.map((r) => r.id).join(",")
  );

  await rt.close();

  // --- 500k binary tier latency ---
  console.log("bench 500k binary scan…");
  const bench = benchBinaryScan500k({ dim: 64, rows: 500_000, topK: 40 });
  report.metrics.dense_500k_ms = Number(bench.ms.toFixed(2));
  report.metrics.dense_500k_dim = bench.dim;
  report.metrics.dense_500k_rows = bench.rows;
  check(
    "dense_500k_under_20ms",
    bench.ms < LATENCY_MS,
    `${report.metrics.dense_500k_ms}ms dim=${bench.dim}`
  );

  report.ok = report.checks.every((c) => c.ok);
} catch (err) {
  report.ok = false;
  report.error = String(err && err.stack ? err.stack : err);
  console.error(err);
}

const out = path.join(resultsDir, `stage5-gate-${process.platform}-2026-08-03.json`);
fs.writeFileSync(out, JSON.stringify(report, null, 2) + "\n");
console.log("wrote", out);
console.log(JSON.stringify({ ok: report.ok, checks: report.checks.length, metrics: report.metrics }, null, 2));
process.exit(report.ok ? 0 : 1);
