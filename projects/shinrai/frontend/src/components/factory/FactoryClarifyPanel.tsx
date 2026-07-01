"use client";

import { draftToIr, irToDraft, type FactoryIrDraft } from "@/lib/factoryIr";
import { useMemo, useState } from "react";

type ClarifyItem = { code: string; message_en: string; message_ja?: string };

type Props = {
    ir: Record<string, unknown>;
    clarify: ClarifyItem[];
    locale: "en" | "ja";
    busy: boolean;
    labels: {
        title: string;
        submit: string;
        units: string;
        width: string;
        height: string;
        extrude: string;
        hole: string;
        holeDiameter: string;
        holeCenter: string;
    };
    onSubmit: (ir: Record<string, unknown>) => void;
};

function num(v: string, fallback: number): number {
    const n = parseFloat(v);
    return Number.isFinite(n) && n > 0 ? n : fallback;
}

export function FactoryClarifyPanel({ ir, clarify, locale, busy, labels, onSubmit }: Props) {
    const initial = useMemo(() => irToDraft(ir), [ir]);
    const [draft, setDraft] = useState<FactoryIrDraft>(initial);

    const clarifyText = (c: ClarifyItem) =>
        locale === "ja" && c.message_ja ? c.message_ja : c.message_en;

    return (
        <div className="factory-clarify-panel">
            <h3 className="factory-clarify-title">{labels.title}</h3>
            {clarify.length > 0 && (
                <ul className="factory-clarify-notes">
                    {clarify.map((c) => (
                        <li key={c.code}>{clarifyText(c)}</li>
                    ))}
                </ul>
            )}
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
                        onChange={(e) => setDraft((d) => ({ ...d, width: num(e.target.value, d.width) }))}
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
                        onChange={(e) => setDraft((d) => ({ ...d, height: num(e.target.value, d.height) }))}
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
                            setDraft((d) => ({ ...d, extrudeHeight: num(e.target.value, d.extrudeHeight) }))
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
                                        holeDiameter: num(e.target.value, d.holeDiameter),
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
            <button
                type="button"
                className="shinrai-btn shinrai-btn-primary factory-clarify-submit"
                disabled={busy}
                onClick={() => onSubmit(draftToIr(draft, ir))}
            >
                {labels.submit}
            </button>
        </div>
    );
}
