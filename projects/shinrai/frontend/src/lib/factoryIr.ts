/** SketchIR draft helpers for FACTORY operator clarify UI.
 *
 * Supports plate (rect+extrude+holes), disk (circle+extrude+holes),
 * polygon+revolve, and polygon+extrude.
 * Never silently downgrade a polygon/disk profile to a rectangle.
 */

export type FactoryProfileMode = "plate" | "disk" | "polygon_revolve" | "polygon_extrude";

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
    /** disk mode — outer circle diameter */
    diskDiameter: number;
    /** polygon / disk profile id */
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
type DimLike = { type?: string; id?: string; target?: string; value?: number; dim_type?: string };
type ExtrudeOp = { kind?: string; profile?: string; height?: number };
type RevolveOp = { kind?: string; profile?: string; angle?: number };

const PREVIEW_HEIGHT_RATIO = 0.18;
const MIN_PREVIEW_HEIGHT_MM = 3;
const MAX_PREVIEW_HEIGHT_MM = 12;
const MIN_PREVIEW_HEIGHT_IN = 0.125;
const MAX_PREVIEW_HEIGHT_IN = 0.5;

function clamp(n: number, lo: number, hi: number): number {
    return Math.max(lo, Math.min(hi, n));
}

/** Match backend resolve._infer_preview_extrude_height for operator clarify defaults. */
function inferExtrudeHeight(
    ops: Array<ExtrudeOp | RevolveOp>,
    dimensions: DimLike[] | undefined,
    meta: Record<string, unknown>,
    units: "mm" | "in",
    profileSpan: number,
    defaultExtrude: number,
): number {
    const thicknessDims = (dimensions ?? [])
        .filter((d) => {
            const target = String(d.target ?? "").toLowerCase();
            const id = String(d.id ?? "").toLowerCase();
            const semantic = String(d.dim_type ?? "").toLowerCase();
            return (
                d.type === "thickness" ||
                semantic === "thickness" ||
                id.includes("thick") ||
                id === "t" ||
                ["thickness", "t", "depth", "extrude", "height", "plate_thickness"].includes(target) ||
                target.includes("thickness") ||
                target.endsWith(".t")
            );
        })
        .map((d) => positive(d.value, 0))
        .filter((v) => v >= 0.1 && v <= 50);

    if (thicknessDims.length > 0) {
        return Math.max(...thicknessDims);
    }

    const extrude = ops.find((o) => o.kind === "extrude") as ExtrudeOp | undefined;
    const fromOp = positive(extrude?.height, 0);
    if (fromOp > 0) return fromOp;

    for (const key of ["preview_extrude_height", "thickness", "extrude_height"] as const) {
        const v = positive(meta[key], 0);
        if (v > 0) return v;
    }

    if (profileSpan > 0) {
        if (units === "in") {
            return Math.round(clamp(profileSpan * PREVIEW_HEIGHT_RATIO, MIN_PREVIEW_HEIGHT_IN, MAX_PREVIEW_HEIGHT_IN) * 1000) / 1000;
        }
        return Math.round(clamp(profileSpan * PREVIEW_HEIGHT_RATIO, MIN_PREVIEW_HEIGHT_MM, MAX_PREVIEW_HEIGHT_MM) * 1000) / 1000;
    }

    return defaultExtrude;
}

function positive(n: unknown, fallback: number): number {
    const v = Number(n);
    return Number.isFinite(v) && v > 0 ? v : fallback;
}

function parsePoints(raw: number[][] | undefined): PolygonPoint[] {
    if (!Array.isArray(raw)) return [];
    return raw
        .filter((p) => Array.isArray(p) && p.length >= 2)
        .map((p) => ({
            x: Number(p[0]) || 0,
            y: Number(p[1]) || 0,
        }))
        .filter((p) => Number.isFinite(p.x) && Number.isFinite(p.y));
}

export function inferProfileMode(ir: Record<string, unknown> | null | undefined): FactoryProfileMode {
    const entities = (ir?.entities as EntityLike[] | undefined) ?? [];
    const ops = (ir?.ops as Array<ExtrudeOp | RevolveOp | { kind?: string; profile?: string }> | undefined) ?? [];
    const revolve = ops.find((o) => o.kind === "revolve");
    if (revolve?.profile) {
        const poly = entities.find((e) => e.kind === "polygon" && e.id === revolve.profile);
        if (poly && (poly.points?.length ?? 0) >= 3) return "polygon_revolve";
    }
    // L-profile / sheet_bend solids are polygon+extrude (plus optional sheet_bend op).
    const hasSheetBend = ops.some((o) => o.kind === "sheet_bend");
    const extrude = ops.find((o) => o.kind === "extrude");
    if (extrude?.profile) {
        const poly = entities.find((e) => e.kind === "polygon" && e.id === extrude.profile);
        if (poly && (poly.points?.length ?? 0) >= 3) return "polygon_extrude";
        const circle = entities.find((e) => e.kind === "circle" && e.id === extrude.profile);
        if (circle) return "disk";
    }
    if (hasSheetBend) {
        const poly = entities.find((e) => e.kind === "polygon" && (e.points?.length ?? 0) >= 3);
        if (poly) return "polygon_extrude";
    }
    // Any polygon profile with ≥3 points wins over a stale flat-plate draft.
    const anyPoly = entities.find((e) => e.kind === "polygon" && (e.points?.length ?? 0) >= 3);
    if (anyPoly && extrude) return "polygon_extrude";
    const hasRect = entities.some((e) => e.kind === "rect");
    const circles = entities.filter((e) => e.kind === "circle");
    if (!hasRect && circles.length > 0) return "disk";
    return "plate";
}

function holesFromIr(
    features: HoleFeature[] | undefined,
    dimensions?: DimLike[],
): FactoryHoleDraft[] {
    return (features ?? [])
        .filter((f) => f.kind === "hole")
        .map((f, i) => {
            const id = String(f.id ?? `h${i + 1}`);
            const fromEntity = positive(f.diameter, 0);
            const fromDim = dimValue(dimensions, (d) => {
                const t = String(d.target ?? "");
                const typ = String(d.type ?? "");
                return t === id && (typ === "diameter" || typ === "linear" || typ === "radius");
            });
            // Prefer plausible hole Ø (≤50) over spacing misreads (e.g. 114).
            let diameter = fromEntity > 0 ? fromEntity : 8;
            if (fromDim > 0 && fromDim <= 50 && (fromEntity <= 0 || fromDim >= fromEntity * 0.5)) {
                diameter = fromDim;
            }
            return {
                id,
                diameter,
                cx: Number(f.center?.[0]) || 0,
                cy: Number(f.center?.[1]) || 0,
            };
        });
}

/** Prefer labeled dimensions when entity size clearly disagrees (common OCR underfit). */
function dimValue(
    dimensions: DimLike[] | undefined,
    match: (d: DimLike) => boolean,
): number {
    for (const d of dimensions ?? []) {
        if (!match(d)) continue;
        const v = positive(d.value, 0);
        if (v > 0) return v;
    }
    return 0;
}

function resolvePlateSize(
    rect: EntityLike,
    dimensions: DimLike[] | undefined,
): { width: number; height: number } {
    const entityW = positive(rect.width, 0);
    const entityH = positive(rect.height, 0);
    // Prefer canonical labeled dims (id w/h, target plate.w/h) over noisy ocr_* siblings.
    const dimW =
        dimValue(dimensions, (d) => {
            const t = String(d.target ?? "").toLowerCase();
            const id = String(d.id ?? "").toLowerCase();
            return (t.endsWith(".w") || id === "w" || t === "plate.w" || t === "box.w") && !id.startsWith("ocr_");
        }) ||
        dimValue(dimensions, (d) => {
            const id = String(d.id ?? "").toLowerCase();
            return id === "ocr_w" || String(d.target ?? "").toLowerCase().endsWith(".w");
        });
    const dimH =
        dimValue(dimensions, (d) => {
            const t = String(d.target ?? "").toLowerCase();
            const id = String(d.id ?? "").toLowerCase();
            return (
                (t.endsWith(".h") || id === "h" || t === "plate.h" || t === "box.h") &&
                !id.includes("extrude") &&
                !id.startsWith("ocr_")
            );
        }) ||
        dimValue(dimensions, (d) => {
            const id = String(d.id ?? "").toLowerCase();
            const t = String(d.target ?? "").toLowerCase();
            return (id === "ocr_h" || t.endsWith(".h")) && !id.includes("extrude");
        });

    // Prefer the larger credible labeled dim when entity is tiny vs a clear drawing size
    // (e.g. entity 80×6 but dims say 360×80 for "t=3×80×360").
    let width = entityW > 0 ? entityW : 100;
    let height = entityH > 0 ? entityH : 60;
    if (dimW > 0 && (entityW <= 0 || (dimW >= entityW * 1.5 && dimW >= 20))) {
        width = dimW;
    } else if (dimW > 0 && entityW > 0 && Math.abs(dimW - entityW) / entityW < 0.15) {
        width = dimW;
    }
    if (dimH > 0 && (entityH <= 0 || (dimH >= entityH * 1.5 && dimH >= 10))) {
        height = dimH;
    } else if (dimH > 0 && entityH > 0 && Math.abs(dimH - entityH) / entityH < 0.15) {
        height = dimH;
    }
    // If both dims look like L×W and entity swapped/collapsed height, take dim pair.
    if (dimW > 0 && dimH > 0 && entityH > 0 && entityH < 10 && dimH >= 20) {
        width = Math.max(dimW, dimH) === dimW ? dimW : Math.max(dimW, width);
        height = dimH;
    }
    // When entity and labeled h agree but a larger ocr_h disagrees (common on multi-view
    // sheets where ocr_h is an overall/side-view span), keep the entity/labeled pair.
    const labeledH = dimValue(dimensions, (d) => {
        const id = String(d.id ?? "").toLowerCase();
        return id === "h" || id === "d_h";
    });
    const ocrH = dimValue(dimensions, (d) => String(d.id ?? "").toLowerCase() === "ocr_h");
    if (labeledH > 0 && entityH > 0 && Math.abs(labeledH - entityH) / entityH < 0.2) {
        height = labeledH;
    } else if (
        ocrH > 0 &&
        entityH > 0 &&
        labeledH <= 0 &&
        ocrH > entityH * 1.2 &&
        Math.abs(height - ocrH) < 0.01
    ) {
        // Prefer entity when the only larger candidate is a noisy ocr_* sibling.
        height = entityH;
    }
    return { width: positive(width, 100), height: positive(height, 60) };
}

function resolveDiskDiameter(
    circle: EntityLike,
    dimensions: DimLike[] | undefined,
): number {
    const entityD = positive(circle.diameter, 0);
    const id = String(circle.id ?? "");
    const labeled =
        dimValue(dimensions, (d) => {
            const t = String(d.target ?? "");
            const typ = String(d.type ?? "");
            const dimId = String(d.id ?? "").toLowerCase();
            return (
                t === id &&
                (typ === "diameter" || typ === "linear") &&
                !dimId.startsWith("ocr_")
            );
        }) ||
        dimValue(dimensions, (d) => {
            const t = String(d.target ?? "");
            const typ = String(d.type ?? "");
            return t === id && (typ === "diameter" || typ === "linear");
        });
    if (labeled > 0 && (entityD <= 0 || labeled >= entityD * 1.5 || entityD < 10)) {
        return labeled;
    }
    if (labeled > 0 && entityD > 0 && Math.abs(labeled - entityD) / entityD < 0.15) {
        return labeled;
    }
    return positive(entityD || labeled, 100);
}

function emptyDraft(partial: Partial<FactoryIrDraft>): FactoryIrDraft {
    return {
        mode: "plate",
        units: "mm",
        plateId: "plate",
        width: 100,
        height: 60,
        extrudeHeight: 2,
        hasHole: false,
        holeId: "h1",
        holeDiameter: 8,
        holeCx: 0,
        holeCy: 0,
        diskDiameter: 100,
        profileId: "profile",
        points: [],
        revolveAngle: 360,
        holes: [],
        ...partial,
    };
}

export function irToDraft(ir: Record<string, unknown> | null | undefined): FactoryIrDraft {
    const entities = (ir?.entities as EntityLike[] | undefined) ?? [];
    const features = (ir?.features as HoleFeature[] | undefined) ?? [];
    const ops = (ir?.ops as Array<ExtrudeOp | RevolveOp> | undefined) ?? [];
    const dimensions = ir?.dimensions as DimLike[] | undefined;
    const units = ir?.units === "in" ? "in" : "mm";
    const meta = (ir?.metadata as Record<string, unknown> | undefined) ?? {};
    const defaultExtrude = units === "in" ? 0.08 : 2;
    const holes = holesFromIr(features, dimensions);
    const hole = holes[0];
    const mode = inferProfileMode(ir);

    if (mode === "polygon_revolve") {
        const revolve = ops.find((o) => o.kind === "revolve") as RevolveOp | undefined;
        const profileId = String(revolve?.profile ?? "profile");
        const poly = entities.find((e) => e.kind === "polygon" && e.id === profileId) ?? entities.find((e) => e.kind === "polygon");
        return emptyDraft({
            mode,
            units,
            hasHole: holes.length > 0,
            holeId: hole?.id ?? "h1",
            holeDiameter: hole?.diameter ?? 8,
            holeCx: hole?.cx ?? 0,
            holeCy: hole?.cy ?? 0,
            profileId: String(poly?.id ?? profileId),
            points: parsePoints(poly?.points),
            revolveAngle: positive(revolve?.angle, 360),
            holes,
        });
    }

    if (mode === "polygon_extrude") {
        const extrude = ops.find((o) => o.kind === "extrude") as ExtrudeOp | undefined;
        const profileId = String(extrude?.profile ?? "profile");
        const poly = entities.find((e) => e.kind === "polygon" && e.id === profileId) ?? entities.find((e) => e.kind === "polygon");
        const polyPoints = parsePoints(poly?.points);
        const polySpan = polyPoints.length
            ? Math.max(...polyPoints.map((p) => Math.max(Math.abs(p.x), Math.abs(p.y))))
            : 0;
        return emptyDraft({
            mode,
            units,
            extrudeHeight: inferExtrudeHeight(ops, dimensions, meta, units, polySpan, defaultExtrude),
            hasHole: holes.length > 0,
            holeId: hole?.id ?? "h1",
            holeDiameter: hole?.diameter ?? 8,
            holeCx: hole?.cx ?? 0,
            holeCy: hole?.cy ?? 0,
            profileId: String(poly?.id ?? profileId),
            points: polyPoints,
            holes,
        });
    }

    if (mode === "disk") {
        const extrude = ops.find((o) => o.kind === "extrude") as ExtrudeOp | undefined;
        const profileId = String(extrude?.profile ?? "");
        const circle =
            (profileId ? entities.find((e) => e.kind === "circle" && e.id === profileId) : undefined) ??
            entities
                .filter((e) => e.kind === "circle")
                .sort((a, b) => positive(b.diameter, 0) - positive(a.diameter, 0))[0] ??
            {};
        const diameter = resolveDiskDiameter(circle, dimensions);
        return emptyDraft({
            mode: "disk",
            units,
            plateId: String(circle.id ?? "disk"),
            profileId: String(circle.id ?? (profileId || "disk")),
            diskDiameter: diameter,
            width: diameter,
            height: diameter,
            extrudeHeight: inferExtrudeHeight(ops, dimensions, meta, units, diameter, defaultExtrude),
            hasHole: holes.length > 0,
            holeId: hole?.id ?? "h1",
            holeDiameter: hole?.diameter ?? 8,
            holeCx: hole?.cx ?? 0,
            holeCy: hole?.cy ?? 0,
            holes,
        });
    }

    const rect = entities.find((e) => e.kind === "rect") ?? {};
    const { width: w, height: h } = resolvePlateSize(rect, dimensions);
    return emptyDraft({
        mode: "plate",
        units,
        plateId: String(rect.id ?? "plate"),
        width: w,
        height: h,
        extrudeHeight: inferExtrudeHeight(ops, dimensions, meta, units, Math.max(w, h), defaultExtrude),
        hasHole: holes.length > 0,
        holeId: hole?.id ?? "h1",
        holeDiameter: hole?.diameter ?? 8,
        holeCx: hole?.cx ?? w / 2,
        holeCy: hole?.cy ?? h / 2,
        holes,
    });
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
        // Drop stale verify_report — operator edits must re-verify on the server.
        // operator_confirmed records review intent; it never clears degraded state.
        const meta = { ...(base.metadata as Record<string, unknown>) };
        delete meta.verify_report;
        meta.operator_confirmed = true;
        out.metadata = meta;
    } else {
        out.metadata = { operator_confirmed: true };
    }
    return out;
}

/** Apply labeled diameter/edge dims onto entity + hole fields (FE mirror of backend materialize). */
export function syncLabeledDimensions(ir: Record<string, unknown>): Record<string, unknown> {
    const out = structuredClone(ir);
    const entities = Array.isArray(out.entities) ? (out.entities as EntityLike[]) : [];
    const features = Array.isArray(out.features) ? (out.features as HoleFeature[]) : [];
    const dimensions = out.dimensions as DimLike[] | undefined;
    const ops = Array.isArray(out.ops) ? ([...(out.ops as ExtrudeOp[])] as ExtrudeOp[]) : [];

    for (const ent of entities) {
        if (ent.kind !== "circle" || !ent.id) continue;
        ent.diameter = resolveDiskDiameter(ent, dimensions);
    }
    const syncedHoles = holesFromIr(features, dimensions);
    if (syncedHoles.length > 0) {
        const nonHoles = features.filter((f) => f.kind !== "hole");
        out.features = [...nonHoles, ...buildHoleFeatures(syncedHoles)];
    }
    const units = out.units === "in" ? "in" : "mm";
    const meta = (out.metadata as Record<string, unknown> | undefined) ?? {};
    const span = Math.max(
        ...entities.map((e) =>
            e.kind === "circle"
                ? positive(e.diameter, 0)
                : Math.max(positive(e.width, 0), positive(e.height, 0)),
        ),
        0,
    );
    const thickness = inferExtrudeHeight(ops, dimensions, meta, units, span, units === "in" ? 0.08 : 2);
    out.ops = ops.map((op) =>
        op.kind === "extrude" ? { ...op, height: thickness } : op,
    );
    out.entities = entities;
    return out;
}

/** The base IR's own outline entity, when it is a path that still spans ``w`` x ``h``.
 *
 * `irToDraft` reads a plate's size from `plate.w` / `plate.h`, which a path carries
 * just as a rect does, so the form is right either way -- this is only about what
 * gets written BACK. Returns undefined when the outline is not a path, or when the
 * operator has changed the size out from under it.
 */
function pathOutlineFor(
    base: Record<string, unknown> | null | undefined,
    plateId: string,
    width: number,
    height: number,
): Record<string, unknown> | undefined {
    const entities = (base?.entities as EntityLike[] | undefined) ?? [];
    const ops = (base?.ops as Array<{ kind?: string; profile?: string }> | undefined) ?? [];
    const profileId = String(ops.find((o) => o.kind === "extrude")?.profile ?? plateId);
    const path = entities.find(
        (e) => e.kind === "path" && String(e.id ?? "") === profileId,
    ) as Record<string, unknown> | undefined;
    if (!path) return undefined;
    const span = pathExtent(path);
    if (!span) return undefined;
    const tol = 0.01;
    if (Math.abs(span.width - width) > tol || Math.abs(span.height - height) > tol) {
        return undefined;
    }
    return { ...path, id: plateId };
}

/** The width and height a closed path spans, from its start point and segment ends. */
function pathExtent(
    path: Record<string, unknown>,
): { width: number; height: number } | undefined {
    const pts: Array<[number, number]> = [];
    const start = path.start;
    if (Array.isArray(start) && start.length === 2) {
        pts.push([Number(start[0]), Number(start[1])]);
    }
    for (const seg of (path.segments as Array<Record<string, unknown>> | undefined) ?? []) {
        const to = seg?.to;
        if (Array.isArray(to) && to.length === 2) pts.push([Number(to[0]), Number(to[1])]);
    }
    if (pts.length < 3 || pts.some(([x, y]) => !Number.isFinite(x) || !Number.isFinite(y))) {
        return undefined;
    }
    const xs = pts.map(([x]) => x);
    const ys = pts.map(([, y]) => y);
    // Every arc here is tangent to the two edges it joins, so it bulges nowhere
    // outside them and the endpoints alone give the extent (`paths.rounded_rect_path`).
    return { width: Math.max(...xs) - Math.min(...xs), height: Math.max(...ys) - Math.min(...ys) };
}


export function draftToIr(draft: FactoryIrDraft, base?: Record<string, unknown> | null): Record<string, unknown> {
    // Never silently downgrade a formed L-profile / polygon / disk solid back to a flat
    // plate when Review is still stuck on the plate form (mode UI desync).
    let effective = draft;
    if (draft.mode === "plate" && base) {
        const baseMode = inferProfileMode(base);
        if (baseMode !== "plate") {
            const fromBase = irToDraft(base);
            effective = {
                ...fromBase,
                units: draft.units,
                // Keep operator thickness edits when they touched extrude on the plate form.
                extrudeHeight:
                    draft.extrudeHeight > 0 && Math.abs(draft.extrudeHeight - fromBase.extrudeHeight) > 0.01
                        ? draft.extrudeHeight
                        : fromBase.extrudeHeight,
                // Keep hole edits from the plate form when present.
                holes: draft.holes.length > 0 ? draft.holes : fromBase.holes,
                hasHole: draft.holes.length > 0 || draft.hasHole || fromBase.hasHole,
                diskDiameter:
                    draft.diskDiameter > 0 && draft.mode === "plate"
                        ? fromBase.diskDiameter
                        : draft.diskDiameter || fromBase.diskDiameter,
            };
        }
    }

    if (effective.mode === "polygon_revolve" && effective.points.length >= 3) {
        const ir: Record<string, unknown> = {
            units: effective.units,
            view: typeof base?.view === "string" ? base.view : "side",
            entities: [
                {
                    kind: "polygon",
                    id: effective.profileId,
                    points: effective.points.map((p) => [p.x, p.y]),
                },
            ],
            dimensions: Array.isArray(base?.dimensions) ? base.dimensions : [],
            features: buildHoleFeatures(effective.holes),
            ops: [{ kind: "revolve", profile: effective.profileId, angle: effective.revolveAngle }],
            clarify: [],
        };
        return mergeBaseFields(ir, base);
    }

    if (effective.mode === "polygon_extrude" && effective.points.length >= 3) {
        const baseOps = Array.isArray(base?.ops) ? (base.ops as Array<Record<string, unknown>>) : [];
        const sheetBend = baseOps.find((o) => o.kind === "sheet_bend");
        const ops: Array<Record<string, unknown>> = [
            { kind: "extrude", profile: effective.profileId, height: effective.extrudeHeight },
        ];
        if (sheetBend) {
            ops.push({
                ...sheetBend,
                profile: effective.profileId,
            });
        }
        const ir: Record<string, unknown> = {
            units: effective.units,
            view: typeof base?.view === "string" ? base.view : "front",
            entities: [
                {
                    kind: "polygon",
                    id: effective.profileId,
                    points: effective.points.map((p) => [p.x, p.y]),
                },
            ],
            dimensions: Array.isArray(base?.dimensions) ? base.dimensions : [],
            features: buildHoleFeatures(effective.holes),
            ops,
            clarify: [],
        };
        return mergeBaseFields(ir, base);
    }

    if (effective.mode === "disk") {
        const profileId = effective.profileId || effective.plateId || "disk";
        const diameter = positive(effective.diskDiameter || effective.width, 100);
        const baseEntities = Array.isArray(base?.entities) ? (base!.entities as EntityLike[]) : [];
        const otherCircles = baseEntities
            .filter((e) => e.kind === "circle" && e.id !== profileId)
            .map((e) => ({
                kind: "circle" as const,
                id: String(e.id),
                center: Array.isArray(e.center) ? e.center : [0, 0],
                diameter: resolveDiskDiameter(e, base?.dimensions as DimLike[] | undefined),
            }));
        const holeList =
            effective.holes.length > 0
                ? effective.holes
                : effective.hasHole
                  ? [
                        {
                            id: effective.holeId,
                            diameter: effective.holeDiameter,
                            cx: effective.holeCx,
                            cy: effective.holeCy,
                        },
                    ]
                  : [];
        const dimensions: unknown[] = [
            { type: "diameter", id: "d_outer", value: diameter, target: profileId },
            { type: "linear", id: "t", value: effective.extrudeHeight, target: "plate_thickness" },
        ];
        for (const h of holeList) {
            dimensions.push({
                type: "diameter",
                id: `hole_d_${h.id}`,
                value: h.diameter,
                target: h.id,
            });
        }
        const ir: Record<string, unknown> = {
            units: effective.units,
            view: typeof base?.view === "string" ? base.view : "front",
            entities: [
                {
                    kind: "circle",
                    id: profileId,
                    center: [0, 0],
                    diameter,
                },
                ...otherCircles,
            ],
            dimensions,
            features: buildHoleFeatures(holeList),
            ops: [{ kind: "extrude", profile: profileId, height: effective.extrudeHeight }],
            clarify: [],
        };
        return mergeBaseFields(ir, base);
    }

    // A PLATE WHOSE OUTLINE IS A PATH KEEPS ITS PATH. The plate form edits width,
    // height, thickness and holes -- it has no corner field -- so rebuilding the
    // entity from the form alone silently straightens every rounded corner the
    // reader found. MEASURED 2026-09-13 on 590-260625-9253-MH, whose top two corners
    // are drawn round: Review showed the right 40 x 50, and confirming it returned a
    // plain rect. The same was already true of a STATED `R5 (all four corners)`.
    //
    // The outline still describes the part only while the size is the one it was
    // built at. If the operator changes that, the path is no longer this plate and a
    // rectangle is the honest answer -- they overrode the reading, deliberately.
    const basePath = pathOutlineFor(base, effective.plateId, effective.width, effective.height);
    const ir: Record<string, unknown> = {
        units: effective.units,
        view: typeof base?.view === "string" ? base.view : "front",
        entities: [
            basePath ?? {
                kind: "rect",
                id: effective.plateId,
                corner: [0, 0],
                width: effective.width,
                height: effective.height,
            },
        ],
        dimensions: [
            { type: "linear", id: "w", value: effective.width, target: `${effective.plateId}.w` },
            { type: "linear", id: "h", value: effective.height, target: `${effective.plateId}.h` },
        ],
        features: [],
        ops: [{ kind: "extrude", profile: effective.plateId, height: effective.extrudeHeight }],
        clarify: [],
    };
    const holeList =
        effective.holes.length > 0
            ? effective.holes
            : effective.hasHole
              ? [
                    {
                        id: effective.holeId,
                        diameter: effective.holeDiameter,
                        cx: effective.holeCx,
                        cy: effective.holeCy,
                    },
                ]
              : [];
    if (holeList.length > 0) {
        ir.features = buildHoleFeatures(holeList);
        for (const h of holeList) {
            (ir.dimensions as unknown[]).push({
                type: "diameter",
                id: `hole_d_${h.id}`,
                value: h.diameter,
                target: h.id,
            });
        }
    }
    return mergeBaseFields(ir, base);
}

/** Operator confirms extracted IR as-is (clears clarify flags for finalize). */
export function confirmExtractedIr(base: Record<string, unknown>): Record<string, unknown> {
    const out = syncLabeledDimensions(structuredClone(base));
    out.clarify = [];
    if (out.metadata && typeof out.metadata === "object") {
        const meta = { ...(out.metadata as Record<string, unknown>) };
        delete meta.verify_report;
        meta.operator_confirmed = true;
        out.metadata = meta;
    } else {
        out.metadata = { operator_confirmed: true };
    }
    return out;
}
