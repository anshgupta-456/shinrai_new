#!/usr/bin/env python3
"""fetch_education_corpora.py — download the E4.2 allowed corpora only.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Fetches:
  * nlp-waseda/JMMLU  (GitHub zip) — keeps folder JMMLU/*.csv, deletes JMMLU_NC_ND
  * yahoojapan/JGLUE JCommonsenseQA valid-v1.3.json (CC BY-SA 4.0)

Does NOT fetch IgakuQA. The repo has no license file; items are MHLW 医師国家試験.
Roadmap P9·3.1 named it; the testdata gate still requires a verified line, which
this source does not have.

Usage:
    python scripts/fetch_education_corpora.py
    python scripts/fetch_education_corpora.py --out datasets/education
"""
from __future__ import annotations

import argparse
import io
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from education_corpus import (  # noqa: E402
    LicenseError,
    collect_questions,
    refuse_forbidden,
    write_jsonl,
)

JMMLU_ZIP = "https://github.com/nlp-waseda/JMMLU/archive/refs/heads/main.zip"
JGLUE_JCQA = (
    "https://raw.githubusercontent.com/yahoojapan/JGLUE/main/"
    "datasets/jcommonsenseqa-v1.3/valid-v1.3.json"
)

# Hard refuse: no flag can turn IgakuQA on. Operator must not "just this once".
BLOCKED_FLAGS = ("igakuqa", "nier", "xfund", "asap", "riken")


def _get(url: str, timeout: int = 120) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "SHINRAI-education-eval/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - pinned URLs
        return r.read()


def fetch_jmmlu(raw: Path) -> Path:
    dest = raw / "JMMLU"
    if dest.is_dir() and any(dest.glob("*.csv")):
        print(f"JMMLU already present -> {dest}")
        return dest
    print("fetching nlp-waseda/JMMLU zip (CC BY-SA 4.0 folder only)...")
    blob = _get(JMMLU_ZIP)
    tmp = raw / "_jmmlu_unpack"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        for info in z.infolist():
            name = info.filename.replace("\\", "/")
            if "JMMLU_NC_ND" in name:
                continue
            # Keep only …/JMMLU/*.csv (the CC-BY-SA subject files).
            parts = name.split("/")
            if "JMMLU" not in parts:
                continue
            idx = parts.index("JMMLU")
            rest = parts[idx + 1 :]
            if len(rest) != 1 or not rest[0].endswith(".csv"):
                continue
            target = dest / rest[0]
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, target.open("wb") as out:
                out.write(src.read())
    shutil.rmtree(tmp, ignore_errors=True)
    n = len(list(dest.glob("*.csv")))
    print(f"JMMLU CC-BY-SA csvs: {n} -> {dest}")
    if n < 40:
        raise SystemExit(f"JMMLU extract too small ({n} csvs) — zip layout changed?")
    return dest


def fetch_jglue(raw: Path) -> Path:
    dest = raw / "jcommonsenseqa-v1.3" / "valid-v1.3.json"
    if dest.is_file() and dest.stat().st_size > 1000:
        print(f"JCommonsenseQA already present -> {dest}")
        return dest
    print("fetching yahoojapan/JGLUE JCommonsenseQA valid-v1.3 (CC BY-SA 4.0)...")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(_get(JGLUE_JCQA))
    print(f"JCommonsenseQA -> {dest} ({dest.stat().st_size} bytes)")
    return dest


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=Path("datasets/education"))
    args = ap.parse_args()
    for a in sys.argv[1:]:
        low = a.lower()
        if any(b in low for b in BLOCKED_FLAGS):
            raise LicenseError(f"refusing argument {a!r}: Education negative list")

    out = args.out
    raw = out / "raw"
    refuse_forbidden(raw)
    raw.mkdir(parents=True, exist_ok=True)
    fetch_jmmlu(raw)
    fetch_jglue(raw)

    rows = collect_questions(raw)
    jsonl = out / "questions.jsonl"
    write_jsonl(rows, jsonl)
    print(f"{len(rows)} questions -> {jsonl}")
    print("IgakuQA was NOT fetched (no verified license).")
    print("Next: python scripts/make_answer_sheets.py --source datasets/education/questions.jsonl")


if __name__ == "__main__":
    main()
