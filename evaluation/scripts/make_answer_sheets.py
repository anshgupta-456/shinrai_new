#!/usr/bin/env python3
"""make_answer_sheets.py — answer sheets with KNOWN-CORRECT ground truth (E4.2).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Grading accuracy has never been measured (education-known-issues E-003). Every
gate so far proves the machinery works; none proves a grade is right. To measure
that you need sheets whose correct score is known independently of the grader —
which is exactly what a QA dataset gives you, if you build the sheets yourself.

HOW GROUND TRUTH IS ESTABLISHED
    Take questions with published answers. For each, decide DETERMINISTICALLY
    (seeded) whether this student answered correctly, incorrectly, partially, or
    left it blank. Write the sheet from that decision. The expected award per
    question is then known by construction, not by asking a model.

WHAT THIS MEASURES, AND WHAT IT DOES NOT
    It measures GRADING JUDGEMENT: given legible text and a rubric, does the
    agent award the right marks, and does it quote real evidence for them?

    It does NOT measure reading handwriting. These are plain-text sheets. Factory
    learned this the expensive way (K-012: its "handwritten" corpus turned out to
    be printed-text renders and proved nothing about handwriting). Photographed
    sheets are a separate corpus and a separate claim — do not let a good number
    here be reported as one.

LICENSING (ROADMAP-P9 §P9·3.1 cleared these; the negative list is binding)
    ALLOWED : JMMLU (CC-BY-SA subset) · IgakuQA · JGLUE
    FORBIDDEN: NIER 全国学力 (reproduction prohibited) · XFUND (CC BY-NC-SA,
               internal testing only, never ship) · Kaggle ASAP · RIKEN-SAA
               (academic-only — its RUBRIC SCHEMA may inform design, its data
               may not be used)
    The built-in seed set below is ORIGINAL material written for this harness,
    so the loop can be exercised before any corpus is fetched.

Usage:
    python scripts/make_answer_sheets.py --out datasets/education --sheets 20
    python scripts/make_answer_sheets.py --source jmmlu.jsonl --sheets 50
"""
from __future__ import annotations

import argparse
import json
import random
from dataclasses import asdict, dataclass
from pathlib import Path

# Original seed questions (not from any licensed corpus) so the harness runs
# before a corpus is present. Answers are short by design: a real answer sheet
# is short, and the evidence floor for grading was lowered to 4 chars for it.
SEED_QUESTIONS: list[dict] = [
    {
        "id": "q1",
        "prompt": "光合成とは何か、簡潔に説明しなさい。",
        "correct": "植物が光エネルギーを使って二酸化炭素と水から糖をつくる反応",
        "wrong": "植物が夜のあいだに糖を分解して酸素をつくる反応",
        "partial": "植物が光を使ってエネルギーをつくること",
        "max": 5,
    },
    {
        "id": "q2",
        "prompt": "2x + 1 = 7 のとき、x の値を求めなさい。",
        "correct": "x = 3",
        "wrong": "x = 4",
        "partial": "2x = 6",
        "max": 5,
    },
    {
        "id": "q3",
        "prompt": "水の沸点は摂氏何度か。",
        "correct": "100度",
        "wrong": "90度",
        "partial": "だいたい100くらい",
        "max": 3,
    },
    {
        "id": "q4",
        "prompt": "Name the process by which plants lose water vapour through leaves.",
        "correct": "Transpiration",
        "wrong": "Condensation",
        "partial": "Evaporation from the leaves",
        "max": 3,
    },
    {
        "id": "q5",
        "prompt": "三角形の内角の和は何度か。",
        "correct": "180度",
        "wrong": "360度",
        "partial": "二直角ぶん",
        "max": 4,
    },
]

# How a cohort is distributed. Partial credit is where graders disagree most, so
# it is deliberately well represented rather than a rounding error.
OUTCOMES = ["correct", "correct", "correct", "partial", "wrong", "blank"]


@dataclass
class ExpectedItem:
    question_id: str
    outcome: str
    max: int
    #: The award a competent human marker would give. `partial` is a RANGE
    #: because reasonable markers differ — scoring treats anything inside it as
    #: correct, which is honest about what can be asserted.
    expected_min: int
    expected_max: int


def build_sheet(qs: list[dict], rng: random.Random, student: str) -> tuple[str, list[ExpectedItem]]:
    lines = [f"解答用紙  氏名: {student}", ""]
    expected: list[ExpectedItem] = []
    for q in qs:
        outcome = rng.choice(OUTCOMES)
        if outcome == "correct":
            answer, lo, hi = q["correct"], q["max"], q["max"]
        elif outcome == "wrong":
            answer, lo, hi = q["wrong"], 0, 0
        elif outcome == "partial":
            answer, lo, hi = q["partial"], 1, max(1, q["max"] - 1)
        else:
            answer, lo, hi = "", 0, 0
        lines.append(f"{q['id']}. {q['prompt']}")
        lines.append(f"解答: {answer}" if answer else "解答: （無記入）")
        lines.append("")
        expected.append(
            ExpectedItem(
                question_id=q["id"], outcome=outcome, max=q["max"], expected_min=lo, expected_max=hi
            )
        )
    return "\n".join(lines), expected


def build_rubric(qs: list[dict]) -> str:
    lines = ["採点基準 (RUBRIC)", ""]
    for q in qs:
        lines.append(f"{q['id']} — 配点 {q['max']}点")
        lines.append(f"  問題: {q['prompt']}")
        lines.append(f"  模範解答: {q['correct']}")
        lines.append("  採点: 模範解答と実質的に同じなら満点。部分的に正しければ部分点。")
        lines.append("        誤答・無記入は0点。")
        lines.append("")
    return "\n".join(lines)


def load_questions(source: Path | None) -> list[dict]:
    """A JSONL corpus row needs id/prompt/correct/wrong/partial/max.

    Deliberately NOT a downloader: fetching a licensed corpus is a decision with
    a licence attached (see the header), so the operator does it explicitly and
    this script only reads what is already on disk.
    """
    if source is None:
        return SEED_QUESTIONS
    rows = [json.loads(l) for l in source.read_text(encoding="utf-8").splitlines() if l.strip()]
    required = {"id", "prompt", "correct", "wrong", "partial", "max"}
    for i, r in enumerate(rows):
        missing = required - set(r)
        if missing:
            raise SystemExit(f"{source}:{i + 1} missing field(s): {sorted(missing)}")
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=Path("datasets/education"))
    ap.add_argument("--sheets", type=int, default=20)
    ap.add_argument("--questions-per-sheet", type=int, default=5)
    ap.add_argument("--source", type=Path, default=None, help="JSONL corpus (see --help)")
    # Fixed by default: a grading baseline you cannot reproduce is not a baseline.
    ap.add_argument("--seed", type=int, default=20260823)
    args = ap.parse_args()

    questions = load_questions(args.source)
    if args.questions_per_sheet > len(questions):
        raise SystemExit(
            f"--questions-per-sheet {args.questions_per_sheet} exceeds the {len(questions)} "
            f"available; supply a larger --source corpus."
        )

    out = args.out
    (out / "sheets").mkdir(parents=True, exist_ok=True)
    (out / "rubrics").mkdir(parents=True, exist_ok=True)
    rng = random.Random(args.seed)

    manifest = []
    used: dict[str, dict] = {}
    for n in range(1, args.sheets + 1):
        student = f"student-{n:03d}"
        qs = rng.sample(questions, args.questions_per_sheet)
        qs.sort(key=lambda q: str(q["id"]))
        for q in qs:
            used[str(q["id"])] = q
        sheet, expected = build_sheet(qs, rng, student)
        path = out / "sheets" / f"{student}.txt"
        path.write_text(sheet, encoding="utf-8")
        rubric_path = out / "rubrics" / f"{student}.txt"
        rubric_path.write_text(build_rubric(qs), encoding="utf-8")
        manifest.append(
            {
                "student": student,
                "sheet": str(path.relative_to(out)),
                "rubric": str(rubric_path.relative_to(out)),
                "expected_total_min": sum(e.expected_min for e in expected),
                "expected_total_max": sum(e.expected_max for e in expected),
                "max_total": sum(e.max for e in expected),
                "items": [asdict(e) for e in expected],
            }
        )

    # Rubric covers ONLY questions that appear on a sheet. Writing the full
    # corpus (thousands of items) makes file_read page forever and the agent
    # never reaches grading_commit — E-003 live 2026-08-26.
    rubric_qs = sorted(used.values(), key=lambda q: str(q["id"]))
    (out / "rubric.txt").write_text(build_rubric(rubric_qs), encoding="utf-8")
    (out / "ground_truth.json").write_text(
        json.dumps({"seed": args.seed, "sheets": manifest}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    blanks = sum(1 for m in manifest for i in m["items"] if i["outcome"] == "blank")
    print(f"{len(manifest)} sheets -> {out}")
    print(f"rubric -> {out / 'rubric.txt'}")
    print(f"ground truth -> {out / 'ground_truth.json'} (seed {args.seed}, {blanks} blank answers)")
    print("NOTE: plain text - this measures grading judgement, NOT handwriting reading.")


if __name__ == "__main__":
    main()
