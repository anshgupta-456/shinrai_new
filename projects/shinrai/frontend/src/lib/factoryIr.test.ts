import { describe, expect, it } from "vitest";
import { draftToIr, irToDraft } from "./factoryIr";

describe("irToDraft plate sizing", () => {
    it("prefers labeled 360×80 over collapsed entity 80×6", () => {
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
        expect(draft.width).toBe(360);
        expect(draft.height).toBe(80);
        expect(draft.extrudeHeight).toBe(3);
        expect(draft.holes).toHaveLength(2);
    });

    it("keeps real hole diameters when a spacing dim targets h1", () => {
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
        expect(draft.holes.map((h) => h.diameter)).toEqual([4, 4]);
        expect(draft.width).toBe(360);
    });

    it("draftToIr emits all holes and drops stale verify_report", () => {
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
            },
            base,
        );
        expect((ir.features as unknown[]).length).toBe(2);
        expect((ir.metadata as Record<string, unknown>).verify_report).toBeUndefined();
        expect((ir.metadata as Record<string, unknown>).ocr_text).toBe("t=3");
        expect((ir.metadata as Record<string, unknown>).operator_confirmed).toBe(true);
    });

    it("prefers labeled h over larger noisy ocr_h on multi-view sheets", () => {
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
        expect(draft.width).toBe(230);
        expect(draft.height).toBe(160);
    });

    it("does not downgrade L-profile IR when Review draft is still plate mode", () => {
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
        expect(plateDraft.mode).toBe("plate");
        const out = draftToIr(plateDraft, base);
        expect((out.ops as Array<{ kind: string }>).some((o) => o.kind === "sheet_bend")).toBe(true);
        expect((out.entities as Array<{ kind: string }>)[0].kind).toBe("polygon");
    });
});
