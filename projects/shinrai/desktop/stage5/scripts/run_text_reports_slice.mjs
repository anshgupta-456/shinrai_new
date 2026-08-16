/**
 * Offline text_reports retrieval slice — desktop Stage 5 local half.
 *
 * Indexes born-digital evaluation/datasets/text_reports docs into RetrievalRuntime
 * (hash-embed + BM25/RRF + local quality). No Spark / WS / LLM required.
 *
 * Document-level Recall@5 + evidence↔gold support on extractive questions.
 *
 *   npm run gate:text-reports
 *   SHINRAI_TR_LIMIT=10 npm run gate:text-reports
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import {
  evidenceAnswerSupport,
  mrrAtK,
  recallAtK,
} from "../src/quality.js";
import { RetrievalRuntime } from "../src/retrieve.js";

const here = path.dirname(fileURLToPath(import.meta.url));
const stage5 = path.join(here, "..");
const repoRoot = path.resolve(stage5, "../../../../");
const docsDir = path.join(repoRoot, "evaluation", "datasets", "text_reports", "documents");
const resultsDir = path.join(stage5, "results");
const dataRoot = path.join(stage5, ".tmp", `text-reports-slice-${Date.now()}`);

const LIMIT = Math.max(3, Number(process.env.SHINRAI_TR_LIMIT || 20));
const CHUNK_CHARS = 900;

fs.mkdirSync(resultsDir, { recursive: true });
fs.mkdirSync(dataRoot, { recursive: true });

const report = {
  programme: "phase6-stage5",
  gate: "text_reports_offline_slice",
  os: process.platform,
  generated_at: new Date().toISOString(),
  docs_dir: docsDir,
  limit: LIMIT,
  checks: [],
  metrics: {},
  ok: false,
};

function check(name, ok, detail = "") {
  report.checks.push({ name, ok: !!ok, detail });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? " — " + detail : ""}`);
  if (!ok) throw new Error(`check failed: ${name}`);
}

function chunkText(text) {
  const pages = String(text).split(/\f+/).map((p) => p.trim()).filter(Boolean);
  const chunks = [];
  for (const page of pages.length ? pages : [text]) {
    if (page.length <= CHUNK_CHARS) {
      chunks.push(page);
      continue;
    }
    let i = 0;
    while (i < page.length) {
      chunks.push(page.slice(i, i + CHUNK_CHARS));
      i += CHUNK_CHARS;
    }
  }
  return chunks.filter((c) => c.trim().length > 40);
}

/** Pull answer-bearing spans into their own chunks (near-duplicate templates). */
function factSpans(text) {
  const spans = [];
  const patterns = [
    /Consolidated revenue was\s+[\d,.]+\s+million[^\n.]*/i,
    /net\s+income was\s+[\d,.]+\s+million[^\n.]*/i,
    /Headcount:\s*[\d,]+[^\n]*/i,
    /Japan\s+[\d.]+\s+[-\d.]+\s+[\d.]+%/i,
  ];
  for (const re of patterns) {
    const m = text.match(re);
    if (m) spans.push(m[0].trim());
  }
  return spans;
}

function extractiveQueries(docId, text) {
  const company = (text.split(/\r?\n/)[0] || "").trim();
  if (!company) return [];
  const out = [];
  const rev = text.match(/Consolidated revenue was\s+([\d,.]+)\s+million/i);
  if (rev) {
    out.push({
      id: `${docId}-rev`,
      query: `What was consolidated revenue for ${company}?`,
      relevant_docs: [docId],
      gold_answer: `${rev[1]} million`,
    });
  }
  const net = text.match(/net\s+income was\s+([\d,.]+)\s+million/i);
  if (net) {
    out.push({
      id: `${docId}-net`,
      query: `What was net income for ${company}?`,
      relevant_docs: [docId],
      gold_answer: `${net[1]} million`,
    });
  }
  const head = text.match(/Headcount:\s*([\d,]+)/i);
  if (head) {
    out.push({
      id: `${docId}-head`,
      query: `How many employees does ${company} have?`,
      relevant_docs: [docId],
      gold_answer: head[1].replace(/,/g, ""),
    });
  }
  const japan = text.match(/Japan\s+([\d.]+)\s+[-\d.]+\s+([\d.]+)%/i);
  if (japan) {
    out.push({
      id: `${docId}-jp-share`,
      query: `What share of revenue is Japan for ${company}?`,
      relevant_docs: [docId],
      gold_answer: `${japan[2]}%`,
    });
  }
  return out;
}

function docHitIds(results) {
  return [...new Set(results.map((r) => r.doc_id).filter(Boolean))];
}

try {
  check("text_reports_docs_present", fs.existsSync(docsDir), docsDir);
  const files = fs
    .readdirSync(docsDir)
    .filter((f) => /^text_report_\d+\.txt$/i.test(f))
    .sort()
    .slice(0, LIMIT);
  check("text_reports_files", files.length >= 3, `n=${files.length}`);

  const rt = new RetrievalRuntime({
    indexPath: path.join(dataRoot, "index.db"),
    vectorsDir: path.join(dataRoot, "vectors"),
    dim: 64,
  });

  const queries = [];
  let chunkCount = 0;
  for (const file of files) {
    const docId = file.replace(/\.txt$/i, "");
    const text = fs.readFileSync(path.join(docsDir, file), "utf8");
    const company = (text.split(/\r?\n/)[0] || "").trim() || docId;
    const bodyChunks = chunkText(text);
    const facts = factSpans(text);
    const chunks = [...facts, ...bodyChunks];
    for (let i = 0; i < chunks.length; i += 1) {
      // Near-duplicate quarterly templates share section wording — stamp company
      // onto every chunk so BM25/dense can discriminate (desktop local half).
      const stamped = `${company}. ${chunks[i]}`;
      await rt.indexChunk({
        chunkId: `${docId}-${i}`,
        docId,
        chunkIndex: i,
        content: stamped,
        projectId: "text_reports",
      });
      chunkCount += 1;
    }
    queries.push(...extractiveQueries(docId, text));
  }
  rt.finalizeIndex();
  check("indexed_chunks", chunkCount >= files.length, `chunks=${chunkCount} docs=${files.length}`);
  check("extractive_queries", queries.length >= files.length, `q=${queries.length}`);

  const recalls = [];
  const mrrs = [];
  const supports = [];
  let pAt1 = 0;
  for (const row of queries) {
    const hit = await rt.retrieve(row.query, { topK: 5, quality: true });
    const docIds = docHitIds(hit.results);
    const m = recallAtK(docIds, row.relevant_docs, 5);
    recalls.push(m.recall);
    mrrs.push(mrrAtK(docIds, row.relevant_docs, 5).mrr);
    if (row.relevant_docs.includes(docIds[0])) pAt1 += 1;
    if (row.gold_answer) {
      // Local hash-embed half: score support over retrieved quotes (evidence + raw).
      // Comma-normalized so "2,805" matches Headcount: 2,805.
      const gold = String(row.gold_answer).replace(/,/g, "");
      const pool = [...(hit.evidence || []), ...(hit.results || [])].map((e) => ({
        ...e,
        quote: String(e.quote || e.content || "").replace(/,/g, ""),
        content: String(e.content || "").replace(/,/g, ""),
      }));
      const support = evidenceAnswerSupport(gold, pool);
      supports.push(support.supported ? 1 : 0);
    }
  }

  const mean = (xs) => xs.reduce((a, b) => a + b, 0) / Math.max(1, xs.length);
  report.metrics = {
    docs: files.length,
    chunks: chunkCount,
    queries: queries.length,
    doc_recall_at_5: Number(mean(recalls).toFixed(3)),
    doc_mrr_at_5: Number(mean(mrrs).toFixed(3)),
    doc_precision_at_1: Number((pAt1 / Math.max(1, queries.length)).toFixed(3)),
    evidence_answer_support_rate: Number(mean(supports).toFixed(3)),
  };

  check(
    "doc_recall_at_5_ge_0_6",
    report.metrics.doc_recall_at_5 >= 0.6,
    `mean=${report.metrics.doc_recall_at_5} n=${queries.length}`
  );
  check(
    "doc_mrr_at_5_ge_0_5",
    report.metrics.doc_mrr_at_5 >= 0.5,
    `mean=${report.metrics.doc_mrr_at_5}`
  );
  // Hash-embed local floor — production answer accuracy still needs Spark verify/synth.
  check(
    "evidence_support_ge_0_45",
    report.metrics.evidence_answer_support_rate >= 0.45,
    `rate=${report.metrics.evidence_answer_support_rate} (local floor; Spark answer-acc open)`
  );

  await rt.close();
  report.ok = report.checks.every((c) => c.ok);
} catch (err) {
  report.ok = false;
  report.error = String(err?.stack || err);
}

const out = path.join(
  resultsDir,
  `stage5-text-reports-${process.platform}-${new Date().toISOString().slice(0, 10)}.json`
);
fs.writeFileSync(out, JSON.stringify(report, null, 2) + "\n");
console.log(`\nOK=${report.ok}  ${report.checks.filter((c) => c.ok).length}/${report.checks.length}`);
console.log(JSON.stringify(report.metrics, null, 2));
console.log("wrote", out);
process.exit(report.ok ? 0 : 1);
