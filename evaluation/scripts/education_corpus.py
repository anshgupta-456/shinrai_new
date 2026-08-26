"""education_corpus.py — JMMLU CC-BY-SA + JGLUE → grading JSONL (E4.2).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Converts on-disk licensed corpora into the row shape make_answer_sheets.py
reads: id, prompt, correct, wrong, partial, max.

LICENSING (verified 2026-08-26; testdata/LICENSES.md)
    ALLOWED   nlp-waseda/JMMLU  folder JMMLU/ only — CC BY-SA 4.0
              yahoojapan/JGLUE JCommonsenseQA v1.3 — CC BY-SA 4.0
    FORBIDDEN JMMLU_NC_ND/ (CC BY-NC-ND 4.0: idiom/civics/geography)
              IgakuQA — GitHub ships no license; items are MHLW 医師国家試験
              NIER 全国学力 · XFUND · Kaggle ASAP · RIKEN-SAA data

This module never downloads. Fetch is a separate operator step.
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

REQUIRED = {"id", "prompt", "correct", "wrong", "partial", "max"}

# Path fragments that must never be converted. Matching is case-insensitive on
# the POSIX-style path so a Windows checkout cannot sneak NC-ND in via case.
FORBIDDEN_PATH_RE = re.compile(
    r"(jmmlu_nc_nd|igakuqa|nier|xfund|kaggle.?asap|riken.?saa)",
    re.IGNORECASE,
)


class LicenseError(SystemExit):
    """A forbidden corpus path was offered for conversion."""


def refuse_forbidden(path: Path) -> None:
    text = path.as_posix()
    if FORBIDDEN_PATH_RE.search(text):
        raise LicenseError(
            f"refusing {path}: matches the Education negative list "
            "(JMMLU_NC_ND / IgakuQA / NIER / XFUND / ASAP / RIKEN-SAA)"
        )


def _partial(correct: str) -> str:
    """A hedge that is not the full key — partial-credit band in the sheet builder."""
    stem = correct.strip()
    if len(stem) <= 4:
        return f"たぶん {stem}"
    cut = max(4, len(stem) // 2)
    return stem[:cut] + "..."


def _mc_prompt(question: str, choices: list[str]) -> str:
    letters = "ABCDEFGHIJ"
    lines = [question.strip(), ""]
    for i, c in enumerate(choices):
        lines.append(f"  {letters[i]}. {c}")
    return "\n".join(lines)


def row_from_choices(
    *,
    qid: str,
    question: str,
    choices: list[str],
    correct_idx: int,
) -> dict | None:
    cleaned = [str(c).strip() for c in choices if str(c).strip()]
    if len(cleaned) < 2 or not question.strip():
        return None
    if not (0 <= correct_idx < len(cleaned)):
        return None
    correct = cleaned[correct_idx]
    wrong = next((c for i, c in enumerate(cleaned) if i != correct_idx), None)
    if not wrong or wrong == correct:
        return None
    return {
        "id": qid,
        "prompt": _mc_prompt(question, cleaned),
        "correct": correct,
        "wrong": wrong,
        "partial": _partial(correct),
        "max": min(5, max(3, len(cleaned))),
    }


def parse_jmmlu_csv(path: Path) -> list[dict]:
    refuse_forbidden(path)
    text = path.read_text(encoding="utf-8-sig")
    reader = csv.reader(text.splitlines())
    rows: list[dict] = []
    for i, cells in enumerate(reader):
        if len(cells) < 6:
            continue
        question, *rest = cells
        if i == 0 and question.strip().lower() in {"question", "質問"}:
            continue
        choices = [c.strip() for c in rest[:4]]
        letter = rest[4].strip().upper()[:1]
        idx = "ABCD".find(letter)
        if idx < 0:
            continue
        qid = f"jmmlu-{path.stem}-{i:04d}"
        row = row_from_choices(
            qid=qid, question=question, choices=choices, correct_idx=idx
        )
        if row:
            rows.append(row)
    return rows


def parse_jcommonsenseqa(path: Path) -> list[dict]:
    refuse_forbidden(path)
    rows: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        obj = json.loads(line)
        choices = [obj.get(f"choice{i}", "") for i in range(5)]
        label = int(obj["label"])
        qid = f"jglue-jcqa-{obj.get('q_id', len(rows))}"
        row = row_from_choices(
            qid=qid,
            question=str(obj.get("question") or ""),
            choices=choices,
            correct_idx=label,
        )
        if row:
            rows.append(row)
    return rows


def collect_questions(raw_dir: Path) -> list[dict]:
    """Walk a fetched tree; skip anything on the negative list."""
    refuse_forbidden(raw_dir)
    out: list[dict] = []
    if not raw_dir.is_dir():
        return out
    for path in sorted(raw_dir.rglob("*")):
        if not path.is_file():
            continue
        try:
            refuse_forbidden(path)
        except LicenseError:
            continue
        if path.suffix.lower() == ".csv" and "JMMLU_NC_ND" not in path.as_posix():
            # Only the CC-BY-SA folder; a stray NC-ND csv is skipped above.
            if "JMMLU" in path.as_posix() or path.parent.name.lower() == "jmmlu":
                out.extend(parse_jmmlu_csv(path))
        elif path.suffix.lower() in {".json", ".jsonl"} and "jcommonsenseqa" in path.as_posix().lower():
            out.extend(parse_jcommonsenseqa(path))
    return out


def write_jsonl(rows: list[dict], dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("w", encoding="utf-8") as f:
        for r in rows:
            missing = REQUIRED - set(r)
            if missing:
                raise SystemExit(f"row {r.get('id')} missing {sorted(missing)}")
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
