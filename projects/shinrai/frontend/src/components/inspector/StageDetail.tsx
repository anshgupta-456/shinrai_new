"use client";

/* INSPECTOR:FILE — temporary developer surface. Remove with ops/remove-inspector.sh.
 *
 * Everything one stage recorded, rendered so no JSON inspection is needed:
 * its engineering intent (the `understanding` block), stated reasoning,
 * assumptions, uncertainties, evidence, the model call behind it, and the exact
 * Engineering IR delta it produced.
 *
 * The IR snapshot/diff is fetched lazily and cached by sha256 — snapshots are
 * content-addressed, so a stage that changed nothing reuses the previous blob and
 * costs no second request.
 */
import { useCallback, useEffect, useState } from "react";

import {
    fetchFactoryTraceIrVersion,
    type ApiOptions,
    type FactoryTraceIrVersion,
    type FactoryTraceStage,
} from "@/lib/coreClient";
import styles from "./Inspector.module.css";

function Row({ label, children }: { label: string; children: React.ReactNode }) {
    return (<><dt>{label}</dt><dd>{children}</dd></>);
}

function IrDiff({ opts, jobId, version }: { opts: ApiOptions | null; jobId: string; version: number }) {
    const [snap, setSnap] = useState<FactoryTraceIrVersion | null>(null);
    const [err, setErr] = useState<string | null>(null);

    const load = useCallback(async () => {
        if (!opts) return;
        try {
            setSnap(await fetchFactoryTraceIrVersion(opts, jobId, version));
        } catch (e) {
            setErr((e as { detail?: string })?.detail || "IR snapshot unavailable");
        }
    }, [opts, jobId, version]);

    useEffect(() => { void load(); }, [load]);

    if (err) return <p className={styles.note}>{err}</p>;
    if (!snap) return <p className={styles.note}>loading IR_v{version}…</p>;

    const d = snap.delta;
    return (
        <div>
            <p className={styles.note}>
                IR_v{snap.version} · sha {snap.sha256.slice(0, 12)} · produced by {snap.stage}
            </p>
            {!d ? <p className={styles.note}>no delta recorded</p> : (
                <div className={styles.tableWrap}>
                    <table className={styles.table}>
                        <thead><tr><th>change</th><th>element</th><th>detail</th></tr></thead>
                        <tbody>
                            {d.added.map((a) => (
                                <tr key={`a-${a.key}`}>
                                    <td className={`${styles.mono} ${styles.ok}`}>added</td>
                                    <td className={styles.mono}>{a.key}</td>
                                    <td className={styles.mono}>{a.type}</td>
                                </tr>
                            ))}
                            {d.removed.map((r) => (
                                <tr key={`r-${r.key}`}>
                                    <td className={`${styles.mono} ${styles.bad}`}>removed</td>
                                    <td className={styles.mono}>{r.key}</td>
                                    <td className={styles.mono}>{r.type}</td>
                                </tr>
                            ))}
                            {d.modified.map((m, i) => (
                                <tr key={`m-${i}`}>
                                    <td className={`${styles.mono} ${styles.warn}`}>modified</td>
                                    <td className={styles.mono}>{m.key || "—"}</td>
                                    <td className={styles.mono}>
                                        {m.path}: {JSON.stringify(m.before)} → {JSON.stringify(m.after)}
                                    </td>
                                </tr>
                            ))}
                            {d.added.length + d.removed.length + d.modified.length === 0 && (
                                <tr><td colSpan={3} className={styles.muted}>this stage changed nothing in the IR</td></tr>
                            )}
                        </tbody>
                    </table>
                </div>
            )}
        </div>
    );
}

export function StageDetail({
    stage, opts, jobId,
}: { stage: FactoryTraceStage; opts: ApiOptions | null; jobId: string }) {
    const understanding = Object.entries(stage.understanding ?? {});
    return (
        <div className={styles.detail}>
            {understanding.length > 0 && (
                <section>
                    <div className={styles.detailTitle}>engineering intent — what this stage understood</div>
                    <dl className={styles.kv}>
                        {understanding.map(([k, v]) => (
                            <Row key={k} label={k}>
                                <span className={styles.mono}>
                                    {typeof v === "object" ? JSON.stringify(v) : String(v)}
                                </span>
                            </Row>
                        ))}
                    </dl>
                </section>
            )}

            {stage.confidence !== null && (
                <section>
                    <div className={styles.detailTitle}>confidence basis</div>
                    <p className={styles.note}>
                        {stage.confidence.toFixed(2)} — {stage.confidence_basis || "NO BASIS STATED (ADR-0007 violation)"}
                    </p>
                </section>
            )}

            {stage.reasoning.length > 0 && (
                <section>
                    <div className={styles.detailTitle}>reasoning</div>
                    <ul className={styles.list}>
                        {stage.reasoning.map((r, i) => (
                            <li key={i}>
                                <span className={styles.issueKind}>{r.kind}</span> {r.text_en}
                            </li>
                        ))}
                    </ul>
                </section>
            )}

            {stage.assumptions.length > 0 && (
                <section>
                    <div className={styles.detailTitle}>assumptions</div>
                    <ul className={styles.list}>
                        {stage.assumptions.map((a, i) => (
                            <li key={i}>
                                <span className={styles.issueKind}>{a.code}</span> {a.statement_en}
                                <span className={styles.muted}>
                                    {" "}· basis {a.basis || "—"} · impact {a.impact}
                                    {a.reversible ? " · reversible" : " · NOT reversible"}
                                </span>
                            </li>
                        ))}
                    </ul>
                </section>
            )}

            {stage.uncertainties.length > 0 && (
                <section>
                    <div className={styles.detailTitle}>uncertainties</div>
                    <ul className={styles.list}>
                        {stage.uncertainties.map((u, i) => (
                            <li key={i}>
                                <span className={styles.issueKind}>{u.code}</span> {u.statement_en}
                                <span className={styles.muted}> · resolve by {u.resolution}</span>
                                {u.affected.length > 0 && (
                                    <span className={styles.muted}> · affects {u.affected.join(", ")}</span>
                                )}
                            </li>
                        ))}
                    </ul>
                </section>
            )}

            {stage.evidence.length > 0 && (
                <section>
                    <div className={styles.detailTitle}>evidence</div>
                    <ul className={styles.list}>
                        {stage.evidence.map((e, i) => (
                            <li key={i}>
                                <span className={styles.issueKind}>{e.kind}</span>
                                {e.text && <span className={styles.mono}> “{e.text}”</span>}
                                {e.ref && <span className={styles.muted}> · ref {e.ref}</span>}
                                {e.page !== null && <span className={styles.muted}> · p{e.page}</span>}
                                {/* bbox is schema-ready but the pipeline does not populate it yet */}
                                {e.bbox && <span className={styles.muted}> · bbox {e.bbox.join(", ")}</span>}
                            </li>
                        ))}
                    </ul>
                </section>
            )}

            {stage.model && (
                <section>
                    <div className={styles.detailTitle}>model call</div>
                    <dl className={styles.kv}>
                        <Row label="backend"><span className={styles.mono}>{stage.model.backend || "—"}</span></Row>
                        <Row label="model"><span className={styles.mono}>{stage.model.model_id || "—"}</span></Row>
                        <Row label="prompt"><span className={styles.mono}>{stage.model.prompt_version || "—"}</span></Row>
                        <Row label="tokens">
                            <span className={styles.mono}>
                                in {stage.model.tokens_in ?? "—"} / out {stage.model.tokens_out ?? "—"}
                            </span>
                        </Row>
                        <Row label="latency">
                            <span className={styles.mono}>
                                {stage.model.latency_ms === null ? "—" : `${Math.round(stage.model.latency_ms)}ms`}
                            </span>
                        </Row>
                    </dl>
                </section>
            )}

            {stage.error && (
                <section>
                    <div className={styles.detailTitle}>error</div>
                    <p className={`${styles.note} ${styles.bad}`}>{stage.error}</p>
                </section>
            )}

            <section>
                <div className={styles.detailTitle}>engineering IR</div>
                {stage.ir_version_after === null
                    ? <p className={styles.note}>this stage published no IR snapshot — its effect cannot be isolated</p>
                    : <IrDiff opts={opts} jobId={jobId} version={stage.ir_version_after} />}
            </section>
        </div>
    );
}
