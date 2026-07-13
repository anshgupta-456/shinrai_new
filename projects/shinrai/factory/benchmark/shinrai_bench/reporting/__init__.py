"""Reporting layer — human report + the QA gate.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

from .report import (
    Recommendation,
    Report,
    build_report,
    evaluate_gate,
    report_from_experiment,
    write_reports,
)

__all__ = [
    "Report",
    "Recommendation",
    "build_report",
    "evaluate_gate",
    "report_from_experiment",
    "write_reports",
]
