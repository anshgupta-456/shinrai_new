"""Dual-path run: independent reading → comparison → capability, persisted per job.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design: ADR-0008. One entry point the API calls at the end of a job, and the corpus
evaluator calls per drawing, so the two can never diverge in how they score.

Best-effort by the same contract as the trace itself (ADR-0007): this never touches
job status, readiness or geometry, and a failure here degrades observability only.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from factory_kernel.capability import CapabilitySample, RunKey, score_drawing
from factory_kernel.comparator import ComparisonResult, compare
from factory_kernel.concepts import ExpectedUnderstanding
from factory_kernel.reasoner import read_drawing
from factory_kernel.semantic_flow import InformationLoss, analyse
from factory_kernel.trace import EngineeringTrace

DUAL_PATH_FILE = "dual_path.json"


class DualPathResult(BaseModel):
    """What the second reasoning path concluded, and how it compared."""

    model_config = ConfigDict(extra="ignore")
    schema_version: str = "dual-path/v1"
    run: RunKey = Field(default_factory=RunKey)
    expected: ExpectedUnderstanding = Field(default_factory=ExpectedUnderstanding)
    comparison: ComparisonResult = Field(default_factory=ComparisonResult)
    samples: list[CapabilitySample] = Field(default_factory=list)
    #: where semantic content disappeared, stage by stage (ADR-0008 Information Loss)
    loss: InformationLoss = Field(default_factory=InformationLoss)
    #: set when there was no drawing text to read — honest "could not run", not "agreed"
    skipped_reason: str = ""

    @property
    def ran(self) -> bool:
        return not self.skipped_reason


def run_dual_path(
    *,
    drawing_id: str,
    trace: EngineeringTrace,
    final_ir: dict[str, Any] | None,
    ocr_text: str,
    page_count: int = 1,
    cv: dict[str, Any] | None = None,
    difficulty: str = "unknown",
    ir_lookup: Any = None,
    run: RunKey | None = None,
) -> DualPathResult:
    """Read the drawing independently, compare, and score stage capability.

    The reasoner is given ONLY the drawing (text, page count, CV primitives). It never
    receives the trace or the IR — that independence is what lets it assert a feature
    the pipeline never mentioned (ADR-0008 Context).
    """
    key = run or RunKey()
    if not (ocr_text or "").strip():
        # No text means the independent reader has nothing to read. Reporting
        # "no divergence" here would be false confidence — say it could not run.
        return DualPathResult(run=key, skipped_reason="no drawing text available to read")

    expected = read_drawing(ocr_text=ocr_text, page_count=page_count, cv=cv)
    comparison = compare(expected, final_ir, against=key.against)
    samples = score_drawing(
        drawing_id=drawing_id,
        trace=trace,
        expected=expected,
        ir_lookup=ir_lookup,
        difficulty=difficulty,
    )
    loss = analyse(trace=trace, expected=expected, ir_lookup=ir_lookup, final_ir=final_ir)
    return DualPathResult(run=key, expected=expected, comparison=comparison,
                          samples=samples, loss=loss)


def save(job_dir: Path, result: DualPathResult) -> bool:
    """Persist beside the trace. Best-effort — never raises."""
    try:
        root = Path(job_dir) / "trace"
        root.mkdir(parents=True, exist_ok=True)
        tmp = root / (DUAL_PATH_FILE + ".tmp")
        tmp.write_text(
            json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp.replace(root / DUAL_PATH_FILE)
        return True
    except Exception:  # noqa: BLE001
        return False


def load(job_dir: Path) -> DualPathResult | None:
    try:
        path = Path(job_dir) / "trace" / DUAL_PATH_FILE
        if not path.is_file():
            return None
        return DualPathResult.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except Exception:  # noqa: BLE001
        return None
