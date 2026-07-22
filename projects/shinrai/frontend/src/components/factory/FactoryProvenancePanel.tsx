"use client";

import type { SketchProvenanceNote } from "@/lib/sketchCopilot";

interface FactoryProvenancePanelProps {
    notes: SketchProvenanceNote[];
    locale: string;
    title: string;
    sourceLabel: string;
    additionLabel: string;
    empty: string;
}

export function FactoryProvenancePanel({
    notes,
    locale,
    title,
    sourceLabel,
    additionLabel,
    empty,
}: FactoryProvenancePanelProps) {
    if (notes.length === 0) return null;

    return (
        <aside className="factory-provenance-panel" aria-label={title}>
            <h4 className="factory-provenance-title">{title}</h4>
            <ul className="factory-provenance-list">
                {notes.map((n, i) => (
                    <li key={`${n.at}-${i}`} className="factory-provenance-item">
                        <span
                            className={
                                n.kind === "operator_addition"
                                    ? "factory-provenance-badge factory-provenance-badge-add"
                                    : "factory-provenance-badge factory-provenance-badge-src"
                            }
                        >
                            {n.kind === "operator_addition" ? additionLabel : sourceLabel}
                        </span>
                        <span className="factory-provenance-field">{n.field}</span>
                        <span className="factory-provenance-delta tabular">
                            {String(n.from)} → {String(n.to)}
                        </span>
                        {n.instruction && (
                            <span className="factory-provenance-instruction" title={n.instruction}>
                                “{n.instruction.slice(0, 72)}
                                {n.instruction.length > 72 ? "…" : ""}”
                            </span>
                        )}
                    </li>
                ))}
            </ul>
            {notes.length === 0 && <p className="text-xs text-[var(--color-muted)]">{empty}</p>}
        </aside>
    );
}
