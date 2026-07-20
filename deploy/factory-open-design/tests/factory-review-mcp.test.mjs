import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { mkdtempSync, mkdirSync, readFileSync, rmSync, statSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";

import { handleRequest, runReconstruction, validateCadRequest, validateToolInput, writeCadRequest } from "../mcp/factory-review/server.mjs";

function cadRequest(overrides = {}) {
  return {
    schemaVersion: 1,
    units: "mm",
    partName: "軸受ホルダーベース",
    geometry: {
      kind: "sketch_extrude_v1",
      depth: 3,
      outer: { kind: "rectangle", width: 16, height: 72 },
      holes: [{ x: 0, y: -29, diameter: 6.5 }, { x: 0, y: 29, diameter: 6.5 }],
    },
    evidence: [{ source: "Page 1, visible dimension callouts", claim: "16 x 72 x 3.0 mm, 2 x dia 6.5 holes at 58 mm pitch" }],
    assumptions: ["Visible symmetric pattern represented at y = +/- 58/2; derived end offset is 7 mm."],
    unresolvedDecisions: [],
    ...overrides,
  };
}

function canonical(value) {
  if (Array.isArray(value)) return `[${value.map(canonical).join(",")}]`;
  if (value && typeof value === "object") {
    return `{${Object.entries(value)
      .sort(([left], [right]) => left.localeCompare(right))
      .map(([key, item]) => `${JSON.stringify(key)}:${canonical(item)}`).join(",")}}`;
  }
  return JSON.stringify(value);
}

test("Factory Review MCP accepts only bounded drawing inputs", () => {
  assert.deepEqual(validateToolInput({ source: "01-source/drawings/sample.pdf", locale: "ja" }), { source: "01-source/drawings/sample.pdf", locale: "ja" });
  for (const source of ["../secret.pdf", "/etc/passwd", "C:\\secret.pdf", "source/../secret.pdf", "source/file.txt"]) {
    assert.throws(() => validateToolInput({ source, locale: "en" }));
  }
  assert.throws(() => validateToolInput({ source: "drawing.pdf", locale: "fr" }), /locale/u);
});

test("Factory Review MCP advertises exactly two typed write operations", async () => {
  const response = await handleRequest({ jsonrpc: "2.0", id: 1, method: "tools/list" });
  assert.equal(response.result.tools.length, 2);
  assert.equal(response.result.tools[0].name, "reconstruct_drawing_review");
  assert.deepEqual(response.result.tools[0].inputSchema.required, ["source", "locale"]);
  assert.equal(response.result.tools[1].name, "write_parametric_cad_request");
  assert.deepEqual(response.result.tools[1].inputSchema.required, [
    "schemaVersion", "units", "partName", "geometry", "evidence", "assumptions", "unresolvedDecisions",
  ]);
});

test("Factory CAD writer validates the exact bounded request contract", () => {
  const result = validateCadRequest(cadRequest());
  assert.equal(result.value.geometry.outer.width, 16);
  assert.match(result.encoded, /軸受ホルダーベース/u);

  assert.throws(() => validateCadRequest(cadRequest({ status: "ready" })), /unsupported fields/u);
  assert.throws(() => validateCadRequest(cadRequest({ unresolvedDecisions: ["hole centres"] })), /empty array/u);
  assert.throws(() => validateCadRequest(cadRequest({ evidence: [] })), /1\.\.32/u);
  assert.throws(() => validateCadRequest(cadRequest({ geometry: { ...cadRequest().geometry, outer: { kind: "rectangle", width: 0, height: 72 } } })), /finite supported number/u);
  assert.throws(() => validateCadRequest(cadRequest({ geometry: { ...cadRequest().geometry, holes: [{ x: 99, y: 0, diameter: 6.5 }] } })), /does not fit inside/u);
  assert.throws(() => validateCadRequest(cadRequest({ geometry: { ...cadRequest().geometry, holes: [{ x: 6, y: 0, diameter: 6.5 }] } })), /does not fit inside/u);
  assert.throws(() => validateCadRequest(cadRequest({
    geometry: { ...cadRequest().geometry, holes: [] },
    assumptions: ["The two visible 6.5 mm holes are intentionally excluded because their centres are unresolved."],
  })), /visible holes cannot be excluded/u);
});

test("Factory CAD writer rejects non-simple profiles, edge-clipping circles, and colliding holes", () => {
  const baseGeometry = { ...cadRequest().geometry, outer: { kind: "rectangle", width: 100, height: 60 }, holes: [] };

  assert.throws(() => validateCadRequest(cadRequest({
    geometry: {
      ...baseGeometry,
      outer: { kind: "polygon", points: [[-10, -10], [10, 10], [-10, 10], [10, -10]] },
    },
  })), /simple and non-self-intersecting/u);
  assert.throws(() => validateCadRequest(cadRequest({
    geometry: {
      ...baseGeometry,
      outer: { kind: "polygon", points: [[-10, -10], [10, -10], [10, -10], [10, 10], [-10, 10]] },
    },
  })), /simple and non-self-intersecting/u);
  assert.throws(() => validateCadRequest(cadRequest({
    geometry: { ...baseGeometry, holes: [{ x: 48, y: 0, diameter: 8 }] },
  })), /does not fit inside/u);
  assert.throws(() => validateCadRequest(cadRequest({
    geometry: { ...baseGeometry, holes: [{ x: 0, y: 0, diameter: 10 }, { x: 8, y: 0, diameter: 10 }] },
  })), /overlaps another hole/u);
  assert.throws(() => validateCadRequest(cadRequest({
    geometry: { ...baseGeometry, holes: [{ x: -5, y: 0, diameter: 10 }, { x: 5, y: 0, diameter: 10 }] },
  })), /overlaps another hole/u);
});

test("Factory CAD writer atomically writes only the fixed project-local path", async (t) => {
  const root = mkdtempSync(join(tmpdir(), "shinrai-factory-cad-mcp-"));
  const projects = join(root, "projects");
  const project = join(projects, "factory-test-project");
  mkdirSync(join(project, ".factory"), { recursive: true });
  t.after(() => rmSync(root, { recursive: true, force: true }));

  const result = await writeCadRequest(cadRequest(), {
    cwd: project,
    env: { ...process.env, SHINRAI_FACTORY_MCP_PROJECT_ROOTS: projects },
  });
  const target = join(project, ".factory", "cad-request.json");
  const persisted = JSON.parse(readFileSync(target, "utf8"));
  assert.equal(result.status, "cad_request_ready");
  assert.equal(result.manufacturing, false);
  assert.equal(result.path, ".factory/cad-request.json");
  assert.equal(result.attribution, "Built by Shinrai");
  assert.deepEqual(persisted, cadRequest());
  assert.equal(result.requestSha256, createHash("sha256").update(canonical(persisted)).digest("hex"));
  assert.equal(statSync(target).mode & 0o777, 0o600);
});

test("Factory CAD writer rejects project escape and symlinked artifact directories", async (t) => {
  const root = mkdtempSync(join(tmpdir(), "shinrai-factory-cad-boundary-"));
  const projects = join(root, "projects");
  const project = join(projects, "factory-test-project");
  const outside = join(root, "outside");
  mkdirSync(project, { recursive: true });
  mkdirSync(join(outside, ".factory"), { recursive: true });
  symlinkSync(join(outside, ".factory"), join(project, ".factory"));
  t.after(() => rmSync(root, { recursive: true, force: true }));

  await assert.rejects(
    writeCadRequest(cadRequest(), { cwd: project, env: { ...process.env, SHINRAI_FACTORY_MCP_PROJECT_ROOTS: projects } }),
    /regular project-local directory/u,
  );
  await assert.rejects(
    writeCadRequest(cadRequest(), { cwd: outside, env: { ...process.env, SHINRAI_FACTORY_MCP_PROJECT_ROOTS: projects } }),
    /product-local project/u,
  );
});

test("Factory CAD MCP returns a bounded result and rejects invalid fields as a tool error", async (t) => {
  const root = mkdtempSync(join(tmpdir(), "shinrai-factory-cad-call-"));
  const projects = join(root, "projects");
  const project = join(projects, "factory-test-project");
  mkdirSync(join(project, ".factory"), { recursive: true });
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const options = { cwd: project, env: { ...process.env, SHINRAI_FACTORY_MCP_PROJECT_ROOTS: projects } };

  const accepted = await handleRequest({
    jsonrpc: "2.0", id: 9, method: "tools/call", params: { name: "write_parametric_cad_request", arguments: cadRequest() },
  }, options);
  assert.equal(accepted.result.isError, false);
  assert.equal(accepted.result.structuredContent.status, "cad_request_ready");
  assert.doesNotMatch(accepted.result.content[0].text, /absolute|temporary|prompt/iu);

  const rejected = await handleRequest({
    jsonrpc: "2.0", id: 10, method: "tools/call", params: { name: "write_parametric_cad_request", arguments: cadRequest({ status: "ready" }) },
  }, options);
  assert.equal(rejected.result.isError, true);
  assert.match(rejected.result.content[0].text, /^Factory CAD request rejected:/u);
});

test("Factory Review MCP invokes only the immutable runner with fixed arguments", async (t) => {
  const root = mkdtempSync(join(tmpdir(), "shinrai-factory-mcp-"));
  const projects = join(root, "projects");
  const project = join(projects, "factory-test-project");
  const runnerRoot = join(root, "runner");
  const runner = join(runnerRoot, "reconstruct-review.mjs");
  mkdirSync(join(project, "01-source", "drawings"), { recursive: true });
  mkdirSync(runnerRoot, { recursive: true });
  writeFileSync(join(project, "01-source", "drawings", "sample.pdf"), "source");
  writeFileSync(runner, `process.stdout.write(JSON.stringify({status:"editable_review",manufacturing:false,pages:1,requirements:2,artifact:"sample-drawing-review.html",argv:process.argv.slice(2)})+"\\n");\n`);
  t.after(() => rmSync(root, { recursive: true, force: true }));

  const result = await runReconstruction(
    { source: "01-source/drawings/sample.pdf", locale: "en" },
    { cwd: project, runner, runnerRoot, env: { ...process.env, SHINRAI_FACTORY_MCP_PROJECT_ROOTS: projects } },
  );
  assert.equal(result.status, "editable_review");
  assert.equal(result.manufacturing, false);
  assert.equal(result.attribution, "Built by Shinrai");
  assert.deepEqual(result.argv, ["--source", "01-source/drawings/sample.pdf", "--locale", "en"]);
});

test("Factory Review MCP fails closed outside its product-local project root", async (t) => {
  const root = mkdtempSync(join(tmpdir(), "shinrai-factory-mcp-outside-"));
  const projects = join(root, "projects");
  const outside = join(root, "outside");
  const runnerRoot = join(root, "runner");
  mkdirSync(projects, { recursive: true });
  mkdirSync(outside, { recursive: true });
  mkdirSync(runnerRoot, { recursive: true });
  writeFileSync(join(outside, "sample.pdf"), "source");
  writeFileSync(join(runnerRoot, "reconstruct-review.mjs"), "process.exit(0);\n");
  t.after(() => rmSync(root, { recursive: true, force: true }));
  await assert.rejects(
    runReconstruction(
      { source: "sample.pdf", locale: "en" },
      { cwd: outside, runner: join(runnerRoot, "reconstruct-review.mjs"), runnerRoot, env: { ...process.env, SHINRAI_FACTORY_MCP_PROJECT_ROOTS: projects } },
    ),
    /product-local project/u,
  );
});

test("Factory Review MCP keeps invalid requests as tool errors", async () => {
  const response = await handleRequest({
    jsonrpc: "2.0",
    id: 7,
    method: "tools/call",
    params: { name: "reconstruct_drawing_review", arguments: { source: "../secret.pdf", locale: "en" } },
  });
  assert.equal(response.result.isError, true);
  assert.match(response.result.content[0].text, /^Factory review request rejected:/u);
});

test("Factory Review MCP returns a bounded retryable result when Genius output is incomplete", async (t) => {
  const root = mkdtempSync(join(tmpdir(), "shinrai-factory-mcp-incomplete-"));
  const projects = join(root, "projects");
  const project = join(projects, "factory-test-project");
  const runnerRoot = join(root, "runner");
  const runner = join(runnerRoot, "reconstruct-review.mjs");
  mkdirSync(project, { recursive: true });
  mkdirSync(runnerRoot, { recursive: true });
  writeFileSync(join(project, "sample.pdf"), "source");
  writeFileSync(runner, `process.stderr.write("[shinrai-review-reconstruction] Factory genius exhausted its analysis budget before completing source JSON\\n"); process.exit(1);\n`);
  t.after(() => rmSync(root, { recursive: true, force: true }));

  const response = await handleRequest({
    jsonrpc: "2.0",
    id: 8,
    method: "tools/call",
    params: { name: "reconstruct_drawing_review", arguments: { source: "sample.pdf", locale: "en" } },
  }, { cwd: project, runner, runnerRoot, env: { ...process.env, SHINRAI_FACTORY_MCP_PROJECT_ROOTS: projects } });

  assert.equal(response.result.isError, false);
  assert.deepEqual(response.result.structuredContent, {
    status: "blocked",
    manufacturing: false,
    attribution: "Built by Shinrai",
    code: "SHINRAI_GENIUS_OUTPUT_INCOMPLETE",
    retryable: true,
    message: "Shinrai Genius did not finish the required source record. Retry once with the same drawing.",
  });
  assert.doesNotMatch(response.result.content[0].text, /stderr|Command failed|tool_output_error/iu);
});
