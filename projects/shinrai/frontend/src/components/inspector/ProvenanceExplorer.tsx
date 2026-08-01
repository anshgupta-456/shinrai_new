"use client";

/* INSPECTOR:FILE — temporary developer surface. Remove with ops/remove-inspector.sh.
 *
 * Artifact provenance explorer (ADR-0009 §8).
 *
 * Two views over the same question, "where did this come from?":
 *
 *   ELEMENTS   every item in the reconstructed model — who created it, what
 *              evidence backs it, who consumed it, and whether it reached the
 *              emitted solid. This is what turns "d_h looks wrong" into a
 *              producer/consumer chain with a named origin.
 *   ARTIFACTS  the inter-stage bus, DECLARED against ACTUAL. A stage that
 *              promises an artifact and publishes nothing cannot be measured, and
 *              a rerun planned from that promise would be planning against
 *              fiction.
 *
 * The default filter is risk-bearing elements only. A hundred correctly sourced
 * dimensions are not the finding; the three unsourced ones are.
 */
import { useMemo, useState } from "react";

import type { EngineeringReview, ProvenanceRisk } from "./reviewClient";
import styles from "./Inspector.module.css";

const RISK_CLASS: Record<ProvenanceRisk, string> = {
    critical: styles.bad,
    elevated: styles.warn,
    low: styles.muted,
    none: styles.ok,
};

const RISK_RANK: Record<ProvenanceRisk, number> = {
    critical: 3, elevated: 2, low: 1, none: 0,
};

type View = "elements" | "artifacts";

export function ProvenanceExplorer({ review }: { review: EngineeringReview }) {
    const [view, setView] = useState<View>("elements");
    const [showAll, setShowAll] = useState(false);

    const elements = useMemo(() => {
        const rows = showAll
            ? review.element_provenance
            : review.element_provenance.filter((e) => e.risk !== "none");
        return [...rows].sort(
            (a, b) => RISK_RANK[b.risk] - RISK_RANK[a.risk] || a.key.localeCompare(b.key),
        );
    }, [review.element_provenance, showAll]);

    const notable = useMemo(
        () => review.artifact_flow.filter((a) => a.orphaned || a.unsourced || a.undeclared
            || a.declared_producers.length !== a.actual_producers.length),
        [review.artifact_flow],
    );
    const artifacts = showAll ? review.artifact_flow : notable;

    const riskCount = review.element_provenance.filter((e) => e.risk !== "none").length;

    return (
        <section className={styles.card}>
            <div className={styles.sectionTitle}>
                artifact provenance
                <span className={styles.provTabs}>
                    <button
                        type="button"
                        className={`${styles.provTab} ${view === "elements" ? styles.provTabActive : ""}`}
                        onClick={() => setView("elements")}
                    >
                        elements ({riskCount}/{review.element_provenance.length})
                    </button>
                    <button
                        type="button"
                        className={`${styles.provTab} ${view === "artifacts" ? styles.provTabActive : ""}`}
                        onClick={() => setView("artifacts")}
                    >
                        artifacts ({notable.length}/{review.artifact_flow.length})
                    </button>
                    <button
                        type="button"
                        className={styles.provTab}
                        onClick={() => setShowAll(!showAll)}
                    >
                        {showAll ? "risk only" : "show all"}
                    </button>
                </span>
            </div>

            {view === "elements" ? (
                <div className={styles.tableWrap}>
                    <table className={styles.table}>
                        <thead>
                            <tr>
                                <th>artifact</th><th>created by</th><th>evidence</th>
                                <th>consumers</th><th>reaches CAD</th><th>risk</th>
                            </tr>
                        </thead>
                        <tbody>
                            {elements.length === 0 && (
                                <tr>
                                    <td colSpan={6}>
                                        <span className={styles.muted}>
                                            Every element in the model is traceable to the drawing.
                                        </span>
                                    </td>
                                </tr>
                            )}
                            {elements.map((e) => (
                                <tr key={e.key}>
                                    <td className={styles.mono}>
                                        {e.key}
                                        {e.element_type && (
                                            <span className={styles.chipFrom}> {e.element_type}</span>
                                        )}
                                    </td>
                                    <td className={styles.mono}>
                                        {e.created_by?.replace(/_/gu, " ") ?? "—"}
                                        {e.created_at_version !== null && (
                                            <span className={styles.chipFrom}> IR_v{e.created_at_version}</span>
                                        )}
                                    </td>
                                    <td className={e.evidenced ? styles.ok : styles.dead}>
                                        {e.evidenced ? (e.source || "cited") : "none"}
                                    </td>
                                    <td>
                                        {e.consumers.length === 0
                                            ? <span className={styles.muted}>nothing</span>
                                            : (
                                                <span className={styles.chips}>
                                                    {e.consumers.map((c) => (
                                                        <span key={c} className={styles.chip}>
                                                            {c.replace(/_/gu, " ")}
                                                        </span>
                                                    ))}
                                                </span>
                                            )}
                                    </td>
                                    <td className={styles.mono}>
                                        {e.removed_by
                                            ? <span className={styles.muted}>removed at {e.removed_by.replace(/_/gu, " ")}</span>
                                            : e.survives_to_cad ? "yes" : "no"}
                                    </td>
                                    <td className={RISK_CLASS[e.risk]} title={e.risk_reason_en}>
                                        {e.risk}
                                    </td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                </div>
            ) : (
                <div className={styles.tableWrap}>
                    <table className={styles.table}>
                        <thead>
                            <tr>
                                <th>artifact</th><th>declared producers</th><th>actual producers</th>
                                <th>actual consumers</th><th>status</th>
                            </tr>
                        </thead>
                        <tbody>
                            {artifacts.length === 0 && (
                                <tr>
                                    <td colSpan={5}>
                                        <span className={styles.muted}>
                                            Declared and actual artifact flow agree throughout.
                                        </span>
                                    </td>
                                </tr>
                            )}
                            {artifacts.map((a) => (
                                <tr key={a.key}>
                                    <td className={styles.mono}>{a.key}</td>
                                    <td className={styles.mono}>
                                        {a.declared_producers.map((s) => s.replace(/_/gu, " ")).join(", ") || "—"}
                                    </td>
                                    <td className={a.actual_producers.length === 0 && !a.seeded ? styles.dead : styles.mono}>
                                        {a.seeded
                                            ? "run seed"
                                            : a.actual_producers.map((s) => s.replace(/_/gu, " ")).join(", ")
                                              || "nothing published it"}
                                    </td>
                                    <td className={styles.mono}>
                                        {a.actual_consumers.map((s) => s.replace(/_/gu, " ")).join(", ") || "—"}
                                    </td>
                                    <td>
                                        {a.orphaned && <span className={styles.warn}>orphaned </span>}
                                        {a.unsourced && <span className={styles.bad}>unsourced </span>}
                                        {a.undeclared && <span className={styles.warn}>undeclared </span>}
                                        {!a.orphaned && !a.unsourced && !a.undeclared && (
                                            <span className={styles.muted}>ok</span>
                                        )}
                                    </td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                </div>
            )}

            <p className={`${styles.note} ${styles.panelBody}`}>
                {view === "elements"
                    ? "An element with no evidence was introduced by the reconstruction rather than read from the drawing. Where one of those reaches CAD, it is a manufacturing risk rather than a documentation gap."
                    : "Declared comes from the stage dependency graph; actual comes from what each stage recorded. Where they differ, a rerun planned from the declared contract would replay artifacts that were never captured."}
            </p>
        </section>
    );
}
