"use client";

/* INSPECTOR:FILE — temporary developer surface. Remove with ops/remove-inspector.sh.
 *
 * The ADR-0008 Engineering Intelligence panels: Expected vs Pipeline, Comparator,
 * Coverage / over-capture, Information Loss, Concept Lifecycle and Capability.
 *
 * Nothing here computes a metric. Every number is rendered exactly as the kernel
 * produced it — the comparator owns severity and stage ownership, capability owns
 * its banding, semantic_flow owns `observable`. Recomputing any of that in the
 * browser would let the debug UI and the evaluator disagree, which is the one
 * failure this whole surface exists to prevent.
 */
import type { ConceptLifecycle, Divergence, DualPath, FlowStep } from "./inspectorClient";
import styles from "./Inspector.module.css";

const SEV_TONE: Record<string, string> = {
    error: styles.issueError,
    warn: styles.issueWarn,
    info: styles.issueInfo,
};

function Chips({ items, tone }: { items: string[]; tone?: string }) {
    if (!items.length) return <span className={styles.chipEmpty}>none</span>;
    return (
        <span className={styles.chips}>
            {items.map((c) => (
                <span key={c} className={`${styles.chip} ${tone ?? ""}`}>{c}</span>
            ))}
        </span>
    );
}

function CoverageBlock({ dual }: { dual: DualPath }) {
    const cov = dual.comparison.coverage;
    const score = dual.coverage_score;
    return (
        <div className={styles.panelBody}>
            <div className={styles.totals} style={{ borderTop: 0, paddingLeft: 0, paddingTop: 0 }}>
                <div className={styles.total}>
                    <span className={styles.totalLabel}>coverage</span>
                    <span className={styles.totalValue}>
                        {score === null ? "—" : `${Math.round(score * 100)}%`}
                    </span>
                </div>
                <div className={styles.total}>
                    <span className={styles.totalLabel}>captured</span>
                    <span className={styles.totalValue}>
                        {cov.captured_concepts.length}/{cov.expected_concepts.length}
                    </span>
                </div>
                <div className={styles.total}>
                    <span className={styles.totalLabel}>over-captured</span>
                    <span className={`${styles.totalValue} ${cov.over_captured.length ? styles.warn : ""}`}>
                        {cov.over_captured.length}
                    </span>
                </div>
                <div className={styles.total}>
                    <span className={styles.totalLabel}>measured against</span>
                    <span className={styles.totalValue}>{cov.against}</span>
                </div>
            </div>
            <dl className={styles.kv}>
                <dt>captured</dt><dd><Chips items={cov.captured_concepts} /></dd>
                <dt>missed</dt><dd><Chips items={cov.missed_concepts} tone={styles.chipUnsourced} /></dd>
                <dt>over-captured</dt><dd><Chips items={cov.over_captured} /></dd>
            </dl>
            <p className={styles.note}>
                Recall ships with over-capture on purpose: recall alone is trivially gamed by
                emitting every concept always. &ldquo;{cov.against}&rdquo; measures agreement with the
                independent reading, not correctness against ground truth.
            </p>
        </div>
    );
}

function DivergenceTable({ rows }: { rows: Divergence[] }) {
    if (!rows.length) {
        return <p className={styles.panelBody}><span className={styles.muted}>no divergences</span></p>;
    }
    return (
        <div className={styles.tableWrap}>
            <table className={styles.table}>
                <thead>
                    <tr><th>concept</th><th>kind</th><th>owner stage</th><th>expected</th><th>actual</th><th>statement</th></tr>
                </thead>
                <tbody>
                    {rows.map((d, i) => (
                        <tr key={`${d.concept}-${i}`}>
                            <td className={styles.mono}>{d.concept}</td>
                            <td className={`${styles.mono} ${SEV_TONE[d.severity] ?? ""}`}>
                                {d.kind}
                                {!d.evidenced && <span className={styles.chipFrom}> hypothesis</span>}
                            </td>
                            <td className={styles.mono}>{d.owner}</td>
                            <td className={styles.mono}>{d.expected === null ? "—" : String(d.expected)}</td>
                            <td className={styles.mono}>{d.actual === null ? "—" : String(d.actual)}</td>
                            <td>{d.statement_en}</td>
                        </tr>
                    ))}
                </tbody>
            </table>
        </div>
    );
}

function LossBlock({ dual }: { dual: DualPath }) {
    const loss = dual.loss;
    const steps: FlowStep[] = loss.steps ?? [];
    return (
        <div className={styles.panelBody}>
            <p className={styles.note}>
                {loss.expected_count} expected → {loss.final_count} in the final IR
            </p>
            {steps.length > 0 && (
                <div className={styles.tableWrap}>
                    <table className={styles.table}>
                        <thead>
                            <tr><th>stage</th><th>IR</th><th>before → after</th><th>lost</th><th>gained</th></tr>
                        </thead>
                        <tbody>
                            {steps.map((s, i) => (
                                <tr key={`${s.stage}-${i}`}>
                                    <td className={styles.mono}>
                                        {s.stage}
                                        {!s.observable && <span className={styles.chipFrom}> unobservable</span>}
                                    </td>
                                    <td className={styles.mono}>{s.ir_version === null ? "—" : `v${s.ir_version}`}</td>
                                    <td className={styles.mono}>{s.before} → {s.after}</td>
                                    <td className={s.lost.length ? styles.bad : ""}>{s.lost.join(", ") || "—"}</td>
                                    <td>{s.gained.join(", ") || "—"}</td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                </div>
            )}
            <dl className={styles.kv}>
                <dt>never entered</dt>
                <dd><Chips items={loss.never_entered} tone={styles.chipUnsourced} /></dd>
                <dt>unobservable stages</dt>
                <dd><Chips items={loss.unobservable_stages} /></dd>
            </dl>
            {loss.unobservable_stages.length > 0 && (
                <p className={styles.note}>
                    Unobservable stages published no IR snapshot, so a loss there surfaces at the
                    next stage that did. Attribution is deliberately withheld rather than guessed.
                </p>
            )}
        </div>
    );
}

function LifecycleBlock({ rows }: { rows: ConceptLifecycle[] }) {
    if (!rows.length) {
        return <p className={styles.panelBody}><span className={styles.muted}>no concept lifecycles</span></p>;
    }
    return (
        <div className={styles.panelBody}>
            {rows.map((life) => (
                <div key={life.concept} className={styles.lifecycle}>
                    <div className={styles.nodeHead}>
                        <span className={styles.stageName}>{life.label_en || life.concept}</span>
                        <span className={styles.mono}>{life.concept}</span>
                        <span className={`${styles.rootBadge} ${life.outcome === "persisted" ? styles.ok : styles.bad}`}>
                            {life.outcome}
                        </span>
                        {life.lost_at && <span className={styles.muted}>lost at {life.lost_at}</span>}
                    </div>
                    <div className={styles.trail}>
                        {life.events.map((e, i) => (
                            <span key={i} className={styles.trailStep}>
                                <span className={styles.mono}>{e.event}</span>
                                {e.stage && <span className={styles.chipFrom}> {e.stage}</span>}
                                {e.detail_en && <span className={styles.muted}> — {e.detail_en}</span>}
                            </span>
                        ))}
                    </div>
                    {life.missing_properties.length > 0 && (
                        <p className={`${styles.note} ${styles.warn}`}>
                            present but missing required: {life.missing_properties.join(", ")}
                        </p>
                    )}
                </div>
            ))}
        </div>
    );
}

function CapabilityBlock({ dual }: { dual: DualPath }) {
    if (!dual.samples.length) {
        return <p className={styles.panelBody}><span className={styles.muted}>no capability samples for this drawing</span></p>;
    }
    return (
        <div className={styles.tableWrap}>
            <table className={styles.table}>
                <thead><tr><th>stage</th><th>concept</th><th>outcome</th><th>excluded because</th><th>difficulty</th></tr></thead>
                <tbody>
                    {dual.samples.map((s, i) => (
                        <tr key={i}>
                            <td className={styles.mono}>{s.stage}</td>
                            <td className={styles.mono}>{s.concept}</td>
                            <td className={`${styles.mono} ${s.outcome === "hit" ? styles.ok : s.outcome === "miss" ? styles.bad : styles.muted}`}>
                                {s.outcome}
                            </td>
                            <td className={styles.mono}>{s.reason === "none" ? "—" : s.reason}</td>
                            <td className={styles.mono}>{s.difficulty}</td>
                        </tr>
                    ))}
                </tbody>
            </table>
        </div>
    );
}

export function IntelligencePanels({ dual, error }: { dual: DualPath | null; error: string | null }) {
    if (error || !dual) {
        return (
            <section className={styles.card}>
                <div className={styles.sectionTitle}>engineering intelligence (ADR-0008)</div>
                <p className={styles.empty}>
                    {error ?? "no dual-path result for this job"}
                </p>
            </section>
        );
    }

    // "Could not run" and "the two readings agreed" must never look alike.
    if (!dual.ran) {
        return (
            <section className={styles.card}>
                <div className={styles.sectionTitle}>engineering intelligence (ADR-0008)</div>
                <p className={styles.empty}>
                    The second reasoning path did not run: {dual.skipped_reason}.
                </p>
                <p className={`${styles.note} ${styles.panelBody}`}>
                    This is not agreement. Coverage, divergence and capability are undefined for
                    this drawing — reporting 100% here would be false confidence.
                </p>
            </section>
        );
    }

    const exp = dual.expected;

    return (
        <>
            <section className={styles.card}>
                <div className={styles.sectionTitle}>expected understanding — the independent reading</div>
                <div className={styles.panelBody}>
                    <dl className={styles.kv}>
                        <dt>part family</dt><dd className={styles.mono}>{exp.part_family}</dd>
                        <dt>process</dt><dd className={styles.mono}>{exp.manufacturing_process}</dd>
                        <dt>source</dt><dd className={styles.mono}>{dual.comparison.expected_source}</dd>
                        <dt>claims</dt>
                        <dd>
                            {exp.claims.length === 0
                                ? <span className={styles.chipEmpty}>none</span>
                                : (
                                    <span className={styles.chips}>
                                        {exp.claims.map((c) => (
                                            <span key={c.key} className={`${styles.chip} ${c.evidenced ? "" : styles.chipSeed}`}>
                                                {c.key}
                                                {c.count !== null && <span className={styles.chipFrom}>×{c.count}</span>}
                                                {!c.evidenced && <span className={styles.chipFrom}>hypothesis</span>}
                                            </span>
                                        ))}
                                    </span>
                                )}
                        </dd>
                    </dl>
                    {exp.intent_en && <p className={styles.note}>{exp.intent_en}</p>}
                </div>
            </section>

            <section className={styles.card}>
                <div className={styles.sectionTitle}>coverage &amp; over-capture</div>
                <CoverageBlock dual={dual} />
            </section>

            <section className={styles.card}>
                <div className={styles.sectionTitle}>comparator — what diverged and who owns it</div>
                <DivergenceTable rows={dual.comparison.divergences} />
            </section>

            <section className={styles.card}>
                <div className={styles.sectionTitle}>information loss</div>
                <LossBlock dual={dual} />
            </section>

            <section className={styles.card}>
                <div className={styles.sectionTitle}>concept lifecycle</div>
                <LifecycleBlock rows={dual.loss.lifecycles} />
            </section>

            <section className={styles.card}>
                <div className={styles.sectionTitle}>
                    engineering knowledge graph — detected but not usable
                </div>
                <KnowledgeGraphBlock dual={dual} />
            </section>

            <section className={styles.card}>
                <div className={styles.sectionTitle}>capability samples</div>
                <CapabilityBlock dual={dual} />
            </section>
        </>
    );
}

function KnowledgeGraphBlock({ dual }: { dual: DualPath }) {
    const rows = dual.knowledge_graph ?? [];
    if (!rows.length) {
        return (
            <div className={styles.panelBody}>
                <span className={styles.muted}>
                    no incomplete features — every detected feature carries its required properties
                </span>
            </div>
        );
    }
    return (
        <>
            <div className={styles.tableWrap}>
                <table className={styles.table}>
                    <thead>
                        <tr><th>feature</th><th>element</th><th>required properties</th><th>missing</th></tr>
                    </thead>
                    <tbody>
                        {rows.map((r, i) => (
                            <tr key={`${r.concept}-${r.element_id}-${i}`}>
                                <td className={styles.mono}>{r.concept}</td>
                                <td className={styles.mono}>{r.element_id}</td>
                                <td><Chips items={r.required} /></td>
                                <td><Chips items={r.missing} tone={styles.chipUnsourced} /></td>
                            </tr>
                        ))}
                    </tbody>
                </table>
            </div>
            <p className={`${styles.note} ${styles.panelBody}`}>
                Deterministic — derived from the required-property table, no model asked.
                A row here is the difference between &ldquo;we saw a hole&rdquo; and
                &ldquo;we can machine it&rdquo;.
            </p>
        </>
    );
}
