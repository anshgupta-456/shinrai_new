import assert from "node:assert/strict";
import { mkdtemp, mkdir, readFile, rm, symlink, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { spawnSync } from "node:child_process";
import test from "node:test";

const here = dirname(fileURLToPath(import.meta.url));
const renderer = resolve(here, "../skills/shinrai-drawing-reconstruction/assets/render-review.mjs");
const template = resolve(here, "../skills/shinrai-drawing-reconstruction/assets/template.html");
const ONE_PIXEL_PNG = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=", "base64");
const PAGE_SHA = "sha256:431ced6916a2a21a156e38701afe55bbd7f88969fbbfc56d7fe099d47f265460";
const MODEL_SHA = "sha256:317f480f04bd37917d52310e71ae216a4ee241823612b5835fc8bf8024f3a000";

function baseReviewData() {
  return {
    documentId: "drawing-001",
    title: "Plate <review>",
    locale: "en",
    analysisContract: { runtime: "shinrai-genius", modelAlias: "shinrai-genius", modelArtifactDigest: MODEL_SHA },
    sourceContract: { projectPath: "drawing.pdf", sha256: `sha256:${"a".repeat(64)}`, size: 1 },
    metadata: ["Page 1"],
    pages: [{ label: "Page 1", src: ".factory/pages/drawing-001/page-001.png", raster: { sha256: PAGE_SHA, width: 1, height: 1 } }],
    requirements: [{
      id: "req-1",
      label: "Width",
      verbatim: "50 < 60 & safe </script>",
      normalized: "50 mm",
      confidence: "high",
      provenance: "Page 1, drawing",
      state: "pending",
    }],
    conflicts: [],
    decisions: [],
  };
}

async function withProject(run) {
  const project = await mkdtemp(join(tmpdir(), "shinrai-review-test-"));
  try {
    await mkdir(join(project, ".factory/pages/drawing-001"), { recursive: true });
    await writeFile(join(project, ".factory/pages/drawing-001/page-001.png"), ONE_PIXEL_PNG);
    await run(project);
  } finally {
    await rm(project, { recursive: true, force: true });
  }
}

function render(project, output = "drawing-001-drawing-review.html") {
  return spawnSync(process.execPath, [
    renderer,
    "--data",
    ".factory/review-data.json",
    "--output",
    output,
  ], { cwd: project, encoding: "utf8" });
}

test("renders the trusted interactive template and escapes untrusted drawing text", async () => {
  await withProject(async (project) => {
    await writeFile(join(project, ".factory/review-data.json"), JSON.stringify(baseReviewData()), "utf8");
    const result = render(project);
    assert.equal(result.status, 0, result.stderr);

    const html = await readFile(join(project, "drawing-001-drawing-review.html"), "utf8");
    assert.match(html, /function reviewIsResolved/u);
    assert.match(html, /\/api\/factory\/reviews\/projects\//u);
    assert.match(html, /baseReviewSha256/u);
    assert.match(html, /Save reviewed evidence/u);
    assert.match(html, /failureMessage = payload\.error/u);
    assert.match(html, /Required resolution/u);
    assert.match(html, /control\.readOnly = readOnly \|\| state\.reviewState === "accepted"/u);
    assert.match(html, /index: issueIndices\[kind\]\[index\]/u);
    assert.match(html, /kindOrder = \{ conflict: 0, decision: 1 \}/u);
    assert.match(html, /id: `operator-\$\{crypto\.randomUUID\(\)\}`/u);
    assert.match(html, /confidence: "operator-confirmed"/u);
    assert.match(html, /longitudinal=\[100,540,980,1420,1860,2300\]/u);
    assert.match(html, /centers=\[\(0,-20\),\(0,20\)\]/u);
    assert.match(html, /offsetFromBend=30/u);
    assert.match(html, /dim\(length\)=2400 mm/u);
    assert.match(html, /\\u003creview\\u003e/u);
    assert.match(html, /\\u003c\/script\\u003e/u);
    assert.match(html, /\\u0026/u);
    assert.doesNotMatch(html, /safe <\/script>/u);
    assert.doesNotMatch(html, /\b(?:alert|confirm)\s*\(/u);
    assert.doesNotMatch(html, /confirmAll|applyAllState|operator-confirmation|concept_only/u);
    assert.doesNotMatch(html, /data-add-issue/u);
    assert.match(html, /id="editableBadge">Editable review/u);
    assert.match(html, /id="nonManufacturingBadge">Non-manufacturing/u);
    assert.doesNotMatch(html, />editable_review</u);
    assert.doesNotMatch(html, />non_manufacturing</u);
    assert.match(html, /@media \(max-width: 520px\)[\s\S]*\.topbar \{ align-items: flex-start; flex-direction: column; \}/u);
    assert.match(html, /\.top-status \{ flex-wrap: wrap; width: 100%; \}/u);
    assert.match(html, /\.source-page \{ margin: 0; scroll-margin-top: 82px; \}/u);
    assert.match(html, /@media \(max-width: 520px\)[\s\S]*\.actions \{ align-items: stretch; flex-direction: column; \}/u);
    assert.match(html, /\.action-group \.danger \{ grid-column: 1 \/ -1; \}/u);
    assert.match(html, /data:image\/png;base64,iVBORw0KGgo/u);
    assert.doesNotMatch(html, /\.factory\/pages\/drawing-001\/page-001\.png/u);
    assert.doesNotMatch(html, /window\.location\.replace/u);
    assert.doesNotMatch(html, /https:\/\/shinrai\.shristyverse\.com\/factory\//u);
  });
});

test("raw template redirects to Factory instead of displaying placeholder content", async () => {
  const html = await readFile(template, "utf8");
  assert.match(html, /window\.location\.replace\("https:\/\/shinrai\.shristyverse\.com\/factory\/"\)/u);
});

test("rejects non-pending data when rendering an editable review", async () => {
  await withProject(async (project) => {
    const data = baseReviewData();
    data.requirements[0].state = "confirmed";
    await writeFile(join(project, ".factory/review-data.json"), JSON.stringify(data), "utf8");
    const result = render(project);
    assert.equal(result.status, 1);
    assert.match(result.stderr, /must be pending when an editable review is rendered/u);
  });
});

test("renders a Japanese-only review when Japanese is selected", async () => {
  await withProject(async (project) => {
    const data = baseReviewData();
    data.locale = "ja";
    await writeFile(join(project, ".factory/review-data.json"), JSON.stringify(data), "utf8");
    const result = render(project);
    assert.equal(result.status, 0, result.stderr);

    const html = await readFile(join(project, "drawing-001-drawing-review.html"), "utf8");
    assert.match(html, /SHINRAI 図面レビュー/u);
    assert.match(html, /編集可能な抽出事項/u);
    assert.match(html, /確認済み根拠を保存/u);
    assert.match(html, /解決内容（必須）/u);
    assert.match(html, /「正規化値」には言語に依存しない正確なCAD記法/u);
    assert.match(html, /longitudinal=\[100,540,980,1420,1860,2300\]/u);
    assert.match(html, /centers=\[\(0,-20\),\(0,20\)\]/u);
    assert.match(html, /dim\(length\)=2400 mm/u);
    assert.match(html, /編集可能なレビュー/u);
    assert.match(html, /製造用不可/u);
    assert.doesNotMatch(html, /すべて確認/u);
    assert.match(html, /document\.documentElement\.lang = reviewData\.locale/u);
  });
});

test("rejects an unsupported review locale", async () => {
  await withProject(async (project) => {
    const data = baseReviewData();
    data.locale = "fr";
    await writeFile(join(project, ".factory/review-data.json"), JSON.stringify(data), "utf8");
    const result = render(project);
    assert.equal(result.status, 1);
    assert.match(result.stderr, /locale must be en or ja/u);
  });
});

test("rejects remote source-page URLs and output paths outside the project", async () => {
  await withProject(async (project) => {
    const data = baseReviewData();
    data.pages[0].src = "https://example.com/drawing.png";
    await writeFile(join(project, ".factory/review-data.json"), JSON.stringify(data), "utf8");

    const remoteResult = render(project);
    assert.equal(remoteResult.status, 1);
    assert.match(remoteResult.stderr, /project-relative source image path/u);

    data.pages[0].src = ".factory/pages/drawing-001/page-001.png";
    await writeFile(join(project, ".factory/review-data.json"), JSON.stringify(data), "utf8");
    const escapeResult = render(project, "../escaped-drawing-review.html");
    assert.equal(escapeResult.status, 1);
    assert.match(escapeResult.stderr, /must stay inside the current project/u);
  });
});

test("accepts supported source image formats and rejects missing or non-zero-padded pages", async () => {
  await withProject(async (project) => {
    const data = baseReviewData();
    data.pages[0].src = ".factory/pages/drawing-001/page-1.png";
    await writeFile(join(project, ".factory/review-data.json"), JSON.stringify(data), "utf8");
    const nonPadded = render(project);
    assert.equal(nonPadded.status, 1);
    assert.match(nonPadded.stderr, /page-NNN\.<supported-image>/u);

    await writeFile(join(project, ".factory/pages/drawing-001/page-001.jpg"), "jpeg", "utf8");
    data.pages[0].src = ".factory/pages/drawing-001/page-001.jpg";
    await writeFile(join(project, ".factory/review-data.json"), JSON.stringify(data), "utf8");
    const jpeg = render(project);
    assert.equal(jpeg.status, 1);
    assert.match(jpeg.stderr, /raster digest changed/u);

    data.pages[0].src = ".factory/pages/drawing-001/page-002.png";
    await writeFile(join(project, ".factory/review-data.json"), JSON.stringify(data), "utf8");
    const missing = render(project);
    assert.equal(missing.status, 1);
    assert.match(missing.stderr, /source page does not exist/u);
  });
});

test("rejects a symlinked source page instead of embedding its target", async () => {
  await withProject(async (project) => {
    const pagePath = join(project, ".factory/pages/drawing-001/page-001.png");
    const targetPath = join(project, ".factory/pages/drawing-001/target.png");
    await rm(pagePath);
    await writeFile(targetPath, "target", "utf8");
    await symlink(targetPath, pagePath);
    await writeFile(join(project, ".factory/review-data.json"), JSON.stringify(baseReviewData()), "utf8");

    const result = render(project);
    assert.equal(result.status, 1);
    assert.match(result.stderr, /source page must be a regular project file/u);
  });
});

test("rejects a page reached through a symlinked parent directory", async () => {
  await withProject(async (project) => {
    const outside = await mkdtemp(join(tmpdir(), "shinrai-outside-page-"));
    try {
      await writeFile(join(outside, "page-001.png"), ONE_PIXEL_PNG);
      await rm(join(project, ".factory/pages/drawing-001"), { recursive: true, force: true });
      await symlink(outside, join(project, ".factory/pages/drawing-001"));
      await writeFile(join(project, ".factory/review-data.json"), JSON.stringify(baseReviewData()), "utf8");
      const result = render(project);
      assert.equal(result.status, 1);
      assert.match(result.stderr, /escaped|regular project file|source page/u);
    } finally {
      await rm(outside, { recursive: true, force: true });
    }
  });
});
