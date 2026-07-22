"""report_ja.py — Japanese enterprise evaluation report (報告書).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Renders a formal です・ます調 report suitable for Japanese enterprise review:
表紙・要旨・目的・実施内容・測定条件・OCR検証・評価結果・A/B比較・判定・考察・改善提案・付録.
"""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from utils import Config, REPO_ROOT

_ANSWER_METRICS = ["exact_match", "token_f1", "answer_accuracy", "semantic_similarity"]
_RETRIEVAL_METRICS = ["recall@5", "recall@10", "precision@5", "mrr", "hit_rate", "citation_accuracy"]

_METRIC_LABELS_JA: dict[str, str] = {
    "exact_match": "完全一致（Exact Match）",
    "token_f1": "トークンF1",
    "answer_accuracy": "回答正答率（F1閾値以上）",
    "semantic_similarity": "意味類似度",
    "recall@5": "Recall@5",
    "recall@10": "Recall@10",
    "precision@5": "Precision@5",
    "mrr": "MRR",
    "hit_rate": "ヒット率",
    "citation_accuracy": "引用正確率",
    "avg_retrieval_latency_ms": "平均検索レイテンシ（ms）",
    "avg_generation_latency_ms": "平均生成レイテンシ（ms）",
    "avg_total_latency_ms": "平均合計レイテンシ（ms）",
    "p95_total_latency_ms": "P95合計レイテンシ（ms）",
}

_VERDICT_JA = {
    "improved": "改善",
    "regressed": "悪化",
    "neutral": "横ばい",
    "new": "新規",
    "pass": "合格",
    "warn": "要改善",
    "fail": "不合格",
}


def _fmt(v: Any) -> str:
    if v is None or v == "":
        return "—"
    if isinstance(v, float):
        return f"{v:.4f}" if abs(v) < 100 else f"{v:.1f}"
    return str(v)


def _isnum(v: Any) -> bool:
    try:
        float(v)
        return v != "" and v is not None
    except (TypeError, ValueError):
        return False


def _ja_date(dt: datetime | None = None) -> str:
    dt = dt or datetime.now(timezone.utc)
    return dt.strftime("%Y年%m月%d日")


def _ja_datetime_iso(dt: datetime | None = None) -> str:
    dt = dt or datetime.now(timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _scope_table_ja(scopes: dict[str, Any], metric_names: list[str]) -> str:
    order = ["overall"] + sorted(k for k in scopes if k != "overall")
    headers = ["指標"] + [("全体" if s == "overall" else s) for s in order]
    out = "| " + " | ".join(headers) + " |\n|" + "---|" * len(headers) + "\n"
    for m in metric_names:
        if not any(scopes.get(s, {}).get(m) is not None for s in order):
            continue
        label = _METRIC_LABELS_JA.get(m, m)
        out += f"| {label} | " + " | ".join(_fmt(scopes.get(s, {}).get(m)) for s in order) + " |\n"
    return out


def _rows_table_ja(rows: list[dict[str, Any]], cols: list[tuple[str, str]]) -> str:
    if not rows:
        return "_該当なし_\n"
    out = "| " + " | ".join(label for label, _ in cols) + " |\n|" + "---|" * len(cols) + "\n"
    for r in rows:
        out += "| " + " | ".join(str(r.get(key, "")).replace("|", "\\|").replace("\n", " ") for _, key in cols) + " |\n"
    return out


def _pipeline_steps() -> list[tuple[str, str, str, str]]:
    return [
        ("1", "スキャンPDFコーパス生成", "make_scanned_pdfs.py",
         "20〜30ページの画像のみPDF（OCR強制）をローカル生成"),
        ("2", "OCR接続プレフライト", "check_ocr.py",
         "画像のみプローブPDFを投入し、OCRレーン接続を検証"),
        ("3", "データセット準備", "prepare_dataset.py",
         "評価用ドキュメント一覧・メタデータを整備"),
        ("4", "ドキュメント取込", "ingest_documents.py",
         "Sidecar OCR → チャンク分割 → 埋め込み → GBrain 索引"),
        ("5", "OCR per-doc 検証", "check_ocr.py",
         "各スキャン文書のOCRシグナル・文字密度を確認"),
        ("6", "質問自動生成", "generate_questions.py",
         "取込後テキストから根拠付きQAをGenius LLMで生成"),
        ("7", "評価実行", "run_evaluation.py",
         "検索・回答・引用を計測（full / retrieval_only）"),
        ("8", "指標集計", "compute_metrics.py",
         "回答・検索・引用・レイテンシ指標を集計"),
        ("9", "報告書生成", "generate_report.py",
         "本報告書およびグラフ・HTMLを出力"),
        ("10", "A/B比較（任意）", "compare_runs.py",
         "現行モデルと前回ベースライン metrics.json を比較"),
    ]


def _ingest_summary(manifest_rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not manifest_rows:
        return {"total": 0, "done": 0, "failed": 0, "ocr_yes": 0, "pages": 0}
    done = [r for r in manifest_rows if (r.get("status") or "").lower() == "done"]
    failed = [r for r in manifest_rows if (r.get("status") or "").lower() == "failed"]
    ocr_yes = sum(1 for r in done if str(r.get("ocr_used", "")).lower() in ("true", "1", "yes"))
    pages = sum(int(r.get("page_count") or 0) for r in done if str(r.get("page_count", "")).isdigit())
    return {"total": len(manifest_rows), "done": len(done), "failed": len(failed),
            "ocr_yes": ocr_yes, "pages": pages}


def _ocr_summary(ocr_rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not ocr_rows:
        return {"preflight": None, "docs": 0, "pass": 0, "fail": 0}
    pre = next((r for r in ocr_rows if r.get("scope") == "preflight"), None)
    docs = [r for r in ocr_rows if r.get("scope") != "preflight"]
    passed = sum(1 for r in docs if (r.get("verdict") or "").upper() == "PASS")
    failed = sum(1 for r in docs if (r.get("verdict") or "").upper() != "PASS")
    return {"preflight": pre, "docs": len(docs), "pass": passed, "fail": failed}


def _gate_verdict(value: Any, floor: float, higher_is_better: bool = True) -> str:
    if not _isnum(value):
        return _VERDICT_JA["warn"]
    v = float(value)
    ok = v >= floor if higher_is_better else v <= floor
    if ok:
        return _VERDICT_JA["pass"]
    margin = 0.05 if higher_is_better else floor * 0.25
    near = (v >= floor - margin) if higher_is_better else (v <= floor + margin)
    return _VERDICT_JA["warn"] if near else _VERDICT_JA["fail"]


def _judgment_table(report: dict[str, Any], cfg: Config) -> str:
    o = report.get("scopes", {}).get("overall", {})
    rec = cfg.get("evaluation.report.recommendation", {}) or {}
    rows = [
        ("回答正答率", o.get("answer_accuracy"), float(rec.get("answer_floor", 0.6)), True),
        ("ヒット率", o.get("hit_rate"), float(rec.get("retrieval_hit_floor", 0.7)), True),
        ("引用正確率", o.get("citation_accuracy"), float(rec.get("citation_floor", 0.7)), True),
        ("P95合計レイテンシ（ms）", o.get("p95_total_latency_ms"),
         float(rec.get("p95_latency_ceiling_ms", 20000)), False),
    ]
    out = "| 判定項目 | 測定値 | 基準 | 判定 |\n|---|---|---|---|\n"
    for name, val, threshold, higher in rows:
        if higher:
            crit = f"≥ {threshold:.2f}" if threshold < 10 else f"≥ {threshold:.0f}"
        else:
            crit = f"≤ {threshold:.0f} ms"
        out += f"| {name} | {_fmt(val)} | {crit} | {_gate_verdict(val, threshold, higher)} |\n"
    return out


def _exec_summary_ja(report: dict[str, Any], failures: list[dict[str, Any]], cfg: Config,
                     ocr_sum: dict[str, Any], ingest_sum: dict[str, Any],
                     ab_rows: list[dict[str, Any]] | None) -> list[str]:
    o = report.get("scopes", {}).get("overall", {})
    counts = o.get("counts", {})
    datasets = [s for s in report.get("scopes", {}) if s != "overall"]
    lines = [
        f"本評価では、**{counts.get('n', 0)}** 件の質問（データセット {len(datasets)} 種）に対し、"
        f"SHINRAI 文書RAGパイプライン（モード `{cfg.get('evaluation.mode')}`、"
        f"検索経路 `{cfg.get('shinrai.retrieval.via')}`）の性能を測定しました。",
        f"取込済みドキュメント **{ingest_sum.get('done', 0)}** 件（全 **{ingest_sum.get('pages', 0)}** ページ）、"
        f"OCR検証 **{ocr_sum.get('pass', 0)}/{ocr_sum.get('docs', 0)}** 件合格、"
        f"失敗フラグ付き質問 **{len(failures)}** / {counts.get('n', 0)} 件です。",
        f"回答正答率 **{_fmt(o.get('answer_accuracy'))}**、ヒット率 **{_fmt(o.get('hit_rate'))}**、"
        f"Recall@5 **{_fmt(o.get('recall@5'))}**、引用正確率 **{_fmt(o.get('citation_accuracy'))}**、"
        f"平均合計レイテンシ **{_fmt(o.get('avg_total_latency_ms'))} ms**（P95 {_fmt(o.get('p95_total_latency_ms'))} ms）です。",
    ]
    pf = ocr_sum.get("preflight")
    if pf:
        pf_ok = (pf.get("verdict") or "").upper() == "PASS"
        lines.append(
            f"OCRプレフライトは **{'合格' if pf_ok else '不合格'}**（doc_lane: `{pf.get('doc_lane', '—')}`）です。"
        )
    if ab_rows:
        imp = sum(1 for r in ab_rows if r.get("verdict") == "improved")
        reg = sum(1 for r in ab_rows if r.get("verdict") == "regressed")
        lines.append(
            f"A/B比較（前回モデル対比）では、改善 **{imp}** 指標・悪化 **{reg}** 指標を確認しました。"
        )
    return lines


def _safe_float(v: Any, default: float = 99.0) -> float:
    try:
        if v is None:
            return default
        if isinstance(v, str):
            v = v.strip()
            if v == "":
                return default
        return float(v)
    except (TypeError, ValueError):
        return default


def _latency_metric_names(report: dict[str, Any]) -> list[str]:
    pcts = report.get("config", {}).get("percentiles", [50, 95, 99])
    names: list[str] = []
    for fam in ("retrieval", "generation", "total"):
        names.append(f"avg_{fam}_latency_ms")
        names += [f"{fam}_latency_p{p}_ms" for p in pcts]
    return names


def _top_successes(rows: list[dict[str, Any]], cfg: Config, n: int) -> list[dict[str, Any]]:
    from analysis import question_signals

    primary_k = int(cfg.get("evaluation.retrieval_scoring.primary_k", 5))
    f1_threshold = float(cfg.get("evaluation.answer.accuracy_f1_threshold", 0.5))
    scored = []
    for r in rows:
        sig = question_signals(r, primary_k, f1_threshold)
        if sig["f1"] is None:
            continue
        scored.append({
            "dataset": r.get("dataset", ""),
            "f1": round(sig["f1"], 3),
            "hit": sig["hit_primary"],
            "question": (r.get("question", "") or "")[:160],
            "expected": (sig["gold"] or "")[:160],
            "predicted": (sig["pred"] or "")[:160],
        })
    return sorted(scored, key=lambda s: -s["f1"])[:n]


def _failure_breakdown(failures: list[dict[str, Any]]) -> Counter:
    return Counter(f.get("reason", "Unknown") for f in failures)


def _recommendations_ja(report: dict[str, Any], failures: list[dict[str, Any]], cfg: Config) -> list[str]:
    o = report.get("scopes", {}).get("overall", {})
    rec_cfg = cfg.get("evaluation.report.recommendation", {}) or {}
    hit_floor = float(rec_cfg.get("retrieval_hit_floor", 0.7))
    cite_floor = float(rec_cfg.get("citation_floor", 0.7))
    ans_floor = float(rec_cfg.get("answer_floor", 0.6))
    p95_ceiling = float(rec_cfg.get("p95_latency_ceiling_ms", 20000))
    breakdown = _failure_breakdown(failures)
    recs: list[str] = []

    def below(v, floor):
        return v is not None and _isnum(v) and float(v) < floor

    if below(o.get("hit_rate"), hit_floor):
        recs.append(
            f"検索ヒット率が低い（{_fmt(o.get('hit_rate'))}）ため、top_k の見直しまたは"
            "リランカー top_n の調整を検討してください。"
        )
    if below(o.get("citation_accuracy"), cite_floor):
        recs.append(
            f"引用正確率が低い（{_fmt(o.get('citation_accuracy'))}）ため、"
            "誤引用（Wrong citation）事例の個別確認を推奨します。"
        )
    if below(o.get("answer_accuracy"), ans_floor):
        recs.append(
            f"回答正答率が低い（{_fmt(o.get('answer_accuracy'))}）ため、"
            "失敗分析で検索ミスと生成ミスを切り分けてください。"
        )
    if breakdown.get("Parser failure"):
        recs.append(
            f"{breakdown['Parser failure']} 件がパーサー/取込失敗です。"
            "ingest_manifest.csv の failed 行と Sidecar ログを確認してください。"
        )
    if breakdown.get("No relevant chunk retrieved"):
        recs.append(
            f"{breakdown['No relevant chunk retrieved']} 件で関連チャンクが取得できませんでした。"
            "索引カバレッジを確認してください。"
        )
    if breakdown.get("Hallucination"):
        recs.append(
            f"{breakdown['Hallucination']} 件に幻覚の疑いがあります。"
            "根拠付け・棄権ゲートの強化を検討してください。"
        )
    p95 = o.get("p95_total_latency_ms")
    if p95 is not None and _isnum(p95) and float(p95) > p95_ceiling:
        recs.append(
            f"P95 合計レイテンシが高い（{_fmt(p95)} ms > {p95_ceiling:.0f} ms）。"
            "大規模スイープでは retrieval_only モードの利用を検討してください。"
        )
    if not recs:
        recs.append("主要指標は設定した健全域内です。現状維持で問題ありません。")
    return recs


def _ab_table_ja(ab_rows: list[dict[str, Any]]) -> str:
    if not ab_rows:
        return "_ベースライン metrics.json が未設定、または compare_runs.py 未実行のため、A/B比較はありません。_\n"
    scope = None
    lines: list[str] = []
    for r in ab_rows:
        if r.get("scope") != scope:
            scope = r["scope"]
            title = "全体" if scope == "overall" else str(scope)
            lines += ["", f"### {title}", "",
                      "| 指標 | 前回 | 現行 | 差分 | 変化率 | 判定 |",
                      "|---|---|---|---|---|---|"]
        vja = _VERDICT_JA.get(r.get("verdict", ""), r.get("verdict", ""))
        label = _METRIC_LABELS_JA.get(r["metric"], r["metric"])
        lines.append(
            f"| {label} | {r.get('baseline', '')} | {r.get('current', '')} | "
            f"{r.get('delta', '')} | {r.get('pct_change', '')} | {vja} |"
        )
    return "\n".join(lines) + "\n"


def _artifact_list(cfg: Config) -> str:
    paths = [
        ("質問一覧", "paths.questions_csv"),
        ("取込マニフェスト", "paths.ingest_manifest"),
        ("評価結果", "paths.results_csv"),
        ("指標JSON", "paths.metrics_json"),
        ("OCRレポート", "paths.ocr_report_csv"),
        ("A/B比較CSV", "paths.ab_comparison_csv"),
        ("ドキュメント別指標", "paths.document_metrics_csv"),
        ("失敗分析", "paths.failure_analysis_csv"),
        ("チャンク統計", "paths.chunk_statistics_csv"),
    ]
    lines = "| 名称 | パス |\n|---|---|\n"
    for name, key in paths:
        try:
            p = cfg.path(key)
            rel = p.relative_to(REPO_ROOT) if p.is_absolute() else p
        except Exception:  # noqa: BLE001
            rel = cfg.get(key, "")
        lines += f"| {name} | `{rel}` |\n"
    return lines


def render_japanese_report(
    report: dict[str, Any],
    results_rows: list[dict[str, Any]],
    doc_metrics: list[dict[str, Any]],
    failures: list[dict[str, Any]],
    chunk_stats: list[dict[str, Any]],
    ocr_rows: list[dict[str, Any]],
    manifest_rows: list[dict[str, Any]],
    ab_rows: list[dict[str, Any]] | None,
    cfg: Config,
    charts: dict[str, bytes] | None = None,
) -> str:
    scopes = report.get("scopes", {})
    o = scopes.get("overall", {})
    counts = o.get("counts", {})
    now = datetime.now(timezone.utc)
    version = str(cfg.get("evaluation.report.document_version", "1.0"))
    confidentiality = str(cfg.get("evaluation.report.confidentiality", "社内限"))
    ingest_sum = _ingest_summary(manifest_rows)
    ocr_sum = _ocr_summary(ocr_rows)

    L: list[str] = []
    L.append("---")
    L.append(f'title: "SHINRAI 文書RAG 評価報告書"')
    L.append(f'date: "{_ja_date(now)}"')
    L.append('organization: "スリスティバース合同会社（SHRISTYVERSE G.K）"')
    L.append(f'version: "{version}"')
    L.append("---")
    L.append("")
    L.append("# SHINRAI 文書RAG 評価報告書")
    L.append("")
    L.append("## 文書管理情報")
    L.append("")
    L.append("| 項目 | 内容 |")
    L.append("|---|---|")
    L.append(f"| 文書名 | SHINRAI 文書RAG 評価報告書 |")
    L.append(f"| 作成日 | {_ja_date(now)} |")
    L.append(f"| 作成日時（UTC） | {_ja_datetime_iso(now)} |")
    L.append("| 作成 | SHINRAI 評価フレームワーク（自動生成） |")
    L.append("| 発行 | スリスティバース合同会社（SHRISTYVERSE G.K） |")
    L.append(f"| 版 | {version} |")
    L.append(f"| 機密区分 | {confidentiality} |")
    L.append(f"| 評価対象 | SHINRAI Corporate 文書RAG（product: `{cfg.get('shinrai.auth.product')}`） |")
    L.append("")

    L.append("## 要旨（エグゼクティブサマリー）")
    L.append("")
    for line in _exec_summary_ja(report, failures, cfg, ocr_sum, ingest_sum, ab_rows):
        L.append(f"- {line}")
    L.append("")

    L.append("## 1. 目的")
    L.append("")
    L.append(
        "本評価の目的は、SHINRAI オンプレミス文書RAGパイプラインについて、"
        "スキャンPDF（20〜30ページ規模）を対象とした **OCR → 索引 → 検索 → 回答 → 引用** の一連処理が"
        "設計どおり動作していることを定量的に確認し、必要に応じて **現行モデルと前回モデルの A/B 比較** "
        "により性能変化を記録することです。"
    )
    L.append("")

    L.append("## 2. 実施内容（評価プロセス）")
    L.append("")
    L.append("以下の工程を順に実施しました。")
    L.append("")
    L.append("| 順序 | 工程 | スクリプト | 概要 |")
    L.append("|---|---|---|---|")
    for order, name, script, desc in _pipeline_steps():
        L.append(f"| {order} | {name} | `{script}` | {desc} |")
    L.append("")
    L.append(
        "> **注記：** 本フレームワークは SHINRAI 本番コードを変更せず、"
        "既存 HTTP API のみを呼び出すクライアントです。"
    )
    L.append("")

    L.append("## 3. 測定環境および条件")
    L.append("")
    L.append("| 項目 | 設定値 |")
    L.append("|---|---|")
    L.append(f"| API ベース URL | `{cfg.get('shinrai.api_base')}` |")
    L.append(f"| 評価モード | `{cfg.get('evaluation.mode')}` |")
    L.append(f"| 検索経路 | `{cfg.get('shinrai.retrieval.via')}` |")
    L.append(f"| GBrain URL | `{cfg.get('shinrai.retrieval.gbrain_url')}` |")
    L.append(f"| top_k | {cfg.get('shinrai.retrieval.top_k')} |")
    L.append(f"| 回答F1閾値 | {report.get('config', {}).get('f1_threshold', cfg.get('evaluation.answer.accuracy_f1_threshold'))} |")
    L.append(f"| データセット | {', '.join(cfg.get('evaluation.datasets', [])) or '—'} |")
    L.append(f"| OpenAI/Genius（質問生成） | `{cfg.get('evaluation.question_generation.openai_model', '—')}` |")
    L.append("")

    L.append("## 4. OCR 接続検証結果")
    L.append("")
    if not ocr_rows:
        L.append("_`check_ocr.py` 未実行、または ocr_report.csv がありません。_")
    else:
        pf = ocr_sum.get("preflight")
        if pf:
            pf_v = (pf.get("verdict") or "").upper()
            L.append(
                f"- **プレフライト：** {('合格' if pf_v == 'PASS' else '不合格')} "
                f"（OCRシグナル: {pf.get('ocr_signal')}、doc_lane: `{pf.get('doc_lane', '—')}`）"
            )
        L.append(
            f"- **スキャン文書：** {ocr_sum.get('pass', 0)} 件合格 / {ocr_sum.get('docs', 0)} 件 "
            f"（不合格 {ocr_sum.get('fail', 0)} 件）"
        )
        doc_ocr = [r for r in ocr_rows if r.get("scope") != "preflight"][:20]
        if doc_ocr:
            L.append("")
            L.append("### 4.1 文書別 OCR サマリー（最大20件）")
            L.append("")
            L.append(_rows_table_ja(doc_ocr, [
                ("文書ID", "dataset_doc_id"), ("OCR", "ocr_used"), ("レーン", "doc_lane"),
                ("ページ", "page_count"), ("文字/頁", "chars_per_page"), ("判定", "verdict"),
            ]))
    L.append("")

    L.append("## 5. データセットおよび取込概要")
    L.append("")
    L.append(f"- 評価質問数：**{counts.get('n', 0)}**（正解付き {counts.get('n_answer', 0)}、検索正解付き {counts.get('n_retrieval', 0)}）")
    L.append(f"- データセット：{', '.join(s for s in scopes if s != 'overall') or '—'}")
    L.append(f"- 取込マニフェスト：全 **{ingest_sum.get('total', 0)}** 件（成功 {ingest_sum.get('done', 0)}、失敗 {ingest_sum.get('failed', 0)}）")
    L.append(f"- OCR 有効（取込メタ）：**{ingest_sum.get('ocr_yes', 0)}** 件、合計 **{ingest_sum.get('pages', 0)}** ページ")
    L.append(f"- 文書別評価行数：**{len(doc_metrics)}**")
    L.append("")

    L.append("## 6. 評価結果")
    L.append("")
    L.append("### 6.1 総合指標（回答）")
    L.append("")
    L.append(_scope_table_ja({"overall": o}, _ANSWER_METRICS))
    L.append("")
    L.append("### 6.2 総合指標（検索・引用）")
    L.append("")
    L.append(_scope_table_ja({"overall": o}, _RETRIEVAL_METRICS))
    L.append("")
    L.append("### 6.3 データセット別指標")
    L.append("")
    L.append("**回答**")
    L.append("")
    L.append(_scope_table_ja(scopes, _ANSWER_METRICS))
    if charts and "answer" in charts:
        L.append("")
        L.append("![回答品質](charts/answer.png)")
    L.append("")
    L.append("**検索・引用**")
    L.append("")
    L.append(_scope_table_ja(scopes, _RETRIEVAL_METRICS))
    if charts and "retrieval" in charts:
        L.append("")
        L.append("![検索品質](charts/retrieval.png)")
    L.append("")

    cap = int(cfg.get("evaluation.report.max_document_rows", 100))
    L.append("### 6.4 文書別指標（抜粋）")
    L.append("")
    if doc_metrics:
        primary_k = report.get("config", {}).get("primary_k", 5)
        shown = doc_metrics[:cap]
        L.append(_rows_table_ja(shown, [
            ("文書", "document"), ("データセット", "dataset"), ("質問数", "n_questions"),
            ("正答率", "answer_accuracy"), (f"Recall@{primary_k}", f"recall@{primary_k}"),
            ("レイテンシms", "avg_total_latency_ms"), ("引用", "citation_accuracy"),
        ]))
        if len(doc_metrics) > cap:
            L.append(f"\n_（全 {len(doc_metrics)} 件中 {cap} 件を表示。詳細は document_metrics.csv）_\n")
    else:
        L.append("_document_metrics.csv がありません。_")
    L.append("")

    L.append("## 7. A/B 比較（現行モデル vs 前回モデル）")
    L.append("")
    base_path = cfg.get("evaluation.ab.baseline_metrics", "")
    L.append(f"- ベースライン：`{base_path or '未設定'}`")
    L.append(f"- 現行：`{cfg.get('paths.metrics_json', 'evaluation/outputs/metrics.json')}`")
    L.append("")
    L.append(_ab_table_ja(ab_rows or []))

    L.append("## 8. レイテンシ分析")
    L.append("")
    L.append(_scope_table_ja(scopes, _latency_metric_names(report)))
    if charts and "latency" in charts:
        L.append("")
        L.append("![レイテンシ](charts/latency.png)")
    L.append("")

    L.append("## 9. チャンク統計")
    L.append("")
    if chunk_stats:
        L.append(_rows_table_ja(chunk_stats, [
            ("スコープ", "scope"), ("文書数", "n_documents"), ("平均サイズ", "avg_chunk_size"),
            ("中央値", "median_chunk_size"), ("文書あたり", "avg_chunks_per_document"),
            ("合計", "total_chunks"), ("重複率", "duplicate_chunk_ratio"),
        ]))
    else:
        L.append("_chunk_statistics.csv がありません。_")
    L.append("")

    L.append("## 10. 失敗分析")
    L.append("")
    bd = Counter(f.get("reason", "Unknown") for f in failures)
    L.append(f"失敗フラグ付き：**{len(failures)}** 件")
    L.append("")
    if bd:
        L.append("| 分類 | 件数 | 構成比 |")
        L.append("|---|---|---|")
        for reason, cnt in bd.most_common():
            share = f"{cnt / len(failures) * 100:.1f}%" if failures else "—"
            L.append(f"| {reason} | {cnt} | {share} |")
    L.append("")

    n_succ = int(cfg.get("evaluation.report.top_n_success", 20))
    n_fail = int(cfg.get("evaluation.report.top_n_failure", 20))
    L.append("### 10.1 良好事例（上位）")
    L.append("")
    L.append(_rows_table_ja(_top_successes(results_rows, cfg, n_succ), [
        ("データセット", "dataset"), ("F1", "f1"), ("質問", "question"),
        ("期待", "expected"), ("予測", "predicted"),
    ]))
    L.append("")
    L.append("### 10.2 失敗事例（上位）")
    L.append("")
    fail_sorted = sorted(
        failures,
        key=lambda f: (_safe_float(f.get("f1")), str(f.get("reason", ""))),
    )
    L.append(_rows_table_ja(fail_sorted[:n_fail], [
        ("データセット", "dataset"), ("理由", "reason"), ("質問", "question"),
        ("期待", "expected"), ("予測", "predicted"), ("F1", "f1"),
    ]))
    L.append("")

    L.append("## 11. 判定（合否）")
    L.append("")
    L.append("設定した基準値に対する総合判定は以下のとおりです。")
    L.append("")
    L.append(_judgment_table(report, cfg))
    L.append("")

    L.append("## 12. 考察")
    L.append("")
    L.append(
        "本結果は、指定コーパスおよび自動生成質問に基づく **再現可能なベンチマーク** です。"
        "スキャンPDF評価では OCR 品質が検索・回答の上限要因となり得るため、"
        "第4章 OCR 検証と第10章 失敗分析を併せて解釈してください。"
        "A/B 比較はモデル切替前後の相対変化の記録であり、単独の絶対合格判定には用いません。"
    )
    L.append("")

    L.append("## 13. 改善提案")
    L.append("")
    for r in _recommendations_ja(report, failures, cfg):
        L.append(f"- {r}")
    L.append("")

    L.append("## 14. 付録")
    L.append("")
    L.append("### 14.1 出力ファイル一覧")
    L.append("")
    L.append(_artifact_list(cfg))
    L.append("")
    L.append("### 14.2 設定スナップショット（metrics.json 内 config）")
    L.append("")
    L.append("```json")
    L.append(json.dumps(report.get("config", {}), ensure_ascii=False, indent=2))
    L.append("```")
    L.append("")
    L.append("---")
    L.append("")
    L.append("*以上*")
    L.append("")
    return "\n".join(L)
