"""_v1.py — bridge to the VERIFIED v1 scoring math (one source of truth).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Per docs/ARCHITECTURE.md §13, v2 *imports* v1's metric functions rather than
copying them, so the scoring semantics can't drift during the transition. The v1
modules that matter here — ``eval/bench_metrics.py`` and ``eval/eud_accuracy.py`` —
are dependency-light (stdlib only; their heavy factory imports are lazy, inside
functions), so importing them has no side effects beyond a path assignment.

If the benchmark is ever vendored away from the factory tree, ``V1_OK`` goes False
and the metrics that depend on it are simply omitted from the registry (with a
warning) — the runner never crashes.
"""
from __future__ import annotations

import sys
from pathlib import Path

# benchmark/shinrai_bench/metrics/_v1.py → parents[3] == factory ; factory/eval
_EVAL_DIR = Path(__file__).resolve().parents[3] / "eval"

V1_OK = False
V1_IMPORT_ERROR: Exception | None = None

# names re-exported to the metric modules (bound on success)
Counts = None            # type: ignore[assignment]
v1_aggregate = None      # type: ignore[assignment]
v1_score_geometry = None  # type: ignore[assignment]
v1_geometry_correct = None  # type: ignore[assignment]
v1_score_one = None      # type: ignore[assignment]
FACET_ORDER: list[str] = []

if _EVAL_DIR.is_dir() and str(_EVAL_DIR) not in sys.path:
    sys.path.insert(0, str(_EVAL_DIR))

try:
    from bench_metrics import (  # type: ignore[import-not-found]
        Counts as _Counts,
        aggregate as _aggregate,
        score_geometry as _score_geometry,
        _geometry_correct as _geom_correct,
    )
    from eud_accuracy import (  # type: ignore[import-not-found]
        FACET_ORDER as _FACET_ORDER,
        score_one as _score_one,
    )
    Counts = _Counts
    v1_aggregate = _aggregate
    v1_score_geometry = _score_geometry
    v1_geometry_correct = _geom_correct
    v1_score_one = _score_one
    FACET_ORDER = list(_FACET_ORDER)
    V1_OK = True
except Exception as exc:  # noqa: BLE001 — degrade gracefully; metrics omit themselves
    V1_IMPORT_ERROR = exc
