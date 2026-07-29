"use client";

/* INSPECTOR:FILE — temporary developer surface. Remove with ops/remove-inspector.sh.
 *
 * Phase 3 Benchmark Workspace — the engineering dashboard.
 *
 * Every number comes from `GET /agent/factory/corpus/capability`, which aggregates
 * the SAME `capability.build_report` the CLI evaluator uses. The browser computes
 * no metric of its own: if the dashboard and the evaluator could disagree, the
 * dashboard would be worse than useless.
 *
 * Two honesty rules are surfaced rather than hidden:
 *   - a capability cell without enough samples is GREY (unmeasured), never red
 *   - drawings whose second reading never ran are counted and shown separately,
 *     so a small denominator can never masquerade as broad agreement
 */
import { useCallback, useEffect, useState } from "react";
import Link from "next/link";

import { type ApiOptions } from "@/lib/coreClient";
import { productPath } from "@/lib/product-routes";
import { fetchCorpusCapability, type CorpusCapability } from "./inspectorClient";
import styles from "./Inspector.module.css";

const BAND_TONE: Record<string, string> = {
    green: styles.ok,
    amber: styles.warn,
    red: styles.bad,
    grey: styles.muted,
};

function Rank({ title, rows, empty }: {
    title: string;
    rows: Array<{ key: string; count: number }>;
    empty: string;
}) {
    return (
        <section className={styles.card}>
            <div className={styles.sectionTitle}>{title}</div>
            {rows.length === 0
                ? <p className={styles.empty}>{empty}</p>
                : (
                    <div className={styles.tableWrap}>
                        <table className={styles.table}>
                            <tbody>
                                {rows.map((r) => (
                                    <tr key={r.key}>
                                        <td className={styles.mono}>{r.key}</td>
                                        <td className={styles.mono} style={{ width: "4rem", textAlign: "right" }}>
                                            {r.count}
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                )}
        </section>
    );
}

export function BenchmarkWorkspace({ opts, product }: { opts: ApiOptions | null; product: string }) {
    const [data, setData] = useState<CorpusCapability | null>(null);
    const [error, setError] = useState<string | null>(null);
    const [busy, setBusy] = useState(false);

    const load = useCallback(async () => {
        if (!opts) return;
        setBusy(true);
        setError(null);
        try {
            setData(await fetchCorpusCapability(opts));
        } catch (err) {
            setData(null);
            setError((err as { detail?: string })?.detail || "could not load the corpus benchmark");
        } finally {
            setBusy(false);
        }
    }, [opts]);

    useEffect(() => { void load(); }, [load]);

    if (!data) {
        return (
            <div className={styles.card}>
                <p className={styles.empty}>{busy ? "Aggregating recorded runs…" : error ?? "No benchmark data."}</p>
            </div>
        );
    }

    const cap = data.capability;
    const heat = cap.heatmap as Array<{
        stage: string; concept: string; label_en: string; overall: string; overall_band: string;
        easy?: string; standard?: string; complex?: string;
    }>;

    return (
        <>
            <section className={styles.card}>
                <div className={styles.totals}>
                    <div className={styles.total}>
                        <span className={styles.totalLabel}>drawings</span>
                        <span className={styles.totalValue}>{data.drawings}</span>
                    </div>
                    <div className={styles.total}>
                        <span className={styles.totalLabel}>mean coverage</span>
                        <span className={styles.totalValue}>
                            {data.mean_coverage === null ? "—" : `${Math.round(data.mean_coverage * 100)}%`}
                        </span>
                    </div>
                    <div className={styles.total}>
                        <span className={styles.totalLabel}>scored on</span>
                        <span className={styles.totalValue}>{data.coverage_n}</span>
                    </div>
                    <div className={styles.total}>
                        <span className={styles.totalLabel}>over-captured</span>
                        <span className={`${styles.totalValue} ${data.over_captured_total ? styles.warn : ""}`}>
                            {data.over_captured_total}
                        </span>
                    </div>
                    <div className={styles.total}>
                        <span className={styles.totalLabel}>no second reading</span>
                        <span className={`${styles.totalValue} ${data.drawings_without_dual_path ? styles.warn : ""}`}>
                            {data.drawings_without_dual_path}
                        </span>
                    </div>
                    <div className={styles.total}>
                        <span className={styles.totalLabel}>unmeasured cells</span>
                        <span className={styles.totalValue}>{cap.unmeasured_cells}</span>
                    </div>
                </div>
                <p className={styles.verdict}>
                    Vocabulary {data.run.vocab_version} · corpus {data.run.corpus_version} · pipeline{" "}
                    {data.run.pipeline_sha ?? "unknown"}. Runs are only comparable when these match —
                    a vocabulary bump changes the denominator, so without them a version change reads
                    as a regression.
                    {data.drawings_without_dual_path > 0 && (
                        <> {data.drawings_without_dual_path} of {data.drawings} drawings have no second
                        reading and are excluded from coverage — not counted as agreement.</>
                    )}
                </p>
                <div className={styles.jobBar}>
                    <Link className={styles.button} href={productPath(product as never, "inspector")}>
                        Open Pipeline Inspector
                    </Link>
                    <button className={styles.button} type="button" onClick={() => void load()} disabled={busy}>
                        {busy ? "Refreshing…" : "Refresh"}
                    </button>
                </div>
            </section>

            <section className={styles.card}>
                <div className={styles.sectionTitle}>weakest capabilities</div>
                {data.weakest_capabilities.length === 0
                    ? <p className={styles.empty}>No capability has enough samples to be called weak yet.</p>
                    : (
                        <div className={styles.tableWrap}>
                            <table className={styles.table}>
                                <thead><tr><th>stage</th><th>concept</th><th>rate</th></tr></thead>
                                <tbody>
                                    {data.weakest_capabilities.map((w, i) => (
                                        <tr key={i}>
                                            <td className={styles.mono}>{w.stage}</td>
                                            <td className={styles.mono}>{w.concept}</td>
                                            <td className={`${styles.mono} ${BAND_TONE[w.band] ?? ""}`}>{w.label}</td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                    )}
            </section>

            <section className={styles.card}>
                <div className={styles.sectionTitle}>capability heatmap — stage × concept × difficulty</div>
                {heat.length === 0
                    ? <p className={styles.empty}>No capability samples recorded yet.</p>
                    : (
                        <div className={styles.tableWrap}>
                            <table className={styles.table}>
                                <thead>
                                    <tr>
                                        <th>stage</th><th>concept</th><th>overall</th>
                                        <th>easy</th><th>standard</th><th>complex</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    {heat.map((row, i) => (
                                        <tr key={i}>
                                            <td className={styles.mono}>{row.stage}</td>
                                            <td className={styles.mono}>{row.label_en || row.concept}</td>
                                            <td className={`${styles.mono} ${BAND_TONE[row.overall_band] ?? ""}`}>
                                                {row.overall}
                                            </td>
                                            {(["easy", "standard", "complex"] as const).map((d) => (
                                                <td key={d} className={BAND_TONE[String(row[d] ?? "grey")] ?? ""}>
                                                    ●
                                                </td>
                                            ))}
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                    )}
                <p className={`${styles.note} ${styles.panelBody}`}>
                    Grey means fewer than {cap.min_samples} scored samples — insufficient evidence,
                    which is a different and more useful statement than &ldquo;bad&rdquo;. Grey cells
                    are the labeling worklist, not the fix-it worklist.
                </p>
            </section>

            <Rank
                title="root cause distribution"
                rows={data.root_cause_distribution}
                empty="No engineering root cause was localised in any recorded run."
            />
            <Rank
                title="infrastructure blocks — runs that never got a fair chance"
                rows={data.infrastructure_blocks}
                empty="No run was blocked by a dependency outage."
            />
            <Rank
                title="most frequently lost concepts"
                rows={data.most_lost_concepts}
                empty="No concept was observed entering the IR and then disappearing."
            />
            <Rank
                title="most frequently never-entered concepts"
                rows={data.most_never_entered}
                empty="Every expected concept reached the Engineering IR at least once."
            />
        </>
    );
}
