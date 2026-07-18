/**
 * gen-factory-samples.mjs — regenerate src/lib/factorySampleSketches.ts from the
 * factory handwritten-sketch corpus manifest. Run from projects/shinrai:
 *   node frontend/scripts/gen-factory-samples.mjs
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const repo = resolve(here, "../..");
const manifestPath = resolve(repo, "factory/eval/corpus/handwritten-sketch/manifest.json");
const outPath = resolve(repo, "frontend/src/lib/factorySampleSketches.ts");

// Engineering-drawing-friendly bilingual titles, keyed by corpus id.
const TITLES = {
    inch_bracket: ["Bracket (inch)", "ブラケット（インチ）"],
    ja_phi_disk: ["φ30 disk", "φ30 円板"],
    ja_plate_t10: ["Plate t=10", "板 t=10"],
    ja_thickness_base: ["Thickness base", "厚み基準板"],
    plate_with_hole: ["Plate with hole", "穴あき板"],
    rect_two_holes: ["Plate, 2 holes", "2穴プレート"],
    rect_with_hole_2d: ["Rect + hole (2D)", "矩形＋穴"],
    simple_rect_2d: ["Simple rectangle", "矩形"],
    wide_plate: ["Wide plate", "ワイド板"],
    tall_block: ["Tall block", "縦ブロック"],
    circle_2d: ["Circle (2D)", "円 (2D)"],
    circle_extrude: ["Extruded circle", "押出し円"],
    polygon_2d: ["Polygon (2D)", "多角形 (2D)"],
    triangle_extrude: ["Extruded triangle", "押出し三角形"],
};

const manifest = JSON.parse(readFileSync(manifestPath, "utf8"));
const items = (manifest.samples || []).map((s) => {
    const t = TITLES[s.id] || [s.id.replace(/_/g, " "), s.id.replace(/_/g, " ")];
    return {
        id: s.id,
        title_en: t[0],
        title_ja: t[1],
        image: `/factory/samples/${s.id}.png`,
        ocr_labels: s.ocr_labels || [],
    };
});

const header = [
    "/**",
    " * factorySampleSketches.ts — GENERATED from",
    " * factory/eval/corpus/handwritten-sketch/manifest.json (do not hand-edit).",
    " * The verified handwritten-sketch corpus, bundled as static /public assets so",
    " * the Factory Assistant can offer them as attachable example sketches WITHOUT",
    " * the factory backend — the prototype-preview fallback, same spirit as the",
    " * pages usingSample pattern.",
    " * Regenerate: node frontend/scripts/gen-factory-samples.mjs",
    " * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社",
    " */",
    "export interface FactorySampleSketch {",
    "    id: string;",
    "    title_en: string;",
    "    title_ja: string;",
    "    /** Static path under /public. */",
    "    image: string;",
    '    /** Real OCR dimension labels from the corpus (e.g. "t=10", "φ30mm"). */',
    "    ocr_labels: string[];",
    "}",
    "",
    `export const FACTORY_SAMPLE_SKETCHES: FactorySampleSketch[] = ${JSON.stringify(items, null, 4)};`,
    "",
].join("\n");

writeFileSync(outPath, header);
console.log(`wrote ${items.length} samples → ${outPath}`);
