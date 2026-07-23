"use client";

/**
 * HITL v2 review panel (docs/planning/hitl-v2-design.md §4) — renders the
 * EngineeringIR envelope as a validation work queue: elements grouped by panel,
 * lowest-confidence first, per-element verify/reject, job-level Validate gate.
 * The AI proposal is never hidden — rejected elements stay visible, struck.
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

const DOCUMENT_FIELDS = ["material", "thickness_mm", "part_name", "drawing_number", "quantity", "ocr_lane"] as const;

/** Numeric fields an operator can correct inline, per element shape. */
function editableFields(el: FactoryElement): string[] {
    const v = (el.history[0]?.value ?? {}) as Record<string, unknown>;
    const candidates = ["value", "diameter", "width", "height"];
    const fields = candidates.filter((k) => typeof v[k] === "number");
    if (el.collection === "ops" && typeof v.height === "number") return ["height"];
    return fields;
}

const PANEL_GROUPS: Array<{ key: "geometry" | "dimensions"; collections: string[] }> = [
    { key: "geometry", collections: ["entities", "features"] },
    { key: "dimensions", collections: ["dimensions", "ops"] },
];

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

function statusClass(status: FactoryElement["status"]): string {
    switch (status) {
        case "verified":
        case "added":
            return "text-emerald-500";
        case "modified":
            return "text-sky-500";
        case "rejected":
        case "deleted":
            return "text-rose-500 line-through";
        default:
            return "text-amber-500";
    }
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

    const act = async (id: string, action: "verify" | "reject") => {
        setPendingId(id);
        try {
            await onElementAction(id, action);
        } finally {
            setPendingId(null);
        }
    };

    return (
        <div className="rounded-xl border border-border bg-card p-4 space-y-3" data-testid="factory-validation-panel">
            <div className="flex items-center justify-between gap-3">
                <h3 className="text-sm font-semibold">{labels.title}</h3>
                <span className="text-xs text-muted-foreground">
                    {labels.progress}: {resolved}/{total}
                </span>
            </div>
            <div className="h-1.5 w-full rounded bg-muted">
                <div
                    className={`h-1.5 rounded ${validated ? "bg-emerald-500" : "bg-amber-500"}`}
                    style={{ width: total ? `${(resolved / total) * 100}%` : "0%" }}
                />
            </div>

            {PANEL_GROUPS.map((group) => {
                const rows = elements
                    .filter((e) => group.collections.includes(e.collection))
                    .sort((a, b) => a.confidence - b.confidence);
                if (!rows.length) return null;
                return (
                    <div key={group.key} className="space-y-1">
                        <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                            {group.key === "geometry" ? labels.geometry : labels.dimensions}
                        </div>
                        <ul className="space-y-1">
                            {rows.map((el) => {
                                const fields = editableFields(el);
                                const editing = editingId === el.id;
                                return (
                                    <li
                                        key={el.id}
                                        className="rounded-md border border-border/60 px-2 py-1 text-xs"
                                    >
                                        <div className="flex items-center justify-between gap-2">
                                            <span className={`truncate ${statusClass(el.status)}`} title={el.id}>
                                                {summarize(el)}
                                            </span>
                                            <span className="flex shrink-0 items-center gap-2">
                                                <span className="text-muted-foreground" title={labels.confidenceLabel}>
                                                    {el.source} · {Math.round(el.confidence * 100)}%
                                                </span>
                                                {el.status === "proposed" && !editing ? (
                                                    <>
                                                        <button
                                                            type="button"
                                                            className="rounded bg-emerald-600/90 px-2 py-0.5 text-white disabled:opacity-50"
                                                            disabled={busy || pendingId === el.id || validated}
                                                            onClick={() => act(el.id, "verify")}
                                                        >
                                                            {labels.verify}
                                                        </button>
                                                        {fields.length > 0 ? (
                                                            <button
                                                                type="button"
                                                                className="rounded border border-border px-2 py-0.5 disabled:opacity-50"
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
                                                            className="rounded bg-rose-600/80 px-2 py-0.5 text-white disabled:opacity-50"
                                                            disabled={busy || pendingId === el.id || validated}
                                                            onClick={() => act(el.id, "reject")}
                                                        >
                                                            {labels.reject}
                                                        </button>
                                                    </>
                                                ) : !editing ? (
                                                    <span className={statusClass(el.status)}>{el.status}</span>
                                                ) : null}
                                            </span>
                                        </div>
                                        {editing ? (
                                            <div className="mt-1 flex flex-wrap items-center gap-2 border-t border-border/40 pt-1">
                                                {fields.map((f) => (
                                                    <label key={f} className="flex items-center gap-1">
                                                        <span className="text-muted-foreground">{f}</span>
                                                        <input
                                                            className="w-20 rounded border border-border bg-background px-1 py-0.5"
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
                                                    className="rounded bg-sky-600/90 px-2 py-0.5 text-white disabled:opacity-50"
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
                                                    className="rounded border border-border px-2 py-0.5"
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

            {/* Panel 3 — Document (read model; unknowns render as explicit gaps, never invented) */}
            <div className="space-y-1">
                <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{labels.document}</div>
                <ul className="grid grid-cols-2 gap-x-4 gap-y-0.5 text-xs">
                    {DOCUMENT_FIELDS.map((field) => {
                        const raw = envelope.document?.[field];
                        const empty = raw === null || raw === undefined || raw === "";
                        return (
                            <li key={field} className="flex items-center justify-between gap-2">
                                <span className="text-muted-foreground">{field}</span>
                                <span className={empty ? "text-amber-500" : ""}>
                                    {empty ? labels.missingValue : String(raw)}
                                </span>
                            </li>
                        );
                    })}
                </ul>
            </div>

            {/* Panel 5 — Warnings (highlighted, never silently ignored) */}
            {warnings && warnings.length > 0 ? (
                <div className="space-y-1">
                    <div className="text-xs font-medium uppercase tracking-wide text-amber-600">{labels.warnings}</div>
                    <ul className="space-y-0.5 text-xs">
                        {warnings.map((w) => (
                            <li key={w.key} className="flex items-center gap-1.5 text-amber-600/90">
                                <span aria-hidden>⚠</span>
                                <span className="truncate" title={w.elementId ?? undefined}>{w.text}</span>
                            </li>
                        ))}
                    </ul>
                </div>
            ) : null}

            <div className="flex items-center justify-between gap-2 pt-1">
                <button
                    type="button"
                    className="rounded border border-border px-2 py-1 text-xs disabled:opacity-50"
                    disabled={busy || validated || confidentProposed.length === 0}
                    onClick={async () => {
                        for (const el of confidentProposed) {
                            // sequential so each response's counts stay consistent
                            // eslint-disable-next-line no-await-in-loop
                            await act(el.id, "verify");
                        }
                    }}
                >
                    {labels.verifyAllConfident} ({confidentProposed.length})
                </button>
                <button
                    type="button"
                    className="rounded bg-primary px-3 py-1 text-xs font-semibold text-primary-foreground disabled:opacity-50"
                    disabled={busy || validated || resolved < total}
                    onClick={() => onValidate()}
                    data-testid="factory-validate-job"
                >
                    {validated ? labels.validated : labels.validateJob}
                </button>
            </div>
        </div>
    );
}
