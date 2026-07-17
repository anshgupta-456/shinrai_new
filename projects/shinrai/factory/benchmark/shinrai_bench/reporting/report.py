"""reporting/report.py -- the human report + the QA gate (Phase 6, fixes W10).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Turns a run's ``metrics.json`` (the summary) + ``samples.jsonl`` (the rows) +
``manifest.json`` (provenance) into a report whose headline ALWAYS separates the
three failure classes -- MODEL vs INFRA vs INCONCLUSIVE -- so no one mistakes a broken
stack for a weak model. Sections mirror docs/ARCHITECTURE.md §8.

The Recommendations engine flags against ``evaluation.thresholds``; ``evaluation.gate.block_on``
decides which violations FAIL the run (non-zero exit for CI). ``false_ready > 0`` is
always surfaced as a release blocker. A report is a pure function of the run dir, so it
can be regenerated with no live services (``shinrai-bench report <dir>``).

Renders md + json + a self-contained html (no external deps -- on-prem safe). The
section model is built once and rendered to every format, so they never drift.
"""
from __future__ import annotations

import html
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..config import Config
from ..logging_setup import read_jsonl


# ── the QA gate ──────────────────────────────────────────────────────────────
@dataclass
class Recommendation:
    level: str          # "block" | "warn" | "ok"
    key: str
    message: str

    def to_dict(self) -> dict[str, str]:
        return {"level": self.level, "key": self.key, "message": self.message}


def evaluate_gate(summary: dict[str, Any], cfg: Config) -> list[Recommendation]:
    th = cfg.get("evaluation.thresholds", {}) or {}
    block_on = set(cfg.get("evaluation.gate.block_on", ["false_ready", "infra_error_rate"]))
    h = summary.get("headline", {})
    mx = summary.get("metrics", {}) or {}
    recs: list[Recommendation] = []

    def add(key: str, message: str) -> None:
        recs.append(Recommendation("block" if key in block_on else "warn", key, message))

    false_ready = int((mx.get("geometry_honesty") or {}).get("false_ready", 0) or 0)
    fr_max = int(th.get("false_ready_max", 0) or 0)
    if false_ready > fr_max:
        add("false_ready", f"{false_ready} false-ready / wrong-CAD job(s) > {fr_max} -- release blocker")

    ie = float(h.get("infra_error_rate", 0) or 0)
    iec = float(th.get("infra_error_ceiling", 1) or 1)
    if ie > iec:
        add("infra_error_rate", f"infra_error_rate {ie:.1%} > {iec:.0%} -- results are untrustworthy")

    to = float(h.get("timeout_rate", 0) or 0)
    toc = float(th.get("timeout_rate_ceiling", 1) or 1)
    if to > toc:
        add("timeout_rate", f"timeout_rate {to:.1%} > {toc:.0%} -- capacity/latency problem")

    fa = (mx.get("eud_facets") or {}).get("overall_facet_accuracy")
    faf = float(th.get("facet_accuracy_floor", 0) or 0)
    if isinstance(fa, (int, float)) and fa < faf:
        add("facet_accuracy", f"facet_accuracy {fa:.1%} < {faf:.0%} -- below quality floor")

    mf = (mx.get("geometry_prf") or {}).get("macro_f1")
    mff = float(th.get("macro_f1_floor", 0) or 0)
    if isinstance(mf, (int, float)) and mf < mff:
        add("macro_f1", f"macro_f1 {mf:.2f} < {mff:.2f} -- below quality floor")

    # per-tier quote-ready floors (Factory release policy; WS layer sets the floors).
    per_tier = summary.get("per_tier", {}) or {}
    for tier, floor in (th.get("tier_ready_floors") or {}).items():
        rate = (per_tier.get(tier) or {}).get("quote_ready_rate")
        if isinstance(rate, (int, float)) and rate < float(floor):
            add("tier_ready", f"tier '{tier}' quote-ready {rate:.1%} < {float(floor):.0%} floor")

    # corpus coverage — a partial / short run must not pass the gate silently.
    require_total = cfg.get("evaluation.gate.require_total")
    if require_total:
        total = int(h.get("total", 0))
        if total != int(require_total):
            add("coverage", f"processed {total} samples != required {require_total}")

    if not recs:
        recs.append(Recommendation("ok", "all", "all configured thresholds met"))
    return recs


# ── section model (built once; rendered to md + html) ────────────────────────
@dataclass
class Table:
    headers: list[str]
    rows: list[list[Any]]


@dataclass
class Section:
    title: str
    tables: list[Table] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass
class Report:
    summary: dict[str, Any]
    rows: list[dict[str, Any]]
    manifest: dict[str, Any]
    recommendations: list[Recommendation]
    top_n_failures: int = 20

    @property
    def gate_ok(self) -> bool:
        return not any(r.level == "block" for r in self.recommendations)

    # rendering ---------------------------------------------------------------
    def to_json(self) -> dict[str, Any]:
        return {
            "run_id": self.manifest.get("run_id"),
            "gate": {"ok": self.gate_ok,
                     "recommendations": [r.to_dict() for r in self.recommendations]},
            "manifest": self.manifest,
            "summary": self.summary,
        }

    def to_markdown(self) -> str:
        return render_markdown(self)

    def to_html(self) -> str:
        return render_html(self)


def _pct(x: Any) -> str:
    return f"{x:.1%}" if isinstance(x, (int, float)) else "-"


def _num(x: Any, n: int = 3) -> str:
    return f"{x:.{n}f}" if isinstance(x, (int, float)) else "-"


def _per_stage(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    stats: dict[str, dict[str, Any]] = {}
    for r in rows:
        for s in r.get("stages") or []:
            st = stats.setdefault(s["stage"], {"pass": 0, "skipped": 0, "fail": 0, "lat": []})
            status = s.get("status")
            if status == "PASS":
                st["pass"] += 1
            elif status == "SKIPPED":
                st["skipped"] += 1
            else:
                st["fail"] += 1
            lat = s.get("latency_ms")
            if isinstance(lat, (int, float)) and lat > 0:
                st["lat"].append(lat)
    return stats


_SEVERITY = {"MODEL_ERROR": 0, "JSON_ERROR": 0, "OCR_ERROR": 1, "INFRA_ERROR": 1, "TIMEOUT": 2}


def build_sections(report: Report) -> list[Section]:
    s = report.summary
    h = s.get("headline", {})
    rows = report.rows
    mx = s.get("metrics", {}) or {}
    out: list[Section] = []

    # 1. Executive Summary
    exec_tbl = Table(
        ["total", "PASS", "model_fail", "infra", "timeout", "skipped",
         "model_success", "infra_rate", "timeout_rate", "valid_json"],
        [[h.get("total"), h.get("pass"), h.get("model_failures"), h.get("infra_failures"),
          h.get("timeout"), h.get("skipped"), _pct(h.get("model_success_rate")),
          _pct(h.get("infra_error_rate")), _pct(h.get("timeout_rate")),
          _pct(h.get("valid_json_rate"))]],
    )
    out.append(Section("Executive Summary", [exec_tbl], [
        f"Model success (over model-attributable samples): **{_pct(h.get('model_success_rate'))}**. "
        f"Infrastructure failures: **{_pct(h.get('infra_error_rate'))}** -- never counted as model errors."
    ]))

    # 2. Failure Breakdown (the core separation)
    counts = s.get("status_distribution", {})
    fb = Table(["class", "count", "statuses"], [
        ["model", h.get("model_failures", 0), "MODEL_ERROR + JSON_ERROR"],
        ["infra", h.get("infra_failures", 0), "OCR_ERROR + INFRA_ERROR"],
        ["inconclusive", (h.get("timeout", 0) + h.get("skipped", 0)), "TIMEOUT + SKIPPED"],
    ])
    dist = Table(["status", "count"], [[k, v] for k, v in counts.items() if v])
    out.append(Section("Failure Breakdown", [fb, dist]))

    # 3. Model Accuracy
    acc = Section("Model Accuracy")
    ef = mx.get("eud_facets")
    if ef:
        acc.notes.append(f"eud_facets overall facet accuracy: **{_pct(ef.get('overall_facet_accuracy'))}** "
                         f"({ef.get('scored_facets')} facets scored)")
        acc.tables.append(Table(["facet", "pass_rate", "n"],
                                [[f, _pct(v["pass_rate"]), v["n"]] for f, v in ef.get("per_facet", {}).items()]))
    gp = mx.get("geometry_prf")
    if gp:
        acc.notes.append(f"geometry_prf macro-F1: **{_num(gp.get('macro_f1'))}**")
        acc.tables.append(Table(["feature", "P", "R", "F1", "tp", "fp", "fn"],
                                [[f, _num(v["precision"]), _num(v["recall"]), _num(v["f1"]),
                                  v["tp"], v["fp"], v["fn"]] for f, v in gp.get("per_feature", {}).items()]))
    po = mx.get("pipeline_outcome")
    if po:
        acc.notes.append(f"pipeline_outcome geometry-OK rate: **{_pct(po.get('geometry_ok_rate'))}** "
                         f"({po.get('distribution')})")
    gh = mx.get("geometry_honesty")
    if gh:
        blocker = " -- **RELEASE BLOCKER**" if gh.get("false_ready") else ""
        acc.notes.append(f"geometry_honesty avg {_num(gh.get('avg_score'))}, "
                         f"false_ready **{gh.get('false_ready')}**{blocker}, pass_rate {_pct(gh.get('pass_rate'))}")
    if not acc.tables and not acc.notes:
        acc.notes.append("no labeled accuracy metrics for this run.")
    out.append(acc)

    # 4. Per-Tier + 5. Per-Dataset (quote_ready shown when full-mode outcomes exist)
    for title, key in (("Per-Tier", "per_tier"), ("Per-Dataset", "per_dataset")):
        grp = s.get(key, {})
        if grp:
            out.append(Section(title, [Table(
                ["name", "total", "PASS", "model_success", "quote_ready"],
                [[name, v["total"], v["pass"], _pct(v["model_success_rate"]),
                  _pct(v.get("quote_ready_rate"))] for name, v in grp.items()],
            )]))

    # 6. Pipeline Stages
    ps = _per_stage(rows)
    if ps:
        out.append(Section("Pipeline Stages", [Table(
            ["stage", "PASS", "SKIPPED", "terminal_fail", "avg_latency_ms"],
            [[name, v["pass"], v["skipped"], v["fail"],
              _num(sum(v["lat"]) / len(v["lat"]), 1) if v["lat"] else "-"] for name, v in ps.items()],
        )], ["'terminal_fail' = the stage where a non-PASS sample stopped."]))

    # 7. Latency
    lat = s.get("latency_ms_total", {})
    out.append(Section("Latency (ms, total per sample)", [Table(
        ["avg", "p50", "p95", "p99"],
        [[_num(lat.get("avg"), 1), _num(lat.get("p50"), 1), _num(lat.get("p95"), 1), _num(lat.get("p99"), 1)]],
    )]))

    # 8. Top Failures
    top_n = int(report.top_n_failures)
    fails = sorted((r for r in rows if r.get("status") not in ("PASS", "SKIPPED")),
                   key=lambda r: _SEVERITY.get(r.get("status"), 9))
    if fails:
        out.append(Section("Top Failures", [Table(
            ["sample", "status", "stage", "error"],
            [[r.get("sample_id"), r.get("status"), r.get("terminal_stage") or "",
              (r.get("error") or "")[:100]] for r in fails[:top_n]],
        )]))

    # 9. Recommendations
    rec = Section("Recommendations")
    for r in report.recommendations:
        rec.notes.append(f"[{r.level.upper()}] {r.message}")
    out.append(rec)
    return out


# ── renderers ────────────────────────────────────────────────────────────────
def _header_lines(report: Report) -> list[str]:
    m = report.manifest
    git = m.get("git", {})
    sel = m.get("selection", {})
    gate = "PASS" if report.gate_ok else "FAIL"
    n_block = sum(1 for r in report.recommendations if r.level == "block")
    return [
        f"# SHINRAI Benchmark Report -- {m.get('run_id', '?')}",
        "",
        "> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社",
        "",
        f"- run: **{m.get('name')}** · model: **{sel.get('model')}** · mode: **{sel.get('pipeline_mode')}** "
        f"· datasets: {sel.get('datasets')}",
        f"- git: `{git.get('sha', '?')[:12]}`{' (dirty)' if git.get('dirty') else ''} "
        f"· seed: {m.get('seed')} · suite {m.get('suite', {}).get('version')}",
        f"- created: {m.get('created_at')} · finished: {m.get('finished_at')}",
        f"- **GATE: {gate}**" + (f" ({n_block} blocking)" if n_block else ""),
        "",
    ]


def render_markdown(report: Report) -> str:
    lines = _header_lines(report)
    for sec in build_sections(report):
        lines.append(f"## {sec.title}")
        lines.append("")
        for note in sec.notes:
            lines.append(f"- {note}")
        if sec.notes:
            lines.append("")
        for t in sec.tables:
            lines.append("| " + " | ".join(str(x) for x in t.headers) + " |")
            lines.append("|" + "|".join(["---"] * len(t.headers)) + "|")
            for row in t.rows:
                lines.append("| " + " | ".join("" if c is None else str(c) for c in row) + " |")
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


_HTML_CSS = """
:root{color-scheme:light dark}
body{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;max-width:1000px;margin:2rem auto;padding:0 1rem;line-height:1.5}
h1{border-bottom:2px solid currentColor;padding-bottom:.3rem}
table{border-collapse:collapse;margin:.5rem 0 1.2rem;font-size:.92rem}
th,td{border:1px solid #8886;padding:.3rem .6rem;text-align:left}
th{background:#8882}
.gate-pass{color:#0a0;font-weight:700}.gate-fail{color:#c00;font-weight:700}
.block{color:#c00;font-weight:600}.warn{color:#b80}.ok{color:#0a0}
code{background:#8882;padding:.1rem .3rem;border-radius:3px}
"""


def render_html(report: Report) -> str:
    m = report.manifest
    sel = m.get("selection", {})
    gate_cls = "gate-pass" if report.gate_ok else "gate-fail"
    parts = ["<!doctype html><meta charset='utf-8'>",
             f"<title>SHINRAI Benchmark -- {html.escape(str(m.get('run_id')))}</title>",
             f"<style>{_HTML_CSS}</style>",
             f"<h1>SHINRAI Benchmark Report</h1>",
             "<p>Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社</p>",
             f"<p>run <b>{html.escape(str(m.get('name')))}</b> · model <b>{html.escape(str(sel.get('model')))}</b>"
             f" · mode <b>{html.escape(str(sel.get('pipeline_mode')))}</b> · "
             f"run_id <code>{html.escape(str(m.get('run_id')))}</code></p>",
             f"<p class='{gate_cls}'>GATE: {'PASS' if report.gate_ok else 'FAIL'}</p>"]
    for sec in build_sections(report):
        parts.append(f"<h2>{html.escape(sec.title)}</h2>")
        if sec.notes:
            parts.append("<ul>")
            for note in sec.notes:
                cls = ""
                if note.startswith("[BLOCK]"):
                    cls = " class='block'"
                elif note.startswith("[WARN]"):
                    cls = " class='warn'"
                elif note.startswith("[OK]"):
                    cls = " class='ok'"
                parts.append(f"<li{cls}>{html.escape(note)}</li>")
            parts.append("</ul>")
        for t in sec.tables:
            parts.append("<table><thead><tr>"
                         + "".join(f"<th>{html.escape(str(x))}</th>" for x in t.headers)
                         + "</tr></thead><tbody>")
            for row in t.rows:
                parts.append("<tr>" + "".join(
                    f"<td>{html.escape('' if c is None else str(c))}</td>" for c in row) + "</tr>")
            parts.append("</tbody></table>")
    return "\n".join(parts) + "\n"


# ── build + IO ───────────────────────────────────────────────────────────────
def build_report(summary: dict[str, Any], rows: list[dict[str, Any]],
                 manifest: dict[str, Any], cfg: Config) -> Report:
    return Report(summary=summary, rows=rows, manifest=manifest,
                  recommendations=evaluate_gate(summary, cfg),
                  top_n_failures=int(cfg.get("reporting.top_n_failures", 20)))


def report_from_experiment(run_dir: Path, cfg: Config) -> Report:
    run_dir = Path(run_dir)
    summary = json.loads((run_dir / "metrics.json").read_text(encoding="utf-8"))
    rows = read_jsonl(run_dir / "samples.jsonl")
    manifest_path = run_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
    return build_report(summary, rows, manifest, cfg)


def write_reports(report: Report, run_dir: Path, formats: list[str]) -> dict[str, Path]:
    run_dir = Path(run_dir)
    out: dict[str, Path] = {}
    renderers = {"md": report.to_markdown, "html": report.to_html,
                 "json": lambda: json.dumps(report.to_json(), indent=2, ensure_ascii=False) + "\n"}
    for fmt in formats:
        r = renderers.get(fmt)
        if not r:
            continue
        p = run_dir / f"report.{fmt}"
        p.write_text(r(), encoding="utf-8")
        out[fmt] = p
    return out
