import assert from "node:assert/strict";
import test from "node:test";
import { buildArtifacts, pageOutputPath, parseAnalysisJson } from "../skills/shinrai-drawing-reconstruction/assets/reconstruct-review.mjs";

test("passes the rasterizer its project-relative output contract", () => {
  assert.equal(pageOutputPath("drawing-001"), ".factory/pages/drawing-001");
});

test("parses genius JSON and builds ordered evidence artifacts", () => {
  const analysis = parseAnalysisJson(`result {"title":"ベース板","metadata":["SUS 2B"],"pages":[{"page":1,"summary":"主図","requirements":[{"label":"板厚","verbatim":"t3","normalized":"3 mm","confidence":"high","region":"材料注記"}],"conflicts":[],"decisions":[]},{"page":2,"summary":"詳細図","requirements":[{"label":"数量","verbatim":"× 1枚","normalized":"1 piece","confidence":"medium","region":"右下"}],"conflicts":["穴数が不鮮明"],"decisions":["穴数を確認"]}],"globalConflicts":[],"unresolvedDecisions":[]} done`);
  const artifacts = buildArtifacts({ analysis, sourceName: "drawing.pdf", stem: "drawing", locale: "ja", pageNames: ["page-001.png", "page-002.png"] });
  assert.equal(artifacts.review.requirements.length, 2);
  assert.equal(artifacts.review.requirements[0].verbatim, "t3");
  assert.equal(artifacts.review.requirements[1].normalized, "1 piece");
  assert.deepEqual(artifacts.review.pages.map((page) => page.src), [".factory/pages/drawing/page-001.png", ".factory/pages/drawing/page-002.png"]);
  assert.match(artifacts.ledger, /Pages inspected in order: 2/u);
  assert.deepEqual(artifacts.review.conflicts, ["Page 2: 穴数が不鮮明"]);
  assert.deepEqual(artifacts.review.decisions, ["Page 2: 穴数を確認"]);
});

test("rejects missing, duplicate, or invalid page evidence", () => {
  assert.throws(() => buildArtifacts({ analysis: { pages: [] }, sourceName: "x.pdf", stem: "x", locale: "en", pageNames: ["page-001.png"] }), /exactly 1 ordered page records/u);
  assert.throws(() => buildArtifacts({ analysis: { pages: [{ page: 1 }, { page: 1 }] }, sourceName: "x.pdf", stem: "x", locale: "en", pageNames: ["page-001.png", "page-002.png"] }), /duplicate or invalid page numbering/u);
  assert.throws(() => parseAnalysisJson("not json"), /did not return a JSON object/u);
});
