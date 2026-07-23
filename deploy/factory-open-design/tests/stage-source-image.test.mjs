import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtemp, readFile, readdir, rm, symlink, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";

const here = dirname(fileURLToPath(import.meta.url));
const stager = resolve(here, "../skills/shinrai-drawing-reconstruction/assets/stage-source-image.mjs");
const ONE_PIXEL_PNG = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
  "base64",
);

function run(project, ...args) {
  return spawnSync(process.execPath, [stager, ...args], { cwd: project, encoding: "utf8" });
}

test("stages a validated image as deterministic page 1", async (t) => {
  const project = await mkdtemp(join(tmpdir(), "shinrai-image-test-"));
  t.after(() => rm(project, { recursive: true, force: true }));
  await writeFile(join(project, "sketch.png"), ONE_PIXEL_PNG);

  const result = run(project, "sketch.png", ".factory/pages/sketch");
  assert.equal(result.status, 0, result.stderr);
  assert.deepEqual(await readdir(join(project, ".factory/pages/sketch")), ["page-001.png"]);
  assert.deepEqual(await readFile(join(project, ".factory/pages/sketch/page-001.png")), ONE_PIXEL_PNG);
  assert.deepEqual(JSON.parse(result.stdout).pages, ["page-001.png"]);
});

test("rejects traversal, symbolic files, and extension spoofing", async (t) => {
  const project = await mkdtemp(join(tmpdir(), "shinrai-image-guard-"));
  t.after(() => rm(project, { recursive: true, force: true }));
  const source = join(project, "sketch.png");
  await writeFile(source, ONE_PIXEL_PNG);

  const traversal = run(project, "sketch.png", "../pages/sketch");
  assert.equal(traversal.status, 1);
  assert.match(traversal.stderr, /output must be exactly/u);

  await symlink(source, join(project, "linked.png"));
  const linked = run(project, "linked.png", ".factory/pages/linked");
  assert.equal(linked.status, 1);
  assert.match(linked.stderr, /regular, non-symbolic/u);

  await writeFile(join(project, "fake.png"), "<html>not an image</html>", "utf8");
  const spoofed = run(project, "fake.png", ".factory/pages/fake");
  assert.equal(spoofed.status, 1);
  assert.match(spoofed.stderr, /signature does not match/u);
});
