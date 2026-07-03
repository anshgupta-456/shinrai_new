/** SketchIR draft helpers for FACTORY operator clarify UI.
 *
 * Supports plate (rect+extrude+holes), polygon+revolve, and polygon+extrude.
 * Never silently downgrade a polygon profile to a rectangle.
 */

export type FactoryProfileMode = "plate" | "polygon_revolve" | "polygon_extrude";

export type PolygonPoint = { x: number; y: number };

export type FactoryHoleDraft = {
    id: string;
    diameter: number;
    cx: number;
    cy: number;
};

export type FactoryIrDraft = {
    mode: FactoryProfileMode;
    units: "mm" | "in";
    /** plate mode */
    plateId: string;
    width: number;
    height: number;
    extrudeHeight: number;
    hasHole: boolean;
    holeId: string;
    holeDiameter: number;
    holeCx: number;
    holeCy: number;
    /** polygon modes */
    profileId: string;
    points: PolygonPoint[];
    revolveAngle: number;
    holes: FactoryHoleDraft[];
};

type EntityLike = {
    kind?: string;
    id?: string;
    width?: number;
    height?: number;
    corner?: number[];
    points?: number[][];
    center?: number[];
    diameter?: number;
};
type HoleFeature = { kind?: string; id?: string; center?: number[]; diameter?: number };
type ExtrudeOp = { kind?: string; profile?: string; height?: number };
type RevolveOp = { kind?: string; profile?: string; angle?: number };

function positive(n: unknown, fallback: number): number {
    const v = Number(n);
    return Number.isFinite(v) && v > 0 ? v : fallback;
}

function parsePoints(raw: number[][] | undefined): PolygonPoint[] {
    if (!Array.isArray(raw)) return [];
    return raw
        .filter((p) => Array.isArray(p) && p.length >= 2)
        .map((p, i) => ({
            x: Number(p[0]) || 0,
            y: Number(p[1]) || 0,
        }))
        .filter((p) => Number.isFinite(p.x) && Number.isFinite(p.y));
}

export function inferProfileMode(ir: Record<string, unknown> | null | undefined): FactoryProfileMode {
    const entities = (ir?.entities as EntityLike[] | undefined) ?? [];
    const ops = (ir?.ops as Array<ExtrudeOp | RevolveOp> | undefined) ?? [];
    const revolve = ops.find((o) => o.kind === "revolve");
    if (revolve?.profile) {
        const poly = entities.find((e) => e.kind === "polygon" && e.id === revolve.profile);
        if (poly && (poly.points?.length ?? 0) >= 3) return "polygon_revolve";
    }
    const extrude = ops.find((o) => o.kind === "extrude");
    if (extrude?.profile) {
        const poly = entities.find((e) => e.kind === "polygon" && e.id === extrude.profile);
        if (poly && (poly.points?.length ?? 0) >= 3) return "polygon_extrude";
    }
    return "plate";
}

function holesFromIr(features: HoleFeature[] | undefined): FactoryHoleDraft[] {
    return (features ?? [])
        .filter((f) => f.kind === "hole")
        .map((f, i) => ({
            id: String(f.id ?? `h${i + 1}`),
            diameter: positive(f.diameter, 8),
            cx: Number(f.center?.[0]) || 0,
            cy: Number(f.center?.[1]) || 0,
        }));
}

export function irToDraft(ir: Record<string, unknown> | null | undefined): FactoryIrDraft {
    const entities = (ir?.entities as EntityLike[] | undefined) ?? [];
    const features = (ir?.features as HoleFeature[] | undefined) ?? [];
    const ops = (ir?.ops as Array<ExtrudeOp | RevolveOp> | undefined) ?? [];
    const units = ir?.units === "in" ? "in" : "mm";
    const meta = (ir?.metadata as Record<string, unknown> | undefined) ?? {};
    const metaHeight = positive(meta.thickness ?? meta.preview_extrude_height, 0);
    const defaultExtrude = units === "in" ? 0.08 : 2;
    const holes = holesFromIr(features);
    const hole = holes[0];
    const mode = inferProfileMode(ir);

    if (mode === "polygon_revolve") {
        const revolve = ops.find((o) => o.kind === "revolve") as RevolveOp | undefined;
        const profileId = String(revolve?.profile ?? "profile");
        const poly = entities.find((e) => e.kind === "polygon" && e.id === profileId) ?? entities.find((e) => e.kind === "polygon");
        return {
            mode,
            units,
            plateId: "plate",
            width: 100,
            height: 60,
            extrudeHeight: defaultExtrude,
            hasHole: holes.length > 0,
            holeId: hole?.id ?? "h1",
            holeDiameter: hole?.diameter ?? 8,
            holeCx: hole?.cx ?? 0,
            holeCy: hole?.cy ?? 0,
            profileId: String(poly?.id ?? profileId),
            points: parsePoints(poly?.points),
            revolveAngle: positive(revolve?.angle, 360),
            holes,
        };
    }

    if (mode === "polygon_extrude") {
        const extrude = ops.find((o) => o.kind === "extrude") as ExtrudeOp | undefined;
        const profileId = String(extrude?.profile ?? "profile");
        const poly = entities.find((e) => e.kind === "polygon" && e.id === profileId) ?? entities.find((e) => e.kind === "polygon");
        return {
            mode,
            units,
            plateId: "plate",
            width: 100,
            height: 60,
            extrudeHeight: positive(extrude?.height, metaHeight > 0 ? metaHeight : defaultExtrude),
            hasHole: holes.length > 0,
            holeId: hole?.id ?? "h1",
            holeDiameter: hole?.diameter ?? 8,
            holeCx: hole?.cx ?? 0,
            holeCy: hole?.cy ?? 0,
            profileId: String(poly?.id ?? profileId),
            points: parsePoints(poly?.points),
            revolveAngle: 360,
            holes,
        };
    }

    const rect = entities.find((e) => e.kind === "rect") ?? {};
    const extrude = ops.find((o) => o.kind === "extrude") as ExtrudeOp | undefined;
    const w = positive(rect.width, 100);
    const h = positive(rect.height, 60);
    return {
        mode: "plate",
        units,
        plateId: String(rect.id ?? "plate"),
        width: w,
        height: h,
        extrudeHeight: positive(extrude?.height, metaHeight > 0 ? metaHeight : defaultExtrude),
        hasHole: Boolean(hole),
        holeId: hole?.id ?? "h1",
        holeDiameter: hole?.diameter ?? 8,
        holeCx: hole?.cx ?? w / 2,
        holeCy: hole?.cy ?? h / 2,
        profileId: "profile",
        points: [],
        revolveAngle: 360,
        holes,
    };
}

function buildHoleFeatures(holes: FactoryHoleDraft[]): HoleFeature[] {
    return holes.map((h) => ({
        kind: "hole",
        id: h.id,
        center: [h.cx, h.cy],
        diameter: h.diameter,
    }));
}

function mergeBaseFields(out: Record<string, unknown>, base?: Record<string, unknown> | null): Record<string, unknown> {
    if (!base) return out;
    if (base.view) out.view = base.view;
    if (base.metadata && typeof base.metadata === "object") {
        out.metadata = { ...(base.metadata as Record<string, unknown>) };
    }
    if (Array.isArray(base.dimensions) && base.dimensions.length > 0) {
        out.dimensions = base.dimensions;
    }
    return out;
}

export function draftToIr(draft: FactoryIrDraft, base?: Record<string, unknown> | null): Record<string, unknown> {
    if (draft.mode === "polygon_revolve" && draft.points.length >= 3) {
        const ir: Record<string, unknown> = {
            units: draft.units,
            view: typeof base?.view === "string" ? base.view : "side",
            entities: [
                {
                    kind: "polygon",
                    id: draft.profileId,
                    points: draft.points.map((p) => [p.x, p.y]),
                },
            ],
            dimensions: Array.isArray(base?.dimensions) ? base.dimensions : [],
            features: buildHoleFeatures(draft.holes),
            ops: [{ kind: "revolve", profile: draft.profileId, angle: draft.revolveAngle }],
            clarify: [],
        };
        return mergeBaseFields(ir, base);
    }

    if (draft.mode === "polygon_extrude" && draft.points.length >= 3) {
        const ir: Record<string, unknown> = {
            units: draft.units,
            view: typeof base?.view === "string" ? base.view : "front",
            entities: [
                {
                    kind: "polygon",
                    id: draft.profileId,
                    points: draft.points.map((p) => [p.x, p.y]),
                },
            ],
            dimensions: Array.isArray(base?.dimensions) ? base.dimensions : [],
            features: buildHoleFeatures(draft.holes),
            ops: [{ kind: "extrude", profile: draft.profileId, height: draft.extrudeHeight }],
            clarify: [],
        };
        return mergeBaseFields(ir, base);
    }

    const ir: Record<string, unknown> = {
        units: draft.units,
        view: typeof base?.view === "string" ? base.view : "front",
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
    return mergeBaseFields(ir, base);
}

/** Operator confirms extracted IR as-is (clears clarify flags for finalize). */
export function confirmExtractedIr(base: Record<string, unknown>): Record<string, unknown> {
    const out = structuredClone(base);
    out.clarify = [];
    return out;
}
