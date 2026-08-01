"use client";

/* INSPECTOR:FILE — temporary developer surface. Remove with ops/remove-inspector.sh.
 *
 * The Engineering Review tab (ADR-0009).
 *
 * Reads like a design review, not an AI dashboard: an executive summary, the
 * earliest root cause, how the failure propagated, a geometry-first trust ladder,
 * mechanical findings, rule violations, provenance, counterfactuals, recovery,
 * capability and a signed verdict.
 *
 * Two rules govern this file.
 *
 * 1. **Nothing is computed here.** Every score, band, severity and risk comes from
 *    the kernel. The browser recomputing any of it is how a debug surface starts
 *    disagreeing with the evaluator.
 * 2. **Epistemic status is always visible.** Each assertion carries a basis chip —
 *    observed / verified / inferred / recommended — because a reader must never
 *    have to guess whether they are looking at a fact, a check, a conclusion or a
 *    suggestion.
 */
import { useCallback, useEffect, useState } from "react";

import type { ApiOptions } from "@/lib/coreClient";
import { PropagationGraphView } from "./PropagationGraph";
import { ProvenanceExplorer } from "./ProvenanceExplorer";
import {
    fetchEngineeringReview,
    type Basis,
    type Correctness,
    type EngineeringReview as Review,
    type RiskBand,
    type Severity,
    type TrustMetric,
} from "./reviewClient";
import styles from "./Inspector.module.css";

const RISK_CLASS: Record<RiskBand, string> = {
    LOW: styles.riskLow,
    MODERATE: styles.riskModerate,
    HIGH: styles.riskHigh,
    UNACCEPTABLE: styles.riskUnacceptable,
};

const SEVERITY_CLASS: Record<Severity, string> = {
    critical: styles.issueError,
    major: styles.issueWarn,
    advisory: styles.issueInfo,
    info: styles.issueInfo,
};

const OUTCOME_CLASS: Record<Correctness, string> = {
    correct: styles.ok,
    near_miss: styles.warn,
    incorrect: styles.bad,
    unsupported: styles.bad,
};

const OUTCOME_LABEL: Record<Correctness, string> = {
    correct: "correct",
    near_miss: "near miss",
    incorrect: "not recovered",
    unsupported: "unsupported",
};

function pct(value: number | null | undefined): string {
    return value === null || value === undefined ? "—" : `${Math.round(value * 100)}%`;
}

function seconds(value: number): string {
    if (value <= 0) return "immediate";
    return value >= 60 ? `${(value / 60).toFixed(1)} min` : `${value.toFixed(0)} s`;
}

/** The epistemic label. Never omitted — it is the point of the whole document. */
function BasisChip({ basis }: { basis: Basis }) {
    return <span className={`${styles.basisChip} ${styles[`basis_${basis}`]}`}>{basis}</span>;
}

function Section({ title, hint, children }: {
    title: string; hint?: string; children: React.ReactNode;
}) {
    return (
        <section className={styles.card}>
            <div className={styles.sectionTitle}>
                {title}
                {hint && <span className={styles.hintInline}>{hint}</span>}
            </div>
            {children}
        </section>
    );
}

function SummaryCard({ review }: { review: Review }) {
    const { summary, meta, risk } = review;
    return (
        <section className={`${styles.card} ${styles.reviewHeader}`}>
            <div className={styles.reviewHeadline}>{summary.headline_en}</div>
            <div className={styles.totals}>
                <div className={styles.total}>
                    <span className={styles.totalLabel}>status</span>
                    <span className={styles.reviewStatus}>{summary.status_en}</span>
                </div>
                <div className={styles.total}>
                    <span className={styles.totalLabel}>engineering trust</span>
                    <span className={styles.totalValue}>{pct(summary.engineering_trust)}</span>
                </div>
                <div className={styles.total}>
                    <span className={styles.totalLabel}>manufacturing risk</span>
                    <span className={`${styles.totalValue} ${RISK_CLASS[summary.risk]}`}>
                        {summary.risk}
                    </span>
                </div>
                <div className={styles.total}>
                    <span className={styles.totalLabel}>blocking items</span>
                    <span className={`${styles.totalValue} ${review.blocking_violation_count ? styles.bad : ""}`}>
                        {review.blocking_violation_count}
                    </span>
                </div>
                <div className={styles.total}>
                    <span className={styles.totalLabel}>drawing</span>
                    <span className={styles.totalValue}>{meta.drawing_type}</span>
                </div>
            </div>
            <p className={styles.verdict}>
                <strong>Recommendation.</strong> {summary.recommendation_en}
            </p>
            {risk.verify_ok !== null && (
                <p className={styles.note}>
                    Deterministic geometry check: {risk.verify_ok ? "passed" : "did not pass"}
                    {risk.readiness ? ` · job readiness: ${risk.readiness}` : ""}
                </p>
            )}
            {meta.limitations_en.length > 0 && (
                <div className={styles.limitations}>
                    <span className={styles.limitationsTitle}>reviewed on a partial record</span>
                    <ul className={styles.list}>
                        {meta.limitations_en.map((l) => <li key={l}>{l}</li>)}
                    </ul>
                </div>
            )}
        </section>
    );
}

function RootCauseCard({ review }: { review: Review }) {
    const rc = review.root_cause;
    return (
        <Section title="earliest root cause" hint="the stage that introduced it, not where it surfaced">
            <div className={styles.panelBody}>
                <div className={styles.rootHead}>
                    <span className={styles.rootStage}>
                        {rc.stage_name_en || (rc.blocked_by_infrastructure ? "blocked by infrastructure" : "none")}
                    </span>
                    <BasisChip basis={rc.basis} />
                    <span className={`${styles.rootSeverity} ${SEVERITY_CLASS[rc.severity]}`}>
                        {rc.severity}
                    </span>
                </div>
                <dl className={styles.kv}>
                    <dt>issue</dt><dd>{rc.issue_en}</dd>
                    <dt>evidence</dt><dd>{rc.evidence_en || "—"}</dd>
                    <dt>impact</dt><dd>{rc.impact_en}</dd>
                </dl>
                {!rc.agrees_with_trace_report && (
                    <p className={styles.note}>
                        The execution-trace reviewer independently named{" "}
                        <span className={styles.mono}>{rc.trace_report_stage ?? "no stage"}</span>. The two
                        answer slightly different questions — that one attributes the earliest
                        confirmed error, this one the earliest condition nothing upstream explains.
                        The disagreement is reported rather than resolved.
                    </p>
                )}
            </div>
        </Section>
    );
}

function TrustRow({ metric, band }: { metric: TrustMetric; band: string }) {
    const [open, setOpen] = useState(false);
    return (
        <div className={styles.trustRow}>
            <button
                type="button"
                className={styles.trustHead}
                onClick={() => setOpen(!open)}
                aria-expanded={open}
            >
                <span className={styles.trustLabel}>{metric.label_en}</span>
                <span className={styles.trustBarWrap}>
                    <span
                        className={`${styles.trustBar} ${styles[`band_${band}`]}`}
                        style={{ width: `${Math.round(metric.effective * 100)}%` }}
                    />
                    {metric.capped_by && (
                        <span
                            className={styles.trustLocal}
                            style={{ left: `${Math.round(metric.local * 100)}%` }}
                            title={`Own evidence supports ${pct(metric.local)}`}
                        />
                    )}
                </span>
                <span className={`${styles.trustValue} ${styles[`band_text_${band}`]}`}>
                    {metric.measured ? pct(metric.effective) : "unmeasured"}
                </span>
            </button>
            {metric.capped_by && (
                <div className={styles.trustCapped}>
                    own evidence supports {pct(metric.local)} — limited to {pct(metric.effective)} by{" "}
                    <span className={styles.mono}>{metric.capped_by.replace(/_/gu, " ")}</span>
                </div>
            )}
            {open && (
                <div className={styles.trustDetail}>
                    <dl className={styles.kv}>
                        <dt>how measured</dt><dd>{metric.basis_en}</dd>
                        <dt>downstream impact</dt><dd>{metric.downstream_impact_en}</dd>
                    </dl>
                    {metric.supporting.length > 0 && (
                        <>
                            <div className={styles.detailTitle}>supporting evidence</div>
                            <ul className={styles.list}>
                                {metric.supporting.map((a, i) => (
                                    <li key={i}><BasisChip basis={a.basis} /> {a.statement_en}</li>
                                ))}
                            </ul>
                        </>
                    )}
                    {metric.contradicting.length > 0 && (
                        <>
                            <div className={styles.detailTitle}>contradictory evidence</div>
                            <ul className={styles.list}>
                                {metric.contradicting.map((a, i) => (
                                    <li key={i} className={styles.bad}>
                                        <BasisChip basis={a.basis} /> {a.statement_en}
                                    </li>
                                ))}
                            </ul>
                        </>
                    )}
                </div>
            )}
        </div>
    );
}

function TrustDashboardPanel({ review }: { review: Review }) {
    return (
        <Section
            title="engineering trust — geometry first"
            hint="a level can never be rated above the levels supporting it"
        >
            <div className={styles.panelBody}>
                <div className={styles.trustOverall}>
                    <span className={styles.totalLabel}>overall engineering trust</span>
                    <span className={styles.trustOverallValue}>{pct(review.trust.overall)}</span>
                </div>
                {review.trust.metrics.map((m) => (
                    <TrustRow
                        key={m.level}
                        metric={m}
                        band={review.trust_bands[m.level] ?? "grey"}
                    />
                ))}
                <p className={styles.note}>{review.trust.narrative_en}</p>
            </div>
        </Section>
    );
}

function FindingsPanel({ review }: { review: Review }) {
    return (
        <Section title="mechanical findings" hint="what a design engineer would flag">
            <div className={styles.panelBody}>
                <ul className={styles.findings}>
                    {review.findings.map((f) => (
                        <li key={`${f.code}-${f.subject}`} className={styles.finding}>
                            <span className={`${styles.findingDot} ${SEVERITY_CLASS[f.severity]}`}>•</span>
                            <span className={styles.findingBody}>
                                {f.statement_en}
                                <span className={styles.findingMeta}>
                                    <BasisChip basis={f.basis} />
                                    {f.owner && <span className={styles.mono}>{f.owner.replace(/_/gu, " ")}</span>}
                                </span>
                            </span>
                        </li>
                    ))}
                </ul>
            </div>
        </Section>
    );
}

function NearMissPanel({ review }: { review: Review }) {
    if (!review.near_misses.length) return null;
    return (
        <Section
            title="near-miss detection"
            hint="where the reconstruction is close to correct — the highest-leverage cases"
        >
            <div className={styles.tableWrap}>
                <table className={styles.table}>
                    <thead>
                        <tr>
                            <th>concept</th><th>status</th><th>completion</th>
                            <th>shortfall</th><th>owner</th>
                        </tr>
                    </thead>
                    <tbody>
                        {review.near_misses.map((n) => (
                            <tr key={n.concept}>
                                <td>{n.label_en}</td>
                                <td className={OUTCOME_CLASS[n.outcome]}>{OUTCOME_LABEL[n.outcome]}</td>
                                <td className={styles.mono}>{pct(n.completion)}</td>
                                <td>{n.shortfall_en || n.reason_en}</td>
                                <td className={styles.mono}>{n.owner?.replace(/_/gu, " ") ?? "—"}</td>
                            </tr>
                        ))}
                    </tbody>
                </table>
            </div>
        </Section>
    );
}

function ViolationsPanel({ review }: { review: Review }) {
    if (!review.rule_violations.length) {
        return (
            <Section title="engineering rule validation">
                <p className={styles.panelBody}>
                    <span className={styles.muted}>Every engineering rule evaluated clean.</span>
                </p>
            </Section>
        );
    }
    return (
        <Section title="engineering rule validation" hint="severity · responsible stage · consequence · repair">
            <div className={styles.panelBody}>
                {review.rule_violations.map((v) => (
                    <div key={`${v.code}-${v.subject}`} className={styles.violation}>
                        <div className={styles.violationHead}>
                            <span className={`${styles.violationSeverity} ${SEVERITY_CLASS[v.severity]}`}>
                                {v.severity}
                            </span>
                            <span className={styles.violationTitle}>{v.title_en}</span>
                            {v.blocking && <span className={styles.blockingBadge}>BLOCKING</span>}
                            <BasisChip basis={v.basis} />
                            <span className={styles.violationStage}>
                                {v.responsible_stage?.replace(/_/gu, " ") ?? "unattributed"}
                            </span>
                        </div>
                        <dl className={styles.kv}>
                            <dt>subject</dt><dd className={styles.mono}>{v.subject || "—"}</dd>
                            <dt>detail</dt><dd>{v.detail_en}</dd>
                            <dt>consequence</dt><dd>{v.consequence_en}</dd>
                            <dt>repair</dt><dd>{v.repair_en}</dd>
                        </dl>
                    </div>
                ))}
            </div>
        </Section>
    );
}

function CounterfactualPanel({ review }: { review: Review }) {
    if (!review.counterfactuals.length) return null;
    return (
        <Section
            title="counterfactual analysis"
            hint="what would have happened — computed by re-scoring, not estimated"
        >
            <div className={styles.panelBody}>
                {review.counterfactuals.map((c) => (
                    <div key={c.condition} className={styles.counterfactual}>
                        <div className={styles.counterfactualHead}>
                            <span>{c.premise_en}</span>
                            <BasisChip basis={c.basis} />
                        </div>
                        <div className={styles.propChain}>
                            {c.chain_en.map((step, i) => (
                                <span key={`${step}-${i}`} className={styles.propChainStep}>
                                    {step}
                                    {i < c.chain_en.length - 1 && (
                                        <span className={styles.propChainArrow}>↓</span>
                                    )}
                                </span>
                            ))}
                        </div>
                        <div className={styles.deltaRow}>
                            <span className={styles.totalLabel}>overall trust</span>
                            <span className={styles.mono}>
                                {pct(c.overall_before)} → {pct(c.overall_after)}
                            </span>
                            <span className={`${styles.mono} ${c.overall_after > c.overall_before ? styles.ok : styles.muted}`}>
                                {c.overall_after >= c.overall_before ? "+" : ""}
                                {Math.round((c.overall_after - c.overall_before) * 100)}%
                            </span>
                            <span className={styles.totalLabel}>risk</span>
                            <span className={styles.mono}>
                                <span className={RISK_CLASS[c.risk_before]}>{c.risk_before}</span>
                                {" → "}
                                <span className={RISK_CLASS[c.risk_after]}>{c.risk_after}</span>
                            </span>
                        </div>
                        {c.trust_deltas.length > 0 ? (
                            <ul className={styles.list}>
                                {c.trust_deltas.map((d) => (
                                    <li key={d.level}>
                                        {d.label_en}: {pct(d.before)} → {pct(d.after)}{" "}
                                        <span className={styles.ok}>
                                            ({d.after >= d.before ? "+" : ""}
                                            {Math.round((d.after - d.before) * 100)}%)
                                        </span>
                                    </li>
                                ))}
                            </ul>
                        ) : (
                            <p className={styles.note}>
                                Resolving this alone changes nothing: the levels it feeds are already
                                limited by something further up the ladder.
                            </p>
                        )}
                    </div>
                ))}
            </div>
        </Section>
    );
}

function RecoveryPanel({ review }: { review: Review }) {
    if (!review.recovery.length) return null;
    return (
        <Section
            title="recovery — the smallest effective intervention"
            hint="ranked by benefit per second, costed from this run's own timings"
        >
            <div className={styles.panelBody}>
                {review.recovery.map((r, i) => (
                    <div key={`${r.kind}-${r.stage ?? i}`} className={styles.recovery}>
                        <div className={styles.recoveryHead}>
                            <span className={styles.recoveryRank}>{i + 1}</span>
                            <span className={styles.recoveryTitle}>{r.title_en}</span>
                            <span className={styles.recoveryKind}>{r.kind.replace(/_/gu, " ")}</span>
                            {r.uses_model && <span className={styles.recoveryGpu}>GPU</span>}
                        </div>
                        <p className={styles.recoveryDetail}>{r.detail_en}</p>
                        <div className={styles.deltaRow}>
                            <span className={styles.totalLabel}>runtime</span>
                            <span className={styles.mono}>{seconds(r.estimated_seconds)}</span>
                            <span className={styles.totalLabel}>trust gain</span>
                            <span className={`${styles.mono} ${r.expected_overall_gain > 0 ? styles.ok : styles.muted}`}>
                                {r.expected_overall_gain > 0 ? "+" : ""}
                                {Math.round(r.expected_overall_gain * 100)}%
                            </span>
                            <span className={styles.totalLabel}>risk after</span>
                            <span className={`${styles.mono} ${RISK_CLASS[r.expected_risk_after]}`}>
                                {r.expected_risk_after}
                            </span>
                        </div>
                        {r.rerun_stages.length > 0 && (
                            <div className={styles.chips}>
                                {r.rerun_stages.map((s) => (
                                    <span key={s} className={styles.chip}>{s.replace(/_/gu, " ")}</span>
                                ))}
                                {r.replayed_stages.length > 0 && (
                                    <span className={styles.chipEmpty}>
                                        +{r.replayed_stages.length} replayed from the record
                                    </span>
                                )}
                            </div>
                        )}
                    </div>
                ))}
            </div>
        </Section>
    );
}

function MissingInfoPanel({ review }: { review: Review }) {
    if (!review.missing_information.length) return null;
    return (
        <Section
            title="missing engineering information"
            hint="and what its absence costs at the shop"
        >
            <div className={styles.tableWrap}>
                <table className={styles.table}>
                    <thead>
                        <tr><th>specification</th><th>severity</th><th>source</th><th>effect on manufacturability</th></tr>
                    </thead>
                    <tbody>
                        {review.missing_information.map((m) => (
                            <tr key={m.key}>
                                <td>
                                    {m.label_en}
                                    {m.blocking && <span className={styles.blockingBadge}>BLOCKING</span>}
                                </td>
                                <td className={SEVERITY_CLASS[m.severity]}>{m.severity}</td>
                                <td className={styles.mono}>
                                    {m.hinted_in_drawing ? "on the drawing — not extracted" : "not on the drawing"}
                                </td>
                                <td>{m.manufacturing_effect_en}</td>
                            </tr>
                        ))}
                    </tbody>
                </table>
            </div>
        </Section>
    );
}

function CapabilityPanel({ review }: { review: Review }) {
    const { capability, learning } = review;
    return (
        <Section title="capability profile" hint={`${capability.drawing_type} · ${capability.difficulty}`}>
            <div className={styles.panelBody}>
                <p>{capability.summary_en}</p>
                <dl className={styles.kv}>
                    <dt>strengths</dt>
                    <dd>
                        {capability.strengths.length === 0
                            ? <span className={styles.chipEmpty}>none measured</span>
                            : (
                                <span className={styles.chips}>
                                    {capability.strengths.map((n) => (
                                        <span key={n.concept} className={`${styles.chip} ${styles.chipOk}`} title={n.detail_en}>
                                            {n.label_en}
                                        </span>
                                    ))}
                                </span>
                            )}
                    </dd>
                    <dt>weaknesses</dt>
                    <dd>
                        {capability.weaknesses.length === 0
                            ? <span className={styles.chipEmpty}>none</span>
                            : (
                                <span className={styles.chips}>
                                    {capability.weaknesses.map((n) => (
                                        <span key={n.concept} className={`${styles.chip} ${styles.chipUnsourced}`} title={n.detail_en}>
                                            {n.label_en}
                                        </span>
                                    ))}
                                </span>
                            )}
                    </dd>
                    <dt>unmeasured</dt>
                    <dd>
                        {capability.unmeasured.length === 0
                            ? <span className={styles.chipEmpty}>none</span>
                            : (
                                <span className={styles.chips}>
                                    {capability.unmeasured.map((c) => (
                                        <span key={c} className={`${styles.chip} ${styles.chipSeed}`}>{c}</span>
                                    ))}
                                </span>
                            )}
                    </dd>
                </dl>
                <p className={styles.note}>
                    Unmeasured is not weak: nothing in this run could observe those, which makes
                    them a labelling worklist rather than a score.
                </p>

                {learning.length > 0 && (
                    <>
                        <div className={styles.detailTitle}>learning opportunities</div>
                        {learning.map((l, i) => (
                            <div key={`${l.stage}-${i}`} className={styles.learning}>
                                <div className={styles.learningHead}>
                                    <span className={styles.mono}>{l.stage?.replace(/_/gu, " ") ?? "—"}</span>
                                    <span>{l.weak_capability}</span>
                                </div>
                                <dl className={styles.kv}>
                                    <dt>failure pattern</dt><dd>{l.failure_pattern_en}</dd>
                                    <dt>suggested change</dt><dd>{l.suggested_improvement_en}</dd>
                                    <dt>expected effect</dt><dd>{l.expected_improvement_en}</dd>
                                </dl>
                            </div>
                        ))}
                        <p className={styles.note}>
                            For the engineers improving SHINRAI. Nothing here retrains a model — this
                            subsystem only analyses completed executions.
                        </p>
                    </>
                )}
            </div>
        </Section>
    );
}

function ObservabilityPanel({ review }: { review: Review }) {
    if (!review.observability.length) return null;
    return (
        <Section
            title="pipeline observability review"
            hint="stages whose contribution this run could not isolate"
        >
            <div className={styles.panelBody}>
                {review.observability.map((g) => (
                    <div key={g.stage} className={styles.violation}>
                        <div className={styles.violationHead}>
                            <span className={styles.violationTitle}>{g.stage_name_en}</span>
                            <span className={styles.violationStage}>
                                {g.attribution_possible ? "partially attributable" : "not attributable"}
                            </span>
                        </div>
                        <dl className={styles.kv}>
                            <dt>engineering IR modified</dt><dd>{g.mutated_ir ? "yes" : "no"}</dd>
                            <dt>published artifacts</dt>
                            <dd>
                                {g.published_artifacts.length === 0
                                    ? <span className={styles.dead}>none</span>
                                    : <span className={styles.mono}>{g.published_artifacts.join(", ")}</span>}
                            </dd>
                            <dt>declared artifacts</dt>
                            <dd className={styles.mono}>{g.declared_artifacts.join(", ") || "—"}</dd>
                            <dt>issue</dt><dd>{g.issue_en}</dd>
                            <dt>recommendation</dt><dd>{g.recommendation_en}</dd>
                        </dl>
                    </div>
                ))}
            </div>
        </Section>
    );
}

function RiskPanel({ review }: { review: Review }) {
    return (
        <Section title="manufacturing risk">
            <div className={styles.panelBody}>
                <div className={styles.riskBand}>
                    <span className={`${styles.riskBadge} ${RISK_CLASS[review.risk.band]}`}>
                        {review.risk.band}
                    </span>
                    <span>{review.risk.recommendation_en}</span>
                </div>
                <div className={styles.detailTitle}>reasons</div>
                <ul className={styles.list}>
                    {review.risk.reasons.map((r, i) => (
                        <li key={`${r.code}-${i}`} className={SEVERITY_CLASS[r.severity]}>
                            {r.statement_en}
                        </li>
                    ))}
                </ul>
            </div>
        </Section>
    );
}

function VerdictPanel({ review }: { review: Review }) {
    return (
        <section className={`${styles.card} ${styles.verdictCard}`}>
            <div className={styles.sectionTitle}>final engineering verdict</div>
            <div className={styles.panelBody}>
                {review.verdict.paragraphs_en.map((p, i) => (
                    <p key={i} className={styles.verdictParagraph}>{p}</p>
                ))}
                <p className={styles.verdictScope}>{review.verdict.scope_en}</p>
                <p className={styles.note}>
                    Advisory. The deterministic geometry check remains the authority on whether
                    geometry may be emitted; this review does not change job readiness.
                </p>
            </div>
        </section>
    );
}

export function EngineeringReviewTab({ opts, jobId }: { opts: ApiOptions | null; jobId: string }) {
    const [review, setReview] = useState<Review | null>(null);
    const [error, setError] = useState<string | null>(null);
    const [busy, setBusy] = useState(false);

    const load = useCallback(async (refresh = false) => {
        if (!opts || !jobId.trim()) return;
        setBusy(true);
        setError(null);
        try {
            setReview(await fetchEngineeringReview(opts, jobId.trim(), refresh));
        } catch (err) {
            setReview(null);
            const detail = (err as { detail?: string })?.detail;
            setError(detail || "no engineering review for this job");
        }
        setBusy(false);
    }, [opts, jobId]);

    useEffect(() => { void load(); }, [load]);

    if (!review) {
        return (
            <div className={styles.card}>
                <p className={styles.empty}>
                    {busy ? "Loading engineering review…" : error ?? "Enter a job id to review it."}
                </p>
            </div>
        );
    }

    if (!review.ran) {
        return (
            <div className={styles.card}>
                <p className={styles.empty}>
                    No engineering review could be produced: {review.skipped_reason}
                </p>
            </div>
        );
    }

    return (
        <>
            <SummaryCard review={review} />
            <RootCauseCard review={review} />

            <Section
                title="failure propagation"
                hint="select a condition to isolate its causal path"
            >
                <PropagationGraphView graph={review.propagation} />
            </Section>

            <TrustDashboardPanel review={review} />
            <FindingsPanel review={review} />
            <NearMissPanel review={review} />
            <ViolationsPanel review={review} />
            <ProvenanceExplorer review={review} />
            <CounterfactualPanel review={review} />
            <RecoveryPanel review={review} />
            <MissingInfoPanel review={review} />
            <CapabilityPanel review={review} />
            <ObservabilityPanel review={review} />
            <RiskPanel review={review} />
            <VerdictPanel review={review} />

            <div className={styles.reviewFooter}>
                <button
                    type="button"
                    className={styles.button}
                    onClick={() => void load(true)}
                    disabled={busy}
                >
                    {busy ? "recomputing…" : "recompute review"}
                </button>
                <span className={styles.hint}>
                    reviewed {review.meta.reviewed_at} · trace {review.meta.trace_id.slice(0, 8)} ·{" "}
                    {review.meta.stages_run} stages
                </span>
            </div>
        </>
    );
}
