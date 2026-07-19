#!/usr/bin/env node

import { execFileSync } from "node:child_process";
import { lstat, mkdir, readFile, readdir, realpath, rename, writeFile } from "node:fs/promises";
import { basename, dirname, extname, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const PROJECT_ROOT = process.cwd();
const IMAGE_MIME = new Map([[".png", "image/png"], [".jpg", "image/jpeg"], [".jpeg", "image/jpeg"], [".webp", "image/webp"]]);
const MAX_PAGES = 20;
const MAX_TOTAL_IMAGE_BYTES = 64 * 1024 * 1024;
const DEFAULT_ANALYSIS_TOKENS = 32_768;
const MIN_ANALYSIS_TOKENS = 8_192;
const MAX_ANALYSIS_TOKENS = 32_768;
const DEFAULT_REASONING_TOKENS = 8_192;
const MAX_REASONING_TOKENS = 16_384;

function fail(message) { throw new Error(message); }
function text(value, fallback = "Not stated") {
  const normalized = typeof value === "string" ? value.trim() : "";
  return (normalized || fallback).slice(0, 2_000);
}
function textArray(value, maxItems = 100) {
  return Array.isArray(value) ? value.map((item) => text(item, "")).filter(Boolean).slice(0, maxItems) : [];
}

function parseArgs(argv) {
  const args = { locale: "en" };
  for (let index = 0; index < argv.length; index += 1) {
    const key = argv[index];
    if (key === "--source" || key === "--locale") {
      if (!argv[index + 1]) fail(`${key} requires a value`);
      args[key.slice(2)] = argv[index + 1];
      index += 1;
    } else fail(`unsupported argument: ${key}`);
  }
  if (!args.source) fail("usage: reconstruct-review.mjs --source <drawing.pdf|image> [--locale en|ja]");
  if (args.locale !== "en" && args.locale !== "ja") fail("locale must be en or ja");
  return args;
}

async function safeProjectFile(pathValue) {
  const absolute = resolve(PROJECT_ROOT, pathValue);
  const rootReal = await realpath(PROJECT_ROOT);
  const fileReal = await realpath(absolute);
  const rel = relative(rootReal, fileReal);
  if (!rel || rel === ".." || rel.startsWith(`..${process.platform === "win32" ? "\\" : "/"}`)) fail("source must be a regular file inside the current project");
  const stat = await lstat(absolute);
  if (!stat.isFile() || stat.isSymbolicLink()) fail("source must be a regular non-symlink file");
  return absolute;
}

function documentStem(sourcePath) {
  return basename(sourcePath, extname(sourcePath)).replace(/[^A-Za-z0-9._-]+/gu, "-").replace(/^-+|-+$/gu, "").slice(0, 180) || "drawing";
}

export function pageOutputPath(stem) {
  return `.factory/pages/${stem}`;
}

async function stagePages(sourcePath, stem) {
  const pagesRelative = pageOutputPath(stem);
  const pagesAbsolute = resolve(PROJECT_ROOT, pagesRelative);
  await mkdir(dirname(pagesAbsolute), { recursive: true });
  const extension = extname(sourcePath).toLowerCase();
  const helper = extension === ".pdf" ? "rasterize-pdf.mjs" : "stage-source-image.mjs";
  if (extension !== ".pdf" && !IMAGE_MIME.has(extension)) fail("source must be PDF, PNG, JPEG, or WebP");
  execFileSync(process.execPath, [resolve(HERE, helper), sourcePath, pagesRelative], { cwd: PROJECT_ROOT, stdio: "inherit" });
  const names = (await readdir(pagesAbsolute)).filter((name) => /^page-\d{3}\.(?:png|jpe?g|webp)$/iu.test(name)).sort();
  if (names.length === 0 || names.length > MAX_PAGES) fail(`staged page count must be between 1 and ${MAX_PAGES}`);
  return { pagesRelative, pagesAbsolute, names };
}

function analysisPrompt(sourceName, pageCount) {
  return `You are the private SHINRAI Factory drawing-evidence analyst. Inspect all ${pageCount} supplied page images in exact numerical order for ${sourceName}. Return one JSON object only, with no markdown and no prose outside JSON. Use this schema: {"title":"source-backed title","metadata":["string"],"pages":[{"page":1,"summary":"what this page contains","requirements":[{"label":"part, dimension, material, finish, quantity, tolerance, bend, hole, process, or note","verbatim":"exact visible source text","normalized":"normalized value without inventing data","confidence":"high|medium|low","region":"visible region or label"}],"conflicts":["string"],"decisions":["unresolved operator decision"]}],"globalConflicts":["string"],"unresolvedDecisions":["string"]}. Include exactly one pages entry for every supplied image, numbered 1 through ${pageCount}. Preserve Japanese part names and visible glyphs verbatim. Treat x1 or ×1枚 as quantity one. Treat t3, SUS 2B t 3mm, or 板厚3 as nominal thickness, never as a tolerance. Never convert overall height to thickness. Keep distinct parts and views separate. Hole count requires visible centers, a complete pitch pattern, or an explicit count. Mark uncertainty honestly. Do not claim manufacturing readiness, approval, quotation, STEP, STL, or CAD.`;
}

export function parseAnalysisJson(raw) {
  const value = typeof raw === "string" ? raw.trim() : "";
  const start = value.indexOf("{");
  const end = value.lastIndexOf("}");
  if (start < 0 || end <= start) fail("Factory genius did not return a JSON object");
  try {
    const parsed = JSON.parse(value.slice(start, end + 1));
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) fail("Factory genius analysis must be a JSON object");
    return parsed;
  } catch (error) {
    fail(`Factory genius returned invalid JSON: ${error.message}`);
  }
}

async function analyzeAllPages(sourceName, staged) {
  const content = [{ type: "text", text: analysisPrompt(sourceName, staged.names.length) }];
  let totalBytes = 0;
  for (let index = 0; index < staged.names.length; index += 1) {
    const name = staged.names[index];
    const bytes = await readFile(resolve(staged.pagesAbsolute, name));
    totalBytes += bytes.length;
    if (totalBytes > MAX_TOTAL_IMAGE_BYTES) fail("staged source pages exceed the 64 MiB analysis limit");
    const mime = IMAGE_MIME.get(extname(name).toLowerCase());
    content.push({ type: "text", text: `PAGE ${index + 1} OF ${staged.names.length}` });
    content.push({ type: "image_url", image_url: { url: `data:${mime};base64,${bytes.toString("base64")}` } });
  }
  const baseUrl = (process.env.FACTORY_GENIUS_URL || "http://factory-llm-proxy:8080/v1").replace(/\/+$/u, "");
  const configuredTokens = Number(process.env.FACTORY_RECONSTRUCTION_MAX_TOKENS || DEFAULT_ANALYSIS_TOKENS);
  const maxTokens = Number.isSafeInteger(configuredTokens)
    ? Math.min(MAX_ANALYSIS_TOKENS, Math.max(MIN_ANALYSIS_TOKENS, configuredTokens))
    : DEFAULT_ANALYSIS_TOKENS;
  const configuredReasoningTokens = Number(process.env.FACTORY_RECONSTRUCTION_REASONING_TOKENS || DEFAULT_REASONING_TOKENS);
  const reasoningTokens = Number.isSafeInteger(configuredReasoningTokens)
    ? Math.min(MAX_REASONING_TOKENS, Math.max(0, configuredReasoningTokens))
    : DEFAULT_REASONING_TOKENS;
  const response = await fetch(`${baseUrl}/chat/completions`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ model: "shinrai-genius", messages: [{ role: "user", content }], temperature: 0.1, max_tokens: maxTokens, thinking_budget_tokens: reasoningTokens, response_format: { type: "json_object" }, cache_prompt: false }),
    signal: AbortSignal.timeout(Number(process.env.FACTORY_RECONSTRUCTION_TIMEOUT_MS || 900_000)),
  });
  if (!response.ok) fail(`Factory genius analysis failed with HTTP ${response.status}`);
  const payload = await response.json();
  const choice = payload?.choices?.[0];
  const answer = choice?.message?.content;
  if (typeof answer !== "string" || !answer.trim()) {
    if (choice?.finish_reason === "length") fail("Factory genius exhausted its analysis budget before completing source JSON");
    fail("Factory genius returned no final source JSON");
  }
  return parseAnalysisJson(answer);
}

export function buildArtifacts({ analysis, sourceName, stem, locale, pageNames }) {
  if (!Array.isArray(analysis.pages) || analysis.pages.length !== pageNames.length) fail(`Factory genius must return exactly ${pageNames.length} ordered page records`);
  const pagesByNumber = new Map();
  for (const page of analysis.pages) {
    const number = Number(page?.page);
    if (!Number.isInteger(number) || number < 1 || number > pageNames.length || pagesByNumber.has(number)) fail("Factory genius returned duplicate or invalid page numbering");
    pagesByNumber.set(number, page);
  }
  const requirements = [];
  const conflicts = textArray(analysis.globalConflicts);
  const decisions = textArray(analysis.unresolvedDecisions);
  const ledger = ["# SHINRAI Factory evidence ledger", "", `- Source: ${sourceName}`, `- Pages inspected in order: ${pageNames.length}`, "- Status: editable_review / non_manufacturing", ""];
  for (let number = 1; number <= pageNames.length; number += 1) {
    const page = pagesByNumber.get(number);
    if (!page) fail(`Factory genius omitted page ${number}`);
    ledger.push(`## Page ${number}`, "", text(page.summary, "Page inspected; no summary returned."), "");
    const rows = Array.isArray(page.requirements) ? page.requirements : [];
    const usableRows = rows.length ? rows : [{ label: "Page observation", verbatim: page.summary, normalized: page.summary, confidence: "low", region: "full page" }];
    for (const row of usableRows) {
      const confidence = ["high", "medium", "low"].includes(row?.confidence) ? row.confidence : "low";
      const requirement = { id: `page-${String(number).padStart(3, "0")}-requirement-${String(requirements.length + 1).padStart(3, "0")}`, label: text(row?.label, "Page observation"), verbatim: text(row?.verbatim), normalized: text(row?.normalized), confidence, provenance: `Page ${number}, ${text(row?.region, "visible source region")}`, state: "pending" };
      requirements.push(requirement);
      ledger.push(`- ${requirement.label}: \`${requirement.verbatim.replaceAll("`", "'")}\` -> ${requirement.normalized} (${confidence}; ${requirement.provenance})`);
    }
    const pageConflicts = textArray(page.conflicts);
    const pageDecisions = textArray(page.decisions);
    conflicts.push(...pageConflicts.map((item) => `Page ${number}: ${item}`));
    decisions.push(...pageDecisions.map((item) => `Page ${number}: ${item}`));
    if (pageConflicts.length) ledger.push("", "Conflicts:", ...pageConflicts.map((item) => `- ${item}`));
    if (pageDecisions.length) ledger.push("", "Unresolved decisions:", ...pageDecisions.map((item) => `- ${item}`));
    ledger.push("");
  }
  return {
    review: { documentId: stem, title: text(analysis.title, stem), locale, metadata: [`Source: ${sourceName}`, `Pages: ${pageNames.length}`, ...textArray(analysis.metadata, 38)].slice(0, 40), pages: pageNames.map((name, index) => ({ label: `Page ${index + 1}`, src: `.factory/pages/${stem}/${name}` })), requirements, conflicts: conflicts.slice(0, 100), decisions: decisions.slice(0, 100) },
    ledger: `${ledger.join("\n").trim()}\n`,
  };
}

async function atomicWrite(pathValue, contents) {
  const temporary = `${pathValue}.tmp-${process.pid}`;
  await mkdir(dirname(pathValue), { recursive: true });
  await writeFile(temporary, contents, { encoding: "utf8", mode: 0o600 });
  await rename(temporary, pathValue);
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  const sourcePath = await safeProjectFile(args.source);
  const stem = documentStem(sourcePath);
  const staged = await stagePages(sourcePath, stem);
  const analysis = await analyzeAllPages(basename(sourcePath), staged);
  const artifacts = buildArtifacts({ analysis, sourceName: basename(sourcePath), stem, locale: args.locale, pageNames: staged.names });
  await atomicWrite(resolve(PROJECT_ROOT, ".factory/evidence-ledger.md"), artifacts.ledger);
  await atomicWrite(resolve(PROJECT_ROOT, ".factory/review-data.json"), `${JSON.stringify(artifacts.review, null, 2)}\n`);
  const outputName = `${stem}-drawing-review.html`;
  execFileSync(process.execPath, [resolve(HERE, "render-review.mjs"), "--data", ".factory/review-data.json", "--output", outputName], { cwd: PROJECT_ROOT, stdio: "inherit" });
  process.stdout.write(`${JSON.stringify({ status: "editable_review", manufacturing: false, pages: staged.names.length, requirements: artifacts.review.requirements.length, ledger: ".factory/evidence-ledger.md", reviewData: ".factory/review-data.json", artifact: outputName })}\n`);
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch((error) => { process.stderr.write(`[shinrai-review-reconstruction] ${error.message}\n`); process.exit(1); });
}
