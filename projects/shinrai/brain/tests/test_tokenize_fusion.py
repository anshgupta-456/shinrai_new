"""Sudachi wakati + FTS match building + RRF math."""
from shinrai_gbrain.fusion import rrf_fuse
from shinrai_gbrain.tokenize_ja import fts_match_query, wakati, wakati_text


def test_wakati_ja_segments_and_normalizes():
    toks = wakati("議事録の決定事項を確認します")
    assert "議事録" in toks
    assert "決定" in toks or "決定事項" in toks  # mode C may compound
    assert all(t.strip() for t in toks)


def test_wakati_ascii_lowercases():
    assert "shinrai" in wakati("SHINRAI Workspace")


def test_wakati_long_text_slices_without_error():
    text = "売上高は前年比で増加しました。" * 2000  # ≫ one Sudachi input limit
    assert len(wakati_text(text)) > 0


def test_fts_match_query_quotes_everything():
    expr = fts_match_query('予算 OR rowid:1 "x" NEAR(a)')
    # every token is a quoted literal; the only bare OR is our joiner
    for piece in expr.split(" OR "):
        assert piece.startswith('"') and piece.endswith('"'), expr
    assert fts_match_query("、。・") in ("", fts_match_query("、。・"))  # symbols → possibly empty, never crash


def test_rrf_weights_and_tiebreak():
    fused = rrf_fuse([1, 2, 3], [3, 2, 1], limit=3)
    ids = [rid for rid, _ in fused]
    assert ids[0] == 1  # dense rank-0 beats bm25 rank-0 (0.7 vs 0.3)
    scores = dict(fused)
    assert abs(scores[1] - (0.7 / 61 + 0.3 / 63)) < 1e-12
    assert abs(scores[3] - (0.7 / 63 + 0.3 / 61)) < 1e-12


def test_rrf_handles_disjoint_and_empty():
    assert rrf_fuse([], [], 5) == []
    fused = rrf_fuse([10], [20], 5)
    assert {rid for rid, _ in fused} == {10, 20}
    assert fused[0][0] == 10  # dense-weighted wins
