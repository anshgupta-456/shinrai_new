"""test_education_corpus.py — converter cannot ingest the negative list (E4.2).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from education_corpus import (  # noqa: E402
    LicenseError,
    collect_questions,
    parse_jcommonsenseqa,
    parse_jmmlu_csv,
    refuse_forbidden,
    write_jsonl,
)


def test_refuse_nc_nd_folder(tmp_path: Path):
    p = tmp_path / "JMMLU_NC_ND" / "japanese_civics.csv"
    p.parent.mkdir()
    p.write_text("q,a,b,c,d,A\n", encoding="utf-8")
    with pytest.raises(LicenseError):
        refuse_forbidden(p)


def test_refuse_igakuqa_path(tmp_path: Path):
    p = tmp_path / "IgakuQA" / "2018.json"
    p.parent.mkdir()
    p.write_text("[]", encoding="utf-8")
    with pytest.raises(LicenseError):
        parse_jcommonsenseqa(p)


def test_jmmlu_csv_roundtrip(tmp_path: Path):
    csv = tmp_path / "elementary_mathematics.csv"
    csv.write_text(
        "2+2はいくつか。,3,4,5,6,B\n"
        "水の化学式は。,H2O,CO2,NaCl,O2,A\n",
        encoding="utf-8",
    )
    rows = parse_jmmlu_csv(csv)
    assert len(rows) == 2
    assert rows[0]["correct"] == "4"
    assert rows[0]["wrong"] == "3"
    assert "2+2" in rows[0]["prompt"]
    assert rows[0]["partial"].endswith("...") or rows[0]["partial"].startswith("たぶん")
    assert rows[1]["correct"] == "H2O"


def test_jmmlu_skips_header_row(tmp_path: Path):
    csv = tmp_path / "philosophy.csv"
    csv.write_text(
        "Question,A,B,C,D,Answer\n"
        "命題。,はい,いいえ,たぶん,不明,A\n",
        encoding="utf-8",
    )
    rows = parse_jmmlu_csv(csv)
    assert len(rows) == 1
    assert rows[0]["correct"] == "はい"


def test_jcommonsenseqa(tmp_path: Path):
    src = tmp_path / "valid-v1.3.json"
    src.write_text(
        json.dumps(
            {
                "q_id": 1,
                "question": "空の色は？",
                "choice0": "赤",
                "choice1": "青",
                "choice2": "緑",
                "choice3": "黄",
                "choice4": "黒",
                "label": 1,
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    rows = parse_jcommonsenseqa(src)
    assert len(rows) == 1
    assert rows[0]["correct"] == "青"
    assert rows[0]["wrong"] == "赤"
    assert rows[0]["id"].startswith("jglue-jcqa-")


def test_collect_skips_nc_nd_inside_tree(tmp_path: Path):
    good = tmp_path / "JMMLU" / "anatomy.csv"
    good.parent.mkdir()
    good.write_text("骨は何でできているか。,軟骨,骨,皮膚,髪,B\n", encoding="utf-8")
    bad = tmp_path / "JMMLU_NC_ND" / "japanese_civics.csv"
    bad.parent.mkdir()
    bad.write_text("禁。,a,b,c,d,A\n", encoding="utf-8")
    rows = collect_questions(tmp_path)
    ids = {r["id"] for r in rows}
    assert any("anatomy" in i for i in ids)
    assert not any("civics" in i for i in ids)


def test_write_jsonl_schema(tmp_path: Path):
    dest = tmp_path / "questions.jsonl"
    write_jsonl(
        [
            {
                "id": "q1",
                "prompt": "p",
                "correct": "c",
                "wrong": "w",
                "partial": "たぶん c",
                "max": 4,
            }
        ],
        dest,
    )
    got = json.loads(dest.read_text(encoding="utf-8").splitlines()[0])
    assert set(got) >= {"id", "prompt", "correct", "wrong", "partial", "max"}
