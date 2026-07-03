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

type Props = {
    ir: Record<string, unknown>;
    clarify: ClarifyItem[];
    locale: "en" | "ja";
    busy: boolean;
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
        modeRevolve: string;
        modeExtrude: string;
        profileId: string;
        revolveAngle: string;
        polygonPoints: string;
        pointIndex: string;
        pointX: string;
        pointY: string;
        holesCount: string;
    };
    onSubmit: (ir: Record<string, unknown>) => void;
};

function num(v: string, fallback: number): number {
    const n = parseFloat(v);
    return Number.isFinite(n) ? n : fallback;
}

function numPositive(v: string, fallback: number): number {
    const n = parseFloat(v);
    return Number.isFinite(n) && n > 0 ? n : fallback;
}

export function FactoryClarifyPanel({ ir, clarify, locale, busy, labels, onSubmit }: Props) {
    const mode = useMemo(() => inferProfileMode(ir), [ir]);
    const initial = useMemo(() => irToDraft(ir), [ir]);
    const [draft, setDraft] = useState<FactoryIrDraft>(initial);

    useEffect(() => {
        setDraft(irToDraft(ir));
    }, [ir]);

    const clarifyText = (c: ClarifyItem) =>
        locale === "ja" && c.message_ja ? c.message_ja : c.message_en;

    const modeLabel =
        mode === "polygon_revolve"
            ? labels.modeRevolve
            : mode === "polygon_extrude"
              ? labels.modeExtrude
              : labels.modePlate;

    const updatePoint = (index: number, field: keyof PolygonPoint, value: number) => {
        setDraft((d) => {
            const points = d.points.map((p, i) => (i === index ? { ...p, [field]: value } : p));
            return { ...d, points };
        });
    };

    const isPolygon = mode === "polygon_revolve" || mode === "polygon_extrude";

    return (
        <div className="factory-clarify-panel factory-clarify-panel-surface">
            <header className="factory-clarify-header">
                <h3 className="factory-clarify-title">{labels.title}</h3>
                <span className="factory-clarify-mode-pill">{modeLabel}</span>
            </header>

            {clarify.length > 0 && (
                <ul className="factory-clarify-notes">
                    {clarify.map((c) => (
                        <li key={c.code}>{clarifyText(c)}</li>
                    ))}
                </ul>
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
                            checked={draft.hasHole}
                            disabled={busy}
                            onChange={(e) => setDraft((d) => ({ ...d, hasHole: e.target.checked }))}
                        />
                        <span>{labels.hole}</span>
                    </label>
                    {draft.hasHole && (
                        <>
                            <label className="factory-clarify-field">
                                <span>{labels.holeDiameter}</span>
                                <input
                                    type="number"
                                    min={0.1}
                                    step={0.1}
                                    disabled={busy}
                                    value={draft.holeDiameter}
                                    onChange={(e) =>
                                        setDraft((d) => ({
                                            ...d,
                                            holeDiameter: numPositive(e.target.value, d.holeDiameter),
                                        }))
                                    }
                                />
                            </label>
                            <label className="factory-clarify-field">
                                <span>{labels.holeCenter} X</span>
                                <input
                                    type="number"
                                    step={0.1}
                                    disabled={busy}
                                    value={draft.holeCx}
                                    onChange={(e) =>
                                        setDraft((d) => ({ ...d, holeCx: num(e.target.value, d.holeCx) }))
                                    }
                                />
                            </label>
                            <label className="factory-clarify-field">
                                <span>{labels.holeCenter} Y</span>
                                <input
                                    type="number"
                                    step={0.1}
                                    disabled={busy}
                                    value={draft.holeCy}
                                    onChange={(e) =>
                                        setDraft((d) => ({ ...d, holeCy: num(e.target.value, d.holeCy) }))
                                    }
                                />
                            </label>
                        </>
                    )}
                </div>
            )}

            <div className="factory-clarify-actions">
                <button
                    type="button"
                    className="shinrai-btn shinrai-btn-primary factory-clarify-submit"
                    disabled={busy || (isPolygon && draft.points.length < 3)}
                    onClick={() => onSubmit(draftToIr(draft, ir))}
                >
                    {labels.submit}
                </button>
                {isPolygon && (
                    <button
                        type="button"
                        className="shinrai-btn shinrai-btn-ghost factory-clarify-submit"
                        disabled={busy}
                        onClick={() => onSubmit(confirmExtractedIr(ir))}
                    >
                        {labels.confirmExtracted}
                    </button>
                )}
            </div>
        </div>
    );
}
