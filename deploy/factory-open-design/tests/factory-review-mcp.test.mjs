import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { mkdtempSync, mkdirSync, readFileSync, rmSync, statSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";

import { handleRequest, runReconstruction, validateCadRequest, validateToolInput, writeCadRequest } from "../mcp/factory-review/server.mjs";

function canonical(value) {
  if (Array.isArray(value)) return `[${value.map(canonical).join(",")}]`;
  if (value && typeof value === "object") {
    return `{${Object.entries(value)
      .sort(([left], [right]) => left.localeCompare(right))
      .map(([key, item]) => `${JSON.stringify(key)}:${canonical(item)}`).join(",")}}`;
  }
  return JSON.stringify(value);
}

const digest = (value) => createHash("sha256").update(value).digest("hex");

function sourceSemantic(requirementId, geometryBinding = "required") {
  return {
    sourceSha256: digest(canonical({
      id: requirementId,
      label: requirementId,
      verbatim: requirementId,
      normalized: requirementId,
    })),
    geometryBinding,
  };
}

function persistedRequirement(mapping) {
  return {
    ...mapping,
    sourceSemantic: sourceSemantic(
      mapping.requirementId,
      mapping.disposition === "reference_only" ? "non_geometric" : "required",
    ),
  };
}

function lAngleGeometry() {
  const longitudinal = Array.from({ length: 6 }, (_, index) => 100 + 440 * index);
  return {
    kind: "l_angle_v1", length: 2400, legA: 40, legB: 80, thickness: 6,
    holes: [
      ...longitudinal.map((position, index) => ({ id: `top-${index + 1}`, face: "top", longitudinal: position, offsetFromBend: 30, diameter: 5 })),
      ...longitudinal.map((position, index) => ({ id: `vertical-${index + 1}`, face: "vertical", longitudinal: position, offsetFromBend: 60, diameter: 12 })),
    ],
  };
}

const requirementIds = ["req-length", "req-legs", "req-thickness", "req-top-holes", "req-vertical-holes", "req-material"];

function mappings(geometry = lAngleGeometry()) {
  const top = geometry.holes.filter((hole) => hole.face === "top").map((hole) => `hole:${hole.id}`);
  const vertical = geometry.holes.filter((hole) => hole.face === "vertical").map((hole) => `hole:${hole.id}`);
  return [
    { requirementId: "req-length", disposition: "modeled", geometryRefs: ["length"], corroboratesRequirementId: null },
    { requirementId: "req-legs", disposition: "modeled", geometryRefs: ["legA", "legB"], corroboratesRequirementId: null },
    { requirementId: "req-thickness", disposition: "modeled", geometryRefs: ["thickness"], corroboratesRequirementId: null },
    { requirementId: "req-top-holes", disposition: "modeled", geometryRefs: top, corroboratesRequirementId: null },
    { requirementId: "req-vertical-holes", disposition: "modeled", geometryRefs: vertical, corroboratesRequirementId: null },
    { requirementId: "req-material", disposition: "reference_only", geometryRefs: [], corroboratesRequirementId: null },
  ];
}

function cadRequest(overrides = {}) {
  const geometry = overrides.geometry || lAngleGeometry();
  return {
    schemaVersion: 2, units: "mm", partName: "636 L-angle bracket", geometry,
    coverage: { requirements: mappings(geometry) }, assumptions: [], unresolvedDecisions: [],
    ...overrides,
  };
}

function reviewData(overrides = {}) {
  return {
    documentId: "636", title: "L-angle", locale: "en", metadata: [], pages: [], reviewState: "accepted",
    humanReview: { reviewedAt: "2026-07-21T08:00:00.000Z", reviewedBy: "factory-operator" }, resolutions: [],
    requirements: [
      ["req-length", "Overall length", "2400", "dim(length)=2400 mm"],
      ["req-legs", "L-angle leg dimensions", "40 / 80", "dim(legA)=40 mm; dim(legB)=80 mm"],
      ["req-thickness", "Thickness", "t6", "dim(thickness)=6 mm"],
      ["req-top-holes", "Top hole pattern", "5φ × 6", "face=top; count=6; diameter=5; longitudinal=[100,540,980,1420,1860,2300]; offsetFromBend=30"],
      ["req-vertical-holes", "Vertical hole pattern", "12φ × 6", "face=vertical; count=6; diameter=12; longitudinal=[100,540,980,1420,1860,2300]; offsetFromBend=60"],
      ["req-material", "Material", "SUS304 2B", "SUS304 2B"],
    ].map(([id, label, verbatim, normalized]) => ({ id, label, verbatim, normalized, confidence: "high", provenance: "Page 1", state: "confirmed" })),
    conflicts: [], decisions: [], ...overrides,
  };
}

async function makeReadyProject(project, review = reviewData()) {
  mkdirSync(join(project, ".factory"), { recursive: true });
  mkdirSync(join(project, "01-source", "drawings"), { recursive: true });
  const sourceBytes = Buffer.from("fixture drawing source\n", "utf8");
  writeFileSync(join(project, "01-source", "drawings", "636.pdf"), sourceBytes);
  const reviewBytes = `${JSON.stringify(review, null, 2)}\n`;
  writeFileSync(join(project, ".factory", "review-data.json"), reviewBytes);
  const reviewSha256 = digest(reviewBytes);
  writeFileSync(join(project, "project-intake.json"), `${JSON.stringify({
    schemaVersion: 1, status: "prepared_for_review",
    attachments: [{ projectPath: "01-source/drawings/636.pdf", sha256: digest(sourceBytes) }],
    gates: { extraction: "complete", humanConfirmation: "required", parametricCad: "ready", manufacturingExport: "blocked", reviewSha256 },
  }, null, 2)}\n`);
  return reviewSha256;
}

function persistedCadRequest(authoring = cadRequest()) {
  const sourceBinding = { intakeSha256: "a".repeat(64), reviewSha256: "b".repeat(64), requirementIds: [...requirementIds] };
  const requirements = authoring.coverage.requirements.map(persistedRequirement);
  const assertions = [
    { requirementId: "req-length", kind: "dimensions", values: [{ geometryRef: "length", value: authoring.geometry.length }] },
    { requirementId: "req-legs", kind: "dimensions", values: [{ geometryRef: "legA", value: authoring.geometry.legA }, { geometryRef: "legB", value: authoring.geometry.legB }] },
    { requirementId: "req-thickness", kind: "dimensions", values: [{ geometryRef: "thickness", value: authoring.geometry.thickness }] },
    { requirementId: "req-top-holes", kind: "hole_pattern", face: "top", count: 6, diameter: 5, longitudinal: [100, 540, 980, 1420, 1860, 2300], offsetFromBend: 30 },
    { requirementId: "req-vertical-holes", kind: "hole_pattern", face: "vertical", count: 6, diameter: 12, longitudinal: [100, 540, 980, 1420, 1860, 2300], offsetFromBend: 60 },
  ];
  return {
    schemaVersion: 2, units: "mm", partName: authoring.partName, geometry: authoring.geometry, sourceBinding,
    coverage: { requirements, assertions, coverageSha256: digest(canonical({ sourceBinding, requirements, assertions })) },
    assumptions: authoring.assumptions, unresolvedDecisions: authoring.unresolvedDecisions,
  };
}

function redigestCoverage(value) {
  value.coverage.coverageSha256 = digest(canonical({
    sourceBinding: value.sourceBinding,
    requirements: value.coverage.requirements,
    assertions: value.coverage.assertions,
  }));
  return value;
}

function sketchRequest(geometry) {
  const requirementIdsLocal = ["req-width", "req-height", "req-depth", ...geometry.holes.map((hole) => `req-${hole.id}`)];
  const requirements = [
    { requirementId: "req-width", disposition: "modeled", geometryRefs: ["outer.width"], corroboratesRequirementId: null },
    { requirementId: "req-height", disposition: "modeled", geometryRefs: ["outer.height"], corroboratesRequirementId: null },
    { requirementId: "req-depth", disposition: "modeled", geometryRefs: ["depth"], corroboratesRequirementId: null },
    ...geometry.holes.map((hole) => ({ requirementId: `req-${hole.id}`, disposition: "modeled", geometryRefs: [`hole:${hole.id}`], corroboratesRequirementId: null })),
  ].map(persistedRequirement);
  const assertions = [
    { requirementId: "req-width", kind: "dimensions", values: [{ geometryRef: "outer.width", value: geometry.outer.width }] },
    { requirementId: "req-height", kind: "dimensions", values: [{ geometryRef: "outer.height", value: geometry.outer.height }] },
    { requirementId: "req-depth", kind: "dimensions", values: [{ geometryRef: "depth", value: geometry.depth }] },
    ...geometry.holes.map((hole) => ({ requirementId: `req-${hole.id}`, kind: "hole_pattern", face: "unspecified", count: 1, diameter: hole.diameter, centers: [{ x: hole.x, y: hole.y }] })),
  ];
  const sourceBinding = { intakeSha256: "c".repeat(64), reviewSha256: "d".repeat(64), requirementIds: requirementIdsLocal };
  return { schemaVersion: 2, units: "mm", partName: "plate", geometry, sourceBinding,
    coverage: { requirements, assertions, coverageSha256: digest(canonical({ sourceBinding, requirements, assertions })) }, assumptions: [], unresolvedDecisions: [] };
}

function sketchAuthoringFixture() {
  const geometry = {
    kind: "sketch_extrude_v2",
    depth: 3,
    outer: { kind: "rectangle", width: 100, height: 60 },
    holes: [
      { id: "left", x: -30, y: 0, diameter: 8 },
      { id: "right", x: 30, y: 0, diameter: 8 },
    ],
  };
  const authoring = {
    schemaVersion: 2,
    units: "mm",
    partName: "mounting plate",
    geometry,
    coverage: {
      requirements: [
        { requirementId: "req-width", disposition: "modeled", geometryRefs: ["outer.width"], corroboratesRequirementId: null },
        { requirementId: "req-height", disposition: "modeled", geometryRefs: ["outer.height"], corroboratesRequirementId: null },
        { requirementId: "req-depth", disposition: "modeled", geometryRefs: ["depth"], corroboratesRequirementId: null },
        { requirementId: "req-holes", disposition: "modeled", geometryRefs: ["hole:left", "hole:right"], corroboratesRequirementId: null },
      ],
    },
    assumptions: [],
    unresolvedDecisions: [],
  };
  const review = reviewData({
    title: "Mounting plate",
    requirements: [
      ["req-width", "Width", "100", "dim(outer.width)=100 mm"],
      ["req-height", "Height", "60", "dim(outer.height)=60 mm"],
      ["req-depth", "Thickness", "3", "dim(depth)=3 mm"],
      ["req-holes", "Hole pattern", "2-8キリ", "face=unspecified; count=2; diameter=8; centers=[(-30,0),(30,0)]"],
    ].map(([id, label, verbatim, normalized]) => ({ id, label, verbatim, normalized, confidence: "high", provenance: "Page 1", state: "confirmed" })),
  });
  return { authoring, review };
}

function rectangularMountingPlateReview(extrusionReference = "thickness") {
  return reviewData({
    documentId: "rectangular-mounting-plate",
    title: "RECTANGULAR MOUNTING PLATE",
    requirements: [
      ["req-part", "Part description", "RECTANGULAR MOUNTING PLATE", "RECTANGULAR MOUNTING PLATE"],
      ["req-width", "Overall width", "100 mm", "dim(outer.width)=100 mm"],
      ["req-height", "Overall height", "60 mm", "dim(outer.height)=60 mm"],
      ["req-thickness", "Plate thickness", "3 mm", `dim(${extrusionReference})=3 mm`],
      ["req-holes", "Through-hole pattern", "2 × Ø8 THRU", "face=unspecified; count=2; diameter=8; centers=[(-30,0),(30,0)]"],
      ["req-material", "Material", "ALUMINUM 6061-T6", "ALUMINUM 6061-T6"],
      ["req-finish", "Finish", "CLEAR ANODIZE", "CLEAR ANODIZE"],
      ["req-quantity", "Quantity", "1", "1"],
    ].map(([id, label, verbatim, normalized]) => ({
      id, label, verbatim, normalized, confidence: "high", provenance: "Page 1", state: "confirmed",
    })),
  });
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
  assert.equal(response.result.tools[1].inputSchema.oneOf.length, 2);
  assert.deepEqual(response.result.tools[1].inputSchema.oneOf[0].required, ["mode"]);
  assert.equal(response.result.tools[1].inputSchema.oneOf[0].properties.mode.const, "compile_accepted_review");
  const authoredSchema = response.result.tools[1].inputSchema.oneOf[1];
  assert.deepEqual(authoredSchema.required, [
    "partName", "geometry", "coverage", "assumptions", "unresolvedDecisions",
  ]);
  assert.equal(authoredSchema.properties.schemaVersion, undefined);
  assert.equal(authoredSchema.properties.units, undefined);
  const mappingSchema = authoredSchema.properties.coverage.properties.requirements.items;
  assert.deepEqual(mappingSchema.required, ["requirementId", "disposition", "geometryRefs", "corroboratesRequirementId"]);
  assert.equal(mappingSchema.properties.requirementId.pattern, "^[A-Za-z0-9][A-Za-z0-9._-]*$");
  assert.equal(mappingSchema.properties.requirementId.maxLength, 80);
  assert.equal(mappingSchema.properties.geometryRefs.maxItems, 132);
});

test("Factory CAD writer validates the exact bounded request contract", () => {
  const result = validateCadRequest(persistedCadRequest());
  assert.equal(result.value.geometry.kind, "l_angle_v1");
  assert.equal(result.value.geometry.holes.length, 12);
  assert.throws(() => validateCadRequest({ ...persistedCadRequest(), schemaVersion: 1 }), /schemaVersion 2/u);
  assert.throws(() => validateCadRequest({ ...persistedCadRequest(), status: "ready" }), /unsupported fields/u);
  assert.throws(() => validateCadRequest({ ...persistedCadRequest(), unresolvedDecisions: ["hole centres"] }), /empty array/u);
  assert.throws(() => validateCadRequest({ ...persistedCadRequest(), assumptions: ["The 6th top hole and the front holes are not included and treated as unresolved decisions."] }), /cannot be omitted/u);
  const nonAsciiId = persistedCadRequest();
  nonAsciiId.sourceBinding.requirementIds[0] = "要件-1";
  assert.throws(() => validateCadRequest(nonAsciiId), /stable ASCII feature ID/u);
  const excessiveOffset = persistedCadRequest();
  excessiveOffset.geometry.holes[0].offsetFromBend = 1_001;
  assert.throws(() => validateCadRequest(excessiveOffset), /finite supported number/u);

  const unicodeBound = persistedCadRequest();
  unicodeBound.partName = "😀".repeat(120);
  assert.doesNotThrow(() => validateCadRequest(unicodeBound));
  unicodeBound.partName += "😀";
  assert.throws(() => validateCadRequest(unicodeBound), /partName must be a bounded/u);

  const idBound = persistedCadRequest();
  const eightyCharacterId = `r${"a".repeat(79)}`;
  idBound.sourceBinding.requirementIds[0] = eightyCharacterId;
  idBound.coverage.requirements[0].requirementId = eightyCharacterId;
  idBound.coverage.assertions[0].requirementId = eightyCharacterId;
  assert.doesNotThrow(() => validateCadRequest(redigestCoverage(idBound)));
  const excessiveId = persistedCadRequest();
  const eightyOneCharacterId = `r${"a".repeat(80)}`;
  excessiveId.sourceBinding.requirementIds[0] = eightyOneCharacterId;
  excessiveId.coverage.requirements[0].requirementId = eightyOneCharacterId;
  excessiveId.coverage.assertions[0].requirementId = eightyOneCharacterId;
  assert.throws(() => validateCadRequest(redigestCoverage(excessiveId)), /bounded non-empty string/u);
});

test("Factory CAD coverage has one defining owner and explicit earlier-source corroboration", () => {
  const corroborated = persistedCadRequest();
  corroborated.sourceBinding.requirementIds.splice(1, 0, "req-length-second-view");
  corroborated.coverage.requirements.splice(1, 0, {
    requirementId: "req-length-second-view",
    disposition: "modeled",
    geometryRefs: ["length"],
    corroboratesRequirementId: "req-length",
    sourceSemantic: sourceSemantic("req-length-second-view"),
  });
  corroborated.coverage.assertions.splice(1, 0, {
    requirementId: "req-length-second-view",
    kind: "dimensions",
    values: [{ geometryRef: "length", value: 2400 }],
  });
  assert.doesNotThrow(() => validateCadRequest(redigestCoverage(corroborated)));

  const duplicateOwner = persistedCadRequest();
  duplicateOwner.coverage.requirements[1].geometryRefs.push("length");
  assert.throws(() => validateCadRequest(redigestCoverage(duplicateOwner)), /more than one defining requirement/u);

  const futureTarget = persistedCadRequest();
  futureTarget.coverage.requirements[0].corroboratesRequirementId = "req-legs";
  assert.throws(() => validateCadRequest(redigestCoverage(futureTarget)), /earlier defining requirement/u);

  const outsideSubset = persistedCadRequest();
  outsideSubset.coverage.requirements[1].corroboratesRequirementId = "req-length";
  assert.throws(() => validateCadRequest(redigestCoverage(outsideSubset)), /must be a subset/u);

  const referenceCorroboration = persistedCadRequest();
  referenceCorroboration.coverage.requirements.at(-1).corroboratesRequirementId = "req-length";
  assert.throws(() => validateCadRequest(redigestCoverage(referenceCorroboration)), /reference-only requirements cannot corroborate/u);
});

test("Factory CAD writer rejects every polygon profile, edge-clipping circles, and colliding holes", () => {
  const baseGeometry = { kind: "sketch_extrude_v2", depth: 3, outer: { kind: "rectangle", width: 100, height: 60 }, holes: [] };

  assert.throws(() => validateCadRequest(sketchRequest({ ...baseGeometry, outer: { kind: "polygon", points: [[-10, -10], [10, -10], [10, 10], [-10, 10]] } })), /polygon outer profiles are not source-verifiable/u);
  assert.throws(() => validateCadRequest(sketchRequest({ ...baseGeometry, outer: { kind: "polygon", points: [[-10, -10], [10, 10], [-10, 10], [10, -10]] } })), /polygon outer profiles are not source-verifiable/u);
  assert.throws(() => validateCadRequest(sketchRequest({ ...baseGeometry, holes: [{ id: "edge", x: 48, y: 0, diameter: 8 }] })), /does not fit inside/u);
  assert.throws(() => validateCadRequest(sketchRequest({ ...baseGeometry, holes: [{ id: "one", x: 0, y: 0, diameter: 10 }, { id: "two", x: 8, y: 0, diameter: 10 }] })), /overlaps another hole/u);
});

test("Factory CAD writer atomically writes only the fixed project-local path", async (t) => {
  const root = mkdtempSync(join(tmpdir(), "shinrai-factory-cad-mcp-"));
  const projects = join(root, "projects");
  const project = join(projects, "factory-test-project");
  await makeReadyProject(project);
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
  assert.equal(persisted.schemaVersion, 2);
  assert.equal(persisted.sourceBinding.reviewSha256, result.reviewSha256);
  assert.equal(persisted.coverage.coverageSha256, result.coverageSha256);
  assert.equal(result.requestSha256, createHash("sha256").update(canonical(persisted)).digest("hex"));
  assert.equal(statSync(target).mode & 0o777, 0o600);
});

test("Factory CAD writer supplies immutable protocol constants for model-authored input", async (t) => {
  const root = mkdtempSync(join(tmpdir(), "shinrai-factory-cad-model-envelope-"));
  const projects = join(root, "projects");
  const project = join(projects, "factory-model-authored-project");
  await makeReadyProject(project);
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const modelAuthored = cadRequest();
  delete modelAuthored.schemaVersion;
  delete modelAuthored.units;

  await writeCadRequest(modelAuthored, {
    cwd: project,
    env: { ...process.env, SHINRAI_FACTORY_MCP_PROJECT_ROOTS: projects },
  });
  const persisted = JSON.parse(readFileSync(join(project, ".factory", "cad-request.json"), "utf8"));
  assert.equal(persisted.schemaVersion, 2);
  assert.equal(persisted.units, "mm");
  await assert.rejects(writeCadRequest({ ...modelAuthored, schemaVersion: 1 }, {
    cwd: project,
    env: { ...process.env, SHINRAI_FACTORY_MCP_PROJECT_ROOTS: projects },
  }), /schemaVersion 2/u);
  await assert.rejects(writeCadRequest({ ...modelAuthored, units: "inch" }, {
    cwd: project,
    env: { ...process.env, SHINRAI_FACTORY_MCP_PROJECT_ROOTS: projects },
  }), /millimetres/u);
});

test("Factory CAD writer deterministically compiles an accepted typed review", async (t) => {
  const root = mkdtempSync(join(tmpdir(), "shinrai-factory-cad-compiled-review-"));
  const projects = join(root, "projects");
  const project = join(projects, "factory-compiled-review-project");
  await makeReadyProject(project);
  t.after(() => rmSync(root, { recursive: true, force: true }));

  const result = await writeCadRequest({ mode: "compile_accepted_review" }, {
    cwd: project,
    env: { ...process.env, SHINRAI_FACTORY_MCP_PROJECT_ROOTS: projects },
  });
  const persisted = JSON.parse(readFileSync(join(project, ".factory", "cad-request.json"), "utf8"));
  assert.equal(result.status, "cad_request_ready");
  assert.equal(persisted.partName, "L-angle");
  assert.equal(persisted.geometry.kind, "l_angle_v1");
  assert.deepEqual(
    [persisted.geometry.length, persisted.geometry.legA, persisted.geometry.legB, persisted.geometry.thickness],
    [2400, 40, 80, 6],
  );
  assert.equal(persisted.geometry.holes.length, 12);
  assert.deepEqual(persisted.geometry.holes[0], {
    id: "top-01", face: "top", longitudinal: 100, offsetFromBend: 30, diameter: 5,
  });
  assert.deepEqual(persisted.geometry.holes.at(-1), {
    id: "vertical-06", face: "vertical", longitudinal: 2300, offsetFromBend: 60, diameter: 12,
  });
  assert.deepEqual(persisted.coverage.requirements[3].geometryRefs, [
    "hole:top-01", "hole:top-02", "hole:top-03", "hole:top-04", "hole:top-05", "hole:top-06",
  ]);
  assert.equal(persisted.coverage.assertions.length, 5);
  assert.equal(persisted.manufacturing, undefined);
});

test("Factory CAD compiler accepts human plate thickness language and preserves canonical depth coverage", async (t) => {
  const root = mkdtempSync(join(tmpdir(), "shinrai-factory-cad-human-plate-"));
  const projects = join(root, "projects");
  t.after(() => rmSync(root, { recursive: true, force: true }));

  for (const extrusionReference of ["thickness", "depth"]) {
    const project = join(projects, `factory-human-plate-${extrusionReference}`);
    await makeReadyProject(project, rectangularMountingPlateReview(extrusionReference));
    const result = await writeCadRequest({ mode: "compile_accepted_review" }, {
      cwd: project,
      env: { ...process.env, SHINRAI_FACTORY_MCP_PROJECT_ROOTS: projects },
    });
    const persisted = JSON.parse(readFileSync(join(project, ".factory", "cad-request.json"), "utf8"));
    assert.equal(result.status, "cad_request_ready");
    assert.deepEqual(persisted.sourceBinding.requirementIds, [
      "req-part", "req-width", "req-height", "req-thickness",
      "req-holes", "req-material", "req-finish", "req-quantity",
    ]);
    assert.deepEqual(persisted.geometry, {
      kind: "sketch_extrude_v2",
      depth: 3,
      outer: { kind: "rectangle", width: 100, height: 60 },
      holes: [
        { id: "hole-01", x: -30, y: 0, diameter: 8 },
        { id: "hole-02", x: 30, y: 0, diameter: 8 },
      ],
    });
    const thicknessMapping = persisted.coverage.requirements.find((item) => item.requirementId === "req-thickness");
    assert.deepEqual(thicknessMapping.geometryRefs, ["depth"]);
    assert.deepEqual(
      persisted.coverage.assertions.find((item) => item.requirementId === "req-thickness"),
      { requirementId: "req-thickness", kind: "dimensions", values: [{ geometryRef: "depth", value: 3 }] },
    );
    assert.deepEqual(
      persisted.coverage.assertions.find((item) => item.requirementId === "req-holes"),
      {
        requirementId: "req-holes", kind: "hole_pattern", face: "unspecified",
        count: 2, diameter: 8, centers: [{ x: -30, y: 0 }, { x: 30, y: 0 }],
      },
    );
    for (const requirementId of ["req-part", "req-material", "req-finish", "req-quantity"]) {
      const mapping = persisted.coverage.requirements.find((item) => item.requirementId === requirementId);
      assert.equal(mapping.disposition, "reference_only");
      assert.deepEqual(mapping.geometryRefs, []);
      assert.equal(mapping.sourceSemantic.geometryBinding, "non_geometric");
    }
  }
});

test("Factory CAD compiler rejects ambiguous rectangular plate depth aliases", async (t) => {
  const root = mkdtempSync(join(tmpdir(), "shinrai-factory-cad-ambiguous-plate-depth-"));
  const projects = join(root, "projects");
  t.after(() => rmSync(root, { recursive: true, force: true }));

  for (const [slug, depth] of [["identical", 3], ["conflicting", 4]]) {
    const review = rectangularMountingPlateReview("thickness");
    review.requirements.splice(4, 0, {
      id: `req-depth-${slug}`,
      label: "Extrusion depth",
      verbatim: `${depth} mm`,
      normalized: `dim(depth)=${depth} mm`,
      confidence: "high",
      provenance: "Page 1",
      state: "confirmed",
    });
    const project = join(projects, `factory-ambiguous-plate-depth-${slug}`);
    await makeReadyProject(project, review);
    await assert.rejects(writeCadRequest({ mode: "compile_accepted_review" }, {
      cwd: project,
      env: { ...process.env, SHINRAI_FACTORY_MCP_PROJECT_ROOTS: projects },
    }), /must use exactly one of dim\(depth\) or dim\(thickness\)/u);
  }
});

test("Factory CAD compiler treats identical typed dimensions as source corroboration and rejects conflicts", async (t) => {
  const root = mkdtempSync(join(tmpdir(), "shinrai-factory-cad-dimension-corroboration-"));
  const projects = join(root, "projects");
  const corroboratedProject = join(projects, "factory-corroborated-dimension");
  const corroborated = reviewData();
  corroborated.requirements.push({
    id: "req-thickness-callout",
    label: "Second thickness callout",
    verbatim: "6.0t",
    normalized: "dim(thickness)=6 mm",
    confidence: "high",
    provenance: "Page 1, secondary callout",
    state: "confirmed",
  });
  await makeReadyProject(corroboratedProject, corroborated);
  t.after(() => rmSync(root, { recursive: true, force: true }));

  await writeCadRequest({ mode: "compile_accepted_review" }, {
    cwd: corroboratedProject,
    env: { ...process.env, SHINRAI_FACTORY_MCP_PROJECT_ROOTS: projects },
  });
  const compiled = JSON.parse(readFileSync(join(corroboratedProject, ".factory", "cad-request.json"), "utf8"));
  const corroboratingMapping = compiled.coverage.requirements.find((item) => item.requirementId === "req-thickness-callout");
  assert.deepEqual({ ...corroboratingMapping, sourceSemantic: undefined }, {
    requirementId: "req-thickness-callout",
    disposition: "modeled",
    geometryRefs: ["thickness"],
    corroboratesRequirementId: "req-thickness",
    sourceSemantic: undefined,
  });
  assert.equal(corroboratingMapping.sourceSemantic.geometryBinding, "required");
  assert.match(corroboratingMapping.sourceSemantic.sourceSha256, /^[a-f0-9]{64}$/u);
  assert.ok(compiled.coverage.assertions.some((item) => item.requirementId === "req-thickness-callout"));

  const conflictingProject = join(projects, "factory-conflicting-dimension");
  const conflicting = reviewData();
  conflicting.requirements.push({
    id: "req-thickness-conflict",
    label: "Conflicting thickness callout",
    verbatim: "8t",
    normalized: "dim(thickness)=8 mm",
    confidence: "high",
    provenance: "Page 1, conflicting callout",
    state: "confirmed",
  });
  await makeReadyProject(conflictingProject, conflicting);
  await assert.rejects(writeCadRequest({ mode: "compile_accepted_review" }, {
    cwd: conflictingProject,
    env: { ...process.env, SHINRAI_FACTORY_MCP_PROJECT_ROOTS: projects },
  }), /conflicting typed dimension thickness/u);
});

test("Factory CAD writer blocks pending reviews, conflicts, changed source bytes, torn source binding, and source-hole mismatch", async (t) => {
  const root = mkdtempSync(join(tmpdir(), "shinrai-factory-cad-semantic-"));
  const projects = join(root, "projects");
  const optionsFor = (project) => ({ cwd: project, env: { ...process.env, SHINRAI_FACTORY_MCP_PROJECT_ROOTS: projects } });
  t.after(() => rmSync(root, { recursive: true, force: true }));

  const pendingProject = join(projects, "factory-pending");
  const pending = reviewData();
  pending.requirements[0].state = "pending";
  await makeReadyProject(pendingProject, pending);
  await assert.rejects(writeCadRequest(cadRequest(), optionsFor(pendingProject)), /confirmed or revised/u);

  const ungroundedProject = join(projects, "factory-ungrounded-review");
  const ungrounded = reviewData();
  ungrounded.requirements[0].provenance = "";
  await makeReadyProject(ungroundedProject, ungrounded);
  await assert.rejects(writeCadRequest(cadRequest(), optionsFor(ungroundedProject)), /provenance must be a bounded non-empty string/u);

  const conflictProject = join(projects, "factory-conflict");
  await makeReadyProject(conflictProject, reviewData({ conflicts: ["hole count conflict"] }));
  await assert.rejects(writeCadRequest(cadRequest(), optionsFor(conflictProject)), /conflicts and unresolved decisions/u);

  const tornProject = join(projects, "factory-torn");
  await makeReadyProject(tornProject);
  writeFileSync(join(tornProject, ".factory", "review-data.json"), `${JSON.stringify(reviewData({ title: "changed after intake commit" }), null, 2)}\n`);
  await assert.rejects(writeCadRequest(cadRequest(), optionsFor(tornProject)), /does not bind the current accepted drawing review/u);

  const changedSourceProject = join(projects, "factory-changed-source");
  await makeReadyProject(changedSourceProject);
  writeFileSync(join(changedSourceProject, "01-source", "drawings", "636.pdf"), "replacement drawing bytes\n");
  await assert.rejects(writeCadRequest(cadRequest(), optionsFor(changedSourceProject)), /attachment digest does not match/u);

  const mismatchProject = join(projects, "factory-hole-mismatch");
  await makeReadyProject(mismatchProject);
  const geometry = lAngleGeometry();
  geometry.holes = geometry.holes.filter((hole) => hole.id !== "top-6");
  await assert.rejects(writeCadRequest(cadRequest({ geometry }), optionsFor(mismatchProject)), /source hole count.*does not match/u);

  const stationProject = join(projects, "factory-station-mismatch");
  await makeReadyProject(stationProject);
  const wrongStations = lAngleGeometry();
  wrongStations.holes.find((hole) => hole.id === "top-6").longitudinal = 2260;
  await assert.rejects(writeCadRequest(cadRequest({ geometry: wrongStations }), optionsFor(stationProject)), /source hole stations.*do not match/u);

  const unrelatedSearchTextProject = join(projects, "factory-unrelated-hole-numerals");
  const unrelatedSearchTextReview = reviewData();
  unrelatedSearchTextReview.requirements[3].label = "999 holes diameter 999 on wrong face";
  unrelatedSearchTextReview.requirements[3].verbatim = "999-999キリ vertical";
  await makeReadyProject(unrelatedSearchTextProject, unrelatedSearchTextReview);
  await assert.doesNotReject(writeCadRequest(cadRequest(), optionsFor(unrelatedSearchTextProject)));

  const typedCountProject = join(projects, "factory-typed-hole-count-mismatch");
  const typedCountReview = reviewData();
  typedCountReview.requirements[3].normalized = typedCountReview.requirements[3].normalized.replace("count=6", "count=5");
  await makeReadyProject(typedCountProject, typedCountReview);
  await assert.rejects(writeCadRequest(cadRequest(), optionsFor(typedCountProject)), /incomplete.*longitudinal stations|source hole count.*does not match/u);

  const looseHoleProject = join(projects, "factory-loose-hole-grammar");
  const looseHoleReview = reviewData();
  looseHoleReview.requirements[3].normalized = "top: 6 holes, Ø5 mm; longitudinal=[100,540,980,1420,1860,2300]; offsetFromBend=30";
  await makeReadyProject(looseHoleProject, looseHoleReview);
  await assert.rejects(writeCadRequest(cadRequest(), optionsFor(looseHoleProject)), /malformed typed hole grammar/u);

  const duplicateHoleTokenProject = join(projects, "factory-duplicate-hole-token");
  const duplicateHoleTokenReview = reviewData();
  duplicateHoleTokenReview.requirements[3].normalized += "; count=6";
  await makeReadyProject(duplicateHoleTokenProject, duplicateHoleTokenReview);
  await assert.rejects(writeCadRequest(cadRequest(), optionsFor(duplicateHoleTokenProject)), /repeats typed hole token count/u);

  const unknownHoleTokenProject = join(projects, "factory-unknown-hole-token");
  const unknownHoleTokenReview = reviewData();
  unknownHoleTokenReview.requirements[3].normalized += "; pitch=440";
  await makeReadyProject(unknownHoleTokenProject, unknownHoleTokenReview);
  await assert.rejects(writeCadRequest(cadRequest(), optionsFor(unknownHoleTokenProject)), /unknown typed hole token pitch/u);

  const unsortedHoleProject = join(projects, "factory-unsorted-hole-token");
  const unsortedHoleReview = reviewData();
  unsortedHoleReview.requirements[3].normalized = unsortedHoleReview.requirements[3].normalized.replace("[100,540,", "[540,100,");
  await makeReadyProject(unsortedHoleProject, unsortedHoleReview);
  await assert.rejects(writeCadRequest(cadRequest(), optionsFor(unsortedHoleProject)), /unsorted longitudinal stations/u);

  const untypedProject = join(projects, "factory-untyped-dimension");
  const untypedReview = reviewData();
  untypedReview.requirements[0].normalized = "overall length 2400 mm";
  await makeReadyProject(untypedProject, untypedReview);
  await assert.rejects(writeCadRequest(cadRequest(), optionsFor(untypedProject)), /lacks typed dimension dim\(length\)=<number> mm/u);

  const unrelatedNumberProject = join(projects, "factory-unrelated-number");
  const unrelatedNumberReview = reviewData();
  unrelatedNumberReview.requirements[0].normalized = "drawing number 2400; dim(length)=2399 mm";
  await makeReadyProject(unrelatedNumberProject, unrelatedNumberReview);
  await assert.rejects(writeCadRequest(cadRequest(), optionsFor(unrelatedNumberProject)), /typed dimension length does not match geometry/u);

  const japaneseProject = join(projects, "factory-ja-typed-dimension");
  const japaneseReview = reviewData({ locale: "ja" });
  japaneseReview.requirements[0].normalized = "全長；ｄｉｍ（ｌｅｎｇｔｈ）＝２４００ ｍｍ";
  japaneseReview.requirements[3].label = "上面穴パターン";
  japaneseReview.requirements[3].normalized = "ｆａｃｅ＝ｔｏｐ； ｃｏｕｎｔ＝６； ｄｉａｍｅｔｅｒ＝５； ｌｏｎｇｉｔｕｄｉｎａｌ＝［１００，５４０，９８０，１４２０，１８６０，２３００］； ｏｆｆｓｅｔＦｒｏｍＢｅｎｄ＝３０";
  await makeReadyProject(japaneseProject, japaneseReview);
  await assert.doesNotReject(writeCadRequest(cadRequest(), optionsFor(japaneseProject)));
});

test("Factory CAD writer persists source-ordered corroboration without creating a second owner", async (t) => {
  const root = mkdtempSync(join(tmpdir(), "shinrai-factory-cad-corroboration-"));
  const projects = join(root, "projects");
  const project = join(projects, "factory-corroborated");
  const review = reviewData();
  review.requirements.splice(1, 0, {
    id: "req-length-second-view",
    label: "Overall length, second view",
    verbatim: "2400",
    normalized: "第二図; dim(length)=2400 mm",
    confidence: "high",
    provenance: "Page 2",
    state: "confirmed",
  });
  await makeReadyProject(project, review);
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const authoring = cadRequest();
  authoring.coverage.requirements.splice(1, 0, {
    requirementId: "req-length-second-view",
    disposition: "modeled",
    geometryRefs: ["length"],
    corroboratesRequirementId: "req-length",
  });
  await writeCadRequest(authoring, {
    cwd: project,
    env: { ...process.env, SHINRAI_FACTORY_MCP_PROJECT_ROOTS: projects },
  });
  const persisted = JSON.parse(readFileSync(join(project, ".factory", "cad-request.json"), "utf8"));
  assert.deepEqual(persisted.sourceBinding.requirementIds.slice(0, 3), ["req-length", "req-length-second-view", "req-legs"]);
  assert.equal(persisted.coverage.requirements[1].corroboratesRequirementId, "req-length");
  assert.deepEqual(persisted.coverage.assertions.filter((item) => item.kind === "dimensions" && item.values.some((value) => value.geometryRef === "length")).map((item) => item.requirementId), ["req-length", "req-length-second-view"]);
});

test("Factory CAD writer derives planar holes only from exact normalized tokens", async (t) => {
  const root = mkdtempSync(join(tmpdir(), "shinrai-factory-cad-planar-hole-grammar-"));
  const projects = join(root, "projects");
  const optionsFor = (project) => ({ cwd: project, env: { ...process.env, SHINRAI_FACTORY_MCP_PROJECT_ROOTS: projects } });
  t.after(() => rmSync(root, { recursive: true, force: true }));

  const accepted = sketchAuthoringFixture();
  const acceptedProject = join(projects, "factory-planar-accepted");
  await makeReadyProject(acceptedProject, accepted.review);
  await assert.doesNotReject(writeCadRequest(accepted.authoring, optionsFor(acceptedProject)));

  const mismatched = sketchAuthoringFixture();
  mismatched.review.requirements[3].normalized = "face=unspecified; count=2; diameter=8; centers=[(-29,0),(30,0)]";
  const mismatchedProject = join(projects, "factory-planar-mismatch");
  await makeReadyProject(mismatchedProject, mismatched.review);
  await assert.rejects(writeCadRequest(mismatched.authoring, optionsFor(mismatchedProject)), /source hole centers.*do not match/u);
});

test("Factory CAD writer permits non-geometric bending process notes but rejects geometric bend constraints as reference-only", async (t) => {
  const root = mkdtempSync(join(tmpdir(), "shinrai-factory-cad-bend-semantics-"));
  const projects = join(root, "projects");
  const optionsFor = (project) => ({ cwd: project, env: { ...process.env, SHINRAI_FACTORY_MCP_PROJECT_ROOTS: projects } });
  t.after(() => rmSync(root, { recursive: true, force: true }));

  const processReview = reviewData();
  processReview.requirements.push({
    id: "req-process", label: "Process", verbatim: "レーザー曲げ", normalized: "laser bending process",
    confidence: "high", provenance: "Page 1, process note", state: "confirmed",
  });
  const processProject = join(projects, "factory-process-note");
  await makeReadyProject(processProject, processReview);
  const processRequest = cadRequest();
  processRequest.coverage.requirements.push({ requirementId: "req-process", disposition: "reference_only", geometryRefs: [], corroboratesRequirementId: null });
  await assert.doesNotReject(writeCadRequest(processRequest, optionsFor(processProject)));

  const constrainedReview = reviewData();
  constrainedReview.requirements.push({
    id: "req-bend-radius", label: "Bend radius", verbatim: "曲げ R20", normalized: "bend radius R20",
    confidence: "high", provenance: "Page 1, bend callout", state: "confirmed",
  });
  const constrainedProject = join(projects, "factory-bend-constraint");
  await makeReadyProject(constrainedProject, constrainedReview);
  const constrainedRequest = cadRequest();
  constrainedRequest.coverage.requirements.push({ requirementId: "req-bend-radius", disposition: "reference_only", geometryRefs: [], corroboratesRequirementId: null });
  await assert.rejects(writeCadRequest(constrainedRequest, optionsFor(constrainedProject)), /geometry-binding requirement req-bend-radius/u);

  const shorthandCases = [
    ["c1", "C1"],
    ["m2", "M2"],
    ["diameter-symbol", "Ø6"],
    ["phi-symbol", "φ6"],
    ["corner", "corner"],
    ["chamfer", "chamfer"],
    ["thread", "thread"],
    ["tap", "tap"],
    ["ja-corner", "コーナー"],
    ["ja-chamfer", "面取り"],
    ["ja-thread", "ねじ"],
    ["ja-tap", "タップ"],
    ["omitted-hole-pattern", "2 x diameter-8 holes"],
    ["omitted-hole-symbol", "2×Ø8 holes"],
    ["typed-dimension", "dim(thickness)=6 mm"],
    ["material-thickness", "material thickness t=6 mm"],
    ["typed-thickness-short", "T6"],
    ["typed-thickness-equals", "AL t=6"],
    ["typed-thickness-ja-plate", "板厚 6"],
    ["typed-thickness-ja-thick", "厚み 6"],
    ["typed-thickness-ja-wall", "肉厚 6"],
    ["overall-length-ja", "全長 2400"],
    ["overall-length-oal", "OAL 2400"],
    ["overall-length-equals", "L=2400"],
    ["l-angle-token", "L40×80×6"],
    ["l-angle-ja", "L形鋼 40×80×6"],
  ];
  for (const [slug, shorthand] of shorthandCases) {
    const requirementId = `req-${slug}`;
    const shorthandReview = reviewData();
    shorthandReview.requirements.push({
      id: requirementId,
      label: "Geometry callout",
      verbatim: shorthand,
      normalized: shorthand,
      confidence: "high",
      provenance: "Page 1, callout",
      state: "confirmed",
    });
    const shorthandProject = join(projects, `factory-shorthand-${slug}`);
    await makeReadyProject(shorthandProject, shorthandReview);
    const shorthandRequest = cadRequest();
    shorthandRequest.coverage.requirements.push({
      requirementId,
      disposition: "reference_only",
      geometryRefs: [],
      corroboratesRequirementId: null,
    });
    await assert.rejects(writeCadRequest(shorthandRequest, optionsFor(shorthandProject)), new RegExp(`geometry-binding requirement ${requirementId}`, "u"));
  }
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

test("Factory CAD writer rejects symlinked bound JSON and source files under O_NOFOLLOW reads", async (t) => {
  const root = mkdtempSync(join(tmpdir(), "shinrai-factory-cad-nofollow-"));
  const projects = join(root, "projects");
  const outside = join(root, "outside");
  mkdirSync(outside, { recursive: true });
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const optionsFor = (project) => ({ cwd: project, env: { ...process.env, SHINRAI_FACTORY_MCP_PROJECT_ROOTS: projects } });

  const attachmentProject = join(projects, "factory-symlinked-source");
  await makeReadyProject(attachmentProject);
  const sourcePath = join(attachmentProject, "01-source", "drawings", "636.pdf");
  const outsideSource = join(outside, "636.pdf");
  writeFileSync(outsideSource, readFileSync(sourcePath));
  rmSync(sourcePath);
  symlinkSync(outsideSource, sourcePath);
  await assert.rejects(writeCadRequest(cadRequest(), optionsFor(attachmentProject)), /attachment must be a bounded regular project file/u);

  const intakeProject = join(projects, "factory-symlinked-intake");
  await makeReadyProject(intakeProject);
  const intakePath = join(intakeProject, "project-intake.json");
  const outsideIntake = join(outside, "project-intake.json");
  writeFileSync(outsideIntake, readFileSync(intakePath));
  rmSync(intakePath);
  symlinkSync(outsideIntake, intakePath);
  await assert.rejects(writeCadRequest(cadRequest(), optionsFor(intakeProject)), /project-intake.json must be a bounded regular project file/u);

  const reviewProject = join(projects, "factory-symlinked-review");
  await makeReadyProject(reviewProject);
  const reviewPath = join(reviewProject, ".factory", "review-data.json");
  const outsideReview = join(outside, "review-data.json");
  writeFileSync(outsideReview, readFileSync(reviewPath));
  rmSync(reviewPath);
  symlinkSync(outsideReview, reviewPath);
  await assert.rejects(writeCadRequest(cadRequest(), optionsFor(reviewProject)), /review-data.json must be a bounded regular project file/u);

  const serverSource = readFileSync(new URL("../mcp/factory-review/server.mjs", import.meta.url), "utf8");
  assert.match(serverSource, /constants\.O_NOFOLLOW/u);
  assert.match(serverSource, /handle\.stat\(\{ bigint: true \}\)/u);
});

test("Factory CAD MCP returns a bounded result and rejects invalid fields as a tool error", async (t) => {
  const root = mkdtempSync(join(tmpdir(), "shinrai-factory-cad-call-"));
  const projects = join(root, "projects");
  const project = join(projects, "factory-test-project");
  await makeReadyProject(project);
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

test("Factory Review MCP stops automatic retries after bounded typed-geometry correction", async (t) => {
  const root = mkdtempSync(join(tmpdir(), "shinrai-factory-mcp-grammar-"));
  const projects = join(root, "projects");
  const project = join(projects, "factory-test-project");
  const runnerRoot = join(root, "runner");
  const runner = join(runnerRoot, "reconstruct-review.mjs");
  mkdirSync(project, { recursive: true });
  mkdirSync(runnerRoot, { recursive: true });
  writeFileSync(join(project, "sample.pdf"), "source");
  writeFileSync(runner, `process.stderr.write("[shinrai-review-reconstruction] Factory genius exhausted typed CAD grammar correction: private source details\n"); process.exit(1);\n`);
  t.after(() => rmSync(root, { recursive: true, force: true }));

  const response = await handleRequest({
    jsonrpc: "2.0",
    id: 9,
    method: "tools/call",
    params: { name: "reconstruct_drawing_review", arguments: { source: "sample.pdf", locale: "en" } },
  }, { cwd: project, runner, runnerRoot, env: { ...process.env, SHINRAI_FACTORY_MCP_PROJECT_ROOTS: projects } });

  assert.deepEqual(response.result.structuredContent, {
    status: "blocked",
    manufacturing: false,
    attribution: "Built by Shinrai",
    code: "SHINRAI_GENIUS_GEOMETRY_INCOMPLETE",
    retryable: false,
    message: "Shinrai Genius could not establish a semantically complete typed geometry record after bounded correction. Automatic retry is disabled; inspect the drawing ambiguity. CAD remains blocked.",
  });
  assert.doesNotMatch(response.result.content[0].text, /private source details|stderr|Command failed/iu);
});
