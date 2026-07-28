/* INSPECTOR:FILE — temporary developer surface. Remove with ops/remove-inspector.sh.
 *
 * Pipeline orchestration graph — derived purely from the Engineering Trace
 * (ADR-0007). No backend change, no new endpoint: every fact here comes from
 * `GET /jobs/{id}/trace`, which already records what each stage RECEIVED
 * (`input.refs`) and what it PRODUCED (`output.refs`).
 *
 * The question this answers is "which part of the pipeline is weak", and the
 * honest answer is usually visible in the dataflow rather than in any single
 * stage's self-reported confidence:
 *
 *   - a stage that publishes NO artifact cannot be attributed downstream
 *   - a stage that reads an artifact nobody produced is running on assumptions
 *   - a stage that changed nothing in the IR did no work worth tracing
 *
 * Every signal below is computed, never guessed, and each one names the field
 * it was derived from so a reader can go check it.
 */
import type { FactoryTrace, FactoryTraceStage, FactoryTraceStatus } from "@/lib/coreClient";

/** Artifacts that legitimately have no producing stage — the run's seed input. */
const SEEDED_ARTIFACTS = new Set(["source_doc"]);

export type FlowIssueKind =
    | "stage_failed"
    | "unsourced_input"
    | "no_output"
    | "no_ir_change"
    | "unconsumed_output"
    | "low_confidence"
    | "unstated_confidence";

export type FlowIssue = {
    kind: FlowIssueKind;
    /** Plain-language statement of the defect, in the debug tool's own voice. */
    detail: string;
    /** How bad: "error" blocks understanding, "warn" degrades it, "info" is FYI. */
    severity: "error" | "warn" | "info";
};

export type FlowInput = {
    name: string;
    /** Execution index of the node that produced it; null when nothing did. */
    producedBy: number | null;
    producedByStage: string | null;
    seeded: boolean;
};

export type FlowNode = {
    /** Unique across re-attempts of the same stage. */
    key: string;
    stage: string;
    attempt: number;
    /** Position in ACTUAL execution order, which is not always STAGE_ORDER. */
    order: number;
    status: FactoryTraceStatus;
    confidence: number | null;
    confidenceBasis: string;
    durationMs: number;
    inputs: FlowInput[];
    outputs: string[];
    inputSummary: Record<string, unknown>;
    outputSummary: Record<string, unknown>;
    irDelta: { added: number; removed: number; modified: number } | null;
    irVersionAfter: number | null;
    warnings: Array<{ code: string; severity: string; message: string }>;
    error: string | null;
    issues: FlowIssue[];
    isRootCause: boolean;
    isInfrastructureBlock: boolean;
};

export type ArtifactRow = {
    name: string;
    /** Execution indices that wrote it. More than one = later writes win. */
    producedBy: number[];
    /** Execution indices that read it. Empty = nothing downstream used it. */
    consumedBy: number[];
    seeded: boolean;
};

export type PipelineGraph = {
    nodes: FlowNode[];
    artifacts: ArtifactRow[];
    /** Counts for the header, so the top of the screen states the verdict. */
    totals: {
        stages: number;
        produceNothing: number;
        failed: number;
        totalDurationMs: number;
        issues: number;
    };
    rootCauseStage: string | null;
    blockedByInfrastructure: string | null;
};

function deltaCounts(stage: FactoryTraceStage) {
    if (!stage.ir_delta) return null;
    return {
        added: stage.ir_delta.added.length,
        removed: stage.ir_delta.removed.length,
        modified: stage.ir_delta.modified.length,
    };
}

/** Confidence under this reads as "the stage itself is unsure", not as failure. */
const LOW_CONFIDENCE = 0.6;

function issuesFor(
    stage: FactoryTraceStage,
    inputs: FlowInput[],
    delta: { added: number; removed: number; modified: number } | null,
): FlowIssue[] {
    const issues: FlowIssue[] = [];

    if (stage.status === "fail") {
        issues.push({
            kind: "stage_failed",
            severity: "error",
            detail: stage.error || "the stage could not produce its output",
        });
    }

    for (const input of inputs) {
        if (input.producedBy === null && !input.seeded) {
            issues.push({
                kind: "unsourced_input",
                severity: "error",
                detail: `reads "${input.name}", which no earlier stage published — it is running on an undeclared value`,
            });
        }
    }

    // The big one. A stage with no output ref is a black box: nothing downstream
    // can be attributed to it, so it can never be shown to be the weak link.
    if (stage.output.refs.length === 0 && stage.status !== "skipped" && stage.status !== "blocked") {
        issues.push({
            kind: "no_output",
            severity: "warn",
            detail: "publishes no artifact — its contribution cannot be attributed downstream",
        });
    }

    if (delta && delta.added === 0 && delta.removed === 0 && delta.modified === 0) {
        issues.push({
            kind: "no_ir_change",
            severity: "info",
            detail: "ran but changed nothing in the Engineering IR",
        });
    }

    if (stage.confidence !== null && stage.confidence < LOW_CONFIDENCE) {
        issues.push({
            kind: "low_confidence",
            severity: "warn",
            detail: `self-reported confidence ${stage.confidence.toFixed(2)} — ${stage.confidence_basis || "no basis stated"}`,
        });
    }

    // ADR-0007 rule 3 forbids storing a confidence without a basis, so this
    // should be unreachable. Surfaced anyway: if it ever fires, the invariant broke.
    if (stage.confidence !== null && !stage.confidence_basis.trim()) {
        issues.push({
            kind: "unstated_confidence",
            severity: "error",
            detail: "reports a confidence with no stated basis (ADR-0007 rule 3 violation)",
        });
    }

    return issues;
}

/**
 * Build the dataflow graph from a trace.
 *
 * Producer resolution is strictly backwards-looking: an input is attributed to
 * the most recent EARLIER stage that published that artifact. Attributing it to
 * a later producer would invent a dependency that could not have existed.
 */
export function buildPipelineGraph(trace: FactoryTrace): PipelineGraph {
    const stages = trace.stages ?? [];
    const rootCauseStage = trace.report?.earliest_root_cause ?? null;
    const blockedByInfrastructure = trace.report?.blocked_by_infrastructure ?? null;

    const nodes: FlowNode[] = [];
    // artifact name -> execution indices that produced it, in order
    const produced = new Map<string, number[]>();
    const consumed = new Map<string, number[]>();

    stages.forEach((stage, order) => {
        const inputs: FlowInput[] = (stage.input.refs ?? []).map((name) => {
            const producers = produced.get(name) ?? [];
            const last = producers.length ? producers[producers.length - 1] : null;
            consumed.set(name, [...(consumed.get(name) ?? []), order]);
            return {
                name,
                producedBy: last,
                producedByStage: last === null ? null : stages[last].stage,
                seeded: SEEDED_ARTIFACTS.has(name),
            };
        });

        const delta = deltaCounts(stage);

        nodes.push({
            key: `${stage.stage}#${stage.attempt}@${order}`,
            stage: stage.stage,
            attempt: stage.attempt,
            order,
            status: stage.status,
            confidence: stage.confidence,
            confidenceBasis: stage.confidence_basis,
            durationMs: stage.duration_ms,
            inputs,
            outputs: stage.output.refs ?? [],
            inputSummary: stage.input.summary ?? {},
            outputSummary: stage.output.summary ?? {},
            irDelta: delta,
            irVersionAfter: stage.ir_version_after,
            warnings: (stage.warnings ?? []).map((w) => ({
                code: w.code,
                severity: w.severity,
                message: w.message_en || w.code,
            })),
            error: stage.error,
            issues: issuesFor(stage, inputs, delta),
            isRootCause: rootCauseStage === stage.stage,
            isInfrastructureBlock: blockedByInfrastructure === stage.stage,
        });

        // Register outputs AFTER resolving this stage's inputs, so a stage that
        // both reads and writes the same artifact is not treated as its own source.
        for (const name of stage.output.refs ?? []) {
            produced.set(name, [...(produced.get(name) ?? []), order]);
        }
    });

    // Flag outputs nobody ever read. Done in a second pass because a consumer
    // can only appear after its producer.
    for (const node of nodes) {
        for (const name of node.outputs) {
            const readers = (consumed.get(name) ?? []).filter((i) => i > node.order);
            if (readers.length === 0) {
                node.issues.push({
                    kind: "unconsumed_output",
                    severity: "info",
                    detail: `publishes "${name}", which no later stage reads`,
                });
            }
        }
    }

    const names = new Set<string>([...produced.keys(), ...consumed.keys()]);
    const artifacts: ArtifactRow[] = [...names].sort().map((name) => ({
        name,
        producedBy: produced.get(name) ?? [],
        consumedBy: consumed.get(name) ?? [],
        seeded: SEEDED_ARTIFACTS.has(name),
    }));

    return {
        nodes,
        artifacts,
        totals: {
            stages: nodes.length,
            produceNothing: nodes.filter((n) => n.outputs.length === 0).length,
            failed: nodes.filter((n) => n.status === "fail").length,
            totalDurationMs: trace.total_duration_ms ?? 0,
            issues: nodes.reduce((sum, n) => sum + n.issues.length, 0),
        },
        rootCauseStage,
        blockedByInfrastructure,
    };
}
