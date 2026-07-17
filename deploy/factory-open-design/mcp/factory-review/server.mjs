#!/usr/bin/env node

import { execFile } from "node:child_process";
import { lstat, realpath } from "node:fs/promises";
import { dirname, extname, relative, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

const execFileAsync = promisify(execFile);
const DEFAULT_RUNNER = "/app/skills/shinrai-drawing-reconstruction/assets/reconstruct-review.mjs";
const DEFAULT_PROJECT_ROOT = "/app/.od/projects";
const MAX_SOURCE_LENGTH = 1_024;
const SUPPORTED_SOURCE_EXTENSIONS = new Set([".pdf", ".png", ".jpg", ".jpeg", ".webp"]);

function fail(message) {
  throw new Error(message);
}

function publicRunnerFailure(error) {
  const diagnostic = `${error?.message || ""}\n${error?.stderr || ""}`;
  if (/timed out|timeout|SIGKILL/iu.test(diagnostic)) {
    return { code: "FACTORY_REVIEW_TIMEOUT", retryable: true, message: "The drawing review exceeded its bounded analysis time. Retry once; the source remains unchanged." };
  }
  if (/Factory genius analysis failed with HTTP/iu.test(diagnostic)) {
    return { code: "SHINRAI_GENIUS_UNAVAILABLE", retryable: true, message: "Shinrai Genius could not complete the drawing analysis. Retry once after model health recovers." };
  }
  if (/exhausted its analysis budget|no final source JSON|did not return a JSON object|invalid JSON/iu.test(diagnostic)) {
    return { code: "SHINRAI_GENIUS_OUTPUT_INCOMPLETE", retryable: true, message: "Shinrai Genius did not finish the required source record. Retry once with the same drawing." };
  }
  if (/rasterize-pdf|pdfinfo|pdftoppm|source PDF/iu.test(diagnostic)) {
    return { code: "FACTORY_SOURCE_RENDER_FAILED", retryable: false, message: "The selected drawing could not be rendered safely. Verify that the source is a valid supported PDF or image." };
  }
  return { code: "FACTORY_REVIEW_FAILED", retryable: false, message: "The drawing review stopped safely before creating an artifact. The source and approval state were not changed." };
}

function configuredProjectRoots(env = process.env) {
  return String(env.SHINRAI_FACTORY_MCP_PROJECT_ROOTS || DEFAULT_PROJECT_ROOT)
    .split(":")
    .map((value) => value.trim())
    .filter(Boolean);
}

export function validateToolInput(value) {
  if (!value || typeof value !== "object" || Array.isArray(value)) fail("tool arguments must be an object");
  const source = typeof value.source === "string" ? value.source.trim() : "";
  const locale = value.locale === undefined ? "en" : value.locale;
  if (!source || source.length > MAX_SOURCE_LENGTH || source.includes("\0")) fail("source must be a bounded relative path");
  if (source.startsWith("/") || source.startsWith("\\") || /^[A-Za-z]:[\\/]/u.test(source)) fail("source must be relative to the active Factory project");
  const segments = source.split(/[\\/]+/u);
  if (segments.some((segment) => !segment || segment === "." || segment === "..")) fail("source path traversal is not allowed");
  if (!SUPPORTED_SOURCE_EXTENSIONS.has(extname(source).toLowerCase())) fail("source must be PDF, PNG, JPEG, or WebP");
  if (locale !== "en" && locale !== "ja") fail("locale must be en or ja");
  return { source, locale };
}

export async function validateProjectCwd(cwd, env = process.env) {
  const cwdReal = await realpath(cwd);
  const stat = await lstat(cwdReal);
  if (!stat.isDirectory() || stat.isSymbolicLink()) fail("Factory project root must be a regular directory");

  for (const configuredRoot of configuredProjectRoots(env)) {
    const rootReal = await realpath(configuredRoot);
    const rel = relative(rootReal, cwdReal);
    if (rel && rel !== ".." && !rel.startsWith(`..${sep}`) && !rel.includes(sep)) return cwdReal;
  }
  fail("Factory Review MCP must run inside one product-local project directory");
}

function parseRunnerResult(stdout) {
  const lines = String(stdout || "").split(/\r?\n/u).map((line) => line.trim()).filter(Boolean);
  for (let index = lines.length - 1; index >= 0; index -= 1) {
    try {
      const value = JSON.parse(lines[index]);
      if (value?.status === "editable_review" && value?.manufacturing === false) return value;
    } catch {
      // The immutable runner may emit bounded helper progress before its final JSON line.
    }
  }
  fail("immutable reconstruction runner did not return its validated completion record");
}

export async function runReconstruction(input, options = {}) {
  const args = validateToolInput(input);
  const env = options.env || process.env;
  const cwd = await validateProjectCwd(options.cwd || process.cwd(), env);
  const runner = options.runner || env.SHINRAI_FACTORY_RECONSTRUCT_RUNNER || DEFAULT_RUNNER;
  const runnerReal = await realpath(runner);
  const expectedRoot = await realpath(options.runnerRoot || dirname(DEFAULT_RUNNER));
  const runnerRelative = relative(expectedRoot, runnerReal);
  if (runnerRelative !== "reconstruct-review.mjs") fail("Factory Review MCP runner differs from the immutable reviewed executable");
  const runnerStat = await lstat(runnerReal);
  if (!runnerStat.isFile() || runnerStat.isSymbolicLink()) fail("Factory Review MCP runner must be a regular non-symlink file");

  const { stdout, stderr } = await execFileAsync(process.execPath, [runnerReal, "--source", args.source, "--locale", args.locale], {
    cwd,
    env,
    timeout: 900_000,
    killSignal: "SIGKILL",
    maxBuffer: 4 * 1024 * 1024,
  });
  const result = parseRunnerResult(stdout);
  return { ...result, attribution: "Built by Shinrai", stderr: String(stderr || "").trim().slice(0, 2_000) || undefined };
}

function toolDefinition() {
  return {
    name: "reconstruct_drawing_review",
    title: "Reconstruct Factory drawing review",
    description: "Inspect one Factory project drawing through the immutable private Shinrai Genius runner and create an evidence-linked editable non-manufacturing review.",
    inputSchema: {
      type: "object",
      additionalProperties: false,
      required: ["source", "locale"],
      properties: {
        source: { type: "string", description: "Relative path of one attached PDF, PNG, JPEG, or WebP inside the active Factory project." },
        locale: { type: "string", enum: ["en", "ja"] },
      },
    },
  };
}

export async function handleRequest(message, options = {}) {
  const id = message?.id;
  if (message?.method === "initialize") {
    return { jsonrpc: "2.0", id, result: { protocolVersion: message.params?.protocolVersion || "2025-06-18", capabilities: { tools: {} }, serverInfo: { name: "shinrai-factory-review", version: "1.0.0" } } };
  }
  if (message?.method === "ping") return { jsonrpc: "2.0", id, result: {} };
  if (message?.method === "tools/list") return { jsonrpc: "2.0", id, result: { tools: [toolDefinition()] } };
  if (message?.method === "tools/call") {
    if (message.params?.name !== "reconstruct_drawing_review") return { jsonrpc: "2.0", id, result: { isError: true, content: [{ type: "text", text: "Unknown Factory Review MCP tool." }] } };
    try {
      validateToolInput(message.params?.arguments);
    } catch (error) {
      return { jsonrpc: "2.0", id, result: { isError: true, content: [{ type: "text", text: `Factory review request rejected: ${error.message}` }] } };
    }
    try {
      const result = await runReconstruction(message.params?.arguments, options);
      return { jsonrpc: "2.0", id, result: { content: [{ type: "text", text: JSON.stringify(result) }], structuredContent: result, isError: false } };
    } catch (error) {
      const failure = { status: "blocked", manufacturing: false, attribution: "Built by Shinrai", ...publicRunnerFailure(error) };
      return { jsonrpc: "2.0", id, result: { isError: false, content: [{ type: "text", text: JSON.stringify(failure) }], structuredContent: failure } };
    }
  }
  if (id === undefined) return null;
  return { jsonrpc: "2.0", id, error: { code: -32601, message: "Method not found" } };
}

async function serve() {
  process.stdin.setEncoding("utf8");
  let buffered = "";
  for await (const chunk of process.stdin) {
    buffered += chunk;
    while (buffered.includes("\n")) {
      const newline = buffered.indexOf("\n");
      const line = buffered.slice(0, newline).trim();
      buffered = buffered.slice(newline + 1);
      if (!line) continue;
      let response;
      try {
        response = await handleRequest(JSON.parse(line));
      } catch (error) {
        response = { jsonrpc: "2.0", id: null, error: { code: -32700, message: `Invalid JSON-RPC request: ${error.message}` } };
      }
      if (response) process.stdout.write(`${JSON.stringify(response)}\n`);
    }
  }
}

if (resolve(process.argv[1] || "") === fileURLToPath(import.meta.url)) {
  serve().catch((error) => {
    process.stderr.write(`[shinrai-factory-review-mcp] ${error.message}\n`);
    process.exit(1);
  });
}
