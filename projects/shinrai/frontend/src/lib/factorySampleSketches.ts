/**
 * factorySampleSketches.ts — GENERATED from
 * factory/eval/corpus/handwritten-sketch/manifest.json (do not hand-edit).
 * The verified handwritten-sketch corpus, bundled as static /public assets so
 * the Factory Assistant can offer them as attachable example sketches WITHOUT
 * the factory backend — the prototype-preview fallback, same spirit as the
 * pages usingSample pattern.
 * Regenerate: node frontend/scripts/gen-factory-samples.mjs
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
export interface FactorySampleSketch {
    id: string;
    title_en: string;
    title_ja: string;
    /** Static path under /public. */
    image: string;
    /** Real OCR dimension labels from the corpus (e.g. "t=10", "φ30mm"). */
    ocr_labels: string[];
}

export const FACTORY_SAMPLE_SKETCHES: FactorySampleSketch[] = [
    {
        "id": "inch_bracket",
        "title_en": "Bracket (inch)",
        "title_ja": "ブラケット（インチ）",
        "image": "/factory/samples/inch_bracket.png",
        "ocr_labels": [
            "4 in",
            "2 in",
            "t=0.5 in"
        ]
    },
    {
        "id": "ja_phi_disk",
        "title_en": "φ30 disk",
        "title_ja": "φ30 円板",
        "image": "/factory/samples/ja_phi_disk.png",
        "ocr_labels": [
            "φ30mm",
            "t=5",
            "厚=5",
            "φ30"
        ]
    },
    {
        "id": "ja_plate_t10",
        "title_en": "Plate t=10",
        "title_ja": "板 t=10",
        "image": "/factory/samples/ja_plate_t10.png",
        "ocr_labels": [
            "80 mm",
            "50 mm",
            "t=10",
            "厚=10"
        ]
    },
    {
        "id": "ja_thickness_base",
        "title_en": "Thickness base",
        "title_ja": "厚み基準板",
        "image": "/factory/samples/ja_thickness_base.png",
        "ocr_labels": [
            "100 mm",
            "40 mm",
            "φ6",
            "t=8",
            "厚=8"
        ]
    },
    {
        "id": "triangle_extrude",
        "title_en": "Extruded triangle",
        "title_ja": "押出し三角形",
        "image": "/factory/samples/triangle_extrude.png",
        "ocr_labels": [
            "t=6",
            "厚=6"
        ]
    },
    {
        "id": "circle_2d",
        "title_en": "Circle (2D)",
        "title_ja": "円 (2D)",
        "image": "/factory/samples/circle_2d.png",
        "ocr_labels": [
            "φ20mm"
        ]
    },
    {
        "id": "circle_extrude",
        "title_en": "Extruded circle",
        "title_ja": "押出し円",
        "image": "/factory/samples/circle_extrude.png",
        "ocr_labels": [
            "φ40mm",
            "t=10",
            "厚=10"
        ]
    },
    {
        "id": "plate_with_hole",
        "title_en": "Plate with hole",
        "title_ja": "穴あき板",
        "image": "/factory/samples/plate_with_hole.png",
        "ocr_labels": [
            "120 mm",
            "80 mm",
            "φ10",
            "t=15",
            "厚=15"
        ]
    },
    {
        "id": "polygon_2d",
        "title_en": "Polygon (2D)",
        "title_ja": "多角形 (2D)",
        "image": "/factory/samples/polygon_2d.png",
        "ocr_labels": []
    },
    {
        "id": "rect_two_holes",
        "title_en": "Plate, 2 holes",
        "title_ja": "2穴プレート",
        "image": "/factory/samples/rect_two_holes.png",
        "ocr_labels": [
            "100 mm",
            "50 mm",
            "φ6",
            "t=8",
            "厚=8"
        ]
    },
    {
        "id": "rect_with_hole_2d",
        "title_en": "Rect + hole (2D)",
        "title_ja": "矩形＋穴",
        "image": "/factory/samples/rect_with_hole_2d.png",
        "ocr_labels": [
            "60 mm",
            "40 mm",
            "φ8"
        ]
    },
    {
        "id": "simple_rect_2d",
        "title_en": "Simple rectangle",
        "title_ja": "矩形",
        "image": "/factory/samples/simple_rect_2d.png",
        "ocr_labels": [
            "50 mm",
            "30 mm"
        ]
    },
    {
        "id": "tall_block",
        "title_en": "Tall block",
        "title_ja": "縦ブロック",
        "image": "/factory/samples/tall_block.png",
        "ocr_labels": [
            "30 mm",
            "t=60",
            "厚=60"
        ]
    },
    {
        "id": "wide_plate",
        "title_en": "Wide plate",
        "title_ja": "ワイド板",
        "image": "/factory/samples/wide_plate.png",
        "ocr_labels": [
            "200 mm",
            "20 mm",
            "t=3",
            "厚=3"
        ]
    }
];
