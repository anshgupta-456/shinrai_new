#!/usr/bin/env node

import { constants } from "node:fs";
import { lstat, mkdir, open, readFile, rename, writeFile } from "node:fs/promises";
import { dirname, extname, isAbsolute, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const START_MARKER = "    // SHINRAI_REVIEW_DATA_START\n";
const END_MARKER = "    // SHINRAI_REVIEW_DATA_END\n";
const ALLOWED_STATES = new Set(["pending"]);
const MAX_SOURCE_PAGE_BYTES = 20 * 1024 * 1024;
const MAX_EMBEDDED_SOURCE_BYTES = 64 * 1024 * 1024;
const SOURCE_IMAGE_MIME = new Map([
  [".jpg", "image/jpeg"],
  [".jpeg", "image/jpeg"],
  [".png", "image/png"],
  [".webp", "image/webp"],
]);

function fail(message) {
  process.stderr.write(`[shinrai-review-renderer] ${message}\n`);
  process.exit(1);
}

function parseArgs(argv) {
  const result = {};
  for (let index = 0; index < argv.length; index += 1) {
    const value = argv[index];
    if (value === "--data" || value === "--output") {
      const next = argv[index + 1];
      if (!next) fail(`${value} requires a path`);
      result[value.slice(2)] = next;
      index += 1;
      continue;
    }
    fail(`unsupported argument: ${value}`);
  }
  if (!result.data || !result.output) fail("usage: render-review.mjs --data <review.json> --output <name-drawing-review.html>");
  return result;
}

function requireText(value, label, maxLength = 2_000) {
  if (typeof value !== "string" || value.trim().length === 0) fail(`${label} must be a non-empty string`);
  if (value.length > maxLength) fail(`${label} exceeds ${maxLength} characters`);
}

function requireTextArray(value, label, maxItems) {
  if (!Array.isArray(value) || value.length > maxItems) fail(`${label} must be an array with at most ${maxItems} items`);
  value.forEach((item, index) => requireText(item, `${label}[${index}]`));
}

function validateReviewData(data) {
  if (!data || typeof data !== "object" || Array.isArray(data)) fail("review data must be a JSON object");
  requireText(data.documentId, "documentId", 240);
  requireText(data.title, "title", 240);
  if (data.locale !== "en" && data.locale !== "ja") fail("locale must be en or ja");
  requireTextArray(data.metadata, "metadata", 40);
  requireTextArray(data.conflicts, "conflicts", 100);
  requireTextArray(data.decisions, "decisions", 100);

  if (!Array.isArray(data.pages) || data.pages.length === 0 || data.pages.length > 500) {
    fail("pages must contain between 1 and 500 source pages");
  }
  data.pages.forEach((page, index) => {
    if (!page || typeof page !== "object" || Array.isArray(page)) fail(`pages[${index}] must be an object`);
    requireText(page.label, `pages[${index}].label`, 240);
    requireText(page.src, `pages[${index}].src`, 1_000);
    if (isAbsolute(page.src) || /^(?:[a-z]+:)?\/\//iu.test(page.src) || page.src.split(/[\\/]/u).includes("..")) {
      fail(`pages[${index}].src must be a project-relative source image path`);
    }
  });

  if (!Array.isArray(data.requirements) || data.requirements.length === 0 || data.requirements.length > 1_000) {
    fail("requirements must contain between 1 and 1000 evidence rows");
  }
  const ids = new Set();
  data.requirements.forEach((row, index) => {
    if (!row || typeof row !== "object" || Array.isArray(row)) fail(`requirements[${index}] must be an object`);
    for (const field of ["id", "label", "verbatim", "normalized", "confidence", "provenance", "state"]) {
      requireText(row[field], `requirements[${index}].${field}`);
    }
    if (ids.has(row.id)) fail(`duplicate requirement id: ${row.id}`);
    ids.add(row.id);
    if (!ALLOWED_STATES.has(row.state)) fail(`requirements[${index}].state must be pending when an editable review is rendered`);
  });

  if (data.reviewState !== undefined && data.reviewState !== "pending") {
    fail("reviewState must be pending when an editable review is rendered");
  }
}

function resolveInsideProject(pathValue, label) {
  const projectRoot = process.cwd();
  const absolute = resolve(projectRoot, pathValue);
  const rel = relative(projectRoot, absolute);
  if (rel === ".." || rel.startsWith(`..${process.platform === "win32" ? "\\" : "/"}`) || isAbsolute(rel)) {
    fail(`${label} must stay inside the current project`);
  }
  return absolute;
}

async function embedSourcePages(data) {
  const seen = new Set();
  const embeddedPages = [];
  let totalBytes = 0;
  for (let index = 0; index < data.pages.length; index += 1) {
    const src = data.pages[index].src;
    if (!/^\.factory\/pages\/[^/]+\/page-\d{3}\.(?:png|jpe?g|webp)$/iu.test(src)) {
      fail(`pages[${index}].src must use .factory/pages/<document>/page-NNN.<supported-image>`);
    }
    if (seen.has(src)) fail(`duplicate source page path: ${src}`);
    seen.add(src);

    const sourcePath = resolveInsideProject(src, `pages[${index}].src`);
    let sourceStat;
    try {
      sourceStat = await lstat(sourcePath);
    } catch {
      fail(`source page does not exist: ${src}`);
    }
    if (sourceStat.isSymbolicLink() || !sourceStat.isFile()) {
      fail(`source page must be a regular project file: ${src}`);
    }
    if (sourceStat.size <= 0 || sourceStat.size > MAX_SOURCE_PAGE_BYTES) {
      fail(`source page size is outside the supported range: ${src}`);
    }

    let sourceHandle;
    try {
      sourceHandle = await open(sourcePath, constants.O_RDONLY | constants.O_NOFOLLOW);
      const openedStat = await sourceHandle.stat();
      if (!openedStat.isFile() || openedStat.dev !== sourceStat.dev || openedStat.ino !== sourceStat.ino) {
        fail(`source page changed during validation: ${src}`);
      }
      totalBytes += openedStat.size;
      if (totalBytes > MAX_EMBEDDED_SOURCE_BYTES) {
        fail("source pages exceed the maximum embedded review size");
      }
      const mime = SOURCE_IMAGE_MIME.get(extname(src).toLowerCase());
      if (!mime) fail(`source page has an unsupported image extension: ${src}`);
      const bytes = await sourceHandle.readFile();
      embeddedPages.push({ ...data.pages[index], src: `data:${mime};base64,${bytes.toString("base64")}` });
    } catch (error) {
      if (error?.code === "ELOOP") fail(`source page must not be a symlink: ${src}`);
      throw error;
    } finally {
      await sourceHandle?.close();
    }
  }
  return { ...data, pages: embeddedPages };
}

function serializeForInlineScript(value) {
  return JSON.stringify(value, null, 2)
    .replaceAll("&", "\\u0026")
    .replaceAll("<", "\\u003c")
    .replaceAll(">", "\\u003e")
    .replaceAll("\u2028", "\\u2028")
    .replaceAll("\u2029", "\\u2029")
    .replaceAll("\n", "\n    ");
}

const args = parseArgs(process.argv.slice(2));
if (!args.output.endsWith("-drawing-review.html")) fail("output filename must end with -drawing-review.html");

const dataPath = resolveInsideProject(args.data, "data path");
const outputPath = resolveInsideProject(args.output, "output path");
const templatePath = resolve(dirname(fileURLToPath(import.meta.url)), "template.html");

let reviewData;
try {
  reviewData = JSON.parse(await readFile(dataPath, "utf8"));
} catch (error) {
  fail(`could not read valid JSON from ${args.data}: ${error.message}`);
}
validateReviewData(reviewData);
const renderedReviewData = await embedSourcePages(reviewData);

const template = await readFile(templatePath, "utf8");
const start = template.indexOf(START_MARKER);
const end = template.indexOf(END_MARKER);
if (start < 0 || end < 0 || end <= start) fail("template review-data markers are missing or invalid");

const prefix = template.slice(0, start + START_MARKER.length);
const suffix = template.slice(end);
const rendered = `${prefix}    const reviewData = ${serializeForInlineScript(renderedReviewData)};\n${suffix}`;
const temporaryPath = `${outputPath}.tmp-${process.pid}`;

await mkdir(dirname(outputPath), { recursive: true });
await writeFile(temporaryPath, rendered, { encoding: "utf8", mode: 0o600 });
await rename(temporaryPath, outputPath);
process.stdout.write(`${args.output}\n`);
