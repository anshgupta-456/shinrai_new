"""ODL tables lane (INGEST-PLAN step 6) — hardened, fail-soft, default off.

Walk/extract helpers ported near-verbatim from IDEABOX internal-rag
backend/app/infrastructure/document_processing/opendataloader.py @ 8b90cc7.
SHINRAI changes:
- **Hardened spawn (C2):** the upstream wheel's ``run_jar`` uses a
  timeoutless subprocess (verified in the 2.4.7 wheel) — the ODL JVM-hang
  lesson says never. We invoke the SAME unmodified bundled JAR ourselves as
  a DIRECT child with ``timeout=`` (A2: JAR untouched, subprocess-only).
- **Coordinate law:** ODL emits ``[left, bottom, right, top]`` bottom-left
  origin; EVERY emitted bbox is flipped to canonical in coords.py (the ONE
  flip), using per-page displayed heights from pypdfium2.
- **Fail-soft:** ANY failure (no JRE, JVM hang/timeout, bad JSON, weird
  tree) → ``[]`` — a table-lane failure must never kill text ingest
  (inverting this is Mutant E).
"""
from __future__ import annotations

import importlib.resources
import json
import logging
import os
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium

from shinrai_ingest import coords
from shinrai_ingest.guards import scrub_nul
from shinrai_ingest.types import StructuredTable

logger = logging.getLogger(__name__)

JVM_TIMEOUT_SECONDS = 120.0
# bound each ODL JVM's heap so concurrent uploads cannot exhaust host memory
# (adversarial-verify finding) ...
JVM_MAX_HEAP = os.environ.get("SHINRAI_ODL_XMX", "1024m")
# ... and cap how many JVMs run at once across the process (a fresh JVM per
# call: an unbounded fan-out is the real OOM vector, not one JVM's heap).
_MAX_CONCURRENT = int(os.environ.get("SHINRAI_ODL_CONCURRENCY", "2"))
_spawn_sem = threading.Semaphore(_MAX_CONCURRENT)
_JAR_NAME = "opendataloader-pdf-cli.jar"


def _jar_command(input_pdf: Path, out_dir: Path) -> list[str]:
    jar_ref = importlib.resources.files("opendataloader_pdf").joinpath("jar", _JAR_NAME)
    with importlib.resources.as_file(jar_ref) as jar_path:
        return [
            "java",
            f"-Xmx{JVM_MAX_HEAP}",
            "-Djava.awt.headless=true",
            "-Dapple.awt.UIElement=true",
            "-jar",
            str(jar_path),
            "--output-dir",
            str(out_dir),
            "--format",
            "json",
            "--quiet",
            str(input_pdf),
        ]


def _run_odl_json(pdf_bytes: bytes, timeout: float) -> dict:
    """Spawn the JVM as a DIRECT child with a hard timeout; return the parsed
    ODL JSON tree. Raises on any failure — the caller fail-softs."""
    with tempfile.TemporaryDirectory(prefix="shinrai-odl-") as td:
        tmp = Path(td)
        in_pdf = tmp / "in.pdf"
        in_pdf.write_bytes(pdf_bytes)
        out_dir = tmp / "out"
        out_dir.mkdir()
        with _spawn_sem:  # cap concurrent JVMs across the process
            subprocess.run(
                _jar_command(in_pdf, out_dir),
                capture_output=True,
                check=True,
                timeout=timeout,
            )
        json_files = sorted(out_dir.glob("*.json"))
        if not json_files:
            raise RuntimeError(f"ODL emitted no JSON; outputs: {[p.name for p in out_dir.iterdir()]}")
        return json.loads(json_files[0].read_text(encoding="utf-8"))


def _page_heights(pdf_bytes: bytes) -> dict[int, float]:
    """1-based page → DISPLAYED height in points (rotation applied)."""
    doc = pdfium.PdfDocument(pdf_bytes)
    try:
        heights: dict[int, float] = {}
        for i in range(len(doc)):
            # Closed at once: a page left to the garbage collector can be finalized while doc.close() walks the open
            # pages, and pypdfium2 then raises "Set changed size during iteration".
            page = doc[i]
            try:
                heights[i + 1] = page.get_size()[1]
            finally:
                page.close()
        return heights
    finally:
        doc.close()


# ── internal-rag ports (walk / rows / cells / markdown) ──────────────────────
def _walk_recursive(node: Any, out: list[dict]) -> None:
    if not isinstance(node, dict):
        return
    bbox_raw = node.get("bounding box") or node.get("bbox")
    page = node.get("page number") or node.get("page")
    content = node.get("content") or node.get("text") or ""
    type_ = str(node.get("type") or "").strip()

    if type_ == "table" and not content:
        parts: list[str] = []
        _collect_text(node, parts)
        content = "\n".join(parts)

    if bbox_raw is not None and page is not None and (content or type_ in {"figure", "table"}):
        entry = {
            "type": type_ or "unknown",
            "page": int(page),
            "bbox_odl": bbox_raw,
            "content": str(content).strip(),
        }
        if type_ == "table":
            rows = _extract_table_rows(node)
            if rows:
                entry["structured_rows"] = rows
        out.append(entry)

    for child in node.get("kids", []) or []:
        _walk_recursive(child, out)


def _collect_text(node: Any, parts: list[str]) -> None:
    if not isinstance(node, dict):
        return
    text = (node.get("content") or node.get("text") or "").strip()
    if text:
        parts.append(text)
    for key in ("kids", "rows", "cells"):
        for child in node.get(key, []) or []:
            _collect_text(child, parts)


def _extract_table_rows(node: dict) -> list[list[str]]:
    rows: list[list[str]] = []
    row_nodes = list(node.get("rows") or []) + list(node.get("kids") or [])
    for row_node in row_nodes:
        if not isinstance(row_node, dict):
            continue
        row_type = str(row_node.get("type") or "").strip().lower()
        if row_type in {"table_row", "row", "tr", "table-row", "table row"}:
            cell_nodes = list(row_node.get("cells") or []) or list(row_node.get("kids") or [])
            rows.append(_cells_from_nodes(cell_nodes))
        elif row_type:
            rows.extend(_extract_table_rows(row_node))
    return rows


def _cells_from_nodes(cell_nodes: list[Any]) -> list[str]:
    indexed: list[tuple[int, str]] = []
    for cell_node in cell_nodes:
        if not isinstance(cell_node, dict):
            continue
        cell_text = (cell_node.get("content") or cell_node.get("text") or "").strip()
        if not cell_text:
            cell_parts: list[str] = []
            _collect_text(cell_node, cell_parts)
            cell_text = " ".join(cell_parts)
        col_num = cell_node.get("column number") or cell_node.get("column_number")
        if col_num is not None:
            indexed.append((int(col_num), cell_text))
        else:
            indexed.append((len(indexed) + 1, cell_text))
    if not indexed:
        return []
    indexed.sort(key=lambda t: t[0])
    max_col = indexed[-1][0]
    col_map = {idx: txt for idx, txt in indexed}
    return [col_map.get(c, "") for c in range(indexed[0][0], max_col + 1)]


def _rows_to_markdown(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    lines: list[str] = []
    for i, row in enumerate(rows):
        lines.append("| " + " | ".join(row) + " |")
        if i == 0:
            lines.append("| " + " | ".join("---" for _ in row) + " |")
    return "\n".join(lines)


def _rows_to_text(rows: list[list[str]]) -> str:
    return "\n".join("\t".join(cells) for cells in rows)


def tables_from_odl_json(raw: dict, page_heights: dict[int, float]) -> list[StructuredTable]:
    """ODL JSON tree → StructuredTables with CANONICAL bboxes. Elements whose
    bbox/page can't be resolved keep ``bbox=None`` (fail-soft per element —
    bbox never gates anything)."""
    elements: list[dict] = []
    _walk_recursive(raw, elements)

    tables: list[StructuredTable] = []
    for el in elements:
        if el["type"] != "table":
            continue
        bbox: list[float] | None = None
        height = page_heights.get(el["page"])
        if height is not None:
            try:
                bbox = coords.odl_to_canonical(el["bbox_odl"], height)
            except (ValueError, TypeError):
                bbox = None
        # NUL scrub reaches the structured cells too (Postgres TEXT rejects
        # 0x00) — the markdown/raw_text scrub below does NOT cover rows[][]
        rows = [[scrub_nul(c) for c in row] for row in el.get("structured_rows", [])]
        tables.append(
            StructuredTable(
                table_index=len(tables),
                page_number=el["page"],
                bbox=bbox,
                rows=rows,
                row_count=len(rows),
                column_count=max((len(r) for r in rows), default=0),
                markdown=scrub_nul(_rows_to_markdown(rows) if rows else el["content"]),
                raw_text=scrub_nul(_rows_to_text(rows) if rows else el["content"]),
            )
        )
    return tables


class OdlTableParser:
    """Implements interfaces.LayoutParser. ANY failure → [] (fail-soft)."""

    def __init__(self, timeout: float = JVM_TIMEOUT_SECONDS) -> None:
        self.timeout = timeout

    def extract_tables(self, pdf_bytes: bytes) -> list[StructuredTable]:
        try:
            raw = _run_odl_json(pdf_bytes, self.timeout)
            heights = _page_heights(pdf_bytes)
            return tables_from_odl_json(raw, heights)
        except Exception:
            logger.warning("ODL tables lane failed — continuing table-less", exc_info=True)
            return []


def append_table_sections(text: str, tables: list[StructuredTable]) -> str:
    """internal-rag pattern: table markdown joins the searchable text so
    chunks can cite tables. Additive, deterministic placement (end of doc)."""
    sections = [t.markdown for t in tables if t.markdown]
    if not sections:
        return text
    return text + "\n\n" + "\n\n".join(sections)
