#!/usr/bin/env node

import { execFile } from "node:child_process";
import { createHash, randomUUID } from "node:crypto";
import { lstat, open, realpath, rename, rm } from "node:fs/promises";
import { dirname, extname, join, relative, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

const execFileAsync = promisify(execFile);
const DEFAULT_RUNNER = "/app/skills/shinrai-drawing-reconstruction/assets/reconstruct-review.mjs";
const DEFAULT_PROJECT_ROOT = "/app/.od/projects";
const MAX_SOURCE_LENGTH = 1_024;
const MAX_CAD_REQUEST_BYTES = 64 * 1_024;
const SUPPORTED_SOURCE_EXTENSIONS = new Set([".pdf", ".png", ".jpg", ".jpeg", ".webp"]);
const CAD_REQUEST_KEYS = ["schemaVersion", "units", "partName", "geometry", "evidence", "assumptions", "unresolvedDecisions"];
const CAD_GEOMETRY_KEYS = ["kind", "depth", "outer", "holes"];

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

function record(value) {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

function canonical(value) {
  if (Array.isArray(value)) return `[${value.map(canonical).join(",")}]`;
  if (record(value)) {
    return `{${Object.entries(value)
      .sort(([left], [right]) => left.localeCompare(right))
      .map(([key, item]) => `${JSON.stringify(key)}:${canonical(item)}`).join(",")}}`;
  }
  return JSON.stringify(value);
}

function exactKeys(value, expected, name) {
  const actual = Object.keys(value).sort();
  const wanted = [...expected].sort();
  if (actual.length !== wanted.length || actual.some((key, index) => key !== wanted[index])) {
    fail(`${name} has unsupported fields`);
  }
}

function boundedString(value, name, maximum) {
  if (typeof value !== "string" || !value.trim() || value.length > maximum || value.includes("\0")) {
    fail(`${name} must be a bounded non-empty string`);
  }
  return value.trim();
}

function finite(value, name, minimum = -10_000, maximum = 10_000) {
  if (typeof value !== "number" || !Number.isFinite(value) || value < minimum || value > maximum) {
    fail(`${name} must be a finite supported number`);
  }
  return value;
}

function inside(point, polygon) {
  const [x, y] = point;
  let result = false;
  let previous = polygon[polygon.length - 1];
  for (const current of polygon) {
    if (((previous[1] > y) !== (current[1] > y))
      && x < (current[0] - previous[0]) * (y - previous[1]) / (current[1] - previous[1]) + previous[0]) result = !result;
    previous = current;
  }
  return result;
}

function distanceToSegment(point, start, end) {
  const [px, py] = point;
  const [sx, sy] = start;
  const [ex, ey] = end;
  const dx = ex - sx;
  const dy = ey - sy;
  const lengthSquared = dx * dx + dy * dy;
  if (lengthSquared <= 1e-18) return Math.hypot(px - sx, py - sy);
  const position = Math.max(0, Math.min(1, ((px - sx) * dx + (py - sy) * dy) / lengthSquared));
  return Math.hypot(px - (sx + position * dx), py - (sy + position * dy));
}

function circleInside(point, radius, polygon) {
  if (!inside(point, polygon)) return false;
  return polygon.every((current, index) => distanceToSegment(point, polygon[index - 1] || polygon.at(-1), current) > radius + 1e-6);
}

function orientation(a, b, c) {
  return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
}

function onSegment(a, b, point) {
  return point[0] >= Math.min(a[0], b[0]) - 1e-9
    && point[0] <= Math.max(a[0], b[0]) + 1e-9
    && point[1] >= Math.min(a[1], b[1]) - 1e-9
    && point[1] <= Math.max(a[1], b[1]) + 1e-9;
}

function segmentsIntersect(a, b, c, d) {
  const values = [orientation(a, b, c), orientation(a, b, d), orientation(c, d, a), orientation(c, d, b)];
  if (values[0] * values[1] < -1e-12 && values[2] * values[3] < -1e-12) return true;
  return (Math.abs(values[0]) <= 1e-9 && onSegment(a, b, c))
    || (Math.abs(values[1]) <= 1e-9 && onSegment(a, b, d))
    || (Math.abs(values[2]) <= 1e-9 && onSegment(c, d, a))
    || (Math.abs(values[3]) <= 1e-9 && onSegment(c, d, b));
}

function simplePolygon(polygon) {
  for (let left = 0; left < polygon.length; left += 1) {
    const leftStart = polygon[left];
    const leftEnd = polygon[(left + 1) % polygon.length];
    if (Math.hypot(leftStart[0] - leftEnd[0], leftStart[1] - leftEnd[1]) <= 1e-9) return false;
    for (let right = left + 1; right < polygon.length; right += 1) {
      if (right === left || right === (left + 1) % polygon.length || left === (right + 1) % polygon.length) continue;
      if (segmentsIntersect(leftStart, leftEnd, polygon[right], polygon[(right + 1) % polygon.length])) return false;
    }
  }
  return true;
}

export function validateCadRequest(value) {
  if (!record(value)) fail("CAD request must be an object");
  exactKeys(value, CAD_REQUEST_KEYS, "CAD request");
  if (value.schemaVersion !== 1 || value.units !== "mm") fail("CAD request must use schemaVersion 1 and millimetres");
  value.partName = boundedString(value.partName, "partName", 120);

  if (!Array.isArray(value.evidence) || !value.evidence.length || value.evidence.length > 32) fail("evidence must contain 1..32 references");
  for (const [index, item] of value.evidence.entries()) {
    if (!record(item)) fail(`evidence[${index}] must be an object`);
    exactKeys(item, ["source", "claim"], `evidence[${index}]`);
    item.source = boundedString(item.source, `evidence[${index}].source`, 512);
    item.claim = boundedString(item.claim, `evidence[${index}].claim`, 2_048);
  }
  if (!Array.isArray(value.assumptions) || value.assumptions.length > 32) fail("assumptions must contain at most 32 strings");
  value.assumptions = value.assumptions.map((item, index) => boundedString(item, `assumptions[${index}]`, 2_048));
  if (value.assumptions.some((item) => /(?:exclude|omit|ignore|除外)[^\n]{0,80}(?:holes?|穴|孔|キリ)|(?:holes?|穴|孔|キリ)[^\n]{0,80}(?:exclude|omit|ignore|除外)/iu.test(item))) {
    fail("visible holes cannot be excluded from an accepted CAD request; resolve their evidence-bound placement or keep the CAD stage blocked");
  }
  if (!Array.isArray(value.unresolvedDecisions) || value.unresolvedDecisions.length) fail("unresolvedDecisions must be an empty array");

  if (!record(value.geometry)) fail("geometry must be an object");
  exactKeys(value.geometry, CAD_GEOMETRY_KEYS, "geometry");
  if (value.geometry.kind !== "sketch_extrude_v1") fail("geometry.kind is unsupported");
  finite(value.geometry.depth, "geometry.depth", 0.01, 1_000);

  const outer = value.geometry.outer;
  if (!record(outer)) fail("geometry.outer must be an object");
  let polygon;
  if (outer.kind === "rectangle") {
    exactKeys(outer, ["kind", "width", "height"], "geometry.outer rectangle");
    const width = finite(outer.width, "geometry.outer.width", 0.01);
    const height = finite(outer.height, "geometry.outer.height", 0.01);
    polygon = [[-width / 2, -height / 2], [width / 2, -height / 2], [width / 2, height / 2], [-width / 2, height / 2]];
  } else if (outer.kind === "polygon") {
    exactKeys(outer, ["kind", "points"], "geometry.outer polygon");
    if (!Array.isArray(outer.points) || outer.points.length < 3 || outer.points.length > 128) fail("polygon requires 3..128 points");
    polygon = outer.points.map((point, index) => {
      if (!Array.isArray(point) || point.length !== 2) fail(`geometry.outer.points[${index}] must be [x,y]`);
      return [finite(point[0], `geometry.outer.points[${index}].x`), finite(point[1], `geometry.outer.points[${index}].y`)];
    });
    const area = Math.abs(polygon.reduce((sum, point, index) => {
      const next = polygon[(index + 1) % polygon.length];
      return sum + point[0] * next[1] - next[0] * point[1];
    }, 0)) / 2;
    if (!simplePolygon(polygon)) fail("polygon must be simple and non-self-intersecting");
    if (area < 0.0001) fail("polygon area is zero");
  } else {
    fail("geometry.outer.kind is unsupported");
  }

  if (!Array.isArray(value.geometry.holes) || value.geometry.holes.length > 128) fail("geometry.holes must contain at most 128 holes");
  const acceptedHoles = [];
  for (const [index, hole] of value.geometry.holes.entries()) {
    if (!record(hole)) fail(`geometry.holes[${index}] must be an object`);
    exactKeys(hole, ["x", "y", "diameter"], `geometry.holes[${index}]`);
    const x = finite(hole.x, `geometry.holes[${index}].x`);
    const y = finite(hole.y, `geometry.holes[${index}].y`);
    const diameter = finite(hole.diameter, `geometry.holes[${index}].diameter`, 0.01, 1_000);
    if (!circleInside([x, y], diameter / 2, polygon)) fail(`geometry.holes[${index}] does not fit inside the outer profile`);
    if (acceptedHoles.some((previous) => Math.hypot(x - previous.x, y - previous.y) <= (diameter + previous.diameter) / 2 + 1e-6)) {
      fail(`geometry.holes[${index}] overlaps another hole`);
    }
    acceptedHoles.push({ x, y, diameter });
  }

  const encoded = `${JSON.stringify(value, null, 2)}\n`;
  if (Buffer.byteLength(encoded, "utf8") > MAX_CAD_REQUEST_BYTES) fail("CAD request exceeds the bounded payload size");
  return { value, encoded };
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

export async function writeCadRequest(input, options = {}) {
  const { value, encoded } = validateCadRequest(structuredClone(input));
  const env = options.env || process.env;
  const cwd = await validateProjectCwd(options.cwd || process.cwd(), env);
  const factoryDirectory = join(cwd, ".factory");
  const factoryReal = await realpath(factoryDirectory);
  const factoryStat = await lstat(factoryDirectory);
  if (!factoryStat.isDirectory() || factoryStat.isSymbolicLink() || dirname(factoryReal) !== cwd) {
    fail("Factory artifact directory must be a regular project-local directory");
  }

  const target = join(factoryReal, "cad-request.json");
  try {
    const targetStat = await lstat(target);
    if (!targetStat.isFile() || targetStat.isSymbolicLink()) fail("existing CAD request must be a regular file");
  } catch (error) {
    if (error?.code !== "ENOENT") throw error;
  }

  const temporary = join(factoryReal, `.cad-request-${randomUUID()}.tmp`);
  let handle;
  try {
    handle = await open(temporary, "wx", 0o600);
    await handle.writeFile(encoded, "utf8");
    await handle.sync();
    await handle.close();
    handle = undefined;
    await rename(temporary, target);
  } finally {
    if (handle) await handle.close().catch(() => {});
    await rm(temporary, { force: true }).catch(() => {});
  }

  return {
    status: "cad_request_ready",
    manufacturing: false,
    path: ".factory/cad-request.json",
    requestSha256: createHash("sha256").update(canonical(value)).digest("hex"),
    partName: value.partName,
    attribution: "Built by Shinrai",
  };
}

function reviewToolDefinition() {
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

function cadToolDefinition() {
  return {
    name: "write_parametric_cad_request",
    title: "Write bounded Factory CAD request",
    description: "Validate and atomically write the single evidence-linked non-manufacturing .factory/cad-request.json permitted by the Shinrai parametric CAD skill.",
    inputSchema: {
      type: "object",
      additionalProperties: false,
      required: CAD_REQUEST_KEYS,
      properties: {
        schemaVersion: { const: 1 },
        units: { const: "mm" },
        partName: { type: "string", minLength: 1, maxLength: 120 },
        geometry: {
          type: "object",
          additionalProperties: false,
          required: CAD_GEOMETRY_KEYS,
          properties: {
            kind: { const: "sketch_extrude_v1" },
            depth: { type: "number", exclusiveMinimum: 0, maximum: 1_000 },
            outer: {
              oneOf: [
                { type: "object", additionalProperties: false, required: ["kind", "width", "height"], properties: { kind: { const: "rectangle" }, width: { type: "number", exclusiveMinimum: 0, maximum: 10_000 }, height: { type: "number", exclusiveMinimum: 0, maximum: 10_000 } } },
                { type: "object", additionalProperties: false, required: ["kind", "points"], properties: { kind: { const: "polygon" }, points: { type: "array", minItems: 3, maxItems: 128, items: { type: "array", minItems: 2, maxItems: 2, items: { type: "number", minimum: -10_000, maximum: 10_000 } } } } },
              ],
            },
            holes: { type: "array", maxItems: 128, items: { type: "object", additionalProperties: false, required: ["x", "y", "diameter"], properties: { x: { type: "number", minimum: -10_000, maximum: 10_000 }, y: { type: "number", minimum: -10_000, maximum: 10_000 }, diameter: { type: "number", exclusiveMinimum: 0, maximum: 1_000 } } } },
          },
        },
        evidence: { type: "array", minItems: 1, maxItems: 32, items: { type: "object", additionalProperties: false, required: ["source", "claim"], properties: { source: { type: "string", minLength: 1, maxLength: 512 }, claim: { type: "string", minLength: 1, maxLength: 2_048 } } } },
        assumptions: { type: "array", maxItems: 32, items: { type: "string", minLength: 1, maxLength: 2_048 } },
        unresolvedDecisions: { type: "array", maxItems: 0 },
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
  if (message?.method === "tools/list") return { jsonrpc: "2.0", id, result: { tools: [reviewToolDefinition(), cadToolDefinition()] } };
  if (message?.method === "tools/call") {
    if (message.params?.name === "write_parametric_cad_request") {
      try {
        const result = await writeCadRequest(message.params?.arguments, options);
        return { jsonrpc: "2.0", id, result: { content: [{ type: "text", text: JSON.stringify(result) }], structuredContent: result, isError: false } };
      } catch (error) {
        return { jsonrpc: "2.0", id, result: { isError: true, content: [{ type: "text", text: `Factory CAD request rejected: ${error.message}` }] } };
      }
    }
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
