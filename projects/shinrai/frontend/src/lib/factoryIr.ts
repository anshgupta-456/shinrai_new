/** SketchIR draft helpers for FACTORY operator clarify UI. */

export type FactoryIrDraft = {
    units: "mm" | "in";
    plateId: string;
    width: number;
    height: number;
    extrudeHeight: number;
    hasHole: boolean;
    holeId: string;
    holeDiameter: number;
    holeCx: number;
    holeCy: number;
};

type RectEntity = { kind?: string; id?: string; width?: number; height?: number; corner?: number[] };
type HoleFeature = { kind?: string; id?: string; center?: number[]; diameter?: number };
type ExtrudeOp = { kind?: string; profile?: string; height?: number };

export function irToDraft(ir: Record<string, unknown> | null | undefined): FactoryIrDraft {
    const entities = (ir?.entities as RectEntity[] | undefined) ?? [];
    const features = (ir?.features as HoleFeature[] | undefined) ?? [];
    const ops = (ir?.ops as ExtrudeOp[] | undefined) ?? [];
    const rect = entities.find((e) => e.kind === "rect") ?? entities[0] ?? {};
    const hole = features.find((f) => f.kind === "hole");
    const extrude = ops.find((o) => o.kind === "extrude");
    const units = ir?.units === "in" ? "in" : "mm";
    const w = Number(rect.width) || 100;
    const h = Number(rect.height) || 60;
    const cx = hole?.center?.[0] ?? w / 2;
    const cy = hole?.center?.[1] ?? h / 2;
    const meta = (ir?.metadata as Record<string, unknown> | undefined) ?? {};
    const metaHeight = Number(meta.thickness ?? meta.preview_extrude_height);
    const defaultExtrude = units === "in" ? 0.08 : 2;
    return {
        units,
        plateId: String(rect.id ?? "plate"),
        width: w,
        height: h,
        extrudeHeight:
            Number(extrude?.height) || (metaHeight > 0 ? metaHeight : defaultExtrude),
        hasHole: Boolean(hole),
        holeId: String(hole?.id ?? "h1"),
        holeDiameter: Number(hole?.diameter) || 8,
        holeCx: cx,
        holeCy: cy,
    };
}

export function draftToIr(draft: FactoryIrDraft, base?: Record<string, unknown> | null): Record<string, unknown> {
    const view = typeof base?.view === "string" ? base.view : "front";
    const ir: Record<string, unknown> = {
        units: draft.units,
        view,
        entities: [
            {
                kind: "rect",
                id: draft.plateId,
                corner: [0, 0],
                width: draft.width,
                height: draft.height,
            },
        ],
        dimensions: [
            { type: "linear", id: "w", value: draft.width, target: `${draft.plateId}.w` },
            { type: "linear", id: "h", value: draft.height, target: `${draft.plateId}.h` },
        ],
        features: [],
        ops: [{ kind: "extrude", profile: draft.plateId, height: draft.extrudeHeight }],
        clarify: [],
    };
    if (draft.hasHole) {
        (ir.features as unknown[]).push({
            kind: "hole",
            id: draft.holeId,
            center: [draft.holeCx, draft.holeCy],
            diameter: draft.holeDiameter,
        });
        (ir.dimensions as unknown[]).push({
            type: "diameter",
            id: "hole_d",
            value: draft.holeDiameter,
            target: draft.holeId,
        });
    }
    return ir;
}
