#!/usr/bin/env node

import { execFile } from "node:child_process";
import { createHash, randomUUID } from "node:crypto";
import { constants } from "node:fs";
import { lstat, open, realpath, rename, rm } from "node:fs/promises";
import { dirname, extname, join, relative, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

const execFileAsync = promisify(execFile);
const DEFAULT_RUNNER = "/app/skills/shinrai-drawing-reconstruction/assets/reconstruct-review.mjs";
const DEFAULT_PROJECT_ROOT = "/app/.od/projects";
const MAX_SOURCE_LENGTH = 1_024;
const MAX_CAD_REQUEST_BYTES = 64 * 1_024;
const MAX_BOUND_SOURCE_BYTES = 4 * 1_024 * 1_024;
const MAX_ATTACHMENT_BYTES = 128 * 1_024 * 1_024;
const SUPPORTED_SOURCE_EXTENSIONS = new Set([".pdf", ".png", ".jpg", ".jpeg", ".webp"]);
const CAD_AUTHORING_REQUEST_KEYS = ["schemaVersion", "units", "partName", "geometry", "coverage", "assumptions", "unresolvedDecisions"];
const CAD_MODEL_AUTHORED_KEYS = ["partName", "geometry", "coverage", "assumptions", "unresolvedDecisions"];
const CAD_COMPILE_MODE = "compile_accepted_review";
const CAD_REQUEST_KEYS = ["schemaVersion", "units", "partName", "geometry", "sourceBinding", "coverage", "assumptions", "unresolvedDecisions"];
const SHA256_PATTERN = /^[a-f0-9]{64}$/u;
const RESOLVED_REVIEW_STATES = new Set(["confirmed", "revised"]);
const GEOMETRY_REQUIREMENT = /(?:hole|diameter|radius|dimension|length|width|height|depth|thickness|pitch|offset|angle|profile|leg|face|datum|穴|孔|キリ|径|半径|寸法|長さ|幅|高さ|奥行|厚さ|ピッチ|間隔|角度|形状|脚|面|基準)/iu;
const GEOMETRIC_BEND_REQUIREMENT = /(?:(?:bend|曲げ)[^\n]{0,40}(?:radius|angle|r\s*\d|\d+(?:\.\d+)?\s*(?:deg(?:ree)?s?|°)|半径|角度)|(?:radius|angle|r\s*\d|\d+(?:\.\d+)?\s*(?:deg(?:ree)?s?|°)|半径|角度)[^\n]{0,40}(?:bend|曲げ))/iu;
const GEOMETRY_SHORTHAND_REQUIREMENT = /(?:\b(?:r|c|m)\s*\d+(?:\.\d+)?\b|[Øø⌀φΦ]\s*\d*(?:\.\d+)?|\b(?:corner|radius|fillet|chamfer|thread(?:ed)?|tap(?:ped|ping)?)\b|コーナー|隅(?:部)?|角(?:部|丸)|アール|フィレット|面取り|ねじ|ネジ|螺子|タップ|直径)/iu;
const GEOMETRY_QUANTITY_REQUIREMENT = /(?:\b\d+\s*(?:x|×)\s*(?:(?:dia(?:meter)?|[Øø⌀φΦ])\s*[-:=]?\s*)?\d+(?:\.\d+)?\s*(?:mm\b)?(?:\s*(?:holes?|bores?))?|\b(?:holes?|bores?)\s*[:=]?\s*\d+\b)/iu;
const L_ANGLE_REQUIREMENT = /(?:\bL\s*[-:]?\s*\d+(?:\.\d+)?\s*[x×]\s*\d+(?:\.\d+)?(?:\s*[x×]\s*\d+(?:\.\d+)?)?\b|L\s*(?:angle|profile|section)|L形(?:鋼|材|アングル)?|山形鋼)/iu;
const DRAFTING_DIMENSION_SHORTHAND_REQUIREMENT = /(?:\b(?:t|thk)\s*=?\s*\d+(?:\.\d+)?(?:\s*mm)?\b|\b(?:oal|overall\s+length)\s*[:=]?\s*\d+(?:\.\d+)?(?:\s*mm)?\b|\bL\s*=\s*\d+(?:\.\d+)?(?:\s*mm)?\b|(?:板厚|厚み|肉厚|全長)\s*[:=]?\s*\d+(?:\.\d+)?(?:\s*mm)?)/iu;
const ALLOY_TEMPER_DESIGNATION = /\b(?:AA|A)?[1-8]\d{3}\s*-\s*T\d{1,4}\b/giu;
const TYPED_DIMENSION_PATTERN = /dim\((length|legA|legB|thickness|depth|outer\.width|outer\.height)\)\s*=\s*([+-]?(?:\d+(?:\.\d+)?|\.\d+))\s*mm\b/gu;
const TYPED_DIMENSION_CLAUSE_PATTERN = /^dim\((?:length|legA|legB|thickness|depth|outer\.width|outer\.height)\)\s*=\s*[+-]?(?:\d+(?:\.\d+)?|\.\d+)\s*mm$/u;
const TYPED_HOLE_KEYS = new Set(["face", "count", "diameter", "centers", "longitudinal", "offsetFromBend"]);
const TYPED_NUMBER_PATTERN = /^[+-]?(?:\d+(?:\.\d+)?|\.\d+)$/u;
const TYPED_CENTER_LIST_PATTERN = /^\[\s*\(\s*[+-]?(?:\d+(?:\.\d+)?|\.\d+)\s*,\s*[+-]?(?:\d+(?:\.\d+)?|\.\d+)\s*\)\s*(?:,\s*\(\s*[+-]?(?:\d+(?:\.\d+)?|\.\d+)\s*,\s*[+-]?(?:\d+(?:\.\d+)?|\.\d+)\s*\)\s*)*\]$/u;
const TYPED_NUMBER_LIST_PATTERN = /^\[\s*[+-]?(?:\d+(?:\.\d+)?|\.\d+)\s*(?:,\s*[+-]?(?:\d+(?:\.\d+)?|\.\d+)\s*)*\]$/u;
const DISHONEST_OMISSION = /(?:exclude|omit|ignore|not\s+include(?:d)?|leave\s+out|unmodel(?:ed|led)|treat(?:ed)?\s+as\s+unresolved|除外|含めない|未反映|モデル化しない)[^\n]{0,120}(?:holes?|features?|geometry|穴|孔|キリ|形状)|(?:holes?|features?|geometry|穴|孔|キリ|形状)[^\n]{0,120}(?:exclude|omit|ignore|not\s+include(?:d)?|leave\s+out|unmodel(?:ed|led)|除外|含めない|未反映|モデル化しない)/iu;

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
  if (/exhausted typed CAD grammar correction/iu.test(diagnostic)) {
    return { code: "SHINRAI_GENIUS_GEOMETRY_INCOMPLETE", retryable: false, message: "Shinrai Genius could not establish a semantically complete typed geometry record after bounded correction. Automatic retry is disabled; inspect the drawing ambiguity. CAD remains blocked." };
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

function normalizeCadAuthoringRequest(value) {
  if (!record(value)) fail("CAD request must be an object");
  const allowed = new Set(CAD_AUTHORING_REQUEST_KEYS);
  if (Object.keys(value).some((key) => !allowed.has(key))
    || CAD_MODEL_AUTHORED_KEYS.some((key) => !Object.hasOwn(value, key))) {
    fail("CAD request has unsupported fields");
  }
  if (value.schemaVersion !== undefined && value.schemaVersion !== 2) fail("CAD request must use schemaVersion 2");
  if (value.units !== undefined && value.units !== "mm") fail("CAD request must use millimetres");
  return { ...structuredClone(value), schemaVersion: 2, units: "mm" };
}

function boundedString(value, name, maximum) {
  if (typeof value !== "string" || !value.trim() || [...value].length > maximum || value.includes("\0")) {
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

function sha256Hex(value) {
  return createHash("sha256").update(value).digest("hex");
}

function geometryBearingRequirement(value) {
  const normalized = value.normalize("NFKC");
  const draftingShorthandSource = normalized.replace(ALLOY_TEMPER_DESIGNATION, " ");
  return GEOMETRY_REQUIREMENT.test(normalized)
    || GEOMETRIC_BEND_REQUIREMENT.test(normalized)
    || GEOMETRY_SHORTHAND_REQUIREMENT.test(normalized)
    || GEOMETRY_QUANTITY_REQUIREMENT.test(normalized)
    || L_ANGLE_REQUIREMENT.test(normalized)
    || DRAFTING_DIMENSION_SHORTHAND_REQUIREMENT.test(draftingShorthandSource)
    || /\bdim\s*\(/iu.test(normalized);
}

function requirementSourceSemantic(id, label, verbatim, normalized) {
  const semanticRecord = { id, label, verbatim, normalized };
  return {
    sourceSha256: sha256Hex(canonical(semanticRecord)),
    geometryBinding: geometryBearingRequirement(`${label}; ${verbatim}; ${normalized}`)
      ? "required"
      : "non_geometric",
  };
}

function validateSourceSemantic(value, name) {
  if (!record(value)) fail(`${name} must be an object`);
  exactKeys(value, ["sourceSha256", "geometryBinding"], name);
  if (typeof value.sourceSha256 !== "string" || !SHA256_PATTERN.test(value.sourceSha256)) fail(`${name}.sourceSha256 must be a SHA-256 digest`);
  if (value.geometryBinding !== "required" && value.geometryBinding !== "non_geometric") fail(`${name}.geometryBinding is unsupported`);
  return value;
}

function typedDimensions(requirementId, normalized) {
  const values = new Map();
  const source = normalized.normalize("NFKC");
  for (const match of source.matchAll(TYPED_DIMENSION_PATTERN)) {
    const geometryRef = match[1];
    if (values.has(geometryRef)) fail(`accepted review requirement ${requirementId} repeats typed dimension ${geometryRef}`);
    const value = Number(match[2]);
    if (!Number.isFinite(value)) fail(`accepted review requirement ${requirementId} has an invalid typed dimension ${geometryRef}`);
    values.set(geometryRef, value);
  }
  return values;
}

function featureId(value, name) {
  const result = boundedString(value, name, 80);
  if (!/^[A-Za-z0-9][A-Za-z0-9._-]*$/u.test(result)) fail(`${name} must be a stable ASCII feature ID`);
  return result;
}

function validateOuter(outer) {
  if (!record(outer)) fail("geometry.outer must be an object");
  if (outer.kind !== "rectangle") fail("polygon outer profiles are not source-verifiable in schema v2");
  exactKeys(outer, ["kind", "width", "height"], "geometry.outer rectangle");
  const width = finite(outer.width, "geometry.outer.width", 0.01);
  const height = finite(outer.height, "geometry.outer.height", 0.01);
  return [[-width / 2, -height / 2], [width / 2, -height / 2], [width / 2, height / 2], [-width / 2, height / 2]];
}

function validateGeometry(geometry) {
  if (!record(geometry)) fail("geometry must be an object");
  const featureRefs = new Set();
  const ids = new Set();
  if (geometry.kind === "sketch_extrude_v2") {
    exactKeys(geometry, ["kind", "depth", "outer", "holes"], "geometry");
    finite(geometry.depth, "geometry.depth", 0.01, 1_000);
    const polygon = validateOuter(geometry.outer);
    if (geometry.outer.kind === "rectangle") {
      featureRefs.add("outer.width");
      featureRefs.add("outer.height");
    } else featureRefs.add("outer");
    featureRefs.add("depth");
    if (!Array.isArray(geometry.holes) || geometry.holes.length > 128) fail("geometry.holes must contain at most 128 holes");
    const accepted = [];
    for (const [index, hole] of geometry.holes.entries()) {
      if (!record(hole)) fail(`geometry.holes[${index}] must be an object`);
      exactKeys(hole, ["id", "x", "y", "diameter"], `geometry.holes[${index}]`);
      hole.id = featureId(hole.id, `geometry.holes[${index}].id`);
      if (ids.has(hole.id)) fail("geometry hole IDs must be unique");
      ids.add(hole.id);
      const x = finite(hole.x, `geometry.holes[${index}].x`);
      const y = finite(hole.y, `geometry.holes[${index}].y`);
      const diameter = finite(hole.diameter, `geometry.holes[${index}].diameter`, 0.01, 1_000);
      if (!circleInside([x, y], diameter / 2, polygon)) fail(`geometry.holes[${index}] does not fit inside the outer profile`);
      if (accepted.some((previous) => Math.hypot(x - previous.x, y - previous.y) <= (diameter + previous.diameter) / 2 + 1e-6)) fail(`geometry.holes[${index}] overlaps another hole`);
      accepted.push({ x, y, diameter });
      featureRefs.add(`hole:${hole.id}`);
    }
    return featureRefs;
  }

  if (geometry.kind !== "l_angle_v1") fail("geometry.kind is unsupported");
  exactKeys(geometry, ["kind", "length", "legA", "legB", "thickness", "holes"], "geometry");
  const length = finite(geometry.length, "geometry.length", 0.01);
  const legA = finite(geometry.legA, "geometry.legA", 0.01, 1_000);
  const legB = finite(geometry.legB, "geometry.legB", 0.01, 1_000);
  const thickness = finite(geometry.thickness, "geometry.thickness", 0.01, 1_000);
  if (thickness >= legA || thickness >= legB) fail("L-angle thickness must be smaller than both outside leg dimensions");
  for (const reference of ["length", "legA", "legB", "thickness"]) featureRefs.add(reference);
  if (!Array.isArray(geometry.holes) || geometry.holes.length > 128) fail("geometry.holes must contain at most 128 holes");
  const accepted = { top: [], vertical: [] };
  for (const [index, hole] of geometry.holes.entries()) {
    if (!record(hole)) fail(`geometry.holes[${index}] must be an object`);
    exactKeys(hole, ["id", "face", "longitudinal", "offsetFromBend", "diameter"], `geometry.holes[${index}]`);
    hole.id = featureId(hole.id, `geometry.holes[${index}].id`);
    if (ids.has(hole.id)) fail("geometry hole IDs must be unique");
    ids.add(hole.id);
    if (hole.face !== "top" && hole.face !== "vertical") fail(`geometry.holes[${index}].face must be top or vertical`);
    const longitudinal = finite(hole.longitudinal, `geometry.holes[${index}].longitudinal`, 0);
    const offset = finite(hole.offsetFromBend, `geometry.holes[${index}].offsetFromBend`, 0, 1_000);
    const diameter = finite(hole.diameter, `geometry.holes[${index}].diameter`, 0.01, 1_000);
    const radius = diameter / 2;
    if (longitudinal <= radius + 1e-6 || longitudinal >= length - radius - 1e-6) fail(`geometry.holes[${index}] does not fit along the L-angle length`);
    const outsideLeg = hole.face === "top" ? legA : legB;
    if (offset <= thickness + radius + 1e-6 || offset >= outsideLeg - radius - 1e-6) fail(`geometry.holes[${index}] does not fit on the ${hole.face} face away from the bend`);
    if (accepted[hole.face].some((previous) => Math.hypot(longitudinal - previous.longitudinal, offset - previous.offset) <= radius + previous.radius + 1e-6)) fail(`geometry.holes[${index}] overlaps another ${hole.face} hole`);
    accepted[hole.face].push({ longitudinal, offset, radius });
    featureRefs.add(`hole:${hole.id}`);
  }
  return featureRefs;
}

function geometryHoleFacts(geometry) {
  return new Map(geometry.holes.map((hole) => [hole.id, geometry.kind === "l_angle_v1"
    ? { kind: "l_angle", face: hole.face, diameter: hole.diameter, longitudinal: hole.longitudinal, offsetFromBend: hole.offsetFromBend }
    : { kind: "sketch", face: "unspecified", diameter: hole.diameter, x: hole.x, y: hole.y }]));
}

function geometryNumericFacts(geometry) {
  if (geometry.kind === "l_angle_v1") return new Map([["length", geometry.length], ["legA", geometry.legA], ["legB", geometry.legB], ["thickness", geometry.thickness]]);
  const values = new Map([["depth", geometry.depth]]);
  if (geometry.outer.kind === "rectangle") {
    values.set("outer.width", geometry.outer.width);
    values.set("outer.height", geometry.outer.height);
  }
  return values;
}

function validateSourceAssertions(assertions, requirements, holeFacts, numericFacts) {
  if (!Array.isArray(assertions) || assertions.length > 256) fail("coverage.assertions must be a bounded array");
  const mappings = new Map(requirements.map((mapping) => [mapping.requirementId, mapping]));
  const assertedHoles = new Set();
  const assertedNumbers = new Set();
  const assertionKinds = new Set();
  for (const [index, assertion] of assertions.entries()) {
    if (!record(assertion)) fail(`coverage.assertions[${index}] must be an object`);
    assertion.requirementId = featureId(assertion.requirementId, `coverage.assertions[${index}].requirementId`);
    const mapping = mappings.get(assertion.requirementId);
    if (!mapping || mapping.disposition !== "modeled") fail("source assertions must bind a modeled requirement");
    if (typeof assertion.kind !== "string") fail(`coverage.assertions[${index}].kind is unsupported`);
    const assertionKey = `${assertion.requirementId}\0${assertion.kind}`;
    if (assertionKinds.has(assertionKey)) fail(`source requirement ${assertion.requirementId} repeats assertion kind ${assertion.kind}`);
    assertionKinds.add(assertionKey);
    if (assertion.kind === "dimensions") {
      exactKeys(assertion, ["requirementId", "kind", "values"], `coverage.assertions[${index}]`);
      if (!Array.isArray(assertion.values) || !assertion.values.length || assertion.values.length > 8) fail(`coverage.assertions[${index}].values is invalid`);
      const localRefs = new Set();
      for (const [valueIndex, item] of assertion.values.entries()) {
        if (!record(item)) fail(`coverage.assertions[${index}].values[${valueIndex}] is invalid`);
        exactKeys(item, ["geometryRef", "value"], `coverage.assertions[${index}].values[${valueIndex}]`);
        item.geometryRef = boundedString(item.geometryRef, `coverage.assertions[${index}].values[${valueIndex}].geometryRef`, 96);
        if (localRefs.has(item.geometryRef)) fail(`source requirement ${assertion.requirementId} repeats dimension ${item.geometryRef}`);
        localRefs.add(item.geometryRef);
        const expected = numericFacts.get(item.geometryRef);
        if (expected === undefined || Math.abs(finite(item.value, `coverage.assertions[${index}].values[${valueIndex}].value`) - expected) > 1e-9) fail(`source dimension ${item.geometryRef} does not match geometry`);
        if (!mapping.geometryRefs.includes(item.geometryRef)) fail(`source dimension ${item.geometryRef} is not mapped by its requirement`);
        if (mapping.corroboratesRequirementId === null) {
          if (assertedNumbers.has(item.geometryRef)) fail(`source dimension ${item.geometryRef} has more than one defining assertion`);
          assertedNumbers.add(item.geometryRef);
        }
      }
      continue;
    }
    if (assertion.kind !== "hole_pattern") fail(`coverage.assertions[${index}].kind is unsupported`);
    if (!new Set(["top", "vertical", "unspecified"]).has(assertion.face)) fail(`coverage.assertions[${index}].face is invalid`);
    if (!Number.isSafeInteger(assertion.count) || assertion.count < 1 || assertion.count > 128) fail(`coverage.assertions[${index}].count is invalid`);
    finite(assertion.diameter, `coverage.assertions[${index}].diameter`, 0.01, 1_000);
    const holeRefs = mapping.geometryRefs.filter((reference) => reference.startsWith("hole:"));
    if (holeRefs.length !== assertion.count) fail(`source hole count for ${assertion.requirementId} does not match mapped geometry`);
    const facts = holeRefs.map((reference) => holeFacts.get(reference.slice(5)));
    if (facts.some((hole) => !hole)) fail("source hole assertion references missing geometry");
    if (facts.every((hole) => hole.kind === "l_angle")) {
      exactKeys(assertion, ["requirementId", "kind", "face", "count", "diameter", "longitudinal", "offsetFromBend"], `coverage.assertions[${index}]`);
      if (assertion.face === "unspecified") fail("L-angle hole assertions must identify top or vertical face");
      if (!Array.isArray(assertion.longitudinal) || assertion.longitudinal.length !== assertion.count) fail("L-angle source hole stations must match the source count");
      const stations = assertion.longitudinal.map((item, stationIndex) => finite(item, `coverage.assertions[${index}].longitudinal[${stationIndex}]`));
      if (stations.some((item, stationIndex) => stationIndex > 0 && item <= stations[stationIndex - 1])) fail("L-angle source hole stations must be unique and strictly ascending");
      const expectedStations = facts.map((hole) => hole.longitudinal).sort((left, right) => left - right);
      if (stations.some((item, stationIndex) => Math.abs(item - expectedStations[stationIndex]) > 1e-9)) fail(`source hole stations for ${assertion.requirementId} do not match mapped geometry`);
      const offset = finite(assertion.offsetFromBend, `coverage.assertions[${index}].offsetFromBend`, -10_000, 1_000);
      if (facts.some((hole) => Math.abs(hole.offsetFromBend - offset) > 1e-9)) fail(`source hole bend offset for ${assertion.requirementId} does not match mapped geometry`);
    } else if (facts.every((hole) => hole.kind === "sketch")) {
      exactKeys(assertion, ["requirementId", "kind", "face", "count", "diameter", "centers"], `coverage.assertions[${index}]`);
      if (assertion.face !== "unspecified" || !Array.isArray(assertion.centers) || assertion.centers.length !== assertion.count) fail("sketch source hole centers must match the source count");
      const centers = assertion.centers.map((center, centerIndex) => {
        if (!record(center)) fail(`coverage.assertions[${index}].centers[${centerIndex}] is invalid`);
        exactKeys(center, ["x", "y"], `coverage.assertions[${index}].centers[${centerIndex}]`);
        return { x: finite(center.x, `coverage.assertions[${index}].centers[${centerIndex}].x`), y: finite(center.y, `coverage.assertions[${index}].centers[${centerIndex}].y`) };
      });
      if (centers.some((center, centerIndex) => centerIndex > 0 && (center.x < centers[centerIndex - 1].x || (center.x === centers[centerIndex - 1].x && center.y <= centers[centerIndex - 1].y)))) fail("sketch source hole centers must be unique and sorted by x then y");
      const expectedCenters = facts.map((hole) => ({ x: hole.x, y: hole.y })).sort((left, right) => left.x - right.x || left.y - right.y);
      if (centers.some((center, centerIndex) => Math.abs(center.x - expectedCenters[centerIndex].x) > 1e-9 || Math.abs(center.y - expectedCenters[centerIndex].y) > 1e-9)) fail(`source hole centers for ${assertion.requirementId} do not match mapped geometry`);
    } else fail("one source hole assertion cannot mix geometry kinds");
    for (const reference of holeRefs) {
      const hole = holeFacts.get(reference.slice(5));
      if (!hole || Math.abs(hole.diameter - assertion.diameter) > 1e-9) fail(`source hole diameter for ${assertion.requirementId} does not match mapped geometry`);
      if (assertion.face !== "unspecified" && hole.face !== assertion.face) fail(`source hole face for ${assertion.requirementId} does not match mapped geometry`);
      if (mapping.corroboratesRequirementId === null) assertedHoles.add(reference);
    }
  }
  for (const id of holeFacts.keys()) if (!assertedHoles.has(`hole:${id}`)) fail(`geometry hole ${id} has no typed source hole assertion`);
  for (const reference of numericFacts.keys()) if (!assertedNumbers.has(reference)) fail(`geometry dimension ${reference} has no typed source assertion`);
}

function validateCoverage(coverage, featureRefs, holeFacts, numericFacts, persisted) {
  if (!record(coverage)) fail("coverage must be an object");
  exactKeys(coverage, persisted ? ["requirements", "assertions", "coverageSha256"] : ["requirements"], "coverage");
  if (!Array.isArray(coverage.requirements) || !coverage.requirements.length || coverage.requirements.length > 256) fail("coverage.requirements must contain 1..256 mappings");
  const requirementIds = new Set();
  const definingMappings = new Map();
  const definingOwnerByRef = new Map();
  for (const [index, mapping] of coverage.requirements.entries()) {
    if (!record(mapping)) fail(`coverage.requirements[${index}] must be an object`);
    exactKeys(
      mapping,
      persisted
        ? ["requirementId", "disposition", "geometryRefs", "corroboratesRequirementId", "sourceSemantic"]
        : ["requirementId", "disposition", "geometryRefs", "corroboratesRequirementId"],
      `coverage.requirements[${index}]`,
    );
    mapping.requirementId = featureId(mapping.requirementId, `coverage.requirements[${index}].requirementId`);
    if (requirementIds.has(mapping.requirementId)) fail("each source requirement must be mapped exactly once");
    requirementIds.add(mapping.requirementId);
    if (mapping.disposition !== "modeled" && mapping.disposition !== "reference_only") fail(`coverage.requirements[${index}].disposition is unsupported`);
    if (!Array.isArray(mapping.geometryRefs) || mapping.geometryRefs.length > 132) fail(`coverage.requirements[${index}].geometryRefs must be a bounded array`);
    const uniqueRefs = new Set();
    mapping.geometryRefs = mapping.geometryRefs.map((item, refIndex) => {
      const reference = boundedString(item, `coverage.requirements[${index}].geometryRefs[${refIndex}]`, 96);
      if (!featureRefs.has(reference)) fail(`coverage requirement references unknown geometry feature ${reference}`);
      if (uniqueRefs.has(reference)) fail("coverage geometry references must be unique per requirement");
      uniqueRefs.add(reference);
      return reference;
    });
    if (mapping.corroboratesRequirementId !== null) {
      mapping.corroboratesRequirementId = featureId(mapping.corroboratesRequirementId, `coverage.requirements[${index}].corroboratesRequirementId`);
    }
    if (mapping.disposition === "modeled" && mapping.geometryRefs.length === 0) fail("modeled requirements must reference geometry");
    if (persisted) {
      mapping.sourceSemantic = validateSourceSemantic(mapping.sourceSemantic, `coverage.requirements[${index}].sourceSemantic`);
      if (mapping.sourceSemantic.geometryBinding === "required" && mapping.disposition !== "modeled") {
        fail(`geometry-binding requirement ${mapping.requirementId} must be modeled or corroborated`);
      }
      if (mapping.sourceSemantic.geometryBinding === "non_geometric" && mapping.disposition !== "reference_only") {
        fail(`non-geometric requirement ${mapping.requirementId} cannot define CAD geometry`);
      }
    }
    if (mapping.disposition === "reference_only") {
      if (mapping.geometryRefs.length !== 0) fail("reference-only requirements cannot reference geometry");
      if (mapping.corroboratesRequirementId !== null) fail("reference-only requirements cannot corroborate geometry");
      continue;
    }
    if (mapping.corroboratesRequirementId === null) {
      for (const reference of mapping.geometryRefs) {
        if (definingOwnerByRef.has(reference)) fail(`geometry feature ${reference} has more than one defining requirement`);
        definingOwnerByRef.set(reference, mapping.requirementId);
      }
      definingMappings.set(mapping.requirementId, new Set(mapping.geometryRefs));
      continue;
    }
    const definingRefs = definingMappings.get(mapping.corroboratesRequirementId);
    if (!definingRefs) fail(`corroborating requirement ${mapping.requirementId} must name an earlier defining requirement`);
    if (mapping.geometryRefs.some((reference) => !definingRefs.has(reference))) {
      fail(`corroborating requirement ${mapping.requirementId} geometryRefs must be a subset of ${mapping.corroboratesRequirementId}`);
    }
  }
  for (const reference of featureRefs) if (!definingOwnerByRef.has(reference)) fail(`geometry feature ${reference} has no defining source requirement`);
  if (persisted) validateSourceAssertions(coverage.assertions, coverage.requirements, holeFacts, numericFacts);
  return [...requirementIds];
}

function validateRequestCommon(value, persisted) {
  if (!record(value)) fail("CAD request must be an object");
  exactKeys(value, persisted ? CAD_REQUEST_KEYS : CAD_AUTHORING_REQUEST_KEYS, "CAD request");
  if (value.schemaVersion !== 2 || value.units !== "mm") fail("CAD request must use schemaVersion 2 and millimetres");
  value.partName = boundedString(value.partName, "partName", 120);
  if (!Array.isArray(value.assumptions) || value.assumptions.length > 32) fail("assumptions must contain at most 32 strings");
  value.assumptions = value.assumptions.map((item, index) => boundedString(item, `assumptions[${index}]`, 2_048));
  if (value.assumptions.some((item) => DISHONEST_OMISSION.test(item))) fail("visible or required geometry cannot be omitted from an accepted CAD request");
  if (!Array.isArray(value.unresolvedDecisions) || value.unresolvedDecisions.length) fail("unresolvedDecisions must be an empty array");
  const featureRefs = validateGeometry(value.geometry);
  const mappedRequirementIds = validateCoverage(value.coverage, featureRefs, geometryHoleFacts(value.geometry), geometryNumericFacts(value.geometry), persisted);
  return { featureRefs, mappedRequirementIds };
}

export function validateCadRequest(value) {
  const { mappedRequirementIds } = validateRequestCommon(value, true);
  if (!record(value.sourceBinding)) fail("sourceBinding must be an object");
  exactKeys(value.sourceBinding, ["intakeSha256", "reviewSha256", "requirementIds"], "sourceBinding");
  for (const field of ["intakeSha256", "reviewSha256"]) if (typeof value.sourceBinding[field] !== "string" || !SHA256_PATTERN.test(value.sourceBinding[field])) fail(`sourceBinding.${field} must be a SHA-256 digest`);
  if (!Array.isArray(value.sourceBinding.requirementIds) || !value.sourceBinding.requirementIds.length || value.sourceBinding.requirementIds.length > 256) fail("sourceBinding.requirementIds must contain 1..256 IDs");
  const boundIds = value.sourceBinding.requirementIds.map((item, index) => featureId(item, `sourceBinding.requirementIds[${index}]`));
  if (new Set(boundIds).size !== boundIds.length) fail("sourceBinding requirement IDs must be unique");
  if (boundIds.length !== mappedRequirementIds.length || boundIds.some((item, index) => item !== mappedRequirementIds[index])) fail("coverage mappings must exactly match the bound source requirements in order");
  if (typeof value.coverage.coverageSha256 !== "string" || !SHA256_PATTERN.test(value.coverage.coverageSha256)) fail("coverage.coverageSha256 must be a SHA-256 digest");
  const expectedCoverageSha256 = sha256Hex(canonical({ sourceBinding: value.sourceBinding, requirements: value.coverage.requirements, assertions: value.coverage.assertions }));
  if (value.coverage.coverageSha256 !== expectedCoverageSha256) fail("coverage digest does not match the bound source requirements");
  if (Buffer.byteLength(canonical(value), "utf8") > MAX_CAD_REQUEST_BYTES) fail("CAD request exceeds the bounded payload size");
  const encoded = `${JSON.stringify(value, null, 2)}\n`;
  return { value, encoded };
}

function sameFileSnapshot(left, right) {
  return left.dev === right.dev
    && left.ino === right.ino
    && left.size === right.size
    && left.mtimeNs === right.mtimeNs
    && left.ctimeNs === right.ctimeNs;
}

async function withBoundRegularFile(path, boundaryRoot, options, reader) {
  const { exactParent = false, minimumBytes, maximumBytes, label } = options;
  if (!Number.isInteger(constants.O_NOFOLLOW) || constants.O_NOFOLLOW === 0) fail("Factory runtime must support O_NOFOLLOW source reads");
  const boundaryReal = await realpath(boundaryRoot);
  const candidateParentReal = await realpath(dirname(path));
  const parentRelative = relative(boundaryReal, candidateParentReal);
  if ((exactParent && parentRelative !== "")
    || (!exactParent && (parentRelative === ".." || parentRelative.startsWith(`..${sep}`)))) {
    fail("CAD source binding escaped the Factory project boundary");
  }
  const pathStat = await lstat(path, { bigint: true });
  if (!pathStat.isFile() || pathStat.isSymbolicLink()
    || pathStat.size < BigInt(minimumBytes) || pathStat.size > BigInt(maximumBytes)) {
    fail(`${label} must be a bounded regular project file`);
  }
  const actual = await realpath(path);
  const actualRelative = relative(boundaryReal, actual);
  if ((!actualRelative || actualRelative === ".." || actualRelative.startsWith(`..${sep}`))
    || (exactParent && dirname(actual) !== boundaryReal)) {
    fail("CAD source binding escaped the Factory project boundary");
  }
  let handle;
  try {
    try {
      handle = await open(path, constants.O_RDONLY | constants.O_NOFOLLOW);
    } catch (error) {
      if (error?.code === "ELOOP") fail(`${label} must be a bounded regular project file`);
      throw error;
    }
    const held = await handle.stat({ bigint: true });
    if (!held.isFile() || !sameFileSnapshot(pathStat, held)) fail(`${label} changed during secure open`);
    const result = await reader(handle, held);
    const after = await handle.stat({ bigint: true });
    if (!sameFileSnapshot(held, after)) fail(`${label} changed during verification`);
    return result;
  } finally {
    if (handle) await handle.close().catch(() => {});
  }
}

async function readExactFileHandle(handle, size, label) {
  const length = Number(size);
  const bytes = Buffer.allocUnsafe(length);
  let offset = 0;
  while (offset < length) {
    const { bytesRead } = await handle.read(bytes, offset, length - offset, offset);
    if (bytesRead === 0) fail(`${label} changed during verification`);
    offset += bytesRead;
  }
  const extra = Buffer.allocUnsafe(1);
  if ((await handle.read(extra, 0, 1, length)).bytesRead !== 0) fail(`${label} changed during verification`);
  return bytes;
}

async function hashProjectAttachment(projectRoot, projectPath, expectedSha256) {
  const relativePath = boundedString(projectPath, "project-intake.json attachment projectPath", MAX_SOURCE_LENGTH);
  if (relativePath.startsWith("/") || relativePath.startsWith("\\") || /^[A-Za-z]:[\\/]/u.test(relativePath)) {
    fail("project-intake.json attachment path must be project-relative");
  }
  const segments = relativePath.split(/[\\/]+/u);
  if (segments.some((segment) => !segment || segment === "." || segment === "..")) {
    fail("project-intake.json attachment path traversal is not allowed");
  }
  const candidate = resolve(projectRoot, ...segments);
  const actualDigest = await withBoundRegularFile(candidate, projectRoot, {
    minimumBytes: 1,
    maximumBytes: MAX_ATTACHMENT_BYTES,
    label: "project-intake.json attachment",
  }, async (handle, held) => {
    const hash = createHash("sha256");
    for await (const chunk of handle.createReadStream({ autoClose: false, start: 0, end: Number(held.size) - 1 })) hash.update(chunk);
    return hash.digest("hex");
  });
  if (actualDigest !== expectedSha256) fail("project-intake.json attachment digest does not match the current source file");
}

async function validateIntake(value, reviewSha256, projectRoot) {
  if (!record(value) || value.schemaVersion !== 1) fail("project-intake.json must use the supported Factory intake schema");
  if (!Array.isArray(value.attachments) || !value.attachments.length || value.attachments.length > 256) fail("project-intake.json must contain source attachments");
  const paths = new Set();
  for (const [index, attachment] of value.attachments.entries()) {
    if (!record(attachment)) fail(`project-intake.json attachment ${index} is invalid`);
    const projectPath = boundedString(attachment.projectPath, `project-intake.json attachments[${index}].projectPath`, 1_024);
    if (paths.has(projectPath)) fail("project-intake.json attachment paths must be unique");
    paths.add(projectPath);
    if (typeof attachment.sha256 !== "string" || !SHA256_PATTERN.test(attachment.sha256)) fail(`project-intake.json attachments[${index}].sha256 is invalid`);
    await hashProjectAttachment(projectRoot, projectPath, attachment.sha256);
  }
  if (!record(value.gates)) fail("project-intake.json gates are required");
  exactKeys(value.gates, ["extraction", "humanConfirmation", "parametricCad", "manufacturingExport", "reviewSha256"], "project-intake.json gates");
  if (value.gates.extraction !== "complete" || value.gates.parametricCad !== "ready") fail("Factory intake extraction and parametric CAD review must be complete before CAD authoring");
  if (value.gates.humanConfirmation !== "required" || value.gates.manufacturingExport !== "blocked") fail("Factory intake approval and manufacturing boundaries are invalid");
  if (value.gates.reviewSha256 !== reviewSha256) fail("project-intake.json does not bind the current accepted drawing review");
}

function validateReview(value) {
  if (!record(value) || !Array.isArray(value.requirements) || !value.requirements.length || value.requirements.length > 256) fail(".factory/review-data.json must contain reviewed requirements");
  if (value.reviewState !== "accepted" || !record(value.humanReview)) fail("drawing review must be durably accepted by a human before CAD authoring");
  exactKeys(value.humanReview, ["reviewedAt", "reviewedBy"], "review humanReview");
  const reviewedAt = boundedString(value.humanReview.reviewedAt, "review humanReview.reviewedAt", 64);
  if (!Number.isFinite(Date.parse(reviewedAt))) fail("review humanReview.reviewedAt is invalid");
  boundedString(value.humanReview.reviewedBy, "review humanReview.reviewedBy", 160);
  if (!Array.isArray(value.conflicts) || value.conflicts.length || !Array.isArray(value.decisions) || value.decisions.length) fail("review conflicts and unresolved decisions must be empty before CAD authoring");
  if (!Array.isArray(value.resolutions) || value.resolutions.length > 256) fail("accepted drawing review resolutions must be a bounded array");
  const resolutionKeys = new Set();
  for (const [index, resolution] of value.resolutions.entries()) {
    if (!record(resolution)) fail(`review resolutions[${index}] is invalid`);
    exactKeys(resolution, ["kind", "index", "source", "resolution"], `review resolutions[${index}]`);
    if (resolution.kind !== "conflict" && resolution.kind !== "decision") fail(`review resolutions[${index}].kind is invalid`);
    if (!Number.isSafeInteger(resolution.index) || resolution.index < 0) fail(`review resolutions[${index}].index is invalid`);
    boundedString(resolution.source, `review resolutions[${index}].source`, 2_048);
    boundedString(resolution.resolution, `review resolutions[${index}].resolution`, 2_048);
    const key = `${resolution.kind}:${resolution.index}`;
    if (resolutionKeys.has(key)) fail("accepted review resolutions must be unique");
    resolutionKeys.add(key);
  }
  const ids = [];
  const records = new Map();
  for (const [index, requirement] of value.requirements.entries()) {
    if (!record(requirement)) fail(`review requirements[${index}] is invalid`);
    exactKeys(requirement, ["id", "label", "verbatim", "normalized", "confidence", "provenance", "state"], `review requirements[${index}]`);
    const id = featureId(requirement.id, `review requirements[${index}].id`);
    if (records.has(id)) fail("review requirement IDs must be unique");
    if (!RESOLVED_REVIEW_STATES.has(requirement.state)) fail("every review requirement must be confirmed or revised before CAD authoring");
    const label = boundedString(requirement.label, `review requirements[${index}].label`, 2_048);
    const verbatim = boundedString(requirement.verbatim, `review requirements[${index}].verbatim`, 2_048);
    const normalized = boundedString(requirement.normalized, `review requirements[${index}].normalized`, 2_048);
    boundedString(requirement.confidence, `review requirements[${index}].confidence`, 80);
    boundedString(requirement.provenance, `review requirements[${index}].provenance`, 2_048);
    const searchable = [label, verbatim, normalized].join(" ");
    ids.push(id);
    records.set(id, {
      label,
      verbatim,
      normalized,
      searchable,
      numericSource: normalized,
      sourceSemantic: requirementSourceSemantic(id, label, verbatim, normalized),
    });
  }
  return { ids, records };
}

function compileAcceptedReview(reviewArtifact, review) {
  const dimensionEntries = new Map();
  for (const requirementId of review.ids) {
    const requirement = review.records.get(requirementId);
    for (const [geometryRef, value] of typedDimensions(requirementId, requirement.numericSource)) {
      if (dimensionEntries.has(geometryRef)) {
        const previous = dimensionEntries.get(geometryRef);
        if (Math.abs(previous.value - value) > 1e-9) fail(`accepted review contains conflicting typed dimension ${geometryRef}`);
        previous.requirementIds.push(requirementId);
        continue;
      }
      dimensionEntries.set(geometryRef, { requirementIds: [requirementId], value });
    }
  }

  const lAngleRefs = ["length", "legA", "legB", "thickness"];
  const sketchProfileRefs = ["outer.width", "outer.height"];
  const sketchDepthAliases = ["depth", "thickness"].filter((reference) => dimensionEntries.has(reference));
  const hasLAngle = lAngleRefs.every((reference) => dimensionEntries.has(reference));
  const hasSketchProfile = sketchProfileRefs.every((reference) => dimensionEntries.has(reference));
  if (hasSketchProfile && sketchDepthAliases.length > 1) {
    fail("accepted rectangular plate review must use exactly one of dim(depth) or dim(thickness)");
  }
  const hasSketch = hasSketchProfile && sketchDepthAliases.length === 1;
  if (hasLAngle === hasSketch) fail("accepted review does not select exactly one supported typed geometry");
  const selectedDimensionEntries = hasLAngle
    ? new Map(lAngleRefs.map((reference) => [reference, dimensionEntries.get(reference)]))
    : new Map([
        ...sketchProfileRefs.map((reference) => [reference, dimensionEntries.get(reference)]),
        ["depth", dimensionEntries.get(sketchDepthAliases[0])],
      ]);
  const allowedDimensions = new Set(hasLAngle
    ? lAngleRefs
    : [...sketchProfileRefs, sketchDepthAliases[0]]);
  for (const reference of dimensionEntries.keys()) {
    if (!allowedDimensions.has(reference)) fail(`accepted review mixes unsupported typed dimension ${reference} into the selected geometry`);
  }

  const geometry = hasLAngle
    ? {
        kind: "l_angle_v1",
        length: dimensionEntries.get("length").value,
        legA: dimensionEntries.get("legA").value,
        legB: dimensionEntries.get("legB").value,
        thickness: dimensionEntries.get("thickness").value,
        holes: [],
      }
    : {
        kind: "sketch_extrude_v2",
        depth: selectedDimensionEntries.get("depth").value,
        outer: {
          kind: "rectangle",
          width: selectedDimensionEntries.get("outer.width").value,
          height: selectedDimensionEntries.get("outer.height").value,
        },
        holes: [],
      };

  const refsByRequirement = new Map(review.ids.map((id) => [id, []]));
  for (const [reference, entry] of selectedDimensionEntries) {
    for (const requirementId of entry.requirementIds) refsByRequirement.get(requirementId).push(reference);
  }
  const faceCounters = { top: 0, vertical: 0, unspecified: 0 };
  for (const requirementId of review.ids) {
    const requirement = review.records.get(requirementId);
    const normalized = requirement.numericSource.normalize("NFKC");
    const hasHoleTokens = /(?:^|;)\s*(?:face|count|diameter|centers|longitudinal|offsetFromBend)\s*=/u.test(normalized);
    if (!hasHoleTokens) continue;
    const assertion = holeAssertionFromReview(requirementId, normalized, geometry);
    const references = refsByRequirement.get(requirementId);
    for (let index = 0; index < assertion.count; index += 1) {
      faceCounters[assertion.face] += 1;
      const prefix = assertion.face === "unspecified" ? "hole" : assertion.face;
      const id = `${prefix}-${String(faceCounters[assertion.face]).padStart(2, "0")}`;
      geometry.holes.push(geometry.kind === "l_angle_v1"
        ? {
            id,
            face: assertion.face,
            longitudinal: assertion.longitudinal[index],
            offsetFromBend: assertion.offsetFromBend,
            diameter: assertion.diameter,
          }
        : {
            id,
            x: assertion.centers[index].x,
            y: assertion.centers[index].y,
            diameter: assertion.diameter,
          });
      references.push(`hole:${id}`);
    }
  }

  const requirements = review.ids.map((requirementId) => {
    const source = review.records.get(requirementId);
    const geometryRefs = refsByRequirement.get(requirementId);
    if (geometryRefs.length) {
      const dimensionOwners = new Set(geometryRefs
        .filter((reference) => !reference.startsWith("hole:"))
        .map((reference) => selectedDimensionEntries.get(reference)?.requirementIds[0])
        .filter(Boolean));
      if (dimensionOwners.size > 1 || (dimensionOwners.size === 1 && !dimensionOwners.has(requirementId)
        && geometryRefs.some((reference) => reference.startsWith("hole:")))) {
        fail(`accepted review requirement ${requirementId} mixes defining and corroborating geometry`);
      }
      const soleOwner = dimensionOwners.size === 1 ? [...dimensionOwners][0] : requirementId;
      return {
        requirementId,
        disposition: "modeled",
        geometryRefs,
        corroboratesRequirementId: soleOwner === requirementId ? null : soleOwner,
      };
    }
    if (source.sourceSemantic.geometryBinding === "required") {
      fail(`geometry-binding requirement ${requirementId} is not representable by the selected typed geometry`);
    }
    return { requirementId, disposition: "reference_only", geometryRefs: [], corroboratesRequirementId: null };
  });

  return {
    partName: boundedString(reviewArtifact.title || reviewArtifact.documentId, "accepted review title", 120),
    geometry,
    coverage: { requirements },
    assumptions: [],
    unresolvedDecisions: [],
  };
}

function holeAssertionFromReview(requirementId, normalized, geometry) {
  const clauses = normalized.normalize("NFKC").split(";").map((item) => item.trim()).filter(Boolean);
  const tokens = new Map();
  for (const clause of clauses) {
    if (TYPED_DIMENSION_CLAUSE_PATTERN.test(clause)) continue;
    const match = clause.match(/^([A-Za-z][A-Za-z]*)\s*=\s*(.+)$/u);
    if (!match) fail(`accepted review requirement ${requirementId} contains malformed typed hole grammar`);
    const [, key, rawValue] = match;
    if (!TYPED_HOLE_KEYS.has(key)) fail(`accepted review requirement ${requirementId} contains unknown typed hole token ${key}`);
    if (tokens.has(key)) fail(`accepted review requirement ${requirementId} repeats typed hole token ${key}`);
    tokens.set(key, rawValue.trim());
  }

  const expectedKeys = geometry.kind === "l_angle_v1"
    ? ["face", "count", "diameter", "longitudinal", "offsetFromBend"]
    : ["face", "count", "diameter", "centers"];
  if (tokens.size !== expectedKeys.length || expectedKeys.some((key) => !tokens.has(key))) {
    fail(`accepted review requirement ${requirementId} must use exact typed hole grammar: ${expectedKeys.map((key) => `${key}=...`).join("; ")}`);
  }

  const face = tokens.get("face");
  const expectedFaces = geometry.kind === "l_angle_v1" ? new Set(["top", "vertical"]) : new Set(["unspecified"]);
  if (!expectedFaces.has(face)) fail(`accepted review requirement ${requirementId} has invalid typed hole face ${face}`);

  const countText = tokens.get("count");
  const count = /^\d+$/u.test(countText) ? Number(countText) : Number.NaN;
  if (!Number.isSafeInteger(count) || count < 1 || count > 128) fail(`accepted review requirement ${requirementId} has invalid typed hole count`);
  const diameterText = tokens.get("diameter");
  const diameter = TYPED_NUMBER_PATTERN.test(diameterText) ? Number(diameterText) : Number.NaN;
  if (!Number.isFinite(diameter) || diameter <= 0 || diameter > 1_000) fail(`accepted review requirement ${requirementId} has invalid typed hole diameter`);

  if (geometry.kind === "l_angle_v1") {
    const longitudinalText = tokens.get("longitudinal");
    if (!TYPED_NUMBER_LIST_PATTERN.test(longitudinalText)) fail(`accepted review requirement ${requirementId} has invalid typed longitudinal list`);
    const longitudinal = [...longitudinalText.matchAll(/[+-]?(?:\d+(?:\.\d+)?|\.\d+)/gu)]
      .map((item) => Number(item[0]));
    if (longitudinal.length !== count || longitudinal.some((item, index) => index > 0 && item <= longitudinal[index - 1])) fail(`accepted review requirement ${requirementId} has incomplete, duplicate, or unsorted longitudinal stations`);
    const offsetText = tokens.get("offsetFromBend");
    const offsetFromBend = TYPED_NUMBER_PATTERN.test(offsetText) ? Number(offsetText) : Number.NaN;
    if (!Number.isFinite(offsetFromBend) || offsetFromBend < 0 || offsetFromBend > 1_000) fail(`accepted review requirement ${requirementId} has invalid typed offsetFromBend`);
    return { requirementId, kind: "hole_pattern", face, count, diameter, longitudinal, offsetFromBend };
  }

  const centersText = tokens.get("centers");
  if (!TYPED_CENTER_LIST_PATTERN.test(centersText)) fail(`accepted review requirement ${requirementId} has invalid typed centers list`);
  const centers = [...centersText.matchAll(/\(\s*([+-]?(?:\d+(?:\.\d+)?|\.\d+))\s*,\s*([+-]?(?:\d+(?:\.\d+)?|\.\d+))\s*\)/gu)]
    .map((item) => ({ x: Number(item[1]), y: Number(item[2]) }));
  if (centers.length !== count || centers.some((center, index) => index > 0 && (center.x < centers[index - 1].x || (center.x === centers[index - 1].x && center.y <= centers[index - 1].y)))) fail(`accepted review requirement ${requirementId} has incomplete, duplicate, or unsorted sketch centers`);
  return { requirementId, kind: "hole_pattern", face, count, diameter, centers };
}

function deriveSourceAssertions(review, geometry, requirements) {
  const numericFacts = geometryNumericFacts(geometry);
  const mappingById = new Map(requirements.map((mapping) => [mapping.requirementId, mapping]));
  const sourceDimensionsByRequirement = new Map(review.ids.map((id) => [
    id,
    typedDimensions(id, review.records.get(id).numericSource),
  ]));
  if (geometry.kind === "sketch_extrude_v2") {
    const extrusionAliases = new Set();
    for (const dimensions of sourceDimensionsByRequirement.values()) {
      if (dimensions.has("depth")) extrusionAliases.add("depth");
      if (dimensions.has("thickness")) extrusionAliases.add("thickness");
    }
    if (extrusionAliases.size > 1) {
      fail("accepted rectangular plate review must use exactly one of dim(depth) or dim(thickness)");
    }
    for (const dimensions of sourceDimensionsByRequirement.values()) {
      if (!dimensions.has("thickness")) continue;
      const thickness = dimensions.get("thickness");
      dimensions.delete("thickness");
      dimensions.set("depth", thickness);
    }
  }
  const assertions = [];
  for (const id of review.ids) {
    const recordValue = review.records.get(id);
    const mapping = mappingById.get(id);
    if (!mapping || mapping.disposition !== "modeled") continue;
    const holeRefs = mapping.geometryRefs.filter((reference) => reference.startsWith("hole:"));
    const hasTypedHoleTokens = /(?:^|;)\s*(?:face|count|diameter|centers|longitudinal|offsetFromBend)\s*=/u.test(recordValue.numericSource.normalize("NFKC"));
    if (holeRefs.length) assertions.push(holeAssertionFromReview(id, recordValue.numericSource, geometry));
    else if (hasTypedHoleTokens) fail(`accepted review requirement ${id} contains typed hole tokens but maps no holes`);
    const targetRefs = mapping.geometryRefs.filter((reference) => !reference.startsWith("hole:") && numericFacts.has(reference));
    const sourceDimensions = sourceDimensionsByRequirement.get(id);
    for (const geometryRef of sourceDimensions.keys()) {
      if (!targetRefs.includes(geometryRef)) fail(`accepted review requirement ${id} typed dimension ${geometryRef} is not mapped by that requirement`);
    }
    if (!targetRefs.length) continue;
    const values = targetRefs.map((geometryRef) => {
      const expected = numericFacts.get(geometryRef);
      if (expected === undefined) return null;
      const sourceValue = sourceDimensions.get(geometryRef);
      if (sourceValue === undefined) fail(`accepted review requirement ${id} lacks typed dimension dim(${geometryRef})=<number> mm`);
      if (Math.abs(sourceValue - expected) > 1e-9) fail(`accepted review requirement ${id} typed dimension ${geometryRef} does not match geometry`);
      return { geometryRef, value: expected };
    }).filter(Boolean);
    if (values.length) assertions.push({ requirementId: id, kind: "dimensions", values });
  }
  return assertions;
}

async function readBoundJson(path, parent) {
  const label = path.endsWith("project-intake.json") ? "project-intake.json" : ".factory/review-data.json";
  const bytes = await withBoundRegularFile(path, parent, {
    exactParent: true,
    minimumBytes: 2,
    maximumBytes: MAX_BOUND_SOURCE_BYTES,
    label,
  }, (handle, held) => readExactFileHandle(handle, held.size, label));
  let value;
  try { value = JSON.parse(bytes.toString("utf8")); } catch { fail("CAD source binding JSON is invalid"); }
  return { value, sha256: sha256Hex(bytes) };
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
  const env = options.env || process.env;
  const cwd = await validateProjectCwd(options.cwd || process.cwd(), env);
  const factoryDirectory = join(cwd, ".factory");
  const factoryReal = await realpath(factoryDirectory);
  const factoryStat = await lstat(factoryDirectory);
  if (!factoryStat.isDirectory() || factoryStat.isSymbolicLink() || dirname(factoryReal) !== cwd) {
    fail("Factory artifact directory must be a regular project-local directory");
  }

  const intakeArtifact = await readBoundJson(join(cwd, "project-intake.json"), cwd);
  const reviewArtifact = await readBoundJson(join(factoryReal, "review-data.json"), factoryReal);
  await validateIntake(intakeArtifact.value, reviewArtifact.sha256, cwd);
  const review = validateReview(reviewArtifact.value);

  // Schema version and units are trusted protocol invariants, not evidence for
  // the model to reproduce. Accept legacy callers that send the exact constants,
  // while filling them server-side for the smaller model-facing tool contract.
  let authoredInput = input;
  if (record(input) && input.mode === CAD_COMPILE_MODE) {
    exactKeys(input, ["mode"], "CAD compile request");
    authoredInput = compileAcceptedReview(reviewArtifact.value, review);
  }
  const authoring = normalizeCadAuthoringRequest(authoredInput);
  const { mappedRequirementIds } = validateRequestCommon(authoring, false);
  if (mappedRequirementIds.length !== review.ids.length || mappedRequirementIds.some((item, index) => item !== review.ids[index])) {
    fail("coverage must map every reviewed requirement exactly once and in source order");
  }
  for (const mapping of authoring.coverage.requirements) {
    const source = review.records.get(mapping.requirementId);
    if (!source) fail("coverage references a requirement outside the bound review");
    if (source.sourceSemantic.geometryBinding === "required" && mapping.disposition !== "modeled") {
      fail(`geometry-binding requirement ${mapping.requirementId} must be modeled or corroborated`);
    }
    if (source.sourceSemantic.geometryBinding === "non_geometric" && mapping.disposition !== "reference_only") {
      fail(`non-geometric requirement ${mapping.requirementId} cannot define CAD geometry`);
    }
  }

  const sourceBinding = {
    intakeSha256: intakeArtifact.sha256,
    reviewSha256: reviewArtifact.sha256,
    requirementIds: review.ids,
  };
  const requirements = authoring.coverage.requirements.map((mapping) => ({
    ...mapping,
    sourceSemantic: review.records.get(mapping.requirementId).sourceSemantic,
  }));
  const assertions = deriveSourceAssertions(review, authoring.geometry, requirements);
  const value = {
    schemaVersion: authoring.schemaVersion,
    units: authoring.units,
    partName: authoring.partName,
    geometry: authoring.geometry,
    sourceBinding,
    coverage: {
      requirements,
      assertions,
      coverageSha256: sha256Hex(canonical({ sourceBinding, requirements, assertions })),
    },
    assumptions: authoring.assumptions,
    unresolvedDecisions: authoring.unresolvedDecisions,
  };
  const { encoded } = validateCadRequest(value);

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
    intakeSha256: value.sourceBinding.intakeSha256,
    reviewSha256: value.sourceBinding.reviewSha256,
    coverageSha256: value.coverage.coverageSha256,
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
    description: "Deterministically compile the accepted typed drawing review, or validate a complete source-covered Factory CAD model, and atomically bind it to the project intake.",
    inputSchema: {
      oneOf: [
        {
          type: "object",
          additionalProperties: false,
          required: ["mode"],
          properties: {
            mode: { const: CAD_COMPILE_MODE, description: "Compile only the already accepted, typed, product-local drawing review." },
          },
        },
        {
          type: "object",
          additionalProperties: false,
          required: CAD_MODEL_AUTHORED_KEYS,
          properties: {
        partName: { type: "string", minLength: 1, maxLength: 120 },
        geometry: {
          oneOf: [
            {
              type: "object", additionalProperties: false, required: ["kind", "depth", "outer", "holes"],
              properties: {
                kind: { const: "sketch_extrude_v2" }, depth: { type: "number", exclusiveMinimum: 0, maximum: 1_000 },
                outer: { type: "object", additionalProperties: false, required: ["kind", "width", "height"], properties: { kind: { const: "rectangle" }, width: { type: "number", exclusiveMinimum: 0, maximum: 10_000 }, height: { type: "number", exclusiveMinimum: 0, maximum: 10_000 } } },
                holes: { type: "array", maxItems: 128, items: { type: "object", additionalProperties: false, required: ["id", "x", "y", "diameter"], properties: { id: { type: "string", pattern: "^[A-Za-z0-9][A-Za-z0-9._-]*$", maxLength: 80 }, x: { type: "number", minimum: -10_000, maximum: 10_000 }, y: { type: "number", minimum: -10_000, maximum: 10_000 }, diameter: { type: "number", exclusiveMinimum: 0, maximum: 1_000 } } } },
              },
            },
            {
              type: "object", additionalProperties: false, required: ["kind", "length", "legA", "legB", "thickness", "holes"],
              properties: {
                kind: { const: "l_angle_v1" }, length: { type: "number", exclusiveMinimum: 0, maximum: 10_000 }, legA: { type: "number", exclusiveMinimum: 0, maximum: 1_000 }, legB: { type: "number", exclusiveMinimum: 0, maximum: 1_000 }, thickness: { type: "number", exclusiveMinimum: 0, maximum: 1_000 },
                holes: { type: "array", maxItems: 128, items: { type: "object", additionalProperties: false, required: ["id", "face", "longitudinal", "offsetFromBend", "diameter"], properties: { id: { type: "string", pattern: "^[A-Za-z0-9][A-Za-z0-9._-]*$", maxLength: 80 }, face: { type: "string", enum: ["top", "vertical"] }, longitudinal: { type: "number", minimum: 0, maximum: 10_000 }, offsetFromBend: { type: "number", minimum: 0, maximum: 1_000 }, diameter: { type: "number", exclusiveMinimum: 0, maximum: 1_000 } } } },
              },
            },
          ],
        },
        coverage: { type: "object", additionalProperties: false, required: ["requirements"], properties: { requirements: { type: "array", minItems: 1, maxItems: 256, items: { type: "object", additionalProperties: false, required: ["requirementId", "disposition", "geometryRefs", "corroboratesRequirementId"], properties: { requirementId: { type: "string", pattern: "^[A-Za-z0-9][A-Za-z0-9._-]*$", maxLength: 80 }, disposition: { type: "string", enum: ["modeled", "reference_only"] }, geometryRefs: { type: "array", maxItems: 132, items: { type: "string", minLength: 1, maxLength: 96 } }, corroboratesRequirementId: { anyOf: [{ type: "null" }, { type: "string", pattern: "^[A-Za-z0-9][A-Za-z0-9._-]*$", maxLength: 80 }] } } } } } },
            assumptions: { type: "array", maxItems: 32, items: { type: "string", minLength: 1, maxLength: 2_048 } },
            unresolvedDecisions: { type: "array", maxItems: 0 },
          },
        },
      ],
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
