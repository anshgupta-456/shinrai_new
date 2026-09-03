"""The raw model bytes survive, every attempt, and recording can never hurt the job.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Pinned here, because each is a way this could quietly stop being true:

* unbound sink → a plain parse, no file, no event (eval harnesses, FACTORY_TRACE=0);
* the bracket bug's exact shape is recorded WITH the rule that fixed it;
* an unparseable answer is still recorded, and the caller still sees the exception;
* identical retries share one blob but each attempt keeps its own event and seed;
* attempt 0 is recorded with NO seed, because none was sent;
* Japanese survives the round trip byte-for-byte;
* an oversize answer keeps its head and says it was cut;
* a broken sink is swallowed — the parse result is unchanged and nothing raises.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import extraction_record as xr
from factory_kernel.trace_store import read_events

BROKEN = '{"units":"mm","entities":[{"id":"plate","kind":"rect","width":495,"height":660 ]}'
CLEAN = '{"units":"mm","entities":[]}'


def _blobs(job_dir: Path) -> list[Path]:
    root = job_dir / "trace" / xr.EXTRACTIONS_DIR
    return sorted(root.glob("*.json")) if root.is_dir() else []


def _extraction_events(job_dir: Path) -> list[dict]:
    return [e for e in read_events(job_dir) if e.get("type") == "extraction"]


def test_unbound_sink_is_a_plain_parse(tmp_path: Path) -> None:
    assert xr.bound_sink() is None
    data = xr.parse_model_json_recorded(BROKEN, lane="one_shot_vlm")
    assert data["entities"][0]["width"] == 495
    assert not (tmp_path / "trace").exists()


def test_the_bracket_bug_is_recorded_with_the_rule_that_fixed_it(tmp_path: Path) -> None:
    with xr.recording(tmp_path):
        data = xr.parse_model_json_recorded(
            BROKEN, lane="qwen9b", model="qwen35-9b-vision", finish_reason="stop"
        )
    assert data["entities"][0]["height"] == 660
    blobs = _blobs(tmp_path)
    assert len(blobs) == 1
    blob = json.loads(blobs[0].read_text(encoding="utf-8"))
    assert blob["raw"] == BROKEN, "the raw bytes must be kept verbatim"
    assert blob["repair_stages"] == ["fix_brackets"]
    assert blob["repaired"] is not None and blob["repaired"] != BROKEN
    assert blob["parsed"] == data
    assert blob["parse_error"] is None
    assert blobs[0].stem == xr.raw_sha256(BROKEN)
    (event,) = _extraction_events(tmp_path)
    assert event["lane"] == "qwen9b"
    assert event["model"] == "qwen35-9b-vision"
    assert event["parse_ok"] is True
    assert event["repair_stages"] == ["fix_brackets"]
    assert event["raw_sha256"] == blobs[0].stem


def test_an_unparseable_answer_is_recorded_and_the_error_still_propagates(tmp_path: Path) -> None:
    with xr.recording(tmp_path), pytest.raises(Exception):
        xr.parse_model_json_recorded("I cannot see a drawing.", lane="ernie")
    (blob_path,) = _blobs(tmp_path)
    blob = json.loads(blob_path.read_text(encoding="utf-8"))
    assert blob["raw"] == "I cannot see a drawing."
    assert blob["parsed"] is None
    assert blob["parse_error"]
    (event,) = _extraction_events(tmp_path)
    assert event["parse_ok"] is False
    assert event["parse_error"] == blob["parse_error"]


def test_a_non_object_answer_is_recorded_as_a_parse_error(tmp_path: Path) -> None:
    with xr.recording(tmp_path), pytest.raises(ValueError):
        xr.parse_model_json_recorded("[1, 2, 3]", lane="genie")
    (event,) = _extraction_events(tmp_path)
    assert event["parse_ok"] is False
    assert "not a JSON object" in event["parse_error"]


def test_identical_retries_share_one_blob_but_keep_their_own_attempts(tmp_path: Path) -> None:
    """The measured bug: the same byte on three retries with three seeds. One blob is
    the honest record of the bytes; three events are the honest record of the tries."""
    with xr.recording(tmp_path):
        for attempt in range(3):
            xr.parse_model_json_recorded(
                BROKEN, lane="qwen9b", attempt=attempt,
                seed=None if attempt == 0 else 1000 + attempt,
            )
    assert len(_blobs(tmp_path)) == 1
    events = _extraction_events(tmp_path)
    assert [e["attempt"] for e in events] == [0, 1, 2]
    assert [e["seed"] for e in events] == [None, 1001, 1002]


def test_a_caller_that_sends_no_seed_is_recorded_with_none(tmp_path: Path) -> None:
    """The record says what was SENT and never invents a seed. (The Qwen9B lane now
    seeds every attempt, attempt 0 included — measured 2026-09-04, an unseeded first
    attempt made no two passes over one drawing comparable; lanes that still send
    none are recorded with none.)"""
    with xr.recording(tmp_path):
        xr.parse_model_json_recorded(CLEAN, lane="one_shot_vlm", attempt=0)
    (event,) = _extraction_events(tmp_path)
    assert event["seed"] is None


def test_japanese_survives_the_round_trip(tmp_path: Path) -> None:
    raw = '{"units":"mm","entities":[],"annotations":["材料 SPHC 3.2t 数量3枚 坪井電機工業"]}'
    with xr.recording(tmp_path):
        xr.parse_model_json_recorded(raw, lane="one_shot_vlm")
    (blob_path,) = _blobs(tmp_path)
    blob = json.loads(blob_path.read_text(encoding="utf-8"))
    assert blob["raw"] == raw
    assert "坪井電機工業" in blob_path.read_text(encoding="utf-8")


def test_an_oversize_answer_keeps_its_head_and_says_so(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(xr, "MAX_RAW_CHARS", 64)
    raw = '{"units":"mm","entities":[],"note":"' + "x" * 200 + '"}'
    with xr.recording(tmp_path):
        xr.parse_model_json_recorded(raw, lane="one_shot_vlm")
    (blob_path,) = _blobs(tmp_path)
    blob = json.loads(blob_path.read_text(encoding="utf-8"))
    assert blob["truncated"] is True
    assert blob["raw_chars"] == len(raw)
    assert len(blob["raw"]) == 64
    assert blob["raw_sha256"] == xr.raw_sha256(raw), "the hash is of the whole answer"
    (event,) = _extraction_events(tmp_path)
    assert event["truncated"] is True


def test_a_broken_sink_never_reaches_the_caller(tmp_path: Path) -> None:
    """Bind the sink to a FILE so every directory operation under it fails."""
    not_a_dir = tmp_path / "job"
    not_a_dir.write_text("I am a file", encoding="utf-8")
    with xr.recording(not_a_dir):
        data = xr.parse_model_json_recorded(BROKEN, lane="qwen9b")
    assert data["entities"][0]["width"] == 495


def test_the_sink_is_scoped_to_the_block(tmp_path: Path) -> None:
    with xr.recording(tmp_path):
        assert xr.bound_sink() == tmp_path
    assert xr.bound_sink() is None


def test_multipass_passes_are_told_apart(tmp_path: Path) -> None:
    with xr.recording(tmp_path):
        for name in ("views", "geometry", "dimensions", "handwriting"):
            xr.parse_model_json_recorded(CLEAN, lane="eud_multipass", pass_name=name)
    assert [e["pass"] for e in _extraction_events(tmp_path)] == [
        "views", "geometry", "dimensions", "handwriting"
    ]
