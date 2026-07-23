#!/usr/bin/env node

import { copyFile, lstat, mkdir, mkdtemp, open, realpath, rename, rm } from "node:fs/promises";
import { basename, dirname, extname, isAbsolute, relative, resolve, sep } from "node:path";

const MAX_SOURCE_BYTES = 50 * 1024 * 1024;
const SUPPORTED_EXTENSIONS = new Set([".png", ".jpg", ".jpeg", ".webp"]);

class SourceImageError extends Error {}

function fail(message) {
  throw new SourceImageError(message);
}

function isWithin(root, target) {
  const rel = relative(root, target);
  return rel === "" || (!rel.startsWith(`..${sep}`) && rel !== ".." && !isAbsolute(rel));
}

function parseArgs(argv) {
  if (argv.length !== 2) {
    fail("usage: stage-source-image.mjs <source-image> .factory/pages/<document-stem>");
  }
  return { source: argv[0], output: argv[1] };
}

function resolveOutput(projectRoot, outputArg) {
  const normalized = outputArg.replaceAll("\\", "/").replace(/\/+$/u, "");
  if (!/^\.factory\/pages\/[^/]+$/u.test(normalized)) {
    fail("output must be exactly .factory/pages/<document-stem>");
  }
  const stem = normalized.slice(".factory/pages/".length);
  if (stem === "." || stem === ".." || stem.startsWith(".image-")) {
    fail("output document stem is invalid");
  }
  const outputPath = resolve(projectRoot, normalized);
  if (!isWithin(resolve(projectRoot, ".factory/pages"), outputPath)) {
    fail("output must stay inside .factory/pages");
  }
  return outputPath;
}

function hasExpectedSignature(extension, bytes) {
  if (extension === ".png") {
    return bytes.subarray(0, 8).equals(Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]));
  }
  if (extension === ".jpg" || extension === ".jpeg") {
    return bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff;
  }
  return bytes.subarray(0, 4).toString("ascii") === "RIFF" && bytes.subarray(8, 12).toString("ascii") === "WEBP";
}

async function inspectSource(projectRoot, sourceArg) {
  const sourcePath = resolve(projectRoot, sourceArg);
  if (!isWithin(projectRoot, sourcePath)) fail("source image must stay inside the project");
  const extension = extname(sourcePath).toLowerCase();
  if (!SUPPORTED_EXTENSIONS.has(extension)) fail("source must be PNG, JPEG, or WebP");

  let stat;
  try {
    stat = await lstat(sourcePath);
  } catch {
    fail("source image does not exist");
  }
  if (!stat.isFile() || stat.isSymbolicLink()) fail("source image must be a regular, non-symbolic file");
  if (stat.size < 12 || stat.size > MAX_SOURCE_BYTES) fail("source image size is outside the allowed range");

  const canonicalSource = await realpath(sourcePath);
  if (!isWithin(projectRoot, canonicalSource)) fail("source image resolves outside the project");
  const handle = await open(canonicalSource, "r");
  try {
    const signature = Buffer.alloc(12);
    await handle.read(signature, 0, signature.length, 0);
    if (!hasExpectedSignature(extension, signature)) fail("source image signature does not match its extension");
  } finally {
    await handle.close();
  }
  return { sourcePath: canonicalSource, extension };
}

async function stage(projectRoot, sourcePath, extension, outputPath) {
  const outputParent = dirname(outputPath);
  await mkdir(outputParent, { recursive: true });
  const canonicalParent = await realpath(outputParent);
  if (!isWithin(projectRoot, canonicalParent)) fail("output parent resolves outside the project");
  const staging = await mkdtemp(resolve(outputParent, ".image-"));

  try {
    await copyFile(sourcePath, resolve(staging, `page-001${extension}`));
    await rm(outputPath, { recursive: true, force: true });
    await rename(staging, outputPath);
  } catch (error) {
    await rm(staging, { recursive: true, force: true });
    if (error instanceof SourceImageError) throw error;
    fail(`could not stage source image: ${error instanceof Error ? error.message : String(error)}`);
  }
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  const projectRoot = await realpath(process.cwd());
  const { sourcePath, extension } = await inspectSource(projectRoot, args.source);
  const outputPath = resolveOutput(projectRoot, args.output);
  await stage(projectRoot, sourcePath, extension, outputPath);
  process.stdout.write(`${JSON.stringify({
    source: basename(sourcePath),
    output: relative(projectRoot, outputPath).split(sep).join("/"),
    pageCount: 1,
    pages: [`page-001${extension}`],
  })}\n`);
}

try {
  await main();
} catch (error) {
  process.stderr.write(`stage-source-image: ${error instanceof Error ? error.message : String(error)}\n`);
  process.exitCode = 1;
}
