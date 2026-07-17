import assert from "node:assert/strict";
import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";

import { handleRequest, runReconstruction, validateToolInput } from "../mcp/factory-review/server.mjs";

test("Factory Review MCP accepts only bounded drawing inputs", () => {
  assert.deepEqual(validateToolInput({ source: "01-source/drawings/sample.pdf", locale: "ja" }), { source: "01-source/drawings/sample.pdf", locale: "ja" });
  for (const source of ["../secret.pdf", "/etc/passwd", "C:\\secret.pdf", "source/../secret.pdf", "source/file.txt"]) {
    assert.throws(() => validateToolInput({ source, locale: "en" }));
  }
  assert.throws(() => validateToolInput({ source: "drawing.pdf", locale: "fr" }), /locale/u);
});

test("Factory Review MCP advertises exactly one typed write operation", async () => {
  const response = await handleRequest({ jsonrpc: "2.0", id: 1, method: "tools/list" });
  assert.equal(response.result.tools.length, 1);
  assert.equal(response.result.tools[0].name, "reconstruct_drawing_review");
  assert.deepEqual(response.result.tools[0].inputSchema.required, ["source", "locale"]);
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
