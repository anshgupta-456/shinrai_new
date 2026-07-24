"use client";

/**
 * HITL v2 review — the 5-panel operator workspace (hitl-v2-design §4), styled to
 * the factory cockpit mockup in INDIGO (the app accent). Wired to the real
 * EngineeringIR envelope + validation handlers; no fake data.
 *
 *   Geometry · Dimensions · Document / OCR · Manufacturing · Warnings
 */
import { useMemo, useState } from "react";
import {
    AlertTriangle, Circle, Ruler, FileText, Cog, CheckCircle2, Pencil, XCircle,
    Plus, ShieldCheck, Wand2, History,
} from "lucide-react";
import type { FactoryElement, FactoryEngineeringIr } from "@/lib/coreClient";

type PanelKey = "geometry" | "dimensions" | "document" | "manufacturing" | "warnings";
type Src = string;

export type ReviewLabels = {
    geometry: string; dimensions: string; document: string; manufacturing: string; warnings: string;
    verify: string; edit: string; reject: string; save: string; cancel: string;
    addElement: string; verifyAllConfident: string; validateJob: string; validated: string;
    validatedPct: string; missing: string; jumpTo: string; groupedBy: string; conflictPick: string;
};

export type ReviewWarning = { key: string; text: string; elementId?: string; tone?: "rose" | "amber" };

type Props = {
    envelope: FactoryEngineeringIr;
    labels: ReviewLabels;
    busy?: boolean;
    warnings?: ReviewWarning[];
    toleranceRows?: Array<{ feature: string; nominal?: string; tolerance?: string; source?: string }>;
    onElementAction: (id: string, action: "verify" | "reject") => Promise<void> | void;
    onElementModify: (id: string, value: Record<string, unknown>) => Promise<void> | void;
    onValidate: () => Promise<void> | void;
    onPanelJump?: (panel: PanelKey) => void;
};

function summarize(el: FactoryElement): string {
    const v = (el.history[0]?.value ?? {}) as Record<string, unknown>;
    const p: string[] = [];
    if (typeof v.width === "number" && typeof v.height === "number") p.push(`${v.width} × ${v.height}`);
    if (typeof v.diameter === "number") p.push(`φ${v.diameter}`);
    if (Array.isArray(v.center)) p.push(`@ (${(v.center as number[]).join(", ")})`);
    if (typeof v.value === "number") p.push(String(v.value));
    if (typeof v.height === "number" && el.collection === "ops") p.push(`t = ${v.height}`);
    if (typeof v.target === "string" && v.target) p.push(`→ ${v.target}`);
    return p.join(" · ") || el.type;
}

function editableFields(el: FactoryElement): string[] {
    const v = (el.history[0]?.value ?? {}) as Record<string, unknown>;
    if (el.collection === "ops" && typeof v.height === "number") return ["height"];
    return ["value", "diameter", "width", "height"].filter((k) => typeof v[k] === "number");
}

function StatusChip({ s }: { s: FactoryElement["status"] }) {
    const cfg: Record<string, string> = {
        proposed: "bg-slate-100 text-slate-600",
        verified: "bg-emerald-50 text-emerald-700",
        modified: "bg-amber-50 text-amber-700",
        rejected: "bg-rose-50 text-rose-700",
        deleted: "bg-rose-50 text-rose-700",
        added: "bg-sky-50 text-sky-700",
    };
    return <span className={`rounded-full px-1.5 py-0.5 text-[10px] font-medium ${cfg[s] ?? cfg.proposed}`}>{s}</span>;
}

function ConfBadge({ src, pct }: { src: Src; pct: number }) {
    const tone = pct >= 90 ? "text-emerald-700 bg-emerald-50" : pct >= 70 ? "text-amber-700 bg-amber-50" : "text-rose-700 bg-rose-50";
    return (
        <span className={`inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[10px] font-medium ${tone}`}>
            <span className="rounded bg-white/70 px-1 font-mono text-slate-600">{src}</span> {pct}%
        </span>
    );
}

function MiniBtn({ children, title, tone, onClick, disabled }: {
    children: React.ReactNode; title: string; tone: "emerald" | "rose" | "slate"; onClick?: () => void; disabled?: boolean;
}) {
    const t = tone === "emerald" ? "text-emerald-700 hover:bg-emerald-50" : tone === "rose" ? "text-rose-600 hover:bg-rose-50" : "text-slate-500 hover:bg-slate-100";
    return <button type="button" title={title} disabled={disabled} onClick={onClick} className={`rounded-md p-1 disabled:opacity-40 ${t}`}>{children}</button>;
}

function ElementRow({ el, busy, validated, onAction, onModify, labels }: {
    el: FactoryElement; busy?: boolean; validated: boolean; labels: ReviewLabels;
    onAction: (id: string, a: "verify" | "reject") => void; onModify: (id: string, v: Record<string, unknown>) => void;
}) {
    const [editing, setEditing] = useState(false);
    const [vals, setVals] = useState<Record<string, string>>({});
    const fields = editableFields(el);
    const struck = el.status === "rejected" || el.status === "deleted";
    return (
        <div className={`group rounded-lg border border-slate-100 bg-white/80 px-3 py-2 text-sm transition hover:border-indigo-200 hover:bg-indigo-50/30 ${struck ? "opacity-60" : ""}`}>
            <div className="flex flex-wrap items-center gap-2">
                <span className={`font-medium ${struck ? "text-rose-500 line-through" : "text-slate-800"}`} title={el.id}>
                    {summarize(el)}
                </span>
                <ConfBadge src={el.source} pct={Math.round(el.confidence * 100)} />
                <StatusChip s={el.status} />
                {el.status === "proposed" && !editing && !validated ? (
                    <div className="ml-auto flex items-center gap-1.5">
                        <button type="button" disabled={busy} onClick={() => onAction(el.id, "verify")}
                            className="inline-flex items-center gap-1 rounded-md bg-emerald-600 px-2 py-1 text-[11px] font-medium text-white hover:bg-emerald-700 disabled:opacity-50">
                            <CheckCircle2 className="h-3 w-3" /> {labels.verify}
                        </button>
                        {fields.length > 0 && (
                            <button type="button" disabled={busy} onClick={() => {
                                const v = (el.history[0]?.value ?? {}) as Record<string, unknown>;
                                setVals(Object.fromEntries(fields.map((f) => [f, String(v[f] ?? "")])));
                                setEditing(true);
                            }} className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-600 hover:bg-slate-50 disabled:opacity-50">
                                <Pencil className="h-3 w-3" /> {labels.edit}
                            </button>
                        )}
                        <button type="button" disabled={busy} onClick={() => onAction(el.id, "reject")}
                            className="inline-flex items-center gap-1 rounded-md border border-rose-200 bg-white px-2 py-1 text-[11px] font-medium text-rose-600 hover:bg-rose-50 disabled:opacity-50">
                            <XCircle className="h-3 w-3" /> {labels.reject}
                        </button>
                    </div>
                ) : el.status !== "proposed" && !editing && !validated ? (
                    <button type="button" disabled={busy} onClick={() => onAction(el.id, "verify")}
                        className="ml-auto text-[11px] text-slate-400 underline-offset-2 hover:text-indigo-600 hover:underline disabled:opacity-50">
                        {labels.verify}
                    </button>
                ) : !editing ? (
                    <span className="ml-auto" />
                ) : null}
            </div>
            {editing && (
                <div className="mt-2 flex flex-wrap items-end gap-2 border-t border-slate-100 pt-2">
                    {fields.map((f) => (
                        <label key={f} className="grid gap-0.5 text-[11px] text-slate-500">
                            <span>{f}</span>
                            <input inputMode="decimal" value={vals[f] ?? ""} onChange={(e) => setVals((p) => ({ ...p, [f]: e.target.value }))}
                                className="w-20 rounded-md border border-slate-200 bg-white px-1.5 py-0.5 text-sm text-slate-800 outline-none focus:border-indigo-300" />
                        </label>
                    ))}
                    <button type="button" disabled={busy} onClick={() => {
                        const value: Record<string, unknown> = {};
                        for (const [k, raw] of Object.entries(vals)) { const n = Number(raw); if (!Number.isFinite(n) || n <= 0) return; value[k] = n; }
                        setEditing(false); onModify(el.id, value);
                    }} className="rounded-md bg-indigo-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-indigo-700 disabled:opacity-50">{labels.save}</button>
                    <button type="button" onClick={() => setEditing(false)} className="rounded-md border border-slate-200 px-2.5 py-1 text-[11px] text-slate-600 hover:bg-slate-50">{labels.cancel}</button>
                </div>
            )}
        </div>
    );
}

function GroupLabel({ label }: { label: string }) {
    return <div className="pl-1 pt-1 text-[10px] font-medium uppercase tracking-wider text-slate-400">{label}</div>;
}

export function FactoryReviewPanels({
    envelope, labels, busy, warnings = [], toleranceRows = [],
    onElementAction, onElementModify, onValidate, onPanelJump,
}: Props) {
    const [panel, setPanel] = useState<PanelKey>("geometry");
    const elements = useMemo(() => Object.values(envelope.elements), [envelope.elements]);
    const total = elements.length;
    const resolved = elements.filter((e) => e.status !== "proposed").length;
    const validated = envelope.validation.state === "validated";
    const confident = elements.filter((e) => e.status === "proposed" && e.confidence >= 0.9);
    const pct = total ? Math.round((resolved / total) * 100) : 0;

    const geometry = elements.filter((e) => e.collection === "entities" || e.collection === "features").sort((a, b) => a.confidence - b.confidence);
    const dims = elements.filter((e) => e.collection === "dimensions" || e.collection === "ops").sort((a, b) => a.confidence - b.confidence);
    const doc = envelope.document ?? {};
    const docFields: Array<[string, string]> = [
        ["drawing_number", "Drawing #"], ["revision", "Revision"], ["material", "Material"],
        ["thickness_mm", "Thickness"], ["quantity", "Quantity"], ["part_name", "Part name"],
    ];

    const rowProps = { busy, validated, onAction: onElementAction as (id: string, a: "verify" | "reject") => void, onModify: onElementModify as (id: string, v: Record<string, unknown>) => void, labels };
    const count = (n: number) => <span className="rounded-full bg-white/20 px-1.5 py-0.5 text-[10px]">{n}</span>;

    const tabs: Array<{ k: PanelKey; icon: React.ReactNode; label: string; n: number; tone?: "rose" }> = [
        { k: "geometry", icon: <Circle className="h-3.5 w-3.5" />, label: labels.geometry, n: geometry.length },
        { k: "dimensions", icon: <Ruler className="h-3.5 w-3.5" />, label: labels.dimensions, n: dims.length },
        { k: "document", icon: <FileText className="h-3.5 w-3.5" />, label: labels.document, n: docFields.length },
        { k: "manufacturing", icon: <Cog className="h-3.5 w-3.5" />, label: labels.manufacturing, n: toleranceRows.length },
        { k: "warnings", icon: <AlertTriangle className="h-3.5 w-3.5" />, label: labels.warnings, n: warnings.length, tone: "rose" },
    ];

    return (
        <div className="rounded-2xl border border-slate-200/70 bg-white/90 shadow-sm" data-testid="factory-review-panels">
            <div className="flex flex-wrap items-center gap-1 border-b border-slate-100 px-2 py-2">
                {tabs.map((t) => {
                    const active = panel === t.k;
                    const activeTone = t.tone === "rose" ? "bg-rose-600 text-white" : "bg-indigo-600 text-white";
                    const idle = t.tone === "rose" && t.n > 0 ? "text-rose-600 hover:bg-rose-50" : "text-slate-600 hover:bg-slate-100";
                    return (
                        <button key={t.k} type="button" onClick={() => setPanel(t.k)}
                            className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-[12px] font-medium ${active ? activeTone : idle}`}>
                            {t.icon} {t.label}
                            {active ? count(t.n) : <span className={`rounded-full px-1.5 py-0.5 text-[10px] ${t.tone === "rose" && t.n > 0 ? "bg-rose-100 text-rose-700" : "bg-slate-100 text-slate-500"}`}>{t.n}</span>}
                        </button>
                    );
                })}
                <div className="ml-auto flex items-center gap-2 pr-1">
                    <div className="flex items-center gap-2 text-[11px] text-slate-500">
                        <span>{labels.validatedPct} {pct}%</span>
                        <div className="h-1.5 w-24 overflow-hidden rounded-full bg-slate-100">
                            <div className={`h-full rounded-full ${validated ? "bg-emerald-500" : "bg-gradient-to-r from-indigo-400 to-emerald-500"}`} style={{ width: `${pct}%` }} />
                        </div>
                    </div>
                    <button type="button" disabled={busy || validated || confident.length === 0}
                        onClick={async () => { for (const el of confident) { await onElementAction(el.id, "verify"); } }}
                        className="inline-flex items-center gap-1 rounded-md border border-emerald-200 bg-emerald-50 px-2 py-1 text-[11px] font-medium text-emerald-700 hover:bg-emerald-100 disabled:opacity-50">
                        <Wand2 className="h-3 w-3" /> {labels.verifyAllConfident} ({confident.length})
                    </button>
                    <button type="button" disabled={busy || validated || resolved < total} onClick={() => onValidate()}
                        data-testid="factory-validate-job"
                        className="inline-flex items-center gap-1 rounded-md bg-slate-900 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-slate-800 disabled:opacity-50">
                        <ShieldCheck className="h-3 w-3" /> {validated ? `✓ ${labels.validated}` : labels.validateJob}
                    </button>
                </div>
            </div>

            <div className="space-y-2 p-3">
                {panel === "geometry" && (
                    <>
                        <div className="mb-1 flex items-center justify-between text-[11px] uppercase tracking-wider text-slate-500">
                            <span>{labels.geometry} · {labels.groupedBy} {envelope.sketch_ir?.["view"] as string ?? "front"}</span>
                        </div>
                        {geometry.filter((e) => e.collection === "entities").length > 0 && <GroupLabel label="Outline / shapes" />}
                        {geometry.filter((e) => e.collection === "entities").map((el) => <ElementRow key={el.id} el={el} {...rowProps} />)}
                        {geometry.filter((e) => e.collection === "features").length > 0 && <GroupLabel label="Holes / features" />}
                        {geometry.filter((e) => e.collection === "features").map((el) => <ElementRow key={el.id} el={el} {...rowProps} />)}
                        {geometry.length === 0 && <Empty text={labels.missing} />}
                    </>
                )}

                {panel === "dimensions" && (
                    <>
                        {dims.map((el) => <ElementRow key={el.id} el={el} {...rowProps} />)}
                        {dims.length === 0 && <Empty text={labels.missing} />}
                    </>
                )}

                {panel === "document" && (
                    <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
                        {docFields.map(([key, label]) => {
                            const raw = doc[key];
                            const empty = raw === null || raw === undefined || raw === "";
                            return (
                                <div key={key} className="rounded-lg border border-slate-100 bg-white/80 p-2">
                                    <div className="text-[10px] font-medium uppercase tracking-wider text-slate-500">{label}</div>
                                    <div className={`mt-0.5 text-sm ${empty ? "italic text-amber-600" : "text-slate-800"}`}>
                                        {empty ? labels.missing : String(raw)}
                                    </div>
                                </div>
                            );
                        })}
                    </div>
                )}

                {panel === "manufacturing" && (
                    <div className="space-y-2">
                        {toleranceRows.length > 0 ? toleranceRows.map((r, i) => (
                            <div key={i} className="flex flex-wrap items-center gap-2 rounded-lg border border-slate-100 bg-white/80 px-3 py-2 text-sm">
                                <span className="font-medium text-slate-800">{r.feature}</span>
                                {r.nominal && <span className="text-[12px] text-slate-500">{r.nominal}</span>}
                                {r.tolerance && <span className="rounded-md bg-slate-100 px-1.5 py-0.5 text-[11px] text-slate-600">{r.tolerance}</span>}
                                {r.source && <span className="ml-auto font-mono text-[10px] text-slate-400">{r.source}</span>}
                            </div>
                        )) : <Empty text={labels.missing} />}
                    </div>
                )}

                {panel === "warnings" && (
                    <div className="space-y-2">
                        {warnings.length > 0 ? warnings.map((w) => {
                            const c = w.tone === "rose" ? "border-rose-200 bg-rose-50/60 text-rose-800" : "border-amber-200 bg-amber-50/60 text-amber-800";
                            return (
                                <div key={w.key} className={`rounded-lg border p-2.5 ${c}`}>
                                    <div className="flex items-center gap-2 text-sm font-medium"><AlertTriangle className="h-3.5 w-3.5" /> {w.text}</div>
                                    {w.elementId && (
                                        <button type="button" onClick={() => onPanelJump?.(w.elementId!.startsWith("dimension") || w.elementId!.startsWith("op") ? "dimensions" : "geometry")}
                                            className="mt-1 inline-flex items-center gap-1 text-[11px] font-medium underline-offset-2 hover:underline">
                                            {labels.jumpTo} {w.elementId}
                                        </button>
                                    )}
                                </div>
                            );
                        }) : <Empty text="—" />}
                    </div>
                )}
            </div>
        </div>
    );
}

function Empty({ text }: { text: string }) {
    return <div className="rounded-lg border border-dashed border-slate-200 px-3 py-4 text-center text-[12px] text-slate-400">{text}</div>;
}
