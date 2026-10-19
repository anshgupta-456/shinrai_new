"""Parse documents in worker PROCESSES, so two documents are never inside PDFium at the same moment.

PDFium (used by LiteParse AND by pypdfium2, one shared library per process) is not thread-safe. The sidecar parsed documents in
threads, so three uploads at once could be in it together, and one of them died in a segmentation fault that took the whole sidecar
(and every document in flight) down. MEASURED on the model box, 2026-10-18: three real PDFs sent together segfaulted the sidecar
twice in four runs, inside ``pypdfium2 get_page`` while two other threads were in ``liteparse.parse``.

Each worker here is its own process with its own copy of PDFium. A pool of ``SHINRAI_INGEST_PARSE_WORKERS`` (default 3, the number of
OCR processes) single-process executors takes documents to the least busy one. A worker that crashes loses only its own document: it is
replaced and the document is tried ONCE more (a crash that does not repeat is not the document's fault); a second crash answers 503 (the
BE retries it later). A worker is replaced after ``SHINRAI_INGEST_PARSE_RECYCLE`` documents (default 25) so a slow leak cannot grow without
bound, and a document that runs longer than ``SHINRAI_INGEST_PARSE_TIMEOUT_S`` (default 1800) has its worker killed and answers 503.
``SHINRAI_INGEST_PARSE_WORKERS=0`` parses in threads again (the old behaviour).
"""
from __future__ import annotations

import importlib
import logging
import multiprocessing
import os
import sys
import threading
from concurrent.futures import ProcessPoolExecutor, TimeoutError as FutureTimeout
from concurrent.futures.process import BrokenProcessPool

from shinrai_ingest.guards import GuardRejection
from shinrai_ingest.types import ParsedDocument

logger = logging.getLogger("shinrai-ingest")

DEFAULT_INNER = "shinrai_ingest.parser_router:ParserRouter"
_inner = None  # the parser this worker process runs (built once, after the process starts)


def _init_worker(inner_path: str, extra_sys_path: list[str]) -> None:
    global _inner
    for p in extra_sys_path:
        if p not in sys.path:
            sys.path.insert(0, p)
    module, _, name = inner_path.partition(":")
    _inner = getattr(importlib.import_module(module), name)()


def _parse_in_worker(data: bytes, filename: str):
    """Runs in the worker. Answers are plain tuples: a custom exception does not always survive pickling."""
    try:
        return ("ok", _inner.parse(data, filename))
    except GuardRejection as exc:
        return ("reject", exc.status_code, exc.detail_en, exc.detail_ja)
    except Exception as exc:  # noqa: BLE001
        logger.exception("parse failed in worker")
        return ("error", type(exc).__name__, str(exc)[:500])


def _ping() -> int:
    return os.getpid()


def _env_int(name: str, default: int) -> int:
    try:
        return max(0, int(os.environ.get(name, '') or default))
    except ValueError:
        return default


def parse_workers() -> int:
    try:
        return max(0, int(os.environ.get("SHINRAI_INGEST_PARSE_WORKERS", "3") or "3"))
    except ValueError:
        return 3


class ProcessParser:
    """A TextParser whose ``parse`` runs in a worker process (see the module docstring)."""

    def __init__(self, workers: int | None = None, inner: str = DEFAULT_INNER, extra_sys_path: list[str] | None = None):
        self.workers = parse_workers() if workers is None else workers
        self._inner = inner
        self._extra = list(extra_sys_path or [])
        self._lock = threading.Lock()
        self.recycle_after = _env_int('SHINRAI_INGEST_PARSE_RECYCLE', 25)
        self.timeout_s = _env_int('SHINRAI_INGEST_PARSE_TIMEOUT_S', 1800)
        self._busy = [0] * max(self.workers, 1)
        self._served = [0] * max(self.workers, 1)
        self._slots = [threading.Lock() for _ in range(max(self.workers, 1))]
        self._pools: list[ProcessPoolExecutor | None] = [None] * max(self.workers, 1)

    def _pool(self, k: int) -> ProcessPoolExecutor:
        with self._lock:
            if self._pools[k] is None:
                self._pools[k] = ProcessPoolExecutor(
                    max_workers=1,
                    mp_context=multiprocessing.get_context("spawn"),
                    initializer=_init_worker,
                    initargs=(self._inner, self._extra),
                )
            return self._pools[k]

    def warm(self) -> None:
        """Start every worker now, so the first document does not pay for importing the parsers."""
        for k in range(self.workers):
            self._pool(k).submit(_ping).result()

    def _replace(self, k: int, kill: bool = False) -> None:
        with self._lock:
            old, self._pools[k] = self._pools[k], None
            self._served[k] = 0
        if old is None:
            return
        if kill:  # a worker stuck inside a document: shutdown() alone would wait for it
            for proc in list(getattr(old, "_processes", {}).values()):
                try:
                    proc.terminate()
                except Exception:  # noqa: BLE001
                    pass
        old.shutdown(wait=False, cancel_futures=True)

    def parse(self, data: bytes, filename: str) -> ParsedDocument:
        with self._lock:
            k = min(range(self.workers), key=lambda i: self._busy[i])
            self._busy[k] += 1
        try:
            # one document at a time per worker; a document waiting for its turn is not "running" for the timeout
            with self._slots[k]:
                answer = None
                for attempt in (1, 2):
                    try:
                        answer = self._pool(k).submit(_parse_in_worker, data, filename).result(timeout=self.timeout_s or None)
                        break
                    except BrokenProcessPool:
                        logger.error("a parse worker died on %s (attempt %d): replacing it", filename[:80], attempt)
                        self._replace(k)
                    except FutureTimeout:
                        logger.error("a parse worker ran over %d s on %s: killing it", self.timeout_s, filename[:80])
                        self._replace(k, kill=True)
                        raise GuardRejection(
                            503,
                            "the document took too long to read and was stopped; try again later",
                            "文書の読み取りに時間がかかりすぎたため中断しました。しばらくしてから再試行してください",
                        ) from None
                if answer is None:
                    raise GuardRejection(
                        503,
                        "the document parser crashed on this document twice and is restarting; try again later",
                        "文書の解析プロセスが続けて異常終了したため再起動しています。しばらくしてから再試行してください",
                    )
                with self._lock:
                    self._served[k] += 1
                    recycle = self.recycle_after > 0 and self._served[k] >= self.recycle_after and self._busy[k] == 1
                if recycle:
                    self._replace(k)  # nothing else is waiting for this worker, so replacing it costs no document
        finally:
            with self._lock:
                self._busy[k] -= 1
        if answer[0] == "ok":
            return answer[1]
        if answer[0] == "reject":
            raise GuardRejection(answer[1], answer[2], answer[3])
        raise RuntimeError(f"{answer[1]}: {answer[2]}")
