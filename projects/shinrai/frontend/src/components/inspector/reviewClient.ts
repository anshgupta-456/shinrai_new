/* INSPECTOR:FILE — temporary developer surface. Remove with ops/remove-inspector.sh.
 *
 * The Engineering Review client (ADR-0009). Separate from inspectorClient.ts
 * because the review is a distinct subsystem with a distinct endpoint, and
 * separate from coreClient.ts because of the containment rule in
 * tests/unit/inspector_containment.test.mts.
 *
 * Reads `GET /agent/factory/jobs/{id}/review` and
 * `GET /agent/factory/corpus/review`.
 *
 * Every type here mirrors a kernel Pydantic model 1:1. Nothing in the UI
 * recomputes a score, a band, a severity or a risk: the kernel owns all of it, so
 * the browser and the evaluator cannot disagree about a number.
 */
import { agentApiBase, type ApiOptions } from "@/lib/coreClient";

const PRODUCT_HEADER = "x-shinrai-product";

/** How an assertion was established — the review's trust calibration. */
export type Basis = "observed" | "verified" | "inferred" | "recommended";
export type Severity = "info" | "advisory" | "major" | "critical";
export type RiskBand = "LOW" | "MODERATE" | "HIGH" | "UNACCEPTABLE";
export type Correctness = "correct" | "near_miss" | "incorrect" | "unsupported";
export type ProvenanceRisk = "none" | "low" | "elevated" | "critical";
export type Band = "green" | "amber" | "red" | "grey";

export type TraceRef = {
    kind: string;
    ref: string;
    stage: string | null;
    ir_version: number | null;
    detail_en: string;
};

export type Assertion = {
    basis: Basis;
    statement_en: string;
    statement_ja: string;
    provenance: TraceRef[];
};

export type TrustMetric = {
    level: string;
    label_en: string;
    label_ja: string;
    /** What this level's own evidence supports. */
    local: number;
    /** What it may claim once the levels supporting it are accounted for. */
    effective: number;
    /** The upstream level that bound `effective` below `local`, if any. */
    capped_by: string | null;
    basis_en: string;
    supporting: Assertion[];
    contradicting: Assertion[];
    downstream_impact_en: string;
    /** False when nothing in the run could measure this level. Never render a band. */
    measured: boolean;
};

export type TrustDashboard = {
    metrics: TrustMetric[];
    overall: number;
    weakest_level: string | null;
    narrative_en: string;
    narrative_ja: string;
};

export type MechanicalFinding = {
    code: string;
    statement_en: string;
    statement_ja: string;
    severity: Severity;
    basis: Basis;
    subject: string;
    owner: string | null;
    provenance: TraceRef[];
};

export type NearMiss = {
    concept: string;
    label_en: string;
    outcome: Correctness;
    completion: number;
    reason_en: string;
    shortfall_en: string;
    owner: string | null;
    provenance: TraceRef[];
};

export type ElementProvenance = {
    key: string;
    collection: string;
    element_type: string;
    created_by: string | null;
    created_at_version: number | null;
    source: string;
    evidenced: boolean;
    modified_by: string[];
    consumers: string[];
    removed_by: string | null;
    survives_to_cad: boolean;
    risk: ProvenanceRisk;
    risk_reason_en: string;
};

export type ArtifactFlow = {
    key: string;
    declared_producers: string[];
    actual_producers: string[];
    declared_consumers: string[];
    actual_consumers: string[];
    seeded: boolean;
    orphaned: boolean;
    unsourced: boolean;
    undeclared: boolean;
};

export type RuleViolation = {
    code: string;
    title_en: string;
    severity: Severity;
    basis: Basis;
    responsible_stage: string | null;
    subject: string;
    detail_en: string;
    consequence_en: string;
    repair_en: string;
    blocking: boolean;
    provenance: TraceRef[];
};

export type PropagationNode = {
    id: string;
    label_en: string;
    owner: string | null;
    severity: Severity;
    confidence: number;
    basis: Basis;
    detail_en: string;
    provenance: TraceRef[];
    is_source: boolean;
    is_terminal: boolean;
};

export type PropagationEdge = {
    source: string;
    target: string;
    /** Why propagation occurred. An edge without one is a correlation, not a cause. */
    mechanism_en: string;
    confidence: number;
    basis: Basis;
    evidence: TraceRef[];
};

export type PropagationGraph = {
    nodes: PropagationNode[];
    edges: PropagationEdge[];
    primary_chain: string[];
};

export type RootCause = {
    stage: string | null;
    stage_name_en: string;
    condition: string | null;
    issue_en: string;
    evidence_en: string;
    impact_en: string;
    severity: Severity;
    basis: Basis;
    provenance: TraceRef[];
    /** What the ADR-0007 deterministic reviewer concluded independently. */
    trace_report_stage: string | null;
    agrees_with_trace_report: boolean;
    blocked_by_infrastructure: string | null;
};

export type TrustDelta = {
    level: string;
    label_en: string;
    before: number;
    after: number;
};

export type Counterfactual = {
    condition: string;
    stage: string | null;
    premise_en: string;
    chain_en: string[];
    trust_deltas: TrustDelta[];
    overall_before: number;
    overall_after: number;
    risk_before: RiskBand;
    risk_after: RiskBand;
    basis: Basis;
};

export type RecoveryOption = {
    kind: "rerun_stage" | "ask_operator" | "restore_service" | "supply_document" | "none";
    stage: string | null;
    title_en: string;
    detail_en: string;
    rerun_stages: string[];
    replayed_stages: string[];
    estimated_seconds: number;
    expected_gain: TrustDelta[];
    expected_overall_gain: number;
    expected_risk_after: RiskBand;
    uses_model: boolean;
    /** Benefit per second — the ranking key, exposed so the ordering is auditable. */
    leverage: number;
};

export type MissingInformation = {
    key: string;
    label_en: string;
    severity: Severity;
    manufacturing_effect_en: string;
    /** True when the drawing states it and it still did not reach the model. */
    hinted_in_drawing: boolean;
    blocking: boolean;
    provenance: TraceRef[];
};

export type CapabilityNote = {
    concept: string;
    label_en: string;
    stage: string | null;
    outcome: Correctness;
    detail_en: string;
};

export type CapabilityProfile = {
    drawing_type: string;
    difficulty: string;
    strengths: CapabilityNote[];
    weaknesses: CapabilityNote[];
    /** Nothing could measure these — a labelling worklist, NOT a weakness. */
    unmeasured: string[];
    summary_en: string;
};

export type ObservabilityGap = {
    stage: string;
    stage_name_en: string;
    mutated_ir: boolean;
    published_artifacts: string[];
    declared_artifacts: string[];
    attribution_possible: boolean;
    issue_en: string;
    recommendation_en: string;
};

export type LearningOpportunity = {
    drawing_type: string;
    weak_capability: string;
    failure_pattern_en: string;
    suggested_improvement_en: string;
    expected_improvement_en: string;
    expected_trust_gain: number;
    target_level: string | null;
    stage: string | null;
};

export type ManufacturingRisk = {
    band: RiskBand;
    reasons: Array<{ code: string; statement_en: string; severity: Severity; provenance: TraceRef[] }>;
    recommendation: string;
    recommendation_en: string;
    /** verify.py's own verdict, carried so the two can never differ silently. */
    verify_ok: boolean | null;
    readiness: string;
};

export type EngineeringReview = {
    schema_version: string;
    meta: {
        job_id: string;
        trace_id: string;
        pipeline_sha: string | null;
        drawing_type: string;
        difficulty: string;
        part_family: string;
        page_count: number;
        total_duration_ms: number;
        stages_run: number;
        reviewed_at: string;
        /** What the reviewer could NOT see. Never hide this. */
        limitations_en: string[];
    };
    summary: {
        status_en: string;
        engineering_trust: number;
        risk: RiskBand;
        recommendation: string;
        recommendation_en: string;
        headline_en: string;
    };
    root_cause: RootCause;
    propagation: PropagationGraph;
    trust: TrustDashboard;
    findings: MechanicalFinding[];
    near_misses: NearMiss[];
    element_provenance: ElementProvenance[];
    artifact_flow: ArtifactFlow[];
    rule_violations: RuleViolation[];
    counterfactuals: Counterfactual[];
    recovery: RecoveryOption[];
    missing_information: MissingInformation[];
    capability: CapabilityProfile;
    observability: ObservabilityGap[];
    learning: LearningOpportunity[];
    risk: ManufacturingRisk;
    verdict: {
        paragraphs_en: string[];
        disposition: string;
        scope_en: string;
    };
    skipped_reason: string;
    ran: boolean;
    blocking_violation_count: number;
    /** Kernel-computed bands, keyed by trust level. Never re-derive in the browser. */
    trust_bands: Record<string, Band>;
};

export type CorpusCell = {
    stage: string;
    concept: string;
    label_en: string;
    correct: number;
    near_miss: number;
    incorrect: number;
    unsupported: number;
    n: number;
    rate: number | null;
    near_miss_rate: number | null;
    band: Band;
    label: string;
    sufficient: boolean;
};

export type CorpusReview = {
    drawings: number;
    drawings_matched: number;
    min_samples: number;
    unmeasured_cells: number;
    heatmap: CorpusCell[];
    weakest: Array<Record<string, unknown>>;
    nearest_to_correct: Array<Record<string, unknown>>;
    trust: Array<{
        level: string; label_en: string; mean_effective: number;
        capped_others: number; unmeasured: number; n: number;
    }>;
    mean_engineering_trust: number | null;
    risk_distribution: Record<string, number>;
    root_cause_distribution: Array<{ key: string; count: number }>;
    blocking_rules: Array<{ key: string; count: number }>;
    missing_information: Array<{ key: string; count: number }>;
    observability_gaps: Array<{ key: string; count: number }>;
    available: Record<string, string[]>;
};

export type CorpusFilter = {
    drawing_type?: string;
    difficulty?: string;
    failure_category?: string;
    pipeline_sha?: string;
    part_family?: string;
};

async function get<T>(opts: ApiOptions, path: string): Promise<T> {
    const base = agentApiBase().replace(/\/+$/, "");
    const res = await fetch(`${base}/agent/factory${path}`, {
        headers: {
            Authorization: `Bearer ${opts.token}`,
            [PRODUCT_HEADER]: opts.product,
        },
    });
    const body = await res.json();
    if (!res.ok) throw body;
    return body as T;
}

export async function fetchEngineeringReview(
    opts: ApiOptions, jobId: string, refresh = false,
): Promise<EngineeringReview> {
    const body = await get<{ review: EngineeringReview }>(
        opts, `/jobs/${jobId}/review${refresh ? "?refresh=1" : ""}`,
    );
    return body.review;
}

export async function fetchCorpusReview(
    opts: ApiOptions, filter: CorpusFilter = {},
): Promise<CorpusReview> {
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(filter)) {
        if (value) params.set(key, value);
    }
    const query = params.toString();
    return get<CorpusReview>(opts, `/corpus/review${query ? `?${query}` : ""}`);
}
