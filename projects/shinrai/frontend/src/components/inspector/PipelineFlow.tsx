"use client";

/* INSPECTOR:FILE — temporary developer surface. Remove with ops/remove-inspector.sh.
 *
 * Pipeline orchestration view: for every stage, in ACTUAL execution order, what
 * it consumed and what it published — and which stages are weak. Clicking a stage
 * expands everything it recorded (StageDetail); the ADR-0008 comparator, coverage,
 * loss, lifecycle and capability panels hang below (IntelligencePanels).
 *
 * Two endpoints, no new computation: `GET /jobs/{id}/trace` for the dataflow and
 * `GET /jobs/{id}/dual-path` for the intelligence layer. They fail independently,
 * so a job with no second reading still renders its whole dataflow.
 *
 * Two tabs. PIPELINE is execution-centric: what each stage did. ENGINEERING REVIEW
 * (ADR-0009) is the post-processing auditor: what the execution MEANS for the
 * part. They are separate tabs rather than one long page because they are read by
 * different people for different reasons, and because the review is a document
 * with its own argument rather than another diagnostic panel.
 *
 * Chrome is English-only by design: it is a temporary developer tool, not a
 * product surface, so it is exempt from the bilingual rule. Any JA content the
 * backend supplies is passed through verbatim, never translated here.
 */
import { useCallback, useEffect, useState } from "react";

import { fetchFactoryTrace, type ApiOptions, type FactoryTrace, type FactoryTraceStatus } from "@/lib/coreClient";
import { buildPipelineGraph, type FlowIssue, type FlowNode, type PipelineGraph } from "./pipelineGraph";
import { DrawingPane } from "./DrawingPane";
import { EngineeringReviewTab } from "./EngineeringReview";
import { IntelligencePanels } from "./IntelligencePanels";
import { StageDetail } from "./StageDetail";
import { fetchDualPath, type DualPath } from "./inspectorClient";
import styles from "./Inspector.module.css";

type Tab = "pipeline" | "review";

const GLYPH: Record<FactoryTraceStatus, string> = {
    pass: "✓",
    degraded: "⚠",
    fail: "✗",
    skipped: "⊘",
    blocked: "⊘",
};

const TONE: Record<FactoryTraceStatus, string> = {
    pass: styles.ok,
    degraded: styles.warn,
    fail: styles.bad,
    skipped: styles.muted,
    blocked: styles.muted,
};

const ISSUE_TONE: Record<FlowIssue["severity"], string> = {
    error: styles.issueError,
    warn: styles.issueWarn,
    info: styles.issueInfo,
};

function ms(value: number): string {
    if (value >= 1000) return `${(value / 1000).toFixed(1)}s`;
    return `${Math.round(value)}ms`;
}

function summaryLine(summary: Record<string, unknown>): string {
    const entries = Object.entries(summary).filter(([, v]) => v !== null && v !== undefined && v !== "");
    if (!entries.length) return "";
    return entries.map(([k, v]) => `${k}=${typeof v === "object" ? JSON.stringify(v) : String(v)}`).join("  ");
}

function StageNode({
    node, nodes, selected, onSelect,
}: { node: FlowNode; nodes: FlowNode[]; selected: boolean; onSelect: () => void }) {
    const inSummary = summaryLine(node.inputSummary);
    const outSummary = summaryLine(node.outputSummary);
    return (
        <div
            className={`${styles.node} ${node.isRootCause ? styles.nodeRoot : ""} ${selected ? styles.nodeSelected : ""}`}
            onClick={onSelect}
            role="button"
            tabIndex={0}
            onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onSelect(); } }}
        >
            <div className={styles.order}>{String(node.order + 1).padStart(2, "0")}</div>
            <div>
                <div className={styles.nodeHead}>
                    <span className={TONE[node.status]}>{GLYPH[node.status]}</span>
                    <span className={styles.stageName}>{node.stage}</span>
                    {node.attempt > 1 && <span className={styles.attempt}>attempt {node.attempt}</span>}
                    {node.isRootCause && <span className={styles.rootBadge}>ROOT CAUSE</span>}
                    {node.isInfrastructureBlock && <span className={styles.rootBadge}>INFRA BLOCK</span>}
                    <span className={styles.meta}>
                        {node.confidence !== null && <span title={node.confidenceBasis}>conf {node.confidence.toFixed(2)}</span>}
                        <span>{ms(node.durationMs)}</span>
                        {node.irDelta && (
                            <span title="Engineering IR delta">
                                +{node.irDelta.added} −{node.irDelta.removed} ~{node.irDelta.modified}
                            </span>
                        )}
                        {node.irVersionAfter !== null && <span>IR_v{node.irVersionAfter}</span>}
                    </span>
                </div>

                <div className={styles.io}>
                    <div>
                        <div className={styles.chips}>
                            {node.inputs.length === 0 && <span className={styles.chipEmpty}>no declared input</span>}
                            {node.inputs.map((input) => {
                                const cls = input.seeded
                                    ? styles.chipSeed
                                    : input.producedBy === null
                                        ? styles.chipUnsourced
                                        : "";
                                return (
                                    <span key={input.name} className={`${styles.chip} ${cls}`}>
                                        {input.name}
                                        {input.seeded && <span className={styles.chipFrom}>seed</span>}
                                        {!input.seeded && input.producedBy !== null && (
                                            <span className={styles.chipFrom}>
                                                ←{String(input.producedBy + 1).padStart(2, "0")} {nodes[input.producedBy]?.stage}
                                            </span>
                                        )}
                                        {!input.seeded && input.producedBy === null && (
                                            <span className={styles.chipFrom}>unsourced</span>
                                        )}
                                    </span>
                                );
                            })}
                        </div>
                        {inSummary && <div className={styles.summary}>{inSummary}</div>}
                    </div>

                    <div className={styles.ioArrow}>→</div>

                    <div>
                        <div className={styles.chips}>
                            {node.outputs.length === 0 && <span className={styles.chipEmpty}>publishes nothing</span>}
                            {node.outputs.map((name) => (
                                <span key={name} className={styles.chip}>{name}</span>
                            ))}
                        </div>
                        {outSummary && <div className={styles.summary}>{outSummary}</div>}
                    </div>
                </div>

                {(node.issues.length > 0 || node.warnings.length > 0) && (
                    <div className={styles.issues}>
                        {node.issues.map((issue, i) => (
                            <div key={`${issue.kind}-${i}`} className={`${styles.issue} ${ISSUE_TONE[issue.severity]}`}>
                                <span className={styles.issueKind}>{issue.kind}</span>
                                <span>{issue.detail}</span>
                            </div>
                        ))}
                        {node.warnings.map((w, i) => (
                            <div key={`${w.code}-${i}`} className={`${styles.issue} ${w.severity === "error" ? styles.issueError : styles.issueWarn}`}>
                                <span className={styles.issueKind}>{w.code}</span>
                                <span>{w.message}</span>
                            </div>
                        ))}
                    </div>
                )}
            </div>
        </div>
    );
}

function ArtifactTable({ graph }: { graph: PipelineGraph }) {
    return (
        <div className={styles.tableWrap}>
            <table className={styles.table}>
                <thead>
                    <tr>
                        <th>artifact</th>
                        <th>produced by</th>
                        <th>consumed by</th>
                    </tr>
                </thead>
                <tbody>
                    {graph.artifacts.map((row) => (
                        <tr key={row.name}>
                            <td className={styles.mono}>{row.name}</td>
                            <td>
                                {row.seeded
                                    ? <span className={styles.muted}>run seed</span>
                                    : row.producedBy.length === 0
                                        ? <span className={styles.dead}>nothing — consumed but never published</span>
                                        : row.producedBy.map((i) => `${String(i + 1).padStart(2, "0")} ${graph.nodes[i].stage}`).join(", ")}
                            </td>
                            <td>
                                {row.consumedBy.length === 0
                                    ? <span className={styles.muted}>nothing</span>
                                    : row.consumedBy.map((i) => `${String(i + 1).padStart(2, "0")} ${graph.nodes[i].stage}`).join(", ")}
                            </td>
                        </tr>
                    ))}
                </tbody>
            </table>
        </div>
    );
}

export function PipelineFlow({
    opts, jobId, showDrawing = true,
}: {
    opts: ApiOptions | null;
    jobId: string;
    /** Embedded under Sketch, the source rail is already on screen — showing the
     *  drawing twice wastes the fold and desyncs on job change. */
    showDrawing?: boolean;
}) {
    const [trace, setTrace] = useState<FactoryTrace | null>(null);
    const [graph, setGraph] = useState<PipelineGraph | null>(null);
    const [dual, setDual] = useState<DualPath | null>(null);
    const [dualError, setDualError] = useState<string | null>(null);
    const [error, setError] = useState<string | null>(null);
    const [busy, setBusy] = useState(false);
    // Which stage is expanded. Reset per job so a stale selection from the
    // previous drawing never shows another job's detail.
    const [selected, setSelected] = useState<string | null>(null);
    const [tab, setTab] = useState<Tab>("pipeline");

    const load = useCallback(async () => {
        if (!opts || !jobId.trim()) return;
        const id = jobId.trim();
        setBusy(true);
        setError(null);
        setDualError(null);
        try {
            const next = await fetchFactoryTrace(opts, id, "full");
            setTrace(next);
            setGraph(buildPipelineGraph(next));
        } catch (err) {
            setTrace(null);
            setGraph(null);
            const detail = (err as { detail?: string })?.detail;
            setError(detail || "could not load the trace for this job");
        }
        // The dual path fails INDEPENDENTLY of the trace: a job whose second
        // reading never ran must still render its whole dataflow, not a blank page.
        try {
            setDual(await fetchDualPath(opts, id));
        } catch (err) {
            setDual(null);
            const detail = (err as { detail?: string })?.detail;
            setDualError(detail || "no dual-path result for this job");
        }
        setBusy(false);
    }, [opts, jobId]);

    useEffect(() => {
        setSelected(null);
        void load();
    }, [load]);

    // The tab bar renders unconditionally so a failed trace load never traps the
    // reader on a dead panel — each tab owns its own empty state.
    const tabs = (
        <div className={styles.tabBar} role="tablist">
            <button
                type="button" role="tab" aria-selected={tab === "pipeline"}
                className={`${styles.tab} ${tab === "pipeline" ? styles.tabActive : ""}`}
                onClick={() => setTab("pipeline")}
            >
                pipeline
                <span className={styles.tabHint}>what each stage did</span>
            </button>
            <button
                type="button" role="tab" aria-selected={tab === "review"}
                className={`${styles.tab} ${tab === "review" ? styles.tabActive : ""}`}
                onClick={() => setTab("review")}
            >
                engineering review
                <span className={styles.tabHint}>what it means for the part</span>
            </button>
        </div>
    );

    if (tab === "review") {
        return (
            <>
                {tabs}
                <EngineeringReviewTab opts={opts} jobId={jobId.trim()} />
            </>
        );
    }

    if (!graph || !trace) {
        return (
            <>
                {tabs}
                <div className={styles.card}>
                    <p className={styles.empty}>
                        {busy ? "Loading trace…" : error ?? "Enter a job id to inspect its pipeline."}
                    </p>
                </div>
            </>
        );
    }

    const { totals } = graph;

    return (
        <>
            {tabs}
            <section className={styles.card}>
                <div className={styles.totals}>
                    <div className={styles.total}>
                        <span className={styles.totalLabel}>stages run</span>
                        <span className={styles.totalValue}>{totals.stages}</span>
                    </div>
                    <div className={styles.total}>
                        <span className={styles.totalLabel}>failed</span>
                        <span className={`${styles.totalValue} ${totals.failed ? styles.bad : ""}`}>{totals.failed}</span>
                    </div>
                    <div className={styles.total}>
                        <span className={styles.totalLabel}>publish nothing</span>
                        <span className={`${styles.totalValue} ${totals.produceNothing ? styles.warn : ""}`}>
                            {totals.produceNothing}/{totals.stages}
                        </span>
                    </div>
                    <div className={styles.total}>
                        <span className={styles.totalLabel}>issues</span>
                        <span className={styles.totalValue}>{totals.issues}</span>
                    </div>
                    <div className={styles.total}>
                        <span className={styles.totalLabel}>total time</span>
                        <span className={styles.totalValue}>{ms(totals.totalDurationMs)}</span>
                    </div>
                </div>
                {trace.report && (
                    <p className={styles.verdict}>
                        {graph.blockedByInfrastructure
                            ? `Blocked by infrastructure at "${graph.blockedByInfrastructure}" — a dependency was unreachable, so no stage can fairly be called the weak one.`
                            : graph.rootCauseStage
                                ? `Earliest engineering root cause: "${graph.rootCauseStage}".`
                                : "No engineering root cause identified."}
                        {trace.report.overall_en ? ` ${trace.report.overall_en}` : ""}
                    </p>
                )}
            </section>

            {showDrawing && <DrawingPane opts={opts} jobId={jobId.trim()} />}

            <section className={styles.card}>
                <div className={styles.sectionTitle}>
                    dataflow — execution order
                    <span className={styles.hintInline}>click a stage for its full detail</span>
                </div>
                {graph.nodes.map((node) => (
                    <div key={node.key}>
                        <StageNode
                            node={node}
                            nodes={graph.nodes}
                            selected={selected === node.key}
                            onSelect={() => setSelected(selected === node.key ? null : node.key)}
                        />
                        {selected === node.key && trace.stages[node.order] && (
                            <StageDetail
                                stage={trace.stages[node.order]}
                                opts={opts}
                                jobId={jobId.trim()}
                            />
                        )}
                    </div>
                ))}
            </section>

            <section className={styles.card}>
                <div className={styles.sectionTitle}>artifacts — producer → consumer</div>
                <ArtifactTable graph={graph} />
            </section>

            <IntelligencePanels dual={dual} error={dualError} />
        </>
    );
}
