"use client";

/**
 * HITL v2 review panel (docs/planning/hitl-v2-design.md §4) — renders the
 * EngineeringIR envelope as a validation work queue: elements grouped by panel,
 * lowest-confidence first, per-element verify/reject/modify, job-level Validate.
 * The AI proposal is never hidden — rejected elements stay visible, struck.
 *
 * Styled with the factory design system (--surface / --fg / --line / --color-*),
 * NOT shadcn tokens — this page renders on a dark viewport where bg-card/
 * text-muted-foreground are invisible.
 */
import { useMemo, useState } from "react";
import type { FactoryElement, FactoryEngineeringIr } from "@/lib/coreClient";

export type ValidationLabels = {
    title: string;
    geometry: string;
    dimensions: string;
    document: string;
    warnings: string;
    verify: string;
    reject: string;
    edit: string;
    save: string;
    cancel: string;
    undo: string;
    verifyAllConfident: string;
    validateJob: string;
    validated: string;
    progress: string;
    proposedBadge: string;
    sourceLabel: string;
    confidenceLabel: string;
    missingValue: string;
    lowConfidence: string;
    fabricated: string;
};

export type ValidationWarning = {
    key: string;
    text: string;
    elementId?: string;
};

type Props = {
    envelope: FactoryEngineeringIr;
    labels: ValidationLabels;
    busy?: boolean;
    warnings?: ValidationWarning[];
    onElementAction: (elementId: string, action: "verify" | "reject") => Promise<void> | void;
    onElementModify: (elementId: string, value: Record<string, unknown>) => Promise<void> | void;
    onValidate: () => Promise<void> | void;
};

const PANEL_GROUPS: Array<{ key: "geometry" | "dimensions"; collections: string[] }> = [
    { key: "geometry", collections: ["entities", "features"] },
    { key: "dimensions", collections: ["dimensions", "ops"] },
];

const DOCUMENT_FIELDS = ["material", "thickness_mm", "part_name", "drawing_number", "quantity", "ocr_lane"] as const;

function summarize(el: FactoryElement): string {
    const v = (el.history[0]?.value ?? {}) as Record<string, unknown>;
    const parts: string[] = [el.type];
    if (typeof v.width === "number" && typeof v.height === "number") parts.push(`${v.width}×${v.height}`);
    if (typeof v.diameter === "number") parts.push(`⌀${v.diameter}`);
    if (Array.isArray(v.center)) parts.push(`@(${(v.center as number[]).join(", ")})`);
    if (typeof v.value === "number") parts.push(String(v.value));
    if (typeof v.height === "number" && el.collection === "ops") parts.push(`t=${v.height}`);
    if (typeof v.target === "string" && v.target) parts.push(`→ ${v.target}`);
    return parts.join(" ");
}

function editableFields(el: FactoryElement): string[] {
    const v = (el.history[0]?.value ?? {}) as Record<string, unknown>;
    if (el.collection === "ops" && typeof v.height === "number") return ["height"];
    return ["value", "diameter", "width", "height"].filter((k) => typeof v[k] === "number");
}

export function FactoryValidationPanel({
    envelope,
    labels,
    busy,
    warnings,
    onElementAction,
    onElementModify,
    onValidate,
}: Props) {
    const [pendingId, setPendingId] = useState<string | null>(null);
    const [editingId, setEditingId] = useState<string | null>(null);
    const [editValues, setEditValues] = useState<Record<string, string>>({});
    const elements = useMemo(() => Object.values(envelope.elements), [envelope.elements]);
    const total = elements.length;
    const resolved = elements.filter((e) => e.status !== "proposed").length;
    const validated = envelope.validation.state === "validated";
    const confidentProposed = elements.filter((e) => e.status === "proposed" && e.confidence >= 0.9);
    const pct = total ? Math.round((resolved / total) * 100) : 0;

    const act = async (id: string, action: "verify" | "reject") => {
        setPendingId(id);
        try {
            await onElementAction(id, action);
        } finally {
            setPendingId(null);
        }
    };

    return (
        <section className="factory-validation-surface" data-testid="factory-validation-panel">
            <header className="factory-validation-header">
                <h3 className="factory-validation-title">{labels.title}</h3>
                <span className="factory-validation-progress-text">
                    {labels.progress} {resolved}/{total}
                </span>
            </header>
            <div className="factory-validation-meter" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
                <div className={`factory-validation-meter-fill ${validated ? "is-validated" : ""}`} style={{ width: `${pct}%` }} />
            </div>

            {PANEL_GROUPS.map((group) => {
                const rows = elements
                    .filter((e) => group.collections.includes(e.collection))
                    .sort((a, b) => a.confidence - b.confidence);
                if (!rows.length) return null;
                return (
                    <div key={group.key} className="factory-validation-group">
                        <div className="factory-validation-group-title">
                            {group.key === "geometry" ? labels.geometry : labels.dimensions}
                        </div>
                        <ul className="factory-validation-list">
                            {rows.map((el) => {
                                const fields = editableFields(el);
                                const editing = editingId === el.id;
                                return (
                                    <li key={el.id} className={`factory-validation-row is-${el.status}`}>
                                        <div className="factory-validation-row-main">
                                            <span className="factory-validation-row-summary" title={el.id}>
                                                {summarize(el)}
                                            </span>
                                            <span className="factory-validation-row-meta">
                                                <span
                                                    className={`factory-validation-conf ${el.confidence < 0.6 ? "is-low" : ""}`}
                                                    title={labels.confidenceLabel}
                                                >
                                                    {el.source} · {Math.round(el.confidence * 100)}%
                                                </span>
                                                {el.status === "proposed" && !editing ? (
                                                    <>
                                                        <button
                                                            type="button"
                                                            className="factory-validation-btn is-verify"
                                                            disabled={busy || pendingId === el.id || validated}
                                                            onClick={() => act(el.id, "verify")}
                                                        >
                                                            {labels.verify}
                                                        </button>
                                                        {fields.length > 0 ? (
                                                            <button
                                                                type="button"
                                                                className="factory-validation-btn is-edit"
                                                                disabled={busy || validated}
                                                                onClick={() => {
                                                                    const v = (el.history[0]?.value ?? {}) as Record<string, unknown>;
                                                                    setEditingId(el.id);
                                                                    setEditValues(
                                                                        Object.fromEntries(fields.map((f) => [f, String(v[f] ?? "")])),
                                                                    );
                                                                }}
                                                            >
                                                                {labels.edit}
                                                            </button>
                                                        ) : null}
                                                        <button
                                                            type="button"
                                                            className="factory-validation-btn is-reject"
                                                            disabled={busy || pendingId === el.id || validated}
                                                            onClick={() => act(el.id, "reject")}
                                                        >
                                                            {labels.reject}
                                                        </button>
                                                    </>
                                                ) : !editing ? (
                                                    <span className={`factory-validation-status is-${el.status}`}>{el.status}</span>
                                                ) : null}
                                            </span>
                                        </div>
                                        {editing ? (
                                            <div className="factory-validation-edit">
                                                {fields.map((f) => (
                                                    <label key={f} className="factory-validation-edit-field">
                                                        <span>{f}</span>
                                                        <input
                                                            inputMode="decimal"
                                                            value={editValues[f] ?? ""}
                                                            onChange={(e) =>
                                                                setEditValues((prev) => ({ ...prev, [f]: e.target.value }))
                                                            }
                                                        />
                                                    </label>
                                                ))}
                                                <button
                                                    type="button"
                                                    className="factory-validation-btn is-save"
                                                    disabled={busy}
                                                    onClick={async () => {
                                                        const value: Record<string, unknown> = {};
                                                        for (const [k, raw] of Object.entries(editValues)) {
                                                            const num = Number(raw);
                                                            if (!Number.isFinite(num) || num <= 0) return;
                                                            value[k] = num;
                                                        }
                                                        setEditingId(null);
                                                        await onElementModify(el.id, value);
                                                    }}
                                                >
                                                    {labels.save}
                                                </button>
                                                <button
                                                    type="button"
                                                    className="factory-validation-btn"
                                                    onClick={() => setEditingId(null)}
                                                >
                                                    {labels.cancel}
                                                </button>
                                            </div>
                                        ) : null}
                                    </li>
                                );
                            })}
                        </ul>
                    </div>
                );
            })}

            {/* Panel 3 — Document (unknowns rendered as explicit gaps, never invented) */}
            <div className="factory-validation-group">
                <div className="factory-validation-group-title">{labels.document}</div>
                <ul className="factory-validation-doc">
                    {DOCUMENT_FIELDS.map((field) => {
                        const raw = envelope.document?.[field];
                        const empty = raw === null || raw === undefined || raw === "";
                        return (
                            <li key={field} className="factory-validation-doc-row">
                                <span className="factory-validation-doc-key">{field}</span>
                                <span className={`factory-validation-doc-val ${empty ? "is-missing" : ""}`}>
                                    {empty ? labels.missingValue : String(raw)}
                                </span>
                            </li>
                        );
                    })}
                </ul>
            </div>

            {/* Panel 5 — Warnings (highlighted, never silently ignored) */}
            {warnings && warnings.length > 0 ? (
                <div className="factory-validation-group">
                    <div className="factory-validation-group-title is-warning">{labels.warnings}</div>
                    <ul className="factory-validation-warnings">
                        {warnings.map((w) => (
                            <li key={w.key} className="factory-validation-warning" title={w.elementId ?? undefined}>
                                <span aria-hidden>⚠</span>
                                <span>{w.text}</span>
                            </li>
                        ))}
                    </ul>
                </div>
            ) : null}

            <footer className="factory-validation-actions">
                <button
                    type="button"
                    className="factory-validation-btn"
                    disabled={busy || validated || confidentProposed.length === 0}
                    onClick={async () => {
                        for (const el of confidentProposed) {
                            // eslint-disable-next-line no-await-in-loop
                            await act(el.id, "verify");
                        }
                    }}
                >
                    {labels.verifyAllConfident} ({confidentProposed.length})
                </button>
                <button
                    type="button"
                    className="factory-validation-btn is-validate"
                    disabled={busy || validated || resolved < total}
                    onClick={() => onValidate()}
                    data-testid="factory-validate-job"
                >
                    {validated ? `✓ ${labels.validated}` : labels.validateJob}
                </button>
            </footer>
        </section>
    );
}
