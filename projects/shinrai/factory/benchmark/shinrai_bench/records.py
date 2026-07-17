"""Structured records — the schema every sample and stage is logged with.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

These dataclasses are the contract between the runner, the structured JSONL log,
and the reporting layer. One :class:`SampleResult` per evaluated sample; one
:class:`StageResult` per pipeline stage that ran for it. Everything is JSON-safe
(:meth:`SampleResult.to_row`) so a run is fully reconstructible from its log with
no in-memory state — the reproducibility guarantee (docs/ARCHITECTURE.md §7).
"""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

from .status import SampleStatus, attribution_of


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class StageResult:
    """Outcome of a single pipeline stage for one sample."""

    stage: str                              #: e.g. "ocr" | "vision_eud" | "sketchir" | "verify" | "cad"
    status: SampleStatus                    #: terminal status of THIS stage
    latency_ms: float = 0.0
    retries: int = 0
    error: str | None = None                #: short message; full traceback goes to the log
    #: stage-produced artifact path, relative to the experiment dir (EUD json, scad, …)
    output_path: str | None = None
    #: free-form, stage-specific detail (token counts, doc_lane, confidence, gpu MB…)
    detail: dict[str, Any] = field(default_factory=dict)

    def to_row(self) -> dict[str, Any]:
        row = asdict(self)
        row["status"] = self.status.value
        return row


@dataclass
class SampleResult:
    """The complete, self-describing record of evaluating one sample.

    Field set mirrors the structured-logging spec (docs/ARCHITECTURE.md §6):
    dataset · sample id · model · prompt version · runtime · gpu · status ·
    output path · evaluation metrics · error message · timestamp.
    """

    run_id: str
    dataset: str
    sample_id: str
    model: str
    status: SampleStatus                    #: the sample's terminal status
    prompt_version: str = "unknown"
    #: which stage decided the terminal status (empty when PASS through every stage)
    terminal_stage: str | None = None
    tier: str | None = None                 #: difficulty tier / split, when the dataset exposes one
    language: str | None = None

    stages: list[StageResult] = field(default_factory=list)
    #: computed metric name → per-sample scores (only meaningful when status == PASS)
    metrics: dict[str, Any] = field(default_factory=dict)
    #: raw per-metric sufficient statistics for corpus aggregation — NOT serialised
    #: (Counts objects etc.); the runner reads it to pool, then discards it.
    metric_contributions: dict[str, Any] = field(default_factory=dict, repr=False)

    #: per-stage + total latency, in milliseconds
    latency_ms: dict[str, float] = field(default_factory=dict)
    #: gpu telemetry captured around inference (mem_used_mb, mem_total_mb, util_pct…)
    gpu: dict[str, Any] = field(default_factory=dict)
    retries: int = 0

    error: str | None = None                #: short human message for the failing status
    output_path: str | None = None          #: primary artifact for this sample (dir/file)

    started_at: str = field(default_factory=_utc_now_iso)
    finished_at: str | None = None
    _t0: float = field(default=0.0, repr=False)

    def start_clock(self) -> "SampleResult":
        self._t0 = time.monotonic()
        return self

    def stop_clock(self) -> "SampleResult":
        self.finished_at = _utc_now_iso()
        if self._t0:
            self.latency_ms.setdefault("total", round((time.monotonic() - self._t0) * 1000, 2))
        return self

    def add_stage(self, stage: StageResult) -> StageResult:
        self.stages.append(stage)
        self.latency_ms[stage.stage] = round(stage.latency_ms, 2)
        self.retries += stage.retries
        return stage

    @property
    def attribution(self) -> str:
        return attribution_of(self.status).value

    def to_row(self) -> dict[str, Any]:
        """A flat, JSON-safe dict — one line of the structured log / one report row."""
        return {
            "run_id": self.run_id,
            "dataset": self.dataset,
            "sample_id": self.sample_id,
            "model": self.model,
            "prompt_version": self.prompt_version,
            "status": self.status.value,
            "attribution": self.attribution,
            "terminal_stage": self.terminal_stage,
            "tier": self.tier,
            "language": self.language,
            "metrics": self.metrics,
            "latency_ms": self.latency_ms,
            "gpu": self.gpu,
            "retries": self.retries,
            "error": self.error,
            "output_path": self.output_path,
            "stages": [s.to_row() for s in self.stages],
            "started_at": self.started_at,
            "finished_at": self.finished_at,
        }
