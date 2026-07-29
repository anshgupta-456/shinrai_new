"use client";

/**
 * FactoryTracePanel — the Engineering Trace debug cockpit (ADR-0007).
 *
 * Three panes: the stage ladder, the selected stage's engineering reasoning, and
 * the Engineering IR diff that stage produced. The point is to see WHERE the
 * first incorrect engineering assumption entered, not to admire a pipeline.
 *
 * Read-only by construction — the trace never feeds a gate, and this surface
 * never mutates a job.
 */
import {
    fetchFactoryTrace,
    fetchFactoryTraceIrVersion,
    fetchFactoryTraceRerunPlan,
    type ApiOptions,
    type FactoryTrace,
    type FactoryTraceDelta,
    type FactoryTraceIrVersion,
    type FactoryTraceLadderRow,
    type FactoryTraceRerunPlan,
    type FactoryTraceStage,
    type FactoryTraceStatus,
} from "@/lib/coreClient";
import { useCallback, useEffect, useMemo, useState } from "react";

type Opts = Pick<ApiOptions, "token" | "product">;
type Locale = "en" | "ja";

const STATUS_GLYPH: Record<FactoryTraceStatus, string> = {
    pass: "✓",
    degraded: "⚠",
    fail: "✕",
    skipped: "○",
    blocked: "⊘",
};

const STATUS_TONE: Record<FactoryTraceStatus, string> = {
    pass: "trace-tone-ok",
    degraded: "trace-tone-warn",
    fail: "trace-tone-bad",
    skipped: "trace-tone-muted",
    blocked: "trace-tone-bad",
};

const T = {
    en: {
        title: "Engineering Trace",
        stages: "Stages",
        noTrace: "No engineering trace for this job.",
        noTraceHint:
            "Traces are written by runs with FACTORY_TRACE=1. Re-run the drawing to record one.",
        rootCause: "Earliest root cause",
        blocked: "Blocked by infrastructure",
        noRootCause: "No stage introduced a confirmed engineering error.",
        faultInfra: "INFRA",
        faultCascade: "CASCADE",
        rerun: "Rerun this stage",
        rerunPlanTitle: "Rerunning this stage would…",
        rerunList: "Rerun",
        replayList: "Replay from cache",
        skipList: "Not run",
        rerunNotWired:
            "Planning only — execution ships with the targeted-rerun endpoint. Nothing has run.",
        understanding: "Understanding",
        reasoning: "Reasoning",
        assumptions: "Assumptions",
        uncertainties: "Uncertainties",
        warnings: "Warnings",
        evidence: "Evidence",
        model: "Model call",
        outputJson: "Output JSON",
        irDiff: "Engineering IR diff",
        snapshot: "Snapshot",
        diff: "Diff",
        added: "Added",
        removed: "Removed",
        modified: "Modified",
        noDelta: "This stage did not change the Engineering IR.",
        confidence: "Confidence",
        basis: "Basis",
        duration: "Duration",
        attempts: "Attempts",
        nextAction: "Next action",
        report: "Engineering report",
        selectStage: "Select a stage to inspect what it understood.",
        impact: "impact",
        reversible: "reversible",
        irreversible: "irreversible",
        resolve: "resolve by",
        confirmed: "CONFIRMED",
        plausible: "PLAUSIBLE",
        close: "Close",
        totalTime: "Total",
        loading: "Loading trace…",
    },
    ja: {
        title: "エンジニアリング・トレース",
        stages: "ステージ",
        noTrace: "このジョブのトレースはありません。",
        noTraceHint: "FACTORY_TRACE=1 の実行でトレースが記録されます。再実行してください。",
        rootCause: "最初の根本原因",
        blocked: "インフラ障害により停止",
        noRootCause: "確定的な技術エラーを導入した段階はありません。",
        faultInfra: "インフラ",
        faultCascade: "波及",
        rerun: "この段階を再実行",
        rerunPlanTitle: "この段階を再実行すると…",
        rerunList: "再実行",
        replayList: "キャッシュから再生",
        skipList: "未実行",
        rerunNotWired: "計画のみ — 実行は再実行エンドポイントで提供されます。まだ何も実行していません。",
        understanding: "理解した内容",
        reasoning: "推論",
        assumptions: "前提",
        uncertainties: "不確実性",
        warnings: "警告",
        evidence: "根拠",
        model: "モデル呼び出し",
        outputJson: "出力JSON",
        irDiff: "Engineering IR 差分",
        snapshot: "スナップショット",
        diff: "差分",
        added: "追加",
        removed: "削除",
        modified: "変更",
        noDelta: "この段階は Engineering IR を変更していません。",
        confidence: "確信度",
        basis: "根拠",
        duration: "所要時間",
        attempts: "試行",
        nextAction: "次のアクション",
        report: "エンジニアリング・レポート",
        selectStage: "ステージを選択すると、その理解内容を確認できます。",
        impact: "影響",
        reversible: "可逆",
        irreversible: "不可逆",
        resolve: "解決方法",
        confirmed: "確定",
        plausible: "推定",
        close: "閉じる",
        totalTime: "合計",
        loading: "トレースを読み込み中…",
    },
} as const;

function fmtMs(ms: number): string {
    if (ms < 1000) return `${Math.round(ms)}ms`;
    if (ms < 60_000) return `${(ms / 1000).toFixed(1)}s`;
    return `${Math.floor(ms / 60_000)}m${Math.round((ms % 60_000) / 1000)}s`;
}

function stageName(row: FactoryTraceLadderRow, locale: Locale): string {
    return locale === "ja" ? row.name_ja : row.name_en;
}

function ConfidenceBar({ value }: { value: number | null }) {
    if (value == null) return <span className="trace-conf-na">—</span>;
    const pct = Math.round(value * 100);
    const tone = value >= 0.85 ? "trace-tone-ok" : value >= 0.6 ? "trace-tone-warn" : "trace-tone-bad";
    return (
        <span className="trace-conf" title={`${pct}%`}>
            <span className={`trace-conf-fill ${tone}`} style={{ width: `${pct}%` }} />
            <span className="trace-conf-num tabular">{value.toFixed(2)}</span>
        </span>
    );
}

function DeltaChips({ delta }: { delta: FactoryTraceDelta | null }) {
    if (!delta) return null;
    const { added, removed, modified } = delta;
    if (!added.length && !removed.length && !modified.length) return null;
    return (
        <span className="trace-delta-chips tabular">
            {added.length > 0 && <span className="trace-tone-ok">+{added.length}</span>}
            {removed.length > 0 && <span className="trace-tone-bad">−{removed.length}</span>}
            {modified.length > 0 && <span className="trace-tone-warn">~{modified.length}</span>}
        </span>
    );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
    return (
        <section className="trace-section">
            <h3 className="trace-section-title">{title}</h3>
            {children}
        </section>
    );
}

export function FactoryTracePanel({
    opts,
    jobId,
    locale = "en",
}: {
    opts: Opts | null;
    jobId: string;
    locale?: Locale;
}) {
    const t = T[locale];
    const [trace, setTrace] = useState<FactoryTrace | null>(null);
    const [error, setError] = useState<string | null>(null);
    const [loading, setLoading] = useState(true);
    const [selected, setSelected] = useState<string | null>(null);
    const [irView, setIrView] = useState<FactoryTraceIrVersion | null>(null);
    const [showSnapshot, setShowSnapshot] = useState(false);
    const [rerun, setRerun] = useState<FactoryTraceRerunPlan | null>(null);

    useEffect(() => {
        if (!opts || !jobId) return;
        let live = true;
        setLoading(true);
        fetchFactoryTrace(opts, jobId)
            .then((data) => {
                if (!live) return;
                setTrace(data);
                setError(null);
                // Open on whatever the operator needs to look at first: the
                // engineering root cause, or the stage the outage stopped.
                const root =
                    data.report?.earliest_root_cause ??
                    data.report?.blocked_by_infrastructure;
                setSelected(root ?? data.ladder[0]?.stage ?? null);
            })
            .catch((err: unknown) => {
                if (!live) return;
                setError(err instanceof Error ? err.message : String(err));
            })
            .finally(() => live && setLoading(false));
        return () => {
            live = false;
        };
    }, [opts, jobId]);

    const stageEntries: FactoryTraceStage[] = useMemo(() => {
        if (!trace || !selected) return [];
        return trace.stages.filter((s) => s.stage === selected);
    }, [trace, selected]);

    const current = stageEntries.length ? stageEntries[stageEntries.length - 1] : null;

    useEffect(() => {
        if (!opts || !current?.ir_version_after) {
            setIrView(null);
            return;
        }
        let live = true;
        fetchFactoryTraceIrVersion(opts, jobId, current.ir_version_after)
            .then((data) => live && setIrView(data))
            .catch(() => live && setIrView(null));
        return () => {
            live = false;
        };
    }, [opts, jobId, current?.ir_version_after]);

    const planRerun = useCallback(
        async (stage: string) => {
            if (!opts) return;
            try {
                setRerun(await fetchFactoryTraceRerunPlan(opts, jobId, stage));
            } catch (err) {
                setError(err instanceof Error ? err.message : String(err));
            }
        },
        [opts, jobId],
    );

    if (loading) return <p className="trace-empty">{t.loading}</p>;
    if (error || !trace) {
        return (
            <div className="shinrai-card trace-empty-card">
                <p className="trace-empty">{t.noTrace}</p>
                <p className="trace-empty-hint">{error || t.noTraceHint}</p>
            </div>
        );
    }

    const report = trace.report;
    const rootCause = report?.earliest_root_cause ?? null;
    const rootRow = trace.ladder.find((r) => r.stage === rootCause);
    const blockedAt = report?.blocked_by_infrastructure ?? null;
    const blockedRow = trace.ladder.find((r) => r.stage === blockedAt);

    return (
        <div className="trace-cockpit">
            {/* Run header + root cause — the one thing worth reading first. */}
            <header className="shinrai-card trace-header">
                <div className="trace-header-meta">
                    <h2 className="trace-title">{t.title}</h2>
                    <span className="trace-header-facts tabular">
                        {jobId.slice(0, 12)} · {t.totalTime} {fmtMs(trace.total_duration_ms)}
                        {trace.pipeline_sha ? ` · ${trace.pipeline_sha.slice(0, 7)}` : ""}
                    </span>
                </div>
                {rootCause ? (
                    <div className="trace-rootcause trace-tone-bad">
                        <span className="trace-rootcause-label">⚠ {t.rootCause}</span>
                        <span className="trace-rootcause-stage">
                            {rootRow ? stageName(rootRow, locale) : rootCause}
                        </span>
                        <span className="trace-rootcause-detail">
                            {locale === "ja"
                                ? report?.root_cause_finding?.statement_ja
                                : report?.root_cause_finding?.statement_en}
                        </span>
                        <button
                            type="button"
                            className="shinrai-btn shinrai-btn-ghost trace-rerun-btn"
                            onClick={() => planRerun(rootCause)}
                        >
                            {t.rerun}
                        </button>
                    </div>
                ) : blockedAt ? (
                    /* A dependency was down — naming an engineering root cause here
                       would send someone to rewrite a stage that got no input. */
                    <div className="trace-rootcause trace-tone-warn">
                        <span className="trace-rootcause-label">⊘ {t.blocked}</span>
                        <span className="trace-rootcause-stage">
                            {blockedRow ? stageName(blockedRow, locale) : blockedAt}
                        </span>
                        <span className="trace-rootcause-detail">
                            {locale === "ja" ? report?.overall_ja : report?.overall_en}
                        </span>
                    </div>
                ) : (
                    <p className="trace-rootcause trace-tone-ok">✓ {t.noRootCause}</p>
                )}
            </header>

            {rerun && (
                <div className="shinrai-card trace-rerun-plan" role="status">
                    <div className="trace-rerun-plan-head">
                        <strong>{t.rerunPlanTitle}</strong>
                        <button
                            type="button"
                            className="shinrai-btn shinrai-btn-ghost px-2 py-1 text-xs"
                            onClick={() => setRerun(null)}
                            aria-label={t.close}
                        >
                            ×
                        </button>
                    </div>
                    <dl className="trace-rerun-lists">
                        <div>
                            <dt className="trace-tone-warn">{t.rerunList}</dt>
                            <dd>{rerun.plan.rerun.join(" → ") || "—"}</dd>
                        </div>
                        <div>
                            <dt className="trace-tone-ok">{t.replayList}</dt>
                            <dd>{rerun.plan.replayed.join(", ") || "—"}</dd>
                        </div>
                        <div>
                            <dt className="trace-tone-muted">{t.skipList}</dt>
                            <dd>{rerun.plan.skipped.join(", ") || "—"}</dd>
                        </div>
                    </dl>
                    <p className="trace-rerun-note">
                        {t.rerunNotWired}
                        {rerun.estimated_saved_ms > 0
                            ? ` (${fmtMs(rerun.estimated_saved_ms)} replayed)`
                            : ""}
                    </p>
                </div>
            )}

            <div className="trace-body">
                {/* Left — the stage ladder */}
                <nav className="shinrai-card trace-ladder" aria-label={t.stages}>
                    <h3 className="trace-section-title">{t.stages}</h3>
                    <ol>
                        {trace.ladder.map((row) => (
                            <li key={row.stage}>
                                <button
                                    type="button"
                                    className={`trace-ladder-row ${
                                        selected === row.stage ? "trace-ladder-row-active" : ""
                                    } ${row.stage === rootCause ? "trace-ladder-row-root" : ""}`}
                                    onClick={() => setSelected(row.stage)}
                                    aria-current={selected === row.stage}
                                >
                                    <span className={`trace-glyph ${STATUS_TONE[row.status]}`} aria-hidden>
                                        {STATUS_GLYPH[row.status]}
                                    </span>
                                    <span className="trace-ladder-name">{stageName(row, locale)}</span>
                                    <ConfidenceBar value={row.confidence} />
                                    <span className="trace-ladder-dur tabular">{fmtMs(row.duration_ms)}</span>
                                    {row.delta && <span className="trace-ladder-delta tabular">{row.delta}</span>}
                                    {row.attempts > 1 && (
                                        <span className="trace-ladder-attempts tabular">×{row.attempts}</span>
                                    )}
                                </button>
                            </li>
                        ))}
                    </ol>
                </nav>

                {/* Center — what this stage understood */}
                <article className="shinrai-card trace-detail">
                    {!current ? (
                        <p className="trace-empty">{t.selectStage}</p>
                    ) : (
                        <>
                            <header className="trace-detail-head">
                                <h3 className="trace-detail-title">
                                    <span className={STATUS_TONE[current.status]} aria-hidden>
                                        {STATUS_GLYPH[current.status]}
                                    </span>{" "}
                                    {stageName(
                                        trace.ladder.find((r) => r.stage === current.stage) ?? {
                                            name_en: current.stage,
                                            name_ja: current.stage,
                                        } as FactoryTraceLadderRow,
                                        locale,
                                    )}
                                </h3>
                                <dl className="trace-detail-facts tabular">
                                    <div>
                                        <dt>{t.confidence}</dt>
                                        <dd><ConfidenceBar value={current.confidence} /></dd>
                                    </div>
                                    <div>
                                        <dt>{t.duration}</dt>
                                        <dd>{fmtMs(current.duration_ms)}</dd>
                                    </div>
                                    <div>
                                        <dt>{t.attempts}</dt>
                                        <dd>{stageEntries.length}</dd>
                                    </div>
                                    <div>
                                        <dt>{t.nextAction}</dt>
                                        <dd>{current.next_action}</dd>
                                    </div>
                                </dl>
                                {current.confidence_basis && (
                                    <p className="trace-basis">
                                        <span className="trace-basis-label">{t.basis}:</span>{" "}
                                        {current.confidence_basis}
                                    </p>
                                )}
                            </header>

                            <Section title={t.understanding}>
                                <pre className="trace-json">
                                    {JSON.stringify(current.understanding, null, 2)}
                                </pre>
                            </Section>

                            {current.reasoning.length > 0 && (
                                <Section title={t.reasoning}>
                                    <ul className="trace-list">
                                        {current.reasoning.map((r, i) => (
                                            <li key={i}>
                                                <span className="trace-kind">{r.kind}</span>
                                                {locale === "ja" && r.text_ja ? r.text_ja : r.text_en}
                                            </li>
                                        ))}
                                    </ul>
                                </Section>
                            )}

                            {current.assumptions.length > 0 && (
                                <Section title={t.assumptions}>
                                    <ul className="trace-list">
                                        {current.assumptions.map((a, i) => (
                                            <li key={i}>
                                                <code className="trace-code">{a.code}</code>
                                                <span>
                                                    {locale === "ja" && a.statement_ja
                                                        ? a.statement_ja
                                                        : a.statement_en}
                                                </span>
                                                <span className="trace-meta">
                                                    {a.basis && `${t.basis}: ${a.basis} · `}
                                                    {t.impact}: {a.impact} ·{" "}
                                                    {a.reversible ? t.reversible : t.irreversible}
                                                </span>
                                            </li>
                                        ))}
                                    </ul>
                                </Section>
                            )}

                            {current.uncertainties.length > 0 && (
                                <Section title={t.uncertainties}>
                                    <ul className="trace-list">
                                        {current.uncertainties.map((u, i) => (
                                            <li key={i}>
                                                <code className="trace-code">{u.code}</code>
                                                <span>
                                                    {locale === "ja" && u.statement_ja
                                                        ? u.statement_ja
                                                        : u.statement_en}
                                                </span>
                                                <span className="trace-meta">
                                                    {t.resolve}: {u.resolution}
                                                    {u.affected.length ? ` · ${u.affected.join(", ")}` : ""}
                                                </span>
                                            </li>
                                        ))}
                                    </ul>
                                </Section>
                            )}

                            {current.warnings.length > 0 && (
                                <Section title={t.warnings}>
                                    <ul className="trace-list">
                                        {current.warnings.map((w, i) => (
                                            <li key={i} className={w.severity === "error" ? "trace-tone-bad" : ""}>
                                                <code className="trace-code">{w.code}</code>
                                                <span>
                                                    {locale === "ja" && w.message_ja ? w.message_ja : w.message_en}
                                                </span>
                                            </li>
                                        ))}
                                    </ul>
                                </Section>
                            )}

                            {current.evidence.length > 0 && (
                                <Section title={t.evidence}>
                                    <ul className="trace-list">
                                        {current.evidence.map((e, i) => (
                                            <li key={i}>
                                                <span className="trace-kind">{e.kind}</span>
                                                {e.text || e.ref}
                                                {e.page != null && <span className="trace-meta">p.{e.page}</span>}
                                                {e.bbox && <span className="trace-bbox-chip">◱ bbox</span>}
                                            </li>
                                        ))}
                                    </ul>
                                </Section>
                            )}

                            {current.model && (
                                <Section title={t.model}>
                                    <dl className="trace-kv tabular">
                                        <div><dt>backend</dt><dd>{current.model.backend || "—"}</dd></div>
                                        <div><dt>model</dt><dd>{current.model.model_id || "—"}</dd></div>
                                        <div><dt>prompt</dt><dd>{current.model.prompt_version || "—"}</dd></div>
                                    </dl>
                                </Section>
                            )}

                            <details className="trace-raw">
                                <summary>{t.outputJson}</summary>
                                <pre className="trace-json">
                                    {JSON.stringify({ input: current.input, output: current.output }, null, 2)}
                                </pre>
                            </details>
                        </>
                    )}
                </article>

                {/* Right — the Engineering IR delta this stage produced */}
                <aside className="shinrai-card trace-diff">
                    <header className="trace-diff-head">
                        <h3 className="trace-section-title">
                            {t.irDiff}
                            {current?.ir_version_after && (
                                <span className="trace-meta tabular">
                                    {current.ir_version_before
                                        ? `IR_v${current.ir_version_before} → IR_v${current.ir_version_after}`
                                        : `IR_v${current.ir_version_after}`}
                                </span>
                            )}
                        </h3>
                        {irView && (
                            <div className="trace-diff-toggle">
                                <button
                                    type="button"
                                    className={`shinrai-btn shinrai-btn-ghost px-2 py-1 text-xs ${!showSnapshot ? "trace-toggle-on" : ""}`}
                                    onClick={() => setShowSnapshot(false)}
                                >
                                    {t.diff}
                                </button>
                                <button
                                    type="button"
                                    className={`shinrai-btn shinrai-btn-ghost px-2 py-1 text-xs ${showSnapshot ? "trace-toggle-on" : ""}`}
                                    onClick={() => setShowSnapshot(true)}
                                >
                                    {t.snapshot}
                                </button>
                            </div>
                        )}
                    </header>

                    {!current?.ir_delta ? (
                        <p className="trace-empty">{t.noDelta}</p>
                    ) : showSnapshot && irView ? (
                        <pre className="trace-json">{JSON.stringify(irView.ir, null, 2)}</pre>
                    ) : (
                        <div className="trace-diff-body">
                            <DeltaChips delta={current.ir_delta} />
                            {current.ir_delta.added.length > 0 && (
                                <Section title={t.added}>
                                    <ul className="trace-diff-list">
                                        {current.ir_delta.added.map((a) => (
                                            <li key={a.key} className="trace-tone-ok">
                                                + <code className="trace-code">{a.key}</code> {a.type}
                                            </li>
                                        ))}
                                    </ul>
                                </Section>
                            )}
                            {current.ir_delta.removed.length > 0 && (
                                <Section title={t.removed}>
                                    <ul className="trace-diff-list">
                                        {current.ir_delta.removed.map((r) => (
                                            <li key={r.key} className="trace-tone-bad">
                                                − <code className="trace-code">{r.key}</code> {r.type}
                                            </li>
                                        ))}
                                    </ul>
                                </Section>
                            )}
                            {current.ir_delta.modified.length > 0 && (
                                <Section title={t.modified}>
                                    <ul className="trace-diff-list">
                                        {current.ir_delta.modified.map((m, i) => (
                                            <li key={`${m.key}-${m.path}-${i}`} className="trace-tone-warn">
                                                ~ <code className="trace-code">{m.key || "ir"}.{m.path}</code>{" "}
                                                <span className="tabular">
                                                    {JSON.stringify(m.before)} → {JSON.stringify(m.after)}
                                                </span>
                                            </li>
                                        ))}
                                    </ul>
                                </Section>
                            )}
                        </div>
                    )}
                </aside>
            </div>

            {/* Bottom — the Engineering Report */}
            {report && (
                <section className="shinrai-card trace-report">
                    <h3 className="trace-section-title">{t.report}</h3>
                    <ul className="trace-verdicts">
                        {trace.ladder.map((row) => (
                            <li key={row.stage} className={STATUS_TONE[row.status]}>
                                <span aria-hidden>{STATUS_GLYPH[row.status]}</span> {stageName(row, locale)}
                            </li>
                        ))}
                    </ul>
                    <p className="trace-overall">
                        {locale === "ja" ? report.overall_ja : report.overall_en}
                    </p>
                    {report.findings.length > 0 && (
                        <ul className="trace-list trace-findings">
                            {report.findings.map((f, i) => (
                                <li key={`${f.stage}-${f.code}-${i}`}>
                                    <span
                                        className={`trace-verdict ${
                                            f.fault_class === "infrastructure"
                                                ? "trace-tone-warn"
                                                : f.fault_class === "cascade"
                                                  ? "trace-tone-muted"
                                                  : f.verdict === "CONFIRMED"
                                                    ? "trace-tone-bad"
                                                    : "trace-tone-warn"
                                        }`}
                                    >
                                        {f.fault_class === "infrastructure"
                                            ? t.faultInfra
                                            : f.fault_class === "cascade"
                                              ? t.faultCascade
                                              : f.verdict === "CONFIRMED"
                                                ? t.confirmed
                                                : t.plausible}
                                    </span>
                                    <code className="trace-code">{f.stage}</code>
                                    <span>{locale === "ja" ? f.statement_ja : f.statement_en}</span>
                                </li>
                            ))}
                        </ul>
                    )}
                    <p className="trace-recommend">
                        →{" "}
                        {locale === "ja"
                            ? report.recommended_action.rationale_ja
                            : report.recommended_action.rationale_en}
                    </p>
                </section>
            )}
        </div>
    );
}
