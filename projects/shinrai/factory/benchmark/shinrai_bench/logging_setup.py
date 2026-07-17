"""logging_setup.py — console logs + the structured JSONL sink (fixes W5).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Two independent channels, on purpose:

  * a stdlib logger for human/console + rotating file messages ("started sample 12",
    "OCR sidecar 502, retry 1/3"), and
  * :class:`JsonlSink`, one machine-readable line per sample (``SampleResult.to_row``),
    written live to the run dir. Because every line is self-contained, the whole
    report is a pure function of ``samples.jsonl`` — runs are analyzable, diffable,
    and replayable with no live services.

The sink duck-types its input (anything with ``.to_row()``, else a dict) so it does
not import the records module and stays decoupled.
"""
from __future__ import annotations

import json
import logging
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

_FMT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"


def setup_logging(
    name: str = "shinrai_bench",
    *,
    level: str = "INFO",
    run_dir: Path | None = None,
    console: bool = True,
) -> logging.Logger:
    """Console + (when ``run_dir`` is given) a rotating ``run.log`` inside it."""
    logger = logging.getLogger(name)
    logger.setLevel(str(level).upper())
    logger.handlers.clear()
    logger.propagate = False
    fmt = logging.Formatter(_FMT)

    if console:
        ch = logging.StreamHandler()
        ch.setFormatter(fmt)
        logger.addHandler(ch)

    if run_dir is not None:
        run_dir = Path(run_dir)
        run_dir.mkdir(parents=True, exist_ok=True)
        fh = RotatingFileHandler(run_dir / "run.log", maxBytes=5_000_000,
                                 backupCount=3, encoding="utf-8")
        fh.setFormatter(fmt)
        logger.addHandler(fh)

    return logger


class JsonlSink:
    """Append-only, thread-safe JSONL writer for structured per-sample records.

    Usage::

        with JsonlSink(exp.samples_jsonl) as sink:
            sink.write(sample_result)     # SampleResult, StageResult, or a plain dict
    """

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._fh = self.path.open("a", encoding="utf-8")
        self.count = 0

    def write(self, record: Any) -> None:
        row = record.to_row() if hasattr(record, "to_row") else record
        line = json.dumps(row, ensure_ascii=False, default=str)
        with self._lock:
            self._fh.write(line + "\n")
            self._fh.flush()          # durability: a crashed run keeps every completed sample
            self.count += 1

    def close(self) -> None:
        with self._lock:
            if not self._fh.closed:
                self._fh.close()

    def __enter__(self) -> "JsonlSink":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    """Read a JSONL log back into rows (skips blank/corrupt lines). The reporting
    layer consumes this — a run is fully reconstructible from its log."""
    rows: list[dict[str, Any]] = []
    p = Path(path)
    if not p.is_file():
        return rows
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows
