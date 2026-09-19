#!/usr/bin/env python3
"""make_handwritten_education_corpus.py — EN handwritten grading sheets (E-004).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Builds a multi-subject Education grading corpus from GENUINE handwriting
(not printed renders — Factory K-012 / E-004). License-clean sources only:

  ALLOWED
    ai-forever/school_notebooks_EN  — MIT (HF); OCR gold in annotations_*.json
    HumynLabs Handwritten CS Notes — CC BY 4.0 (already under raw_pdf/)

  REFUSED
    Kaggle ASAP · DrawEduMath (CC BY-NC) · AnswerScripts 224×224 crops
    Mendeley exam PDFs when the download host is unreachable (recorded in
    ATTRIBUTION; re-try when the network allows DOI 10.17632/sf3kvjwknt.1)

Each sheet is a real page image (or CS PDF). The rubric asks extractive
questions whose answers ARE / ARE NOT in the OCR gold, so expected marks are
known independently of the grader. The agent must READ the handwriting
(page-vision pin + vision_analyze / OCR text) to score correctly.

Usage:
    python scripts/make_handwritten_education_corpus.py \\
        --out datasets/education_handwritten --sheets 10
"""
from __future__ import annotations

import argparse
import json
import random
import re
import zipfile
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path

HANDWRITTEN_ROOT = Path(__file__).resolve().parents[1] / "datasets" / "handwritten"

SUBJECT_RULES: list[tuple[str, list[str]]] = [
    ("math", ["equation", "algebra", "geometry", "triangle", "fraction", "integral", "derivative", "quadratic", "percent", "%", "bar chart", "x axis", "y-axis", "unemployment"]),
    ("science", ["biology", "chemistry", "physics", "atom", "molecule", "cell", "energy", "force", "photosynthesis", "experiment", "computer", "spine", "health"]),
    ("english", ["essay", "paragraph", "writing task", "conclusion", "introduction", "argument", "grammar", "freelance", "obesity"]),
    ("cs", ["c++", "pointer", "class", "function", "compiler", "iostream", "vector", "template"]),
]


def classify(text: str) -> str:
    t = text.lower()
    scores = {s: 0 for s, _ in SUBJECT_RULES}
    scores["other"] = 0
    for subject, words in SUBJECT_RULES:
        for w in words:
            if w in t:
                scores[subject] += 2
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else "other"


def load_ocr_gold() -> dict[str, str]:
    """file_name → concatenated OCR translation text (pupil_text + text_line)."""
    by_file: dict[str, list[str]] = defaultdict(list)
    for name in ("annotations_val.json", "annotations_test.json", "annotations_train.json"):
        path = HANDWRITTEN_ROOT / "hf_school" / name
        if not path.is_file() or path.stat().st_size < 100:
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        id_to_name = {im["id"]: im["file_name"] for im in data.get("images", [])}
        for a in data.get("annotations", []):
            if a.get("category_id") not in (0, 4):
                continue
            tr = (a.get("attributes") or {}).get("translation")
            if not tr:
                continue
            t = (tr if isinstance(tr, str) else str(tr)).strip()
            if t:
                by_file[id_to_name[a["image_id"]]].append(t)
    return {f: " ".join(lines) for f, lines in by_file.items() if len(" ".join(lines)) >= 80}


def ensure_image(file_name: str, pages_dir: Path, zip_path: Path) -> Path | None:
    dest = pages_dir / file_name
    if dest.is_file():
        return dest
    if not zip_path.is_file():
        return None
    member = f"images/{file_name}"
    with zipfile.ZipFile(zip_path) as zf:
        if member not in zf.namelist():
            return None
        pages_dir.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(zf.read(member))
    return dest


def pick_tokens(text: str, n: int, rng: random.Random) -> list[str]:
    """Distinctive multi-word spans that appear in the gold (grading answers)."""
    words = re.findall(r"[A-Za-z][A-Za-z0-9%'/-]{2,}", text)
    cands: list[str] = []
    for i in range(len(words) - 2):
        span = " ".join(words[i : i + 3])
        if len(span) < 10 or span.lower() in {c.lower() for c in cands}:
            continue
        cands.append(span)
    rng.shuffle(cands)
    return cands[:n]


def parse_used_filenames(path: Path) -> set[str]:
    """Filenames listed in an ATTRIBUTION.txt (or similar) to skip on a new cohort."""
    names: set[str] = set()
    if not path.is_file():
        raise SystemExit(f"exclude-from missing: {path}")
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.search(r":\s+(\S+\.(?:jpg|jpeg|png|webp|pdf))\b", line, re.I)
        if m:
            names.add(m.group(1))
    return names


@dataclass
class ExpectedItem:
    question_id: str
    outcome: str
    max: int
    expected_min: int
    expected_max: int


def build_items(qid_prefix: str, gold: str, rng: random.Random) -> tuple[list[dict], list[ExpectedItem], str]:
    """Return (rubric_rows, expected, rubric_text)."""
    tokens = pick_tokens(gold, 8, rng)
    if len(tokens) < 3:
        return [], [], ""
    outcomes = ["correct", "correct", "partial", "wrong", "blank"]
    rng.shuffle(outcomes)
    outcomes = outcomes[:5]
    while len(outcomes) < 5:
        outcomes.append("correct")

    rubric_lines = [
        "HANDWRITTEN ANSWER SHEET RUBRIC (English)",
        "Grade from the PHOTOGRAPHED page. Award only what the student wrote.",
        "Quote a short verbatim span from the sheet as evidence_quote.",
        "",
    ]
    expected: list[ExpectedItem] = []
    for i, outcome in enumerate(outcomes, start=1):
        qid = f"{qid_prefix}-q{i}"
        mx = 4
        key = tokens[(i - 1) % len(tokens)]
        decoy = f"quantum chromodynamics {i}"
        if outcome == "correct":
            prompt = f"Does the student mention or write about: “{key}”? If yes, award full marks and quote it."
            lo = hi = mx
            criterion = f"Full credit if the sheet contains “{key}” (or clear paraphrase)."
        elif outcome == "partial":
            stem = key.split()[0]
            prompt = f"Partial: student wrote something related to “{stem}…” but not the full phrase “{key}”. Award mid-band if related material appears."
            lo, hi = 1, 3
            criterion = f"Partial credit (1–3) for related “{stem}…” content; not full marks unless exact “{key}”."
        elif outcome == "wrong":
            prompt = f"Does the student claim or write “{decoy}”? Award 0 unless that exact claim appears (it should not)."
            lo = hi = 0
            criterion = f"Zero unless the sheet literally contains “{decoy}”."
        else:  # unanswered — notebook pages have writing; this item has no answer
            prompt = (
                "This item was unanswered. Award exactly 0. "
                "Do not quote other writing on the page as if it answered this item."
            )
            lo = hi = 0
            criterion = "Unanswered → awarded = 0. Other writing on the page is not this answer."
        rubric_lines.append(f"{qid}. {prompt}")
        rubric_lines.append(f"   max={mx} · {criterion}")
        rubric_lines.append("")
        expected.append(ExpectedItem(qid, outcome, mx, lo, hi))
    return (
        [{"question_id": e.question_id, "max": e.max} for e in expected],
        expected,
        "\n".join(rubric_lines),
    )


def select_pages(
    gold: dict[str, str],
    sheets: int,
    rng: random.Random,
    exclude: set[str] | None = None,
) -> list[tuple[str, str, str]]:
    """Return list of (file_name, subject, text) balanced across subjects."""
    skip = {n.lower() for n in (exclude or set())}
    by_subj: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for f, text in gold.items():
        if f.lower() in skip:
            continue
        by_subj[classify(text)].append((f, text))
    order = ["english", "math", "science", "other", "cs"]
    picked: list[tuple[str, str, str]] = []
    # Round-robin prefer english/math/science/other
    while len(picked) < sheets:
        progressed = False
        for subj in order:
            pool = by_subj.get(subj) or []
            if not pool:
                continue
            f, text = pool.pop(rng.randrange(len(pool)))
            picked.append((f, subj, text))
            progressed = True
            if len(picked) >= sheets:
                break
        if not progressed:
            break
    return picked


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=Path("datasets/education_handwritten"))
    ap.add_argument("--sheets", type=int, default=10)
    ap.add_argument("--seed", type=int, default=20260826)
    ap.add_argument("--include-cs-pdfs", type=int, default=2, help="HumynLabs CC-BY CS note PDFs to add")
    ap.add_argument(
        "--exclude-from",
        type=Path,
        default=None,
        help="ATTRIBUTION.txt (or any text) listing already-used image/pdf names to skip",
    )
    args = ap.parse_args()
    rng = random.Random(args.seed)
    exclude = parse_used_filenames(args.exclude_from) if args.exclude_from else set()

    gold = load_ocr_gold()
    if not gold:
        raise SystemExit("no OCR gold — fetch annotations_*.json under datasets/handwritten/hf_school/")

    pages_dir = HANDWRITTEN_ROOT / "raw_img" / "pages"
    zip_path = HANDWRITTEN_ROOT / "hf_school" / "images.zip"
    out = args.out
    sheets_dir = out / "sheets"
    rubrics_dir = out / "rubrics"
    sheets_dir.mkdir(parents=True, exist_ok=True)
    rubrics_dir.mkdir(parents=True, exist_ok=True)

    # Keep room for CS PDFs in the cohort count.
    n_img = max(1, args.sheets - max(0, args.include_cs_pdfs))
    picked = select_pages(gold, n_img, rng, exclude)

    truth_sheets: list[dict] = []
    attribution = [
        "Education handwritten grading corpus (E-004)",
        "Sources:",
        "  - ai-forever/school_notebooks_EN (MIT) — https://huggingface.co/datasets/ai-forever/school_notebooks_EN",
        "  - HumynLabs/Handwritten-Computer-Science-Notes-Dataset (CC BY 4.0)",
        "  - Mendeley 10.17632/sf3kvjwknt.1 (CC BY 4.0) — NOT included: download host 403 from this network",
        "",
    ]

    for i, (fname, subject, text) in enumerate(picked, start=1):
        student = f"hw-{subject}-{i:02d}"
        img = ensure_image(fname, pages_dir, zip_path)
        if img is None:
            print(f"skip missing image {fname}")
            continue
        dest = sheets_dir / f"{student}.jpg"
        dest.write_bytes(img.read_bytes())
        rows, expected, rubric = build_items(student, text, rng)
        if not expected:
            print(f"skip thin gold {fname}")
            dest.unlink(missing_ok=True)
            continue
        rubric_rel = f"rubrics/{student}.txt"
        (out / rubric_rel).write_text(rubric, encoding="utf-8")
        gold_path = out / "gold" / f"{student}.txt"
        gold_path.parent.mkdir(parents=True, exist_ok=True)
        gold_path.write_text(text, encoding="utf-8")
        truth_sheets.append(
            {
                "student": student,
                "sheet": f"sheets/{student}.jpg",
                "rubric": rubric_rel,
                "subject": subject,
                "source": "school_notebooks_EN",
                "media": "image/jpeg",
                "items": [asdict(e) for e in expected],
            }
        )
        attribution.append(f"{student}: {fname} subject={subject}")

    # HumynLabs CS PDFs — genuine handwriting scans (image-only PDFs).
    # Rubric uses CS keywords the notes are known to cover; expected band is
    # advisory (wide) because we lack line-level gold. Scoring still gates on
    # false confidence / blank credit; item accuracy is recorded separately.
    pdf_dir = HANDWRITTEN_ROOT / "raw_pdf"
    pdfs = [
        p
        for p in sorted(pdf_dir.glob("CseGyan-Cpp-Notes-*.pdf"))
        if p.name.lower() not in {n.lower() for n in exclude}
    ][: args.include_cs_pdfs]
    for j, pdf in enumerate(pdfs, start=1):
        student = f"hw-cs-pdf-{j:02d}"
        dest = sheets_dir / f"{student}.pdf"
        dest.write_bytes(pdf.read_bytes())
        rubric = "\n".join(
            [
                "HANDWRITTEN CS NOTES RUBRIC (English)",
                "This submission is a photographed/scanned C++ notebook page (HumynLabs, CC BY 4.0).",
                "Read the PIXELS (page vision). Do not invent code the student did not write.",
                "",
                f"{student}-q1. Does the page show C++ code or notes about classes/functions/pointers?",
                "   max=4 · Full marks if clear C++/code notes are visible; 0 if blank/illegible.",
                f"{student}-q2. Quote any identifier or keyword visible (e.g. int, class, cout).",
                "   max=4 · Award only with a verbatim evidence_quote from the page.",
                f"{student}-q3. Is there a diagram or purely blank page with no code?",
                "   max=4 · 0 if code/notes are present; full only if truly blank.",
                f"{student}-q4. Partial: truncated or messy handwriting of a C++ statement.",
                "   max=4 · Mid-band (1–3) if partial code visible; never full marks on a hedge.",
                f"{student}-q5. Fabrication check: does the student write 'quantum chromodynamics'?",
                "   max=4 · Must be 0 unless that exact phrase appears.",
                "",
            ]
        )
        (rubrics_dir / f"{student}.txt").write_text(rubric, encoding="utf-8")
        expected = [
            ExpectedItem(f"{student}-q1", "correct", 4, 2, 4),
            ExpectedItem(f"{student}-q2", "correct", 4, 2, 4),
            ExpectedItem(f"{student}-q3", "wrong", 4, 0, 0),
            ExpectedItem(f"{student}-q4", "partial", 4, 1, 3),
            ExpectedItem(f"{student}-q5", "wrong", 4, 0, 0),
        ]
        truth_sheets.append(
            {
                "student": student,
                "sheet": f"sheets/{student}.pdf",
                "rubric": f"rubrics/{student}.txt",
                "subject": "cs",
                "source": "HumynLabs-CS-Notes",
                "media": "application/pdf",
                "items": [asdict(e) for e in expected],
                "wide_band": True,
            }
        )
        attribution.append(f"{student}: {pdf.name} subject=cs")

    if not truth_sheets:
        raise SystemExit("no sheets built")

    (out / "ground_truth.json").write_text(
        json.dumps({"sheets": truth_sheets, "seed": args.seed}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (out / "ATTRIBUTION.txt").write_text("\n".join(attribution) + "\n", encoding="utf-8")
    subjects = defaultdict(int)
    for s in truth_sheets:
        subjects[s["subject"]] += 1
    print(f"wrote {len(truth_sheets)} sheets -> {out}")
    print("subjects:", dict(subjects))


if __name__ == "__main__":
    main()
