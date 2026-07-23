import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import { mkdtemp, readdir, readFile, rm, symlink, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";

const here = dirname(fileURLToPath(import.meta.url));
const rasterizer = resolve(here, "../skills/shinrai-drawing-reconstruction/assets/rasterize-pdf.mjs");

function makePdf(pageCount) {
  const objects = [];
  const pageIds = [];
  let nextId = 3;
  for (let page = 1; page <= pageCount; page += 1) {
    const pageId = nextId;
    const streamId = nextId + 1;
    nextId += 2;
    pageIds.push(`${pageId} 0 R`);
    const stream = `BT /F1 18 Tf 72 720 Td (Page ${page}) Tj ET`;
    objects[pageId] = `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> >> >> /Contents ${streamId} 0 R >>`;
    objects[streamId] = `<< /Length ${Buffer.byteLength(stream)} >>\nstream\n${stream}\nendstream`;
  }
  objects[1] = "<< /Type /Catalog /Pages 2 0 R >>";
  objects[2] = `<< /Type /Pages /Kids [${pageIds.join(" ")}] /Count ${pageCount} >>`;

  let pdf = "%PDF-1.4\n";
  const offsets = [0];
  for (let id = 1; id < objects.length; id += 1) {
    offsets[id] = Buffer.byteLength(pdf);
    pdf += `${id} 0 obj\n${objects[id]}\nendobj\n`;
  }
  const xref = Buffer.byteLength(pdf);
  pdf += `xref\n0 ${objects.length}\n0000000000 65535 f \n`;
  for (let id = 1; id < objects.length; id += 1) {
    pdf += `${String(offsets[id]).padStart(10, "0")} 00000 n \n`;
  }
  pdf += `trailer\n<< /Size ${objects.length} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
  return pdf;
}

function run(project, ...args) {
  return spawnSync(process.execPath, [rasterizer, ...args], {
    cwd: project,
    encoding: "utf8",
  });
}

test("creates complete deterministic zero-padded page rasters", async (t) => {
  execFileSync("pdfinfo", ["-v"], { stdio: "ignore" });
  execFileSync("pdftoppm", ["-v"], { stdio: "ignore" });
  const project = await mkdtemp(join(tmpdir(), "shinrai-raster-test-"));
  t.after(() => rm(project, { recursive: true, force: true }));
  await writeFile(join(project, "drawing.pdf"), makePdf(2), "binary");

  const first = run(project, "drawing.pdf", ".factory/pages/drawing");
  assert.equal(first.status, 0, first.stderr);
  assert.deepEqual(
    (await readdir(join(project, ".factory/pages/drawing"))).sort(),
    [
      "detail-page-001-tile-1.png", "detail-page-001-tile-2.png",
      "detail-page-001-tile-3.png", "detail-page-001-tile-4.png",
      "detail-page-002-tile-1.png", "detail-page-002-tile-2.png",
      "detail-page-002-tile-3.png", "detail-page-002-tile-4.png",
      "page-001.png", "page-002.png",
    ],
  );
  const payload = JSON.parse(first.stdout);
  assert.equal(payload.pageCount, 2);
  assert.deepEqual(payload.pages, ["page-001.png", "page-002.png"]);
  assert.equal(payload.detail.length, 8);
  assert.deepEqual(payload.detail.map(({ page, region }) => [page, region]), [
    [1, "top-left"], [1, "top-right"], [1, "bottom-left"], [1, "bottom-right"],
    [2, "top-left"], [2, "top-right"], [2, "bottom-left"], [2, "bottom-right"],
  ]);

  const before = await readFile(join(project, ".factory/pages/drawing/page-001.png"));
  const second = run(project, "drawing.pdf", ".factory/pages/drawing");
  assert.equal(second.status, 0, second.stderr);
  const after = await readFile(join(project, ".factory/pages/drawing/page-001.png"));
  assert.deepEqual(after, before);
});

test("rejects traversal and symbolic source files", async (t) => {
  const project = await mkdtemp(join(tmpdir(), "shinrai-raster-guard-"));
  t.after(() => rm(project, { recursive: true, force: true }));
  const source = join(project, "drawing.pdf");
  await writeFile(source, makePdf(1), "binary");

  const traversal = run(project, "drawing.pdf", "../pages/drawing");
  assert.equal(traversal.status, 1);
  assert.match(traversal.stderr, /output must be exactly/u);

  await symlink(source, join(project, "linked.pdf"));
  const linked = run(project, "linked.pdf", ".factory/pages/linked");
  assert.equal(linked.status, 1);
  assert.match(linked.stderr, /regular, non-symbolic/u);
});

test("rejects PDFs beyond the reviewer page boundary before rasterization", async (t) => {
  execFileSync("pdfinfo", ["-v"], { stdio: "ignore" });
  const project = await mkdtemp(join(tmpdir(), "shinrai-raster-pages-"));
  t.after(() => rm(project, { recursive: true, force: true }));
  await writeFile(join(project, "drawing.pdf"), makePdf(21), "binary");

  const result = run(project, "drawing.pdf", ".factory/pages/drawing");
  assert.equal(result.status, 1);
  assert.match(result.stderr, /page count must be between 1 and 20/u);
});
