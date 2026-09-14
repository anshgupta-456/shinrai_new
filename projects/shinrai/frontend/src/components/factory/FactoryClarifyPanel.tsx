"use client";

import {
    confirmExtractedIr,
    draftToIr,
    inferProfileMode,
    irToDraft,
    type FactoryIrDraft,
    type PolygonPoint,
} from "@/lib/factoryIr";
import { useEffect, useMemo, useState } from "react";

type ClarifyItem = { code: string; message_en: string; message_ja?: string };
type PartCandidate = { id: string; label: string; page: number };

type Props = {
    ir: Record<string, unknown>;
    clarify: ClarifyItem[];
    locale: "en" | "ja";
    busy: boolean;
    parts?: PartCandidate[];
    selectedPartId?: string | null;
    labels: {
        title: string;
        submit: string;
        confirmExtracted: string;
        units: string;
        width: string;
        height: string;
        extrude: string;
        hole: string;
        holeDiameter: string;
        holeCenter: string;
        modePlate: string;
        modeDisk: string;
        modeRevolve: string;
        modeExtrude: string;
        profileId: string;
        revolveAngle: string;
        polygonPoints: string;
        pointIndex: string;
        pointX: string;
        pointY: string;
        holesCount: string;
        diameter: string;
    };
    onSubmit: (ir: Record<string, unknown>) => void;
    onSelectPart?: (partId: string) => void;
    onSplitParts?: () => void;
};

function num(v: string, fallback: number): number {
    const n = parseFloat(v);
    return Number.isFinite(n) ? n : fallback;
}

function numPositive(v: string, fallback: number): number {
    const n = parseFloat(v);
    return Number.isFinite(n) && n > 0 ? n : fallback;
}

export function FactoryClarifyPanel({
    ir,
    clarify,
    locale,
    busy,
    parts = [],
    selectedPartId,
    labels,
    onSubmit,
    onSelectPart,
    onSplitParts,
}: Props) {
    const initial = useMemo(() => irToDraft(ir), [ir]);
    const [draft, setDraft] = useState<FactoryIrDraft>(initial);

    useEffect(() => {
        setDraft(irToDraft(ir));
    }, [ir]);

    // Remount-safe: if IR topology flips plate↔polygon, force draft from IR.
    const topologyKey = useMemo(() => {
        const mode = inferProfileMode(ir);
        const ents = Array.isArray(ir.entities) ? ir.entities.length : 0;
        const ops = Array.isArray(ir.ops) ? (ir.ops as Array<{ kind?: string }>).map((o) => o.kind).join(",") : "";
        return `${mode}:${ents}:${ops}`;
    }, [ir]);

    useEffect(() => {
        setDraft(irToDraft(ir));
    }, [topologyKey, ir]);

    const clarifyText = (c: ClarifyItem) =>
        locale === "ja" && c.message_ja ? c.message_ja : c.message_en;

    const mode = draft.mode;
    const modeLabel =
        mode === "polygon_revolve"
            ? labels.modeRevolve
            : mode === "polygon_extrude"
              ? labels.modeExtrude
              : mode === "disk"
                ? labels.modeDisk
                : labels.modePlate;

    const switchMode = (next: FactoryIrDraft["mode"]) => {
        setDraft((d) => {
            if (next === d.mode) return d;
            if (next === "plate") {
                return { ...d, mode: "plate" };
            }
            if (next === "disk") {
                const diameter = Math.max(d.diskDiameter, d.width, 10);
                return {
                    ...d,
                    mode: "disk",
                    diskDiameter: diameter,
                    profileId: d.profileId && d.profileId !== "profile" ? d.profileId : "disk",
                };
            }
            // Seed a simple half-profile from plate size when leaving flat-plate mode.
            const points =
                d.points.length >= 3
                    ? d.points
                    : [
                          { x: 0, y: 0 },
                          { x: Math.max(d.width, 10) / 2, y: 0 },
                          { x: Math.max(d.width, 10) / 2, y: Math.max(d.height, 10) },
                          { x: 0, y: Math.max(d.height, 10) },
                      ];
            return {
                ...d,
                mode: next,
                profileId: d.profileId && d.profileId !== "profile" ? d.profileId : "shaft_profile",
                points,
                revolveAngle: d.revolveAngle || 360,
            };
        });
    };

    const updatePoint = (index: number, field: keyof PolygonPoint, value: number) => {
        setDraft((d) => {
            const points = d.points.map((p, i) => (i === index ? { ...p, [field]: value } : p));
            return { ...d, points };
        });
    };

    const isPolygon = mode === "polygon_revolve" || mode === "polygon_extrude";
    const isDisk = mode === "disk";
    const hasSeveralParts = parts.length > 1;
    const pageParts = parts.some((part) => String(part.id || "").startsWith("page-"));
    const pageCodes = new Set(["pages_modelled", "page_autoselected", "multi_part_autoselected"]);
    const requiresPartSelection =
        clarify.some((item) => item.code === "multi_part_drawing" || item.code === "part_selection_invalid") &&
        hasSeveralParts;
    const modelledAllPages = clarify.some((item) => item.code === "pages_modelled") || pageParts;
    const showPartPicker =
        hasSeveralParts &&
        (requiresPartSelection || modelledAllPages || clarify.some((item) => pageCodes.has(item.code)));
    const [partChoice, setPartChoice] = useState(selectedPartId ?? "");

    useEffect(() => setPartChoice(selectedPartId ?? ""), [selectedPartId]);

    return (
        <div className="factory-clarify-panel factory-clarify-panel-surface">
            <header className="factory-clarify-header">
                <h3 className="factory-clarify-title">{labels.title}</h3>
                <label className="factory-clarify-mode-select">
                    <span className="sr-only">{modeLabel}</span>
                    <select
                        value={mode}
                        disabled={busy}
                        onChange={(e) => switchMode(e.target.value as FactoryIrDraft["mode"])}
                        aria-label={modeLabel}
                    >
                        <option value="plate">{labels.modePlate}</option>
                        <option value="disk">{labels.modeDisk}</option>
                        <option value="polygon_revolve">{labels.modeRevolve}</option>
                        <option value="polygon_extrude">{labels.modeExtrude}</option>
                    </select>
                </label>
            </header>

            {clarify.length > 0 && (
                <ul className="factory-clarify-notes">
                    {clarify.map((c) => (
                        <li key={c.code}>{clarifyText(c)}</li>
                    ))}
                </ul>
            )}

            {showPartPicker && (
                <div className="factory-clarify-profile" aria-label={locale === "ja" ? "部品選択" : "Part selection"}>
                    <p className="factory-clarify-hint">
                        {modelledAllPages
                            ? locale === "ja"
                                ? "全ページを並べてモデル化しました。1ページだけ必要な場合は選択するか、部品ごとに分割してください。"
                                : "Every page is in this model. Select one to extract it alone, or split into separate jobs."
                            : locale === "ja"
                              ? "生成する部品を選択してください。選択前はCADを生成できません。"
                              : "Select the part to generate. CAD remains blocked until selection."}
                    </p>
                    <label className="factory-clarify-field">
                        <span>{locale === "ja" ? "部品" : "Part"}</span>
                        <select
                            value={partChoice}
                            disabled={busy}
                            onChange={(event) => setPartChoice(event.target.value)}
                        >
                            <option value="">{locale === "ja" ? "選択してください" : "Choose a part"}</option>
                            {parts.map((part) => (
                                <option key={part.id} value={part.id}>
                                    {part.label} · {locale === "ja" ? "ページ" : "page"} {part.page}
                                </option>
                            ))}
                        </select>
                    </label>
                    <div className="factory-clarify-actions">
                        <button
                            type="button"
                            className="shinrai-btn shinrai-btn-primary"
                            disabled={busy || !partChoice}
                            onClick={() => partChoice && onSelectPart?.(partChoice)}
                        >
                            {locale === "ja" ? "この部品を抽出" : "Extract selected part"}
                        </button>
                        <button
                            type="button"
                            className="shinrai-btn shinrai-btn-ghost"
                            disabled={busy}
                            onClick={() => onSplitParts?.()}
                        >
                            {locale === "ja" ? "部品ごとに分割" : "Split into part jobs"}
                        </button>
                    </div>
                </div>
            )}

            {isPolygon ? (
                <div className="factory-clarify-profile">
                    <p className="factory-clarify-hint">
                        {labels.profileId}: <strong>{draft.profileId}</strong>
                        {draft.holes.length > 0 && (
                            <span className="ml-2 text-[var(--color-muted)]">
                                · {labels.holesCount}: {draft.holes.length}
                            </span>
                        )}
                    </p>

                    <div className="factory-clarify-field">
                        <span>{labels.units}</span>
                        <select
                            value={draft.units}
                            disabled={busy}
                            onChange={(e) =>
                                setDraft((d) => ({ ...d, units: e.target.value as "mm" | "in" }))
                            }
                        >
                            <option value="mm">mm</option>
                            <option value="in">in</option>
                        </select>
                    </div>

                    {mode === "polygon_revolve" ? (
                        <label className="factory-clarify-field">
                            <span>{labels.revolveAngle}</span>
                            <input
                                type="number"
                                min={1}
                                max={360}
                                step={1}
                                disabled={busy}
                                value={draft.revolveAngle}
                                onChange={(e) =>
                                    setDraft((d) => ({
                                        ...d,
                                        revolveAngle: numPositive(e.target.value, d.revolveAngle),
                                    }))
                                }
                            />
                        </label>
                    ) : (
                        <label className="factory-clarify-field">
                            <span>{labels.extrude}</span>
                            <input
                                type="number"
                                min={0.1}
                                step={0.1}
                                disabled={busy}
                                value={draft.extrudeHeight}
                                onChange={(e) =>
                                    setDraft((d) => ({
                                        ...d,
                                        extrudeHeight: numPositive(e.target.value, d.extrudeHeight),
                                    }))
                                }
                            />
                        </label>
                    )}

                    <div className="factory-clarify-points">
                        <span className="factory-clarify-points-label">{labels.polygonPoints}</span>
                        <div className="factory-clarify-points-table">
                            <div className="factory-clarify-points-head">
                                <span>#</span>
                                <span>{labels.pointX}</span>
                                <span>{labels.pointY}</span>
                            </div>
                            {draft.points.map((p, i) => (
                                <div key={i} className="factory-clarify-points-row">
                                    <span className="factory-clarify-point-idx">
                                        {labels.pointIndex} {i + 1}
                                    </span>
                                    <input
                                        type="number"
                                        step={0.1}
                                        disabled={busy}
                                        value={p.x}
                                        onChange={(e) => updatePoint(i, "x", num(e.target.value, p.x))}
                                    />
                                    <input
                                        type="number"
                                        step={0.1}
                                        disabled={busy}
                                        value={p.y}
                                        onChange={(e) => updatePoint(i, "y", num(e.target.value, p.y))}
                                    />
                                </div>
                            ))}
                        </div>
                    </div>
                </div>
            ) : (
                <div className="factory-clarify-grid">
                    <label className="factory-clarify-field">
                        <span>{labels.units}</span>
                        <select
                            value={draft.units}
                            disabled={busy}
                            onChange={(e) =>
                                setDraft((d) => ({ ...d, units: e.target.value as "mm" | "in" }))
                            }
                        >
                            <option value="mm">mm</option>
                            <option value="in">in</option>
                        </select>
                    </label>
                    {isDisk ? (
                        <label className="factory-clarify-field">
                            <span>{labels.diameter}</span>
                            <input
                                type="number"
                                min={0.1}
                                step={0.1}
                                disabled={busy}
                                value={draft.diskDiameter}
                                onChange={(e) =>
                                    setDraft((d) => {
                                        const diskDiameter = numPositive(e.target.value, d.diskDiameter);
                                        return { ...d, diskDiameter, width: diskDiameter, height: diskDiameter };
                                    })
                                }
                            />
                        </label>
                    ) : (
                        <>
                            <label className="factory-clarify-field">
                                <span>{labels.width}</span>
                                <input
                                    type="number"
                                    min={0.1}
                                    step={0.1}
                                    disabled={busy}
                                    value={draft.width}
                                    onChange={(e) =>
                                        setDraft((d) => ({ ...d, width: numPositive(e.target.value, d.width) }))
                                    }
                                />
                            </label>
                            <label className="factory-clarify-field">
                                <span>{labels.height}</span>
                                <input
                                    type="number"
                                    min={0.1}
                                    step={0.1}
                                    disabled={busy}
                                    value={draft.height}
                                    onChange={(e) =>
                                        setDraft((d) => ({ ...d, height: numPositive(e.target.value, d.height) }))
                                    }
                                />
                            </label>
                        </>
                    )}
                    <label className="factory-clarify-field">
                        <span>{labels.extrude}</span>
                        <input
                            type="number"
                            min={0.1}
                            step={0.1}
                            disabled={busy}
                            value={draft.extrudeHeight}
                            onChange={(e) =>
                                setDraft((d) => ({
                                    ...d,
                                    extrudeHeight: numPositive(e.target.value, d.extrudeHeight),
                                }))
                            }
                        />
                    </label>
                    <label className="factory-clarify-check">
                        <input
                            type="checkbox"
                            className="shinrai-checkbox"
                            checked={draft.hasHole || draft.holes.length > 0}
                            disabled={busy}
                            onChange={(e) =>
                                setDraft((d) => {
                                    const on = e.target.checked;
                                    if (!on) {
                                        return { ...d, hasHole: false, holes: [] };
                                    }
                                    if (d.holes.length > 0) return { ...d, hasHole: true };
                                    return {
                                        ...d,
                                        hasHole: true,
                                        holes: [
                                            {
                                                id: d.holeId || "h1",
                                                diameter: d.holeDiameter || 8,
                                                cx: d.holeCx,
                                                cy: d.holeCy,
                                            },
                                        ],
                                    };
                                })
                            }
                        />
                        <span>
                            {labels.hole}
                            {draft.holes.length > 1 ? ` (${draft.holes.length})` : ""}
                        </span>
                    </label>
                    {(draft.hasHole || draft.holes.length > 0) &&
                        (draft.holes.length > 0 ? draft.holes : [
                            {
                                id: draft.holeId,
                                diameter: draft.holeDiameter,
                                cx: draft.holeCx,
                                cy: draft.holeCy,
                            },
                        ]).map((h, i) => (
                            <div key={h.id || i} className="factory-clarify-hole-block">
                                {draft.holes.length > 1 && (
                                    <span className="factory-clarify-hole-label">
                                        {labels.hole} {i + 1}
                                    </span>
                                )}
                                <label className="factory-clarify-field">
                                    <span>{labels.holeDiameter}</span>
                                    <input
                                        type="number"
                                        min={0.1}
                                        step={0.1}
                                        disabled={busy}
                                        value={h.diameter}
                                        onChange={(e) => {
                                            const diameter = numPositive(e.target.value, h.diameter);
                                            setDraft((d) => {
                                                const holes =
                                                    d.holes.length > 0
                                                        ? d.holes.map((hh, j) =>
                                                              j === i ? { ...hh, diameter } : hh,
                                                          )
                                                        : [{ ...h, diameter }];
                                                return {
                                                    ...d,
                                                    holes,
                                                    hasHole: true,
                                                    holeDiameter: i === 0 ? diameter : d.holeDiameter,
                                                };
                                            });
                                        }}
                                    />
                                </label>
                                <label className="factory-clarify-field">
                                    <span>{labels.holeCenter} X</span>
                                    <input
                                        type="number"
                                        step={0.1}
                                        disabled={busy}
                                        value={h.cx}
                                        onChange={(e) => {
                                            const cx = num(e.target.value, h.cx);
                                            setDraft((d) => {
                                                const holes =
                                                    d.holes.length > 0
                                                        ? d.holes.map((hh, j) =>
                                                              j === i ? { ...hh, cx } : hh,
                                                          )
                                                        : [{ ...h, cx }];
                                                return {
                                                    ...d,
                                                    holes,
                                                    hasHole: true,
                                                    holeCx: i === 0 ? cx : d.holeCx,
                                                };
                                            });
                                        }}
                                    />
                                </label>
                                <label className="factory-clarify-field">
                                    <span>{labels.holeCenter} Y</span>
                                    <input
                                        type="number"
                                        step={0.1}
                                        disabled={busy}
                                        value={h.cy}
                                        onChange={(e) => {
                                            const cy = num(e.target.value, h.cy);
                                            setDraft((d) => {
                                                const holes =
                                                    d.holes.length > 0
                                                        ? d.holes.map((hh, j) =>
                                                              j === i ? { ...hh, cy } : hh,
                                                          )
                                                        : [{ ...h, cy }];
                                                return {
                                                    ...d,
                                                    holes,
                                                    hasHole: true,
                                                    holeCy: i === 0 ? cy : d.holeCy,
                                                };
                                            });
                                        }}
                                    />
                                </label>
                            </div>
                        ))}
                </div>
            )}

            <div className="factory-clarify-actions">
                <button
                    type="button"
                    className="shinrai-btn shinrai-btn-primary factory-clarify-submit"
                    disabled={busy || requiresPartSelection || (isPolygon && draft.points.length < 3)}
                    onClick={() => onSubmit(draftToIr(draft, ir))}
                >
                    {labels.submit}
                </button>
                <button
                    type="button"
                    className="shinrai-btn shinrai-btn-ghost factory-clarify-submit"
                    disabled={busy || requiresPartSelection}
                    onClick={() => onSubmit(confirmExtractedIr(ir))}
                >
                    {labels.confirmExtracted}
                </button>
            </div>
        </div>
    );
}
