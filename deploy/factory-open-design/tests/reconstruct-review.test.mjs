import assert from "node:assert/strict";
import { mkdtemp, readFile, realpath, rm, symlink, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { analysisPrompt, buildAnalysisRequest, buildArtifacts, inspectImageBytes, normalizeAnalysisGrammar, pageOutputPath, parseAnalysisJson, readGuardedPage, reportedIssueCount, requireTypedAnalysis, typedGrammarViolations } from "../skills/shinrai-drawing-reconstruction/assets/reconstruct-review.mjs";

const RECTANGULAR_PLATE_FIXTURE = new URL("./fixtures/rectangular-mounting-plate-100x60x3.svg", import.meta.url);
const ONE_PIXEL_PNG = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
  "base64",
);

function pngHeader(width, height) {
  const bytes = Buffer.alloc(33);
  Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]).copy(bytes, 0);
  bytes.writeUInt32BE(13, 8);
  bytes.write("IHDR", 12, "ascii");
  bytes.writeUInt32BE(width, 16);
  bytes.writeUInt32BE(height, 20);
  bytes[24] = 8;
  bytes[25] = 6;
  bytes[26] = 0;
  bytes[27] = 0;
  bytes[28] = 0;
  return bytes;
}

function jpegHeader(width, height) {
  const bytes = Buffer.alloc(21);
  Buffer.from([0xff, 0xd8, 0xff, 0xc0]).copy(bytes, 0);
  bytes.writeUInt16BE(17, 4);
  bytes[6] = 8;
  bytes.writeUInt16BE(height, 7);
  bytes.writeUInt16BE(width, 9);
  bytes[11] = 3;
  return bytes;
}

function webpExtendedHeader(width, height) {
  const bytes = Buffer.alloc(30);
  bytes.write("RIFF", 0, "ascii");
  bytes.writeUInt32LE(22, 4);
  bytes.write("WEBP", 8, "ascii");
  bytes.write("VP8X", 12, "ascii");
  bytes.writeUInt32LE(10, 16);
  const encodedWidth = width - 1;
  const encodedHeight = height - 1;
  bytes[24] = encodedWidth & 0xff;
  bytes[25] = (encodedWidth >> 8) & 0xff;
  bytes[26] = (encodedWidth >> 16) & 0xff;
  bytes[27] = encodedHeight & 0xff;
  bytes[28] = (encodedHeight >> 8) & 0xff;
  bytes[29] = (encodedHeight >> 16) & 0xff;
  return bytes;
}

test("passes the rasterizer its project-relative output contract", () => {
  assert.equal(pageOutputPath("drawing-001"), ".factory/pages/drawing-001");
});

test("keeps the rectangular plate source fixture complete and privacy-safe", async () => {
  const svg = await readFile(RECTANGULAR_PLATE_FIXTURE, "utf8");
  for (const annotation of [
    'width="297mm"',
    'height="210mm"',
    'viewBox="0 0 1122 793"',
    "RECTANGULAR MOUNTING PLATE",
    "ALL DIMENSIONS IN mm",
    "OVERALL WIDTH 100",
    "HEIGHT 60",
    "THICKNESS 3",
    "2X Ø8 THRU",
    "DATUM ORIGIN: PLATE CENTER (0,0)",
    "H1: X=-30, Y=0",
    "H2: X=+30, Y=0",
    "H1: LEFT 20, BOTTOM 30",
    "H2: RIGHT 20, BOTTOM 30",
    "H1 TO H2 PITCH: 60",
    "MATERIAL: ALUMINUM 6061-T6",
    "FINISH: CLEAR ANODIZE",
    "QUANTITY: 1",
  ]) {
    assert.match(svg, new RegExp(annotation.replace(/[.*+?^${}()|[\]\\]/gu, "\\$&"), "u"));
  }

  assert.equal([...svg.matchAll(/<circle\b/gu)].length, 2);
  assert.equal([...svg.matchAll(/2X Ø8 THRU/gu)].length, 1);
  assert.deepEqual(new Set([...svg.matchAll(/#[0-9a-f]{6}/giu)].map(([color]) => color.toLowerCase())), new Set(["#ffffff", "#000000"]));
  assert.doesNotMatch(svg, /customer|client|email|phone|address|drawn\s+by|approved\s+by|signature|project\s+id|date|revision|logo/iu);
  assert.doesNotMatch(svg, /chamfer|radius|thread|tap|tolerance|deburr|roughness/iu);
  assert.doesNotMatch(svg, /<(?:script|image|foreignObject)\b|(?:href|src)=["']https?:\/\//iu);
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

test("keeps Shinrai parsing authoritative instead of the llama response wrapper", () => {
  const messages = [{ role: "user", content: "bounded drawing evidence" }];
  const request = buildAnalysisRequest(messages, 32_768, 2_048);
  assert.deepEqual(request, {
    model: "shinrai-genius",
    messages,
    temperature: 0.1,
    max_tokens: 32_768,
    thinking_budget_tokens: 2_048,
    cache_prompt: false,
  });
  assert.equal("response_format" in request, false);
});

test("binds and validates the intake source contract on the review record", () => {
  const digest = `sha256:${"a".repeat(64)}`;
  const analysis = { title: "drawing", pages: [{ page: 1, summary: "main view", requirements: [], conflicts: [], decisions: [] }] };
  const contract = { projectPath: "01-source/drawings/drawing.pdf", sha256: `sha256:${"c".repeat(64)}`, size: 12345 };
  const artifacts = buildArtifacts({ analysis, sourceName: "drawing.pdf", stem: "drawing", locale: "en", pageNames: ["page-001.png"], modelArtifactDigest: digest, sourceContract: contract });
  assert.deepEqual(artifacts.review.sourceContract, contract);
  assert.throws(() => buildArtifacts({ analysis, sourceName: "drawing.pdf", stem: "drawing", locale: "en", pageNames: ["page-001.png"], sourceContract: { ...contract, projectPath: "/etc/passwd" } }), /source contract is invalid/u);
  assert.throws(() => buildArtifacts({ analysis, sourceName: "drawing.pdf", stem: "drawing", locale: "en", pageNames: ["page-001.png"], sourceContract: { ...contract, projectPath: "../escape.pdf" } }), /source contract is invalid/u);
  assert.throws(() => buildArtifacts({ analysis, sourceName: "drawing.pdf", stem: "drawing", locale: "en", pageNames: ["page-001.png"], sourceContract: { ...contract, sha256: "bad" } }), /source contract is invalid/u);
});

test("records page hashes, dimensions, and the immutable model contract", () => {
  const digest = `sha256:${"a".repeat(64)}`;
  const analysis = { title: "drawing", pages: [{ page: 1, summary: "主図", requirements: [], conflicts: [], decisions: [] }] };
  const evidence = [{ name: "page-001.png", sha256: `sha256:${"b".repeat(64)}`, width: 2200, height: 1600 }];
  const artifacts = buildArtifacts({ analysis, sourceName: "drawing.pdf", stem: "drawing", locale: "ja", pageNames: ["page-001.png"], pageEvidence: evidence, modelArtifactDigest: digest });
  assert.deepEqual(artifacts.review.analysisContract, { runtime: "shinrai-genius", modelAlias: "shinrai-genius", modelArtifactDigest: digest });
  assert.deepEqual(artifacts.review.pages[0].raster, { sha256: evidence[0].sha256, width: 2200, height: 1600 });
  assert.match(artifacts.ledger, new RegExp(evidence[0].sha256, "u"));
});

test("bounds decoded image dimensions before a page reaches the model", () => {
  assert.deepEqual(inspectImageBytes(ONE_PIXEL_PNG, ".png"), { width: 1, height: 1, pixels: 1, decodedBytes: 3 });
  assert.deepEqual(inspectImageBytes(jpegHeader(1200, 800), ".jpg"), { width: 1200, height: 800, pixels: 960_000, decodedBytes: 2_880_000 });
  assert.deepEqual(inspectImageBytes(webpExtendedHeader(1400, 900), ".webp"), { width: 1400, height: 900, pixels: 1_260_000, decodedBytes: 5_040_000 });
  assert.throws(() => inspectImageBytes(pngHeader(6001, 100), ".png"), /edge exceeds 6000 pixels/u);
  assert.throws(() => inspectImageBytes(pngHeader(0, 100), ".png"), /invalid pixel dimensions/u);
  assert.throws(() => inspectImageBytes(Buffer.from("not-an-image"), ".png"), /PNG page header is invalid/u);
  const truncatedWebp = webpExtendedHeader(100, 100);
  truncatedWebp.writeUInt32LE(40, 4);
  assert.throws(() => inspectImageBytes(truncatedWebp, ".webp"), /invalid RIFF length/u);
});

test("opens staged pages without following links and binds the opened inode", async (t) => {
  const directory = await mkdtemp(join(tmpdir(), "shinrai-page-guard-"));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const canonicalDirectory = await realpath(directory);
  const page = join(directory, "page-001.png");
  await writeFile(page, ONE_PIXEL_PNG);
  const inspected = await readGuardedPage(page, ".png", canonicalDirectory);
  assert.equal(inspected.width, 1);
  assert.match(inspected.sha256, /^sha256:[a-f0-9]{64}$/u);

  const linked = join(directory, "page-002.png");
  await symlink(page, linked);
  await assert.rejects(() => readGuardedPage(linked, ".png", canonicalDirectory), /regular file inside the staged page directory/u);
});

test("uses natural EN or JA analysis language while preserving verbatim glyphs", () => {
  assert.match(analysisPrompt("drawing.pdf", 1, "en"), /natural English with spaces between English words/u);
  assert.match(analysisPrompt("drawing.pdf", 1, "ja"), /natural Japanese/u);
  assert.match(analysisPrompt("drawing.pdf", 1, "ja"), /visible source glyph exactly in verbatim/u);
});

test("binds pages entries to supplied images so multi-part sheets stay one page record", () => {
  for (const locale of ["en", "ja"]) {
    const prompt = analysisPrompt("drawing.pdf", 1, locale);
    assert.match(prompt, /The pages array maps one entry to one source page only\./u);
    assert.match(prompt, /Never create additional pages entries for detail crops, parts, views, tables, or sections/u);
    assert.match(prompt, /record them all as separate requirements inside that single page entry/u);
    assert.match(prompt, /individual requirements inside the page record for the image where they appear/u);
    assert.match(prompt, /four overlapping DETAIL CROP images of that same page/u);
    assert.match(prompt, /L-shaped end view with two long orthographic face views proves a formed angle\/channel/u);
  }
});

test("teaches the machine-parsed typed CAD grammar inside the analysis prompt", () => {
  for (const locale of ["en", "ja"]) {
    const prompt = analysisPrompt("drawing.pdf", 1, locale);
    assert.match(prompt, /dim\(length\)=2400 mm/u);
    assert.match(prompt, /length, legA, legB, thickness, depth, outer\.width, outer\.height/u);
    assert.match(prompt, /face=top; count=6; diameter=12; longitudinal=\[100,540,980,1420,1860,2300\]; offsetFromBend=30/u);
    assert.match(prompt, /face=unspecified; count=2; diameter=6\.5; centers=\[\(7,7\),\(7,65\)\]/u);
    assert.match(prompt, /never invent numbers or placeholder letters/u);
    assert.match(prompt, /recompute the chain carefully counting every repeated pitch segment/u);
    assert.match(prompt, /legA is the printed overall span of the top\/horizontal face/u);
    assert.match(prompt, /offsetFromBend is the transverse hole-center distance/u);
    assert.match(prompt, /vertical 80 overall with 60 \+ 20 means legB=80/u);
    assert.match(prompt, /top\/horizontal 40 overall with 30 \+ 10 means legA=40/u);
    assert.match(prompt, /a U-channel requires three faces and two bends/u);
  }
});

test("detects typed-grammar violations for bounded format-only self-correction", () => {
  const typedPage = {
    page: 1,
    requirements: [
      { label: "material", verbatim: "ALUMINUM 6061-T6", normalized: "ALUMINUM 6061-T6" },
      { label: "length", verbatim: "2400", normalized: "dim(length)=2400 mm" },
      { label: "top profile leg", verbatim: "40", normalized: "dim(legA)=40 mm" },
      { label: "vertical profile leg", verbatim: "80", normalized: "dim(legB)=80 mm" },
      { label: "thickness", verbatim: "6t", normalized: "dim(thickness)=6 mm" },
      { label: "hole pattern", verbatim: "6-φ12", normalized: "face=top; count=6; diameter=12; longitudinal=[100,540,980,1420,1860,2300]; offsetFromBend=30" },
      { label: "holes", verbatim: "2×φ6.5", normalized: "face=unspecified; count=2; diameter=6.5; centers=[(7,7),(7,65)]" },
    ],
  };
  assert.deepEqual(typedGrammarViolations({ pages: [typedPage] }, 1), []);
  for (const shorthand of ["M2.2", "R20", "C1"]) {
    const shorthandViolations = typedGrammarViolations({
      pages: [{ page: 1, requirements: [{ label: "callout", verbatim: shorthand, normalized: shorthand }] }],
    }, 1);
    assert.equal(shorthandViolations.length, 1);
    assert.match(shorthandViolations[0], /"callout".*not one complete typed clause/u);
  }
  const splitPages = typedGrammarViolations({ pages: [typedPage, typedPage] }, 1);
  assert.equal(splitPages.length, 1);
  assert.match(splitPages[0], /exactly 1 entries/u);
  const untyped = typedGrammarViolations({
    pages: [{ page: 1, requirements: [
      { label: "thickness", verbatim: "t6", normalized: "6 mm" },
      { label: "hole pattern", verbatim: "6-φ12", normalized: "face=top; count=6; diameter=12" },
    ] }],
  }, 1);
  assert.equal(untyped.length, 2);
  assert.match(untyped[0], /"thickness".*not one complete typed clause/u);
  assert.match(untyped[1], /"hole pattern"/u);
  const placeholders = typedGrammarViolations({
    pages: [{ page: 1, requirements: [], decisions: ["unresolved operator decision"], conflicts: ["string"] }],
    unresolvedDecisions: ["Unresolved operator decision"],
  }, 1);
  assert.equal(placeholders.length, 3);
  for (const violation of placeholders) assert.match(violation, /placeholder text copied from the schema example/u);
  const inventedReference = typedGrammarViolations({
    pages: [{ page: 1, requirements: [{ label: "dimension", verbatim: "58", normalized: "dim(height_between_holes)=58 mm" }] }],
  }, 1);
  assert.equal(inventedReference.length, 1);
  assert.match(inventedReference[0], /not one complete typed clause/u);
  assert.throws(
    () => requireTypedAnalysis({ pages: [{ page: 1, requirements: [{ label: "thickness", verbatim: "t6", normalized: "6 mm" }] }] }, 1),
    /exhausted typed CAD grammar correction.*thickness/u,
  );
  assert.equal(requireTypedAnalysis({ pages: [typedPage] }, 1).pages[0], typedPage);
});

test("rejects semantically invalid formed-profile dimensions and hole coordinates", () => {
  const violations = typedGrammarViolations({
    pages: [{
      page: 1,
      requirements: [
        { label: "length", verbatim: "2400", normalized: "dim(length)=2400 mm" },
        { label: "hole center offset", verbatim: "60", normalized: "dim(legA)=60 mm" },
        { label: "hole center offset", verbatim: "20", normalized: "dim(legB)=20 mm" },
        { label: "thickness", verbatim: "6t", normalized: "dim(thickness)=6 mm" },
        { label: "pitch", verbatim: "440", normalized: "dim(outer.width)=440 mm" },
        { label: "top holes", verbatim: "5φ x 6", normalized: "face=top; count=6; diameter=5; longitudinal=[100,540,980,1420,1860,2300]; offsetFromBend=100" },
        { label: "vertical holes", verbatim: "12φ x 6", normalized: "face=vertical; count=6; diameter=12; longitudinal=[100,540,980,1420,1860,2300]; offsetFromBend=100" },
      ],
    }],
  }, 1);
  assert.ok(violations.some((item) => /formed angle\/channel.*dim\(outer\.width\)/u.test(item)));
  assert.ok(violations.some((item) => /top offsetFromBend=100.*top\/horizontal legA.*\(60 mm\)/u.test(item)));
  assert.ok(violations.some((item) => /vertical offsetFromBend=100.*vertical legB.*\(20 mm\)/u.test(item)));

  const valid = {
    pages: [{
      page: 1,
      requirements: [
        { label: "length", verbatim: "2400", normalized: "dim(length)=2400 mm" },
        { label: "top profile leg", verbatim: "40", normalized: "dim(legA)=40 mm" },
        { label: "vertical profile leg", verbatim: "80", normalized: "dim(legB)=80 mm" },
        { label: "thickness", verbatim: "6t", normalized: "dim(thickness)=6 mm" },
        { label: "top holes", verbatim: "5φ x 6", normalized: "face=top; count=6; diameter=5; longitudinal=[100,540,980,1420,1860,2300]; offsetFromBend=30" },
        { label: "vertical holes", verbatim: "12φ x 6", normalized: "face=vertical; count=6; diameter=12; longitudinal=[100,540,980,1420,1860,2300]; offsetFromBend=60" },
      ],
    }],
  };
  assert.deepEqual(typedGrammarViolations(valid, 1), []);
});

test("normalizes flat-plate hole face tokens and detects grammar defects", () => {
  const analysis = normalizeAnalysisGrammar({
    pages: [{
      page: 1,
      requirements: [
        { label: "hole pattern", normalized: "face=top; count=2; diameter=2.2; centers=[(4,7),(13.5,7)]" },
        { label: "part", normalized: "2-M2.2" },
        { label: "pitch", normalized: "dim(outer.height)=58 mm" },
        { label: "plate height", normalized: "dim(outer.height)=72 mm" },
      ],
      decisions: ["unresolved operator decision"],
    }],
  });
  assert.match(analysis.pages[0].requirements[0].normalized, /face=unspecified/u);
  assert.equal(analysis.pages[0].decisions.length, 0);
  const violations = typedGrammarViolations(analysis, 1);
  assert.ok(violations.some((item) => /hole-count notation/u.test(item)));
  assert.ok(violations.some((item) => /hole pitch or spacing as dim/u.test(item)));
  assert.ok(violations.some((item) => /conflicting dim\(outer\.height\)/u.test(item)));
  const proseHole = typedGrammarViolations({
    pages: [{ page: 1, requirements: [{ label: "hole", normalized: "2 holes, diameter 2.2" }] }],
  }, 1);
  assert.equal(proseHole.length, 1);
  assert.match(proseHole[0], /face=unspecified/u);
  const partialHole = typedGrammarViolations({
    pages: [{ page: 1, requirements: [{ label: "hole", normalized: "count=2; diameter=2.2; type=M2.2" }] }],
  }, 1);
  assert.equal(partialHole.length, 1);
  assert.match(partialHole[0], /face=unspecified/u);
});

test("counts reported conflicts and decisions for the bounded evidence recheck", () => {
  assert.equal(reportedIssueCount({ pages: [{ page: 1 }] }), 0);
  assert.equal(reportedIssueCount({
    pages: [{ page: 1, conflicts: ["width chain 44 vs 45"], decisions: [" ", "operator must pick a datum"] }],
    globalConflicts: ["sheet vs table"],
    unresolvedDecisions: [],
  }), 3);
});

test("rejects missing, duplicate, or invalid page evidence", () => {
  assert.throws(() => buildArtifacts({ analysis: { pages: [] }, sourceName: "x.pdf", stem: "x", locale: "en", pageNames: ["page-001.png"] }), /exactly 1 ordered page records/u);
  assert.throws(() => buildArtifacts({ analysis: { pages: [{ page: 1 }, { page: 1 }] }, sourceName: "x.pdf", stem: "x", locale: "en", pageNames: ["page-001.png", "page-002.png"] }), /duplicate or invalid page numbering/u);
  assert.throws(() => parseAnalysisJson("not json"), /did not return a JSON object/u);
  assert.throws(() => buildArtifacts({ analysis: { pages: [{ page: 1 }] }, sourceName: "x.pdf", stem: "x", locale: "en", pageNames: ["page-001.png"], pageEvidence: [], modelArtifactDigest: "bad" }), /model artifact digest is invalid/u);
});
