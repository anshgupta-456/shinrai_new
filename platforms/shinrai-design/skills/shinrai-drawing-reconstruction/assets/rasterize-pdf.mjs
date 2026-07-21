#!/usr/bin/env node

import { execFile } from "node:child_process";
import {
  lstat,
  mkdtemp,
  mkdir,
  readdir,
  realpath,
  rename,
  rm,
} from "node:fs/promises";
import { basename, dirname, isAbsolute, relative, resolve, sep } from "node:path";
import { promisify } from "node:util";

const execFileAsync = promisify(execFile);
const MAX_PAGES = 20;
const MAX_EDGE_PX = 6000;
const MAX_DPI = 220;
const MIN_DPI = 36;

class RasterizationError extends Error {}

function fail(message) {
  throw new RasterizationError(message);
}

function isWithin(root, target) {
  const rel = relative(root, target);
  return rel === "" || (!rel.startsWith(`..${sep}`) && rel !== ".." && !isAbsolute(rel));
}

function parseArgs(argv) {
  if (argv.length !== 2) {
    fail("usage: rasterize-pdf.mjs <source.pdf> .factory/pages/<document-stem>");
  }
  return { source: argv[0], output: argv[1] };
}

async function inspectSource(projectRoot, sourceArg) {
  const sourcePath = resolve(projectRoot, sourceArg);
  if (!isWithin(projectRoot, sourcePath)) fail("source PDF must stay inside the project");
  if (!sourcePath.toLowerCase().endsWith(".pdf")) fail("source must be a PDF");

  let stat;
  try {
    stat = await lstat(sourcePath);
  } catch {
    fail("source PDF does not exist");
  }
  if (!stat.isFile() || stat.isSymbolicLink()) fail("source PDF must be a regular, non-symbolic file");

  const canonicalSource = await realpath(sourcePath);
  if (!isWithin(projectRoot, canonicalSource)) fail("source PDF resolves outside the project");
  return canonicalSource;
}

function resolveOutput(projectRoot, outputArg) {
  const normalized = outputArg.replaceAll("\\", "/").replace(/\/+$/u, "");
  if (!/^\.factory\/pages\/[^/]+$/u.test(normalized)) {
    fail("output must be exactly .factory/pages/<document-stem>");
  }
  const stem = normalized.slice(".factory/pages/".length);
  if (stem === "." || stem === ".." || stem.startsWith(".raster-")) {
    fail("output document stem is invalid");
  }
  const outputPath = resolve(projectRoot, normalized);
  if (!isWithin(resolve(projectRoot, ".factory/pages"), outputPath)) {
    fail("output must stay inside .factory/pages");
  }
  return outputPath;
}

async function pdfPageCount(sourcePath) {
  let stdout;
  try {
    ({ stdout } = await execFileAsync("pdfinfo", [sourcePath], {
      encoding: "utf8",
      maxBuffer: 1024 * 1024,
      timeout: 30_000,
    }));
  } catch (error) {
    fail(`pdfinfo failed: ${error instanceof Error ? error.message : String(error)}`);
  }
  const match = /^Pages:\s+(\d+)\s*$/mu.exec(stdout);
  if (!match) fail("pdfinfo did not report a page count");
  const count = Number(match[1]);
  if (!Number.isSafeInteger(count) || count < 1 || count > MAX_PAGES) {
    fail(`page count must be between 1 and ${MAX_PAGES}`);
  }
  return count;
}

async function pageSizePoints(sourcePath, pageNumber) {
  let stdout;
  try {
    ({ stdout } = await execFileAsync("pdfinfo", ["-f", String(pageNumber), "-l", String(pageNumber), sourcePath], {
      encoding: "utf8",
      maxBuffer: 1024 * 1024,
      timeout: 30_000,
    }));
  } catch (error) {
    fail(`pdfinfo page-size inspection failed: ${error instanceof Error ? error.message : String(error)}`);
  }
  const match = /^Page(?:\s+\d+)?\s+size:\s+([0-9]+(?:\.[0-9]+)?)\s+x\s+([0-9]+(?:\.[0-9]+)?)\s+pts/mu.exec(stdout);
  if (!match) fail(`pdfinfo did not report page ${pageNumber} dimensions`);
  const width = Number(match[1]);
  const height = Number(match[2]);
  if (!Number.isFinite(width) || !Number.isFinite(height) || width < 1 || height < 1) fail(`PDF page ${pageNumber} dimensions are invalid`);
  return Math.max(width, height);
}

async function rasterDpi(sourcePath, pageCount) {
  let largestPointEdge = 0;
  for (let page = 1; page <= pageCount; page += 1) {
    largestPointEdge = Math.max(largestPointEdge, await pageSizePoints(sourcePath, page));
  }
  const dpi = Math.min(MAX_DPI, Math.floor(((MAX_EDGE_PX - 1) * 72) / largestPointEdge));
  if (!Number.isSafeInteger(dpi) || dpi < MIN_DPI) fail(`PDF page dimensions require an unsupported raster DPI below ${MIN_DPI}`);
  return dpi;
}

async function rasterize(sourcePath, outputPath, pageCount, dpi) {
  const outputParent = dirname(outputPath);
  await mkdir(outputParent, { recursive: true });
  const canonicalParent = await realpath(outputParent);
  if (!isWithin(await realpath(process.cwd()), canonicalParent)) {
    fail("output parent resolves outside the project");
  }
  const staging = await mkdtemp(resolve(outputParent, ".raster-"));

  try {
    await execFileAsync(
      "pdftoppm",
      ["-png", "-r", String(dpi), sourcePath, resolve(staging, "raw")],
      { encoding: "utf8", maxBuffer: 4 * 1024 * 1024, timeout: 300_000 },
    );

    const entries = await readdir(staging);
    const rawPages = entries
      .map((name) => ({ name, match: /^raw-(\d+)\.png$/u.exec(name) }))
      .filter((entry) => entry.match)
      .map((entry) => ({ name: entry.name, page: Number(entry.match[1]) }))
      .sort((a, b) => a.page - b.page);

    if (rawPages.length !== pageCount) {
      fail(`expected ${pageCount} page raster(s), received ${rawPages.length}`);
    }
    for (let index = 0; index < rawPages.length; index += 1) {
      const expectedPage = index + 1;
      if (rawPages[index].page !== expectedPage) fail(`missing raster for page ${expectedPage}`);
      const padded = String(expectedPage).padStart(3, "0");
      await rename(resolve(staging, rawPages[index].name), resolve(staging, `page-${padded}.png`));
    }

    await rm(outputPath, { recursive: true, force: true });
    await rename(staging, outputPath);
  } catch (error) {
    await rm(staging, { recursive: true, force: true });
    if (error instanceof RasterizationError) throw error;
    fail(`pdftoppm failed: ${error instanceof Error ? error.message : String(error)}`);
  }
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  const projectRoot = await realpath(process.cwd());
  const sourcePath = await inspectSource(projectRoot, args.source);
  const outputPath = resolveOutput(projectRoot, args.output);
  const pageCount = await pdfPageCount(sourcePath);
  const dpi = await rasterDpi(sourcePath, pageCount);
  await rasterize(sourcePath, outputPath, pageCount, dpi);

  process.stdout.write(`${JSON.stringify({
    source: basename(sourcePath),
    output: relative(projectRoot, outputPath).split(sep).join("/"),
    pageCount,
    dpi,
    pages: Array.from({ length: pageCount }, (_, index) => `page-${String(index + 1).padStart(3, "0")}.png`),
  })}\n`);
}

try {
  await main();
} catch (error) {
  process.stderr.write(`rasterize-pdf: ${error instanceof Error ? error.message : String(error)}\n`);
  process.exitCode = 1;
}
