"""status_taxonomy: every sample gets exactly one status, with the retrieval
failure split into INDEX_GAP / RETRIEVAL_MISS / RETRIEVAL_AMBIGUOUS and the
spec §0.5 priority order (pre-flight → infra → degraded → index/retrieval →
citation → generation → pass) honored."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from status_taxonomy import Status, classify_status, dup_signals, fileid_indexed_map


def _sig(**over):
    base = dict(
        error="", has_relevant=True, has_gold=True, relevant={"f1"},
        relevant_in_retrieved=True, hit_primary=1.0, answer_ok=True,
        has_citation=True, cite_hit=1.0,
    )
    base.update(over)
    return base


def _row(**over):
    base = dict(dense_used="True", rerank_used="True", question_id="q")
    base.update(over)
    return base


IDX = {"f1": True}  # f1 is indexed


# ── priority order ───────────────────────────────────────────────────────────
def test_pass():
    assert classify_status(_row(), _sig(), IDX, False) == Status.PASS


def test_degraded_preempts_even_a_correct_answer():
    # a lane fell back → the whole sample is flagged regardless of the answer
    assert classify_status(_row(rerank_used="False"), _sig(), IDX, False) == Status.GBRAIN_DEGRADED
    assert classify_status(_row(dense_used="False"), _sig(), IDX, False) == Status.GBRAIN_DEGRADED


def test_errors_map_before_everything():
    assert classify_status(_row(), _sig(error="chat:crash:boom"), IDX, False) == Status.SKIPPED
    assert classify_status(_row(), _sig(error="search:timeout after 900s"), IDX, False) == Status.GROUNDING_TIMEOUT
    assert classify_status(_row(), _sig(error="ocr engine unreachable"), IDX, False) == Status.OCR_ERROR
    assert classify_status(_row(), _sig(error="bad json schema"), IDX, False) == Status.JSON_SCHEMA_ERROR
    assert classify_status(_row(), _sig(error="search:fetch failed"), IDX, False) == Status.INFRA_ERROR


def test_no_ground_truth_is_skipped():
    assert classify_status(_row(), _sig(has_relevant=False, has_gold=False), IDX, False) == Status.SKIPPED


# ── the three-way retrieval split (the whole point of M0) ────────────────────
def test_index_gap_when_gold_never_indexed():
    sig = _sig(relevant_in_retrieved=False, relevant={"fX"})  # fX not in IDX
    assert classify_status(_row(), sig, IDX, False) == Status.INDEX_GAP


def test_retrieval_miss_when_indexed_but_not_retrieved_no_dupes():
    sig = _sig(relevant_in_retrieved=False, relevant={"f1"})  # f1 IS indexed
    assert classify_status(_row(), sig, IDX, dup=False) == Status.RETRIEVAL_MISS


def test_retrieval_ambiguous_when_indexed_missed_amid_dupes():
    sig = _sig(relevant_in_retrieved=False, relevant={"f1"})
    assert classify_status(_row(), sig, IDX, dup=True) == Status.RETRIEVAL_AMBIGUOUS


def test_retrieval_ambiguous_when_retrieved_below_primary_amid_dupes():
    sig = _sig(relevant_in_retrieved=True, hit_primary=0.0)
    assert classify_status(_row(), sig, IDX, dup=True) == Status.RETRIEVAL_AMBIGUOUS


# ── downstream answer/citation ───────────────────────────────────────────────
def test_citation_mismatch():
    sig = _sig(answer_ok=True, has_citation=True, cite_hit=0.0)
    assert classify_status(_row(), sig, IDX, False) == Status.CITATION_MISMATCH


def test_generation_wrong():
    sig = _sig(answer_ok=False, cite_hit=1.0)
    assert classify_status(_row(), sig, IDX, False) == Status.GENERATION_WRONG


# ── signal builders ──────────────────────────────────────────────────────────
def test_fileid_indexed_map():
    mm = {
        "docA": {"file_id": "fa", "status": "done", "chunks_indexed": 8},
        "docB": {"file_id": "fb", "status": "done", "chunks_indexed": 0},   # indexed 0 → gap
        "docC": {"file_id": "fc", "status": "failed", "chunks_indexed": 5}, # not done
    }
    idx = fileid_indexed_map(mm)
    assert idx == {"fa": True, "fb": False, "fc": False}


def test_dup_signals():
    debug = [
        # q1: two DISTINCT docs share the same chunk hash → ambiguous corpus
        {"question_id": "q1", "content_sha": "AAA", "document_id": "d1"},
        {"question_id": "q1", "content_sha": "AAA", "document_id": "d2"},
        # q2: same hash but same doc → NOT a cross-doc duplicate
        {"question_id": "q2", "content_sha": "BBB", "document_id": "d9"},
        {"question_id": "q2", "content_sha": "BBB", "document_id": "d9"},
        # q3: distinct hashes → no dup
        {"question_id": "q3", "content_sha": "C1", "document_id": "d1"},
        {"question_id": "q3", "content_sha": "C2", "document_id": "d2"},
    ]
    d = dup_signals(debug)
    assert d["q1"] is True and d["q2"] is False and d["q3"] is False


def _run_all() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failed = 0
    for t in tests:
        try:
            t()
            print(f"  PASS  {t.__name__}")
        except AssertionError as exc:
            failed += 1
            print(f"  FAIL  {t.__name__}: {exc}")
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(_run_all())
