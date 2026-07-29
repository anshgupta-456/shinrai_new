/* INSPECTOR:FILE — temporary developer surface. Remove with ops/remove-inspector.sh.
 *
 * The Inspector's own API client. It lives HERE rather than in coreClient.ts so
 * that deleting `src/components/inspector/` takes the client with it and the
 * shared module never learns this surface existed — the containment rule in
 * tests/unit/inspector_containment.test.mts.
 *
 * It reads `GET /agent/factory/jobs/{id}/dual-path` (ADR-0008): Expected
 * Understanding, Comparator divergences, Coverage / over-capture, capability
 * samples and the Information-Loss concept lifecycles.
 */
import { agentApiBase, type ApiOptions } from "@/lib/coreClient";

const PRODUCT_HEADER = "x-shinrai-product";

export type ExpectedClaim = {
    key: string;
    present: boolean;
    count: number | null;
    qualifier: string | null;
    basis: string;
    evidenced: boolean;
    confidence: number | null;
};

export type Divergence = {
    concept: string;
    kind: "missing" | "extra" | "count_mismatch" | "qualifier_mismatch";
    severity: "error" | "warn" | "info";
    /** The stage the concept vocabulary says owns this property. */
    owner: string;
    expected: unknown;
    actual: unknown;
    /** An unevidenced Expected claim is a hypothesis — reported, never a root cause. */
    evidenced: boolean;
    statement_en: string;
};

export type Coverage = {
    vocab_version: string;
    /** "expected" measures AGREEMENT; "golden" measures CORRECTNESS. Never averaged. */
    against: string;
    expected_concepts: string[];
    captured_concepts: string[];
    missed_concepts: string[];
    over_captured: string[];
};

export type FlowStep = {
    stage: string;
    ir_version: number | null;
    before: number;
    after: number;
    lost: string[];
    gained: string[];
    /** False when the stage published no IR, so its effect cannot be isolated. */
    observable: boolean;
};

export type ConceptEvent = {
    event: string;
    stage: string | null;
    ir_version: number | null;
    detail_en: string;
    confidence: number | null;
};

export type ConceptLifecycle = {
    concept: string;
    label_en: string;
    events: ConceptEvent[];
    outcome: string;
    lost_at: string | null;
    missing_properties: string[];
};

export type CapabilitySample = {
    drawing_id: string;
    stage: string;
    concept: string;
    outcome: string;
    reason: string;
    difficulty: string;
    evidenced: boolean;
};

export type DualPath = {
    schema_version: string;
    run: { vocab_version: string; corpus_version: string; pipeline_sha: string | null; against: string };
    expected: {
        claims: ExpectedClaim[];
        part_family: string;
        manufacturing_process: string;
        intent_en: string;
    };
    comparison: { divergences: Divergence[]; coverage: Coverage; expected_source: string };
    samples: CapabilitySample[];
    loss: {
        expected_count: number;
        final_count: number;
        steps: FlowStep[];
        lifecycles: ConceptLifecycle[];
        never_entered: string[];
        unobservable_stages: string[];
    };
    /** Non-empty when the second path could not run — NOT the same as "agreed". */
    skipped_reason: string;
    ran: boolean;
    coverage_score: number | null;
    /** Feature → required properties → which are missing. Deterministic. */
    knowledge_graph: Array<{
        concept: string;
        element_id: string;
        required: string[];
        missing: string[];
    }>;
};

export type CorpusCapability = {
    run: { vocab_version: string; corpus_version: string; pipeline_sha: string | null };
    drawings: number;
    drawings_with_dual_path: number;
    drawings_without_dual_path: number;
    mean_coverage: number | null;
    coverage_n: number;
    over_captured_total: number;
    capability: {
        cells: Array<{
            stage: string; concept: string; difficulty: string;
            hits: number; misses: number; excluded: number;
        }>;
        heatmap: Array<Record<string, unknown>>;
        min_samples: number;
        unmeasured_cells: number;
    };
    weakest_capabilities: Array<{ stage: string; concept: string; label: string; band: string }>;
    root_cause_distribution: Array<{ key: string; count: number }>;
    infrastructure_blocks: Array<{ key: string; count: number }>;
    most_lost_concepts: Array<{ key: string; count: number }>;
    most_never_entered: Array<{ key: string; count: number }>;
};

export async function fetchCorpusCapability(opts: ApiOptions): Promise<CorpusCapability> {
    const base = agentApiBase().replace(/\/+$/, "");
    const res = await fetch(`${base}/agent/factory/corpus/capability`, {
        headers: {
            Authorization: `Bearer ${opts.token}`,
            [PRODUCT_HEADER]: opts.product,
        },
    });
    const body = await res.json();
    if (!res.ok) throw body;
    return body as CorpusCapability;
}

export async function fetchDualPath(opts: ApiOptions, jobId: string): Promise<DualPath> {
    const base = agentApiBase().replace(/\/+$/, "");
    const res = await fetch(`${base}/agent/factory/jobs/${jobId}/dual-path`, {
        headers: {
            Authorization: `Bearer ${opts.token}`,
            [PRODUCT_HEADER]: opts.product,
        },
    });
    const body = await res.json();
    if (!res.ok) throw body;
    return body.dual_path as DualPath;
}
