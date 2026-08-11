import { test } from "node:test";
import assert from "node:assert/strict";

import { confirmExtractedIr, draftToIr, irToDraft } from "../../src/lib/factoryIr.ts";

test("irToDraft prefers labeled 360x80 over collapsed entity 80x6", () => {
    const draft = irToDraft({
        units: "mm",
        entities: [{ kind: "rect", id: "plate", corner: [0, 0], width: 80, height: 6 }],
        dimensions: [
            { type: "linear", id: "w", value: 360, target: "plate.w" },
            { type: "linear", id: "h", value: 80, target: "plate.h" },
            { type: "linear", id: "t", value: 3, target: "plate.t" },
            { type: "linear", id: "ocr_w", value: 80, target: "plate.w" },
            { type: "linear", id: "ocr_h", value: 6, target: "plate.h" },
        ],
        features: [
            { kind: "hole", id: "h1", center: [30, 40], diameter: 4 },
            { kind: "hole", id: "h2", center: [90, 40], diameter: 4 },
        ],
        ops: [{ kind: "extrude", profile: "plate", height: 3 }],
    });
    assert.equal(draft.width, 360);
    assert.equal(draft.height, 80);
    assert.equal(draft.extrudeHeight, 3);
    assert.equal(draft.holes.length, 2);
});

test("irToDraft keeps real hole diameters when a spacing dim targets h1", () => {
    const draft = irToDraft({
        units: "mm",
        entities: [{ kind: "rect", id: "plate", corner: [0, 0], width: 360, height: 80 }],
        dimensions: [
            { type: "linear", id: "w", value: 360, target: "plate.w" },
            { type: "linear", id: "h", value: 80, target: "plate.h" },
            { type: "diameter", id: "ocr_hole_d", value: 114, target: "h1" },
        ],
        features: [
            { kind: "hole", id: "h1", center: [30, 40], diameter: 4 },
            { kind: "hole", id: "h2", center: [90, 40], diameter: 4 },
        ],
        ops: [{ kind: "extrude", profile: "plate", height: 3 }],
    });
    assert.deepEqual(
        draft.holes.map((h) => h.diameter),
        [4, 4],
    );
    assert.equal(draft.width, 360);
});

test("draftToIr emits all holes and drops stale verify_report", () => {
    const base = {
        view: "front",
        metadata: { verify_report: { ok: false }, ocr_text: "t=3" },
    };
    const ir = draftToIr(
        {
            mode: "plate",
            units: "mm",
            plateId: "plate",
            width: 360,
            height: 80,
            extrudeHeight: 3,
            hasHole: true,
            holeId: "h1",
            holeDiameter: 4,
            holeCx: 30,
            holeCy: 40,
            profileId: "profile",
            points: [],
            revolveAngle: 360,
            holes: [
                { id: "h1", diameter: 4, cx: 30, cy: 40 },
                { id: "h2", diameter: 4, cx: 90, cy: 40 },
            ],
            diskDiameter: 100,
        },
        base,
    );
    assert.equal((ir.features as unknown[]).length, 2);
    assert.equal((ir.metadata as Record<string, unknown>).verify_report, undefined);
    assert.equal((ir.metadata as Record<string, unknown>).ocr_text, "t=3");
    assert.equal((ir.metadata as Record<string, unknown>).operator_confirmed, true);
});

test("irToDraft prefers labeled h over larger noisy ocr_h on multi-view sheets", () => {
    const draft = irToDraft({
        units: "mm",
        entities: [{ kind: "rect", id: "box", corner: [0, 0], width: 230, height: 160 }],
        dimensions: [
            { type: "linear", id: "w", value: 230, target: "box.w" },
            { type: "linear", id: "h", value: 160, target: "box.h" },
            { type: "linear", id: "ocr_w", value: 230, target: "box.w" },
            { type: "linear", id: "ocr_h", value: 227, target: "box.h" },
        ],
        features: [{ kind: "hole", id: "h1", center: [115, 80], diameter: 4.5 }],
        ops: [{ kind: "extrude", profile: "box", height: 2 }],
    });
    assert.equal(draft.width, 230);
    assert.equal(draft.height, 160);
});

test("draftToIr does not downgrade L-profile IR when Review draft is still plate mode", () => {
    const base = {
        units: "mm",
        entities: [
            {
                kind: "polygon",
                id: "l_profile",
                points: [
                    [0, 0],
                    [227, 0],
                    [227, 10],
                    [10, 10],
                    [10, 157],
                    [0, 157],
                ],
            },
        ],
        dimensions: [
            { type: "linear", id: "leg_a", value: 227, target: "l_profile" },
            { type: "linear", id: "leg_b", value: 157, target: "l_profile" },
        ],
        features: [],
        ops: [
            { kind: "extrude", profile: "l_profile", height: 10 },
            { kind: "sheet_bend", profile: "l_profile", angle_deg: 90, radius: 4.5, axis: "edge_0" },
        ],
        metadata: { ocr_text: "L型" },
    };
    const plateDraft = irToDraft({
        units: "mm",
        entities: [{ kind: "rect", id: "box", corner: [0, 0], width: 230, height: 227 }],
        ops: [{ kind: "extrude", profile: "box", height: 2 }],
        features: [],
        dimensions: [],
    });
    assert.equal(plateDraft.mode, "plate");
    const out = draftToIr(plateDraft, base);
    assert.equal((out.ops as Array<{ kind: string }>).some((o) => o.kind === "sheet_bend"), true);
    assert.equal((out.entities as Array<{ kind: string }>)[0].kind, "polygon");
});

test("irToDraft syncs labeled outer Ø onto disk mode (not plate 100×60 defaults)", () => {
    const draft = irToDraft({
        units: "mm",
        entities: [
            { kind: "circle", id: "outer_circle", center: [0, 0], diameter: 2 },
            { kind: "circle", id: "inner_circle", center: [0, 0], diameter: 62 },
        ],
        dimensions: [
            { type: "diameter", id: "d1", value: 100, target: "outer_circle" },
            { type: "diameter", id: "d2", value: 62, target: "inner_circle" },
            { type: "linear", id: "t1", value: 0.5, target: "plate_thickness" },
        ],
        features: [
            { kind: "hole", id: "h1", center: [0, 0], diameter: 2 },
            { kind: "hole", id: "h2", center: [0, 0], diameter: 6 },
        ],
        ops: [{ kind: "extrude", profile: "outer_circle", height: 0.75 }],
    });
    assert.equal(draft.mode, "disk");
    assert.equal(draft.diskDiameter, 100);
    assert.equal(draft.extrudeHeight, 0.5);
    assert.equal(draft.holes.length, 2);
    const ir = draftToIr(draft, {
        units: "mm",
        entities: [
            { kind: "circle", id: "outer_circle", center: [0, 0], diameter: 2 },
            { kind: "circle", id: "inner_circle", center: [0, 0], diameter: 62 },
        ],
        dimensions: [{ type: "diameter", id: "d1", value: 100, target: "outer_circle" }],
        features: [{ kind: "hole", id: "h1", center: [0, 0], diameter: 2 }],
        ops: [{ kind: "extrude", profile: "outer_circle", height: 0.75 }],
    });
    const outer = (ir.entities as Array<{ id: string; kind: string; diameter: number }>).find(
        (e) => e.id === "outer_circle",
    );
    assert.equal(outer?.kind, "circle");
    assert.equal(outer?.diameter, 100);
    assert.equal((ir.ops as Array<{ height: number }>)[0].height, 0.5);
});

test("confirmExtractedIr materializes labeled diameters before submit", () => {
    const out = confirmExtractedIr({
        units: "mm",
        entities: [{ kind: "circle", id: "outer_circle", center: [0, 0], diameter: 2 }],
        dimensions: [{ type: "diameter", id: "d1", value: 100, target: "outer_circle" }],
        features: [],
        ops: [{ kind: "extrude", profile: "outer_circle", height: 1 }],
        clarify: [{ code: "dimension_mismatch", message_en: "x" }],
        metadata: { verify_report: { ok: false } },
    });
    assert.equal((out.entities as Array<{ diameter: number }>)[0].diameter, 100);
    assert.deepEqual(out.clarify, []);
    assert.equal((out.metadata as Record<string, unknown>).verify_report, undefined);
    assert.equal((out.metadata as Record<string, unknown>).operator_confirmed, true);
});
