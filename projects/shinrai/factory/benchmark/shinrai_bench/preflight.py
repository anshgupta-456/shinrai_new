"""preflight.py — validate a machine BEFORE a run (fixes W4).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

A v1 run would start, then die at sample 30 on an OCR sidecar outage or an
unreachable VLM that was knowable at second 0. Preflight probes everything a run
depends on — writable dirs, disk headroom, the JSON schema, the selected model +
OCR endpoints, and (on the WS) the GPU — and, when ``abort_on_fail`` is set, refuses
to start rather than burn GPU hours producing a report full of ``INFRA_ERROR``.

Policy lives here; the raw probes live in :mod:`shinrai_bench.health`. Which checks
run, and their thresholds, come entirely from ``preflight:`` in the config.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from . import health
from .config import Config, resolve_registry_url

#: back-compat alias — endpoint resolution now lives in config.resolve_registry_url.
_resolve_service_url = resolve_registry_url


@dataclass
class CheckResult:
    """The outcome of one preflight check."""

    name: str
    ok: bool
    hard: bool                       #: hard check → can abort the run; soft → warn only
    message: str
    skipped: bool = False            #: not applicable / disabled — neither pass nor fail
    detail: dict[str, Any] = field(default_factory=dict)

    @property
    def label(self) -> str:
        if self.skipped:
            return "SKIP"
        if self.ok:
            return "PASS"
        return "FAIL" if self.hard else "WARN"

    def to_row(self) -> dict[str, Any]:
        return {"name": self.name, "label": self.label, "ok": self.ok, "hard": self.hard,
                "skipped": self.skipped, "message": self.message, "detail": self.detail}


@dataclass
class PreflightReport:
    results: list[CheckResult]
    model_key: str | None = None
    ocr_key: str | None = None

    @property
    def ok(self) -> bool:
        """The run may proceed iff every HARD, non-skipped check passed."""
        return all(r.ok for r in self.results if r.hard and not r.skipped)

    @property
    def blocking(self) -> list[CheckResult]:
        return [r for r in self.results if r.hard and not r.skipped and not r.ok]

    def to_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "model": self.model_key, "ocr": self.ocr_key,
                "checks": [r.to_row() for r in self.results]}

    def render(self) -> str:
        head = f"PREFLIGHT  model={self.model_key}  ocr={self.ocr_key}"
        width = max((len(r.name) for r in self.results), default=8)
        lines = [head, "-" * len(head)]
        for r in self.results:
            lines.append(f"  [{r.label}] {r.name:<{width}}  {r.message}")
        n_fail = len(self.blocking)
        verdict = "PASS -- clear to run" if self.ok else f"FAIL -- {n_fail} hard check(s) blocking"
        lines.append("-" * len(head))
        lines.append(f"overall: {verdict}")
        return "\n".join(lines)


def run_preflight(
    cfg: Config,
    *,
    model_key: str | None = None,
    ocr_key: str | None = None,
    network: bool = True,
    ensure_dirs: bool = True,
) -> PreflightReport:
    """Run the configured checks against the selected model + OCR backends."""
    checks = cfg.get("preflight.checks", {}) or {}
    timeout = float(cfg.get("preflight.probe_timeout_s", 5))
    model_key = model_key or cfg.get("models.default")
    ocr_key = ocr_key or cfg.get("ocr_engines.default")
    out: list[CheckResult] = []

    # 1) writable experiment dir --------------------------------------------------
    if checks.get("write_permissions", True):
        exp = cfg.path("paths.experiments_dir")
        w = health.can_write(exp, create=ensure_dirs)
        out.append(CheckResult("write_permissions", w["ok"], True,
                               w.get("error") or f"writable: {exp}", detail={"path": str(exp)}))

    # 2) disk headroom ------------------------------------------------------------
    min_mb = float(checks.get("disk_headroom_mb", 0) or 0)
    if min_mb > 0:
        free = health.disk_free_mb(cfg.path("paths.experiments_dir"))
        out.append(CheckResult("disk_headroom", free >= min_mb, True,
                               f"{free:.0f}MB free (need {min_mb:.0f}MB)",
                               detail={"free_mb": round(free, 1), "min_mb": min_mb}))

    # 3) schema present + parseable ----------------------------------------------
    if checks.get("schema_present", True):
        schema_path = cfg.get("preflight.schema_path")
        if not schema_path:
            out.append(CheckResult("schema_present", True, False,
                                   "no preflight.schema_path configured", skipped=True))
        else:
            p = cfg.resolve(schema_path)
            r = health.load_json_schema(p)
            out.append(CheckResult("schema_present", r["ok"], True,
                                   r.get("error") or f"schema loads: {p.name}",
                                   detail={"path": str(p), **(r.get("detail") or {})}))

    # 4) selected model reachable -------------------------------------------------
    if checks.get("model_reachable", True):
        if not network:
            out.append(CheckResult("model_reachable", True, True,
                                   "network checks skipped (--no-network)", skipped=True,
                                   detail={"model": model_key}))
        else:
            url, err = _resolve_service_url(cfg, "models", model_key)
            if err:
                out.append(CheckResult("model_reachable", False, True, err, detail={"model": model_key}))
            else:
                pr = health.http_reachable(url, timeout=timeout)
                msg = (f"reachable (HTTP {pr.get('status')}) {pr.get('url')}" if pr["ok"]
                       else f"UNREACHABLE {url} -- {pr.get('error')}")
                out.append(CheckResult("model_reachable", pr["ok"], True, msg,
                                       detail={"model": model_key, **pr}))

    # 5) selected OCR reachable ---------------------------------------------------
    if checks.get("ocr_reachable", True) and ocr_key not in (None, "none"):
        if not network:
            out.append(CheckResult("ocr_reachable", True, True,
                                   "network checks skipped (--no-network)", skipped=True,
                                   detail={"ocr": ocr_key}))
        else:
            url, err = _resolve_service_url(cfg, "ocr_engines", ocr_key)
            if err:
                out.append(CheckResult("ocr_reachable", False, True, err, detail={"ocr": ocr_key}))
            else:
                pr = health.http_reachable(url, timeout=timeout)
                msg = (f"reachable (HTTP {pr.get('status')}) {pr.get('url')}" if pr["ok"]
                       else f"UNREACHABLE {url} -- {pr.get('error')}")
                out.append(CheckResult("ocr_reachable", pr["ok"], True, msg,
                                       detail={"ocr": ocr_key, **pr}))

    # 5.5) full mode is a client of the Factory API (:8420), NOT the VLM directly —
    #      probe that endpoint too, else a downed Factory service passes preflight and
    #      the whole run dies per-sample as INFRA_ERROR (v1 curl'd :8420 explicitly).
    if str(cfg.get("pipeline.mode")) == "full" and not str(cfg.get("pipeline.full.job_dir") or "").strip():
        if not network:
            out.append(CheckResult("factory_reachable", True, True,
                                   "network checks skipped (--no-network)", skipped=True))
        else:
            furl = str(cfg.get("pipeline.full.factory_url") or "").strip() or "http://127.0.0.1:8420"
            pr = health.http_reachable(furl, timeout=timeout)
            msg = (f"reachable (HTTP {pr.get('status')}) {pr.get('url')}" if pr["ok"]
                   else f"UNREACHABLE {furl} -- {pr.get('error')}")
            out.append(CheckResult("factory_reachable", pr["ok"], True, msg, detail={"url": furl, **pr}))

    # 6) GPU available (WS only; off by default) ---------------------------------
    if checks.get("gpu_available", False):
        gi = health.gpu_info()
        if gi is None:
            out.append(CheckResult("gpu_available", False, True,
                                   "nvidia-smi unavailable / no NVIDIA GPU"))
        else:
            out.append(CheckResult("gpu_available", True, True,
                                   f"{gi.get('name')} {gi.get('mem_used_mb')}/{gi.get('mem_total_mb')}MB "
                                   f"({gi.get('util_pct')}% util)", detail=gi))

    return PreflightReport(out, model_key=model_key, ocr_key=ocr_key)
