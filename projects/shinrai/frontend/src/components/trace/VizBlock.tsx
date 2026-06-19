"use client";

/**
 * VizBlock — renders a `shinrai-viz` fenced block the genius emits inside its
 * answer (presentation intelligence: the model picks the best format — chart,
 * KPI tiles, timeline, table — for the data and we draw it inline).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * TRUST: the genius must populate `data` from grounded/cited context and list the
 * backing citation refs in `sources` — a VLM/LLM never fabricates numbers into a
 * chart any more than it draws a bbox. We render what it gives and surface the
 * sources; an unparseable/empty block degrades to the raw text (never a crash).
 *
 * recharts (MIT) — pure client-side SVG, zero runtime egress (on-prem clean).
 */
import { useEffect, useState, type ReactNode } from "react";
import { useApp } from "@/lib/app-context";
import {
    Area,
    AreaChart,
    Bar,
    BarChart,
    CartesianGrid,
    Cell,
    Legend,
    Line,
    LineChart,
    Pie,
    PieChart,
    ResponsiveContainer,
    Tooltip,
    XAxis,
    YAxis,
} from "recharts";

// Readable on both light + dark themes; index 0 mirrors the brand accent.
const PALETTE = ["#4f8cff", "#16a34a", "#f59e0b", "#ef4444", "#8b5cf6", "#06b6d4", "#db2777", "#65a30d"];

type VizKind = "bar" | "line" | "area" | "pie" | "kpi" | "timeline" | "table";

interface VizSpec {
    kind: VizKind;
    title?: string;
    data?: Array<Record<string, unknown>>;
    x?: string; // category / x-axis field (bar|line|area)
    series?: string[]; // numeric fields to plot
    nameKey?: string; // pie label field
    valueKey?: string; // pie / kpi value field
    unit?: string;
    sources?: number[]; // citation refs backing the data (TRUST)
}

function num(v: unknown): number {
    const n = typeof v === "number" ? v : parseFloat(String(v ?? "").replace(/[^0-9.\-]/g, ""));
    return Number.isFinite(n) ? n : 0;
}

/** Infer the numeric series keys when the genius omits `series`. */
function inferSeries(data: Array<Record<string, unknown>>, x?: string): string[] {
    if (!data.length) return [];
    return Object.keys(data[0]).filter(
        (k) => k !== x && data.every((row) => typeof row[k] === "number" || /^-?[\d.,¥$%\s]+$/.test(String(row[k] ?? "x"))),
    );
}

export function VizBlock({
    raw,
    onCitationClick,
}: {
    raw: string;
    onCitationClick?: (ref: number) => void;
}) {
    const { messages } = useApp();
    const [mounted, setMounted] = useState(false);
    useEffect(() => setMounted(true), []);

    let spec: VizSpec | null = null;
    try {
        spec = JSON.parse(raw) as VizSpec;
    } catch {
        spec = null;
    }

    // Fail-soft: never crash the answer on a malformed block — show the raw text.
    if (!spec || typeof spec !== "object" || !spec.kind) {
        return <pre className="viz-fallback">{raw}</pre>;
    }

    const data = Array.isArray(spec.data) ? spec.data : [];
    const xKey = spec.x ?? Object.keys(data[0] ?? {})[0] ?? "name";
    const series = spec.series?.length ? spec.series : inferSeries(data, xKey);

    const sources = spec.sources ?? [];
    const sourceChips = sources.length > 0 && (
        <div className="viz-sources">
            <span className="viz-sources-label">{messages.sources}</span>
            {sources.map((ref) => (
                <button
                    key={ref}
                    type="button"
                    className="citation-ref"
                    aria-label={messages.citationN.replace("{n}", String(ref))}
                    onClick={() => onCitationClick?.(ref)}
                >
                    [{ref}]
                </button>
            ))}
        </div>
    );

    let body: ReactNode = null;

    if (!mounted && spec.kind !== "kpi" && spec.kind !== "timeline" && spec.kind !== "table") {
        body = <div className="viz-canvas viz-canvas--loading" aria-hidden="true" />;
    } else if (spec.kind === "kpi") {
        body = (
            <div className="viz-kpis">
                {data.map((row, i) => (
                    <div key={i} className="viz-kpi">
                        <div className="viz-kpi-value">
                            {String(row.value ?? row[spec!.valueKey ?? "value"] ?? "")}
                            {spec!.unit ? <span className="viz-kpi-unit">{spec!.unit}</span> : null}
                        </div>
                        <div className="viz-kpi-label">{String(row.label ?? row.name ?? Object.values(row)[0] ?? "")}</div>
                        {row.delta != null && <div className="viz-kpi-delta">{String(row.delta)}</div>}
                    </div>
                ))}
            </div>
        );
    } else if (spec.kind === "timeline") {
        body = (
            <ol className="viz-timeline">
                {data.map((row, i) => (
                    <li key={i} className="viz-timeline-item">
                        <span className="viz-timeline-when">{String(row.time ?? row.date ?? row.when ?? "")}</span>
                        <div className="viz-timeline-body">
                            <span className="viz-timeline-title">{String(row.title ?? row.label ?? row.name ?? "")}</span>
                            {row.detail != null && <span className="viz-timeline-detail">{String(row.detail)}</span>}
                        </div>
                    </li>
                ))}
            </ol>
        );
    } else if (spec.kind === "table") {
        const cols = Object.keys(data[0] ?? {});
        body = (
            <div className="md-table-wrap">
                <table>
                    <thead>
                        <tr>{cols.map((c) => <th key={c}>{c}</th>)}</tr>
                    </thead>
                    <tbody>
                        {data.map((row, i) => (
                            <tr key={i}>{cols.map((c) => <td key={c}>{String(row[c] ?? "")}</td>)}</tr>
                        ))}
                    </tbody>
                </table>
            </div>
        );
    } else if (spec.kind === "pie") {
        const nameKey = spec.nameKey ?? xKey;
        const valueKey = spec.valueKey ?? series[0] ?? "value";
        body = (
            <ResponsiveContainer width="100%" height={260}>
                <PieChart>
                    <Pie
                        data={data.map((r) => ({ name: String(r[nameKey] ?? ""), value: num(r[valueKey]) }))}
                        dataKey="value"
                        nameKey="name"
                        outerRadius={92}
                        label
                    >
                        {data.map((_, i) => (
                            <Cell key={i} fill={PALETTE[i % PALETTE.length]} />
                        ))}
                    </Pie>
                    <Tooltip />
                    <Legend />
                </PieChart>
            </ResponsiveContainer>
        );
    } else {
        // bar | line | area
        const Chart = spec.kind === "line" ? LineChart : spec.kind === "area" ? AreaChart : BarChart;
        body = (
            <ResponsiveContainer width="100%" height={280}>
                <Chart data={data} margin={{ top: 8, right: 12, bottom: 4, left: 4 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--line)" opacity={0.4} />
                    <XAxis dataKey={xKey} tick={{ fontSize: 12, fill: "var(--color-muted)" }} />
                    <YAxis tick={{ fontSize: 12, fill: "var(--color-muted)" }} width={48} />
                    <Tooltip />
                    {series.length > 1 && <Legend />}
                    {series.map((s, i) =>
                        spec!.kind === "line" ? (
                            <Line key={s} type="monotone" dataKey={s} stroke={PALETTE[i % PALETTE.length]} strokeWidth={2} dot={false} />
                        ) : spec!.kind === "area" ? (
                            <Area key={s} type="monotone" dataKey={s} stroke={PALETTE[i % PALETTE.length]} fill={PALETTE[i % PALETTE.length]} fillOpacity={0.18} />
                        ) : (
                            <Bar key={s} dataKey={s} fill={PALETTE[i % PALETTE.length]} radius={[3, 3, 0, 0]} />
                        ),
                    )}
                </Chart>
            </ResponsiveContainer>
        );
    }

    return (
        <figure className="viz-block">
            {spec.title && <figcaption className="viz-title">{spec.title}</figcaption>}
            {body}
            {sourceChips}
        </figure>
    );
}
