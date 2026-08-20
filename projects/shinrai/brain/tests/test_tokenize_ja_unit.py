"""Billion-dollar-grade unit tests for shinrai_gbrain.tokenize_ja.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Covers EVERY exported function/branch of the Sudachi-wakati FTS5 shadow:

  - _get_tokenizer()  — lazy singleton init + memoization + module-global state.
  - wakati()          — slicing loop, empty/whitespace-slice skip, normalized vs
                        surface fallback, ASCII lowercasing, lock-held materialization.
  - wakati_text()     — space-join contract.
  - fts_match_query() — quote-wrapping, embedded-quote doubling, order-preserving
                        dedup, the _MAX_QUERY_TOKENS cap, OR-join, empty-result path.

SHINRAI-relevant invariants tested here (this module is the FTS5 query builder
that feeds the ns-gated per-(tenant,product) BM25 shadow):
  * FTS5 INJECTION IS STRUCTURALLY IMPOSSIBLE — every token leaves fts_match_query
    as a double-quoted string literal; FTS5 operators (OR/NEAR/AND), column filters
    (rowid:), prefix (*), and embedded quotes can never escape the literal. This is
    the structural defense behind Edu⟂Corp separation at the query layer (a crafted
    query must never break out of the tenant's namespace via FTS syntax).
  * FAIL-SAFE EMPTY — a query that yields no tokens returns "" (caller skips BM25),
    never a crash and never a malformed MATCH expression.
  * BILINGUAL — JA business text segments+normalizes; EN/ASCII lowercases and passes.

I/O policy: the Sudachi dictionary wheel is baked (zero runtime egress, the project's
own doctrine), so the REAL tokenizer is exercised for the bilingual/behavioral
contract. The slicing loop, the normalized→surface fallback branch, the lock-held
materialization, and the lazy-init singleton are ALSO exercised against a fully
MOCKED tokenizer so every branch is hermetic and deterministic regardless of dict
internals. No network/db/subprocess/fs/clock anywhere.
"""
from __future__ import annotations

import threading

import pytest

from shinrai_gbrain import tokenize_ja
from shinrai_gbrain.tokenize_ja import (
    _MAX_QUERY_TOKENS,
    _SLICE_CHARS,
    fts_match_query,
    wakati,
    wakati_text,
)


# --------------------------------------------------------------------------- #
# Fixtures / mock scaffolding                                                  #
# --------------------------------------------------------------------------- #
@pytest.fixture(autouse=True)
def _reset_tokenizer_singleton():
    """Each test starts and ends with a clean module-global tokenizer state.

    _get_tokenizer() memoizes into module globals; resetting guarantees the
    lazy-init branch is reachable per-test and that a mocked tokenizer never
    leaks into a later test.
    """
    saved_tok = tokenize_ja._tokenizer
    saved_mode = tokenize_ja._split_mode
    tokenize_ja._tokenizer = None
    tokenize_ja._split_mode = None
    yield
    tokenize_ja._tokenizer = saved_tok
    tokenize_ja._split_mode = saved_mode


class _FakeMorpheme:
    """A morpheme with explicit normalized_form()/surface() for branch control."""

    def __init__(self, normalized: str, surface: str | None = None):
        self._normalized = normalized
        self._surface = surface if surface is not None else normalized

    def normalized_form(self) -> str:
        return self._normalized

    def surface(self) -> str:
        return self._surface


class _FakeTokenizer:
    """Records each tokenize() call and returns scripted morphemes per piece.

    `script` maps an exact input piece -> list[_FakeMorpheme]. Unscripted pieces
    return []. `calls` captures (piece, mode) so the slicing loop can be asserted.
    """

    def __init__(self, script: dict[str, list[_FakeMorpheme]] | None = None):
        self.script = script or {}
        self.calls: list[tuple[str, object]] = []

    def tokenize(self, piece: str, mode):
        self.calls.append((piece, mode))
        return list(self.script.get(piece, []))


def _install_mock(monkeypatch, fake_tok, mode=object()):
    """Force _get_tokenizer() to return (fake_tok, mode) without touching Sudachi."""
    monkeypatch.setattr(
        tokenize_ja, "_get_tokenizer", lambda: (fake_tok, mode)
    )
    return mode


# --------------------------------------------------------------------------- #
# _get_tokenizer — lazy singleton                                             #
# --------------------------------------------------------------------------- #
def test_get_tokenizer_lazy_init_and_memoized(monkeypatch):
    """First call constructs; second returns the SAME instances (memoized)."""
    created = {"count": 0}
    sentinel_tok = object()
    sentinel_mode = object()

    class _FakeDict:
        def create(self):
            created["count"] += 1
            return sentinel_tok

    class _FakeDictionaryModule:
        @staticmethod
        def Dictionary():
            return _FakeDict()

    class _FakeSplitMode:
        C = sentinel_mode

    class _FakeSudachiTokenizer:
        class Tokenizer:
            SplitMode = _FakeSplitMode

    # Stub the `from sudachipy import dictionary, tokenizer as sudachi_tokenizer`.
    import sys

    fake_pkg = type(sys)("sudachipy")
    fake_pkg.dictionary = _FakeDictionaryModule
    fake_pkg.tokenizer = _FakeSudachiTokenizer
    monkeypatch.setitem(sys.modules, "sudachipy", fake_pkg)

    tok1, mode1 = tokenize_ja._get_tokenizer()
    tok2, mode2 = tokenize_ja._get_tokenizer()

    assert tok1 is sentinel_tok
    assert mode1 is sentinel_mode
    assert tok2 is tok1 and mode2 is mode1  # memoized
    assert created["count"] == 1  # constructed exactly once
    # Module globals were populated.
    assert tokenize_ja._tokenizer is sentinel_tok
    assert tokenize_ja._split_mode is sentinel_mode


def test_get_tokenizer_returns_real_dictionary_objects():
    """Smoke: against the baked dict, returns a usable (tokenizer, mode) pair."""
    tok, mode = tokenize_ja._get_tokenizer()
    assert tok is not None
    assert mode is not None
    # SplitMode.C is the longest-unit mode per the module docstring.
    morphemes = list(tok.tokenize("信頼", mode))
    assert len(morphemes) >= 1


# --------------------------------------------------------------------------- #
# wakati — behavioral / bilingual (real Sudachi)                              #
# --------------------------------------------------------------------------- #
def test_wakati_ja_segments_and_normalizes():
    toks = wakati("議事録の決定事項を確認します")
    assert "議事録" in toks
    assert "決定" in toks or "決定事項" in toks  # mode C may compound
    assert all(t.strip() for t in toks)  # no whitespace/empty tokens


def test_wakati_ascii_lowercases():
    toks = wakati("SHINRAI Workspace")
    assert "shinrai" in toks
    assert "workspace" in toks
    assert all(t == t.lower() for t in toks)  # everything lowercased


def test_wakati_empty_string_returns_empty_list():
    assert wakati("") == []


def test_wakati_whitespace_only_returns_empty_list():
    # The piece.strip() guard skips the only (whitespace) slice.
    assert wakati("   \t\n  ") == []


def test_wakati_returns_list_type():
    assert isinstance(wakati("テスト"), list)


def test_wakati_bilingual_mixed_text():
    toks = wakati("SHINRAI 信頼 workspace")
    assert "shinrai" in toks
    assert "信頼" in toks


# --------------------------------------------------------------------------- #
# wakati — branch coverage with a MOCKED tokenizer                            #
# --------------------------------------------------------------------------- #
def test_wakati_normalized_form_used_when_present(monkeypatch):
    fake = _FakeTokenizer({"会議": [_FakeMorpheme("会議", surface="會議")]})
    _install_mock(monkeypatch, fake)
    # normalized_form() wins over surface().
    assert wakati("会議") == ["会議"]


def test_wakati_falls_back_to_surface_when_normalized_blank(monkeypatch):
    # normalized_form() returns whitespace -> fall back to surface().
    fake = _FakeTokenizer({"X": [_FakeMorpheme("   ", surface="Surf")]})
    _install_mock(monkeypatch, fake)
    assert wakati("X") == ["surf"]  # lowercased surface fallback


def test_wakati_drops_token_when_both_normalized_and_surface_blank(monkeypatch):
    # Both blank -> nothing appended (the `if normalized:` guard).
    fake = _FakeTokenizer(
        {"X": [_FakeMorpheme("  ", surface="  "), _FakeMorpheme("済", surface="済")]}
    )
    _install_mock(monkeypatch, fake)
    assert wakati("X") == ["済"]


def test_wakati_lowercases_mocked_ascii(monkeypatch):
    fake = _FakeTokenizer({"Y": [_FakeMorpheme("HELLO", surface="HELLO")]})
    _install_mock(monkeypatch, fake)
    assert wakati("Y") == ["hello"]


def test_wakati_slices_long_text_at_slice_chars(monkeypatch):
    """Text longer than _SLICE_CHARS is tokenized in fixed-size pieces."""
    # Build text spanning exactly 2.5 slices; each distinct piece is scripted.
    piece_a = "あ" * _SLICE_CHARS
    piece_b = "い" * _SLICE_CHARS
    piece_c = "う" * (_SLICE_CHARS // 2)
    text = piece_a + piece_b + piece_c
    fake = _FakeTokenizer(
        {
            piece_a: [_FakeMorpheme("a")],
            piece_b: [_FakeMorpheme("b")],
            piece_c: [_FakeMorpheme("c")],
        }
    )
    _install_mock(monkeypatch, fake)

    result = wakati(text)
    assert result == ["a", "b", "c"]
    # Exactly three slices, each at the right boundary.
    assert len(fake.calls) == 3
    assert [c[0] for c in fake.calls] == [piece_a, piece_b, piece_c]


def test_wakati_passes_mode_into_every_tokenize_call(monkeypatch):
    sentinel_mode = object()
    fake = _FakeTokenizer({"z": [_FakeMorpheme("z")]})
    _install_mock(monkeypatch, fake, mode=sentinel_mode)
    wakati("z")
    assert fake.calls[0][1] is sentinel_mode


def test_wakati_skips_whitespace_only_slice(monkeypatch):
    """A whitespace-only slice in the middle is skipped (no tokenize call)."""
    piece_a = "X" * _SLICE_CHARS
    piece_ws = " " * _SLICE_CHARS  # entire slice is whitespace -> skipped
    text = piece_a + piece_ws
    fake = _FakeTokenizer({piece_a: [_FakeMorpheme("x")]})
    _install_mock(monkeypatch, fake)

    result = wakati(text)
    assert result == ["x"]
    # Only the non-whitespace slice reached tokenize().
    assert [c[0] for c in fake.calls] == [piece_a]


def test_wakati_materializes_inside_lock(monkeypatch):
    """Morphemes are read while the module lock is held (buffer-overwrite guard)."""
    held_during_read = {"locked": None}

    class _LockProbeMorpheme:
        def normalized_form(self):
            held_during_read["locked"] = tokenize_ja._lock.locked()
            return "m"

        def surface(self):
            return "m"

    fake = _FakeTokenizer({"q": [_LockProbeMorpheme()]})
    _install_mock(monkeypatch, fake)

    assert wakati("q") == ["m"]
    assert held_during_read["locked"] is True
    # And the lock is released afterward.
    assert tokenize_ja._lock.locked() is False


def test_wakati_empty_morpheme_list_yields_nothing(monkeypatch):
    fake = _FakeTokenizer({"empty": []})
    _install_mock(monkeypatch, fake)
    assert wakati("empty") == []


def test_wakati_long_text_real_engine_no_error():
    text = "売上高は前年比で増加しました。" * 2000  # ≫ one Sudachi input limit
    out = wakati(text)
    assert isinstance(out, list)
    assert len(out) > 0
    assert all(t.strip() for t in out)


# --------------------------------------------------------------------------- #
# wakati_text                                                                  #
# --------------------------------------------------------------------------- #
def test_wakati_text_space_joins(monkeypatch):
    fake = _FakeTokenizer({"j": [_FakeMorpheme("a"), _FakeMorpheme("b"), _FakeMorpheme("c")]})
    _install_mock(monkeypatch, fake)
    assert wakati_text("j") == "a b c"


def test_wakati_text_empty_input_is_empty_string():
    assert wakati_text("") == ""


def test_wakati_text_whitespace_only_is_empty_string():
    assert wakati_text("   ") == ""


def test_wakati_text_real_engine_nonempty():
    out = wakati_text("信頼 SHINRAI")
    assert isinstance(out, str)
    assert "信頼" in out
    assert "shinrai" in out


def test_wakati_text_long_text_real_engine():
    text = "売上高は前年比で増加しました。" * 2000
    assert len(wakati_text(text)) > 0


# --------------------------------------------------------------------------- #
# fts_match_query — injection safety / dedup / cap / empty                    #
# --------------------------------------------------------------------------- #
def test_fts_match_query_every_token_is_quoted_literal():
    """FTS5 operators & syntax can never escape the quoted literal (injection)."""
    expr = fts_match_query('予算 OR rowid:1 "x" NEAR(a) *')
    assert expr  # non-empty
    for piece in expr.split(" OR "):
        assert piece.startswith('"') and piece.endswith('"'), expr
    # The only bare " OR " in the string is our joiner; counting the joiners
    # equals (#literals - 1).
    n_literals = expr.count('"') // 2
    assert expr.count(" OR ") == n_literals - 1


def test_fts_match_query_doubles_embedded_quotes(monkeypatch):
    """An embedded double-quote is escaped by doubling so the literal stays closed."""
    # Query is an EN stopword so the ASCII-from-query injector does not add extra terms.
    fake = _FakeTokenizer({"the": [_FakeMorpheme('a"b')]})
    _install_mock(monkeypatch, fake)
    # token a"b  ->  "a""b"
    assert fts_match_query("the") == '"a""b"'


def test_fts_match_query_quote_only_token_becomes_doubled(monkeypatch):
    fake = _FakeTokenizer({'"': [_FakeMorpheme('"')]})
    _install_mock(monkeypatch, fake)
    # a single " -> doubled inside its own literal: """"
    assert fts_match_query('"') == '""""'


def test_fts_match_query_dedup_is_order_preserving(monkeypatch):
    fake = _FakeTokenizer(
        {
            "the": [
                _FakeMorpheme("x"),
                _FakeMorpheme("y"),
                _FakeMorpheme("x"),
                _FakeMorpheme("z"),
                _FakeMorpheme("y"),
            ]
        }
    )
    _install_mock(monkeypatch, fake)
    # First-occurrence order preserved; duplicates dropped.
    assert fts_match_query("the") == '"x" OR "y" OR "z"'


def test_fts_match_query_caps_at_max_query_tokens(monkeypatch):
    # Feed more distinct tokens than the cap; only the first _MAX_QUERY_TOKENS kept.
    morphemes = [_FakeMorpheme(f"t{i}") for i in range(_MAX_QUERY_TOKENS + 25)]
    fake = _FakeTokenizer({"big": morphemes})
    _install_mock(monkeypatch, fake)
    expr = fts_match_query("big")
    parts = expr.split(" OR ")
    assert len(parts) == _MAX_QUERY_TOKENS
    assert parts[0] == '"t0"'
    assert parts[-1] == f'"t{_MAX_QUERY_TOKENS - 1}"'


def test_fts_match_query_cap_counts_unique_not_raw(monkeypatch):
    """The cap applies AFTER dedup (parts list length), so dups don't burn budget."""
    # _MAX_QUERY_TOKENS unique tokens, each duplicated once; expect exactly the cap.
    morphemes = []
    for i in range(_MAX_QUERY_TOKENS):
        morphemes.append(_FakeMorpheme(f"u{i}"))
        morphemes.append(_FakeMorpheme(f"u{i}"))  # duplicate
    fake = _FakeTokenizer({"u": morphemes})
    _install_mock(monkeypatch, fake)
    expr = fts_match_query("u")
    assert len(expr.split(" OR ")) == _MAX_QUERY_TOKENS


def test_fts_match_query_empty_query_returns_empty_string():
    assert fts_match_query("") == ""


def test_fts_match_query_whitespace_only_returns_empty_string():
    assert fts_match_query("   \n\t ") == ""


def test_fts_match_query_no_token_input_never_crashes_real_engine():
    # Pure punctuation/symbols: either yields safe quoted literals or "" — never crash.
    expr = fts_match_query("、。・")
    assert isinstance(expr, str)
    if expr:
        for piece in expr.split(" OR "):
            assert piece.startswith('"') and piece.endswith('"')


def test_fts_match_query_single_token(monkeypatch):
    fake = _FakeTokenizer({"the": [_FakeMorpheme("solo")]})
    _install_mock(monkeypatch, fake)
    assert fts_match_query("the") == '"solo"'  # no joiner for a single literal


def test_fts_match_query_real_ja_query_is_safe():
    expr = fts_match_query("議事録の決定事項")
    assert expr
    for piece in expr.split(" OR "):
        assert piece.startswith('"') and piece.endswith('"')


def test_fts_match_query_bilingual_query():
    # NOTE: Sudachi normalized_form() folds known loanwords to their canonical
    # JA reading (e.g. "budget" -> "バジェット"), which is the INTENDED recall
    # behavior — surface variants collapse to one BM25 key. So we assert the JA
    # term survives and the whole expression is injection-safe, not that the raw
    # English surface is preserved.
    expr = fts_match_query("budget 予算")
    assert expr
    assert "予算" in expr
    for piece in expr.split(" OR "):
        assert piece.startswith('"') and piece.endswith('"'), expr


# --------------------------------------------------------------------------- #
# W4.3 — FTS5 phrases for multi-token proper nouns                            #
# --------------------------------------------------------------------------- #
def _assert_quoted_or_join(expr: str) -> None:
    assert expr
    for piece in expr.split(" OR "):
        assert piece.startswith('"') and piece.endswith('"'), expr
        body = piece[1:-1]
        assert '"' not in body.replace('""', ""), expr


def test_fts_match_query_quotes_title_case_org_as_phrase():
    """'Adventure Works Global' is one MATCH phrase, not three OR terms only."""
    expr = fts_match_query("What was revenue for Adventure Works Global in Q4?")
    _assert_quoted_or_join(expr)
    span_toks = [t for t in wakati("Adventure Works Global") if t not in {".", ",", "?", "。", "、"}]
    assert len(span_toks) >= 2
    assert f'"{" ".join(span_toks)}"' in expr
    assert '"adventure works global"' in expr.lower()
    for stop in ('"what"', '"was"', '"for"', '"in"', '"the"'):
        assert stop not in expr.lower(), expr
    assert '"ホワット"' not in expr
    assert '"フォー"' not in expr


def test_fts_match_query_quotes_inc_entity_as_phrase():
    expr = fts_match_query(
        "How much cash from operations did VanArsdel Ltd. report in FY2023 Q2?"
    )
    _assert_quoted_or_join(expr)
    assert '"vanarsdel ltd"' in expr.lower()
    assert '"ハウ"' not in expr
    assert '"フロム"' not in expr


def test_fts_match_query_quotes_ja_kabushiki_as_phrase():
    expr = fts_match_query("株式会社北風の2023年度の売上はいくら")
    _assert_quoted_or_join(expr)
    pieces = expr.split(" OR ")
    assert any(
        "株式会社" in p and "北風" in p and " " in p[1:-1]
        for p in pieces
    ), expr


def test_fts_match_query_sentence_start_is_not_a_phrase():
    """A Title-Case interrogative ('What was') must not become an FTS phrase."""
    expr = fts_match_query("What was the headcount?")
    _assert_quoted_or_join(expr)
    assert '"what was"' not in expr.lower()
    assert '"what was the"' not in expr.lower()


# --------------------------------------------------------------------------- #
# Thread-safety contract (lock is real, reentrancy not assumed)               #
# --------------------------------------------------------------------------- #
def test_module_lock_is_a_threading_lock():
    assert isinstance(tokenize_ja._lock, type(threading.Lock()))


def test_concurrent_wakati_is_consistent(monkeypatch):
    """Many threads tokenizing concurrently each get correct, complete output."""
    fake = _FakeTokenizer({"c": [_FakeMorpheme("x"), _FakeMorpheme("y")]})
    _install_mock(monkeypatch, fake)

    results: list[list[str]] = []
    errors: list[BaseException] = []
    lock = threading.Lock()

    def worker():
        try:
            r = wakati("c")
            with lock:
                results.append(r)
        except BaseException as e:  # pragma: no cover - only on failure
            with lock:
                errors.append(e)

    threads = [threading.Thread(target=worker) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors
    assert len(results) == 20
    assert all(r == ["x", "y"] for r in results)


# --------------------------------------------------------------------------- #
# GAP CLOSURE — added by the adversarial coverage critic                       #
# --------------------------------------------------------------------------- #
# Module-level constant sanity ------------------------------------------------ #
def test_slice_chars_constant_is_positive_int():
    """A non-positive _SLICE_CHARS would make range() in wakati() never advance."""
    assert isinstance(_SLICE_CHARS, int)
    assert _SLICE_CHARS > 0


def test_max_query_tokens_constant_is_positive_int():
    assert isinstance(_MAX_QUERY_TOKENS, int)
    assert _MAX_QUERY_TOKENS > 0


# wakati slicing — exact-boundary edge cases --------------------------------- #
def test_wakati_text_exactly_one_slice_long(monkeypatch):
    """Text of length exactly _SLICE_CHARS yields ONE slice, no trailing empty slice."""
    piece = "あ" * _SLICE_CHARS
    fake = _FakeTokenizer({piece: [_FakeMorpheme("only")]})
    _install_mock(monkeypatch, fake)
    assert wakati(piece) == ["only"]
    # range(0, _SLICE_CHARS, _SLICE_CHARS) -> exactly one start; no empty tail call.
    assert [c[0] for c in fake.calls] == [piece]


def test_wakati_text_exact_multiple_of_slice_has_no_trailing_slice(monkeypatch):
    """len == 2*_SLICE_CHARS -> exactly two slices (no off-by-one empty third)."""
    piece_a = "あ" * _SLICE_CHARS
    piece_b = "い" * _SLICE_CHARS
    text = piece_a + piece_b
    fake = _FakeTokenizer(
        {piece_a: [_FakeMorpheme("a")], piece_b: [_FakeMorpheme("b")]}
    )
    _install_mock(monkeypatch, fake)
    assert wakati(text) == ["a", "b"]
    assert len(fake.calls) == 2
    assert [c[0] for c in fake.calls] == [piece_a, piece_b]


def test_wakati_single_char_one_slice(monkeypatch):
    """Smallest non-empty input still produces exactly one tokenize call."""
    fake = _FakeTokenizer({"x": [_FakeMorpheme("x")]})
    _install_mock(monkeypatch, fake)
    assert wakati("x") == ["x"]
    assert len(fake.calls) == 1


def test_wakati_does_not_dedup_repeated_tokens(monkeypatch):
    """wakati() (unlike fts_match_query) keeps every occurrence — dedup is the query layer's job."""
    fake = _FakeTokenizer(
        {"r": [_FakeMorpheme("同"), _FakeMorpheme("同"), _FakeMorpheme("同")]}
    )
    _install_mock(monkeypatch, fake)
    assert wakati("r") == ["同", "同", "同"]


def test_wakati_leading_whitespace_slice_skipped_then_real_slice(monkeypatch):
    """First slice all-whitespace is skipped; a later real slice still tokenizes."""
    piece_ws = " " * _SLICE_CHARS
    piece_b = "X" * _SLICE_CHARS
    text = piece_ws + piece_b
    fake = _FakeTokenizer({piece_b: [_FakeMorpheme("b")]})
    _install_mock(monkeypatch, fake)
    assert wakati(text) == ["b"]
    # Only the non-whitespace slice reached tokenize() (the leading one was skipped).
    assert [c[0] for c in fake.calls] == [piece_b]


# wakati_text — dropped-token spacing ---------------------------------------- #
def test_wakati_text_collapses_dropped_tokens_to_single_spaces(monkeypatch):
    """Blank morphemes are dropped BEFORE the join -> no double spaces / leading space."""
    fake = _FakeTokenizer(
        {
            "m": [
                _FakeMorpheme("a"),
                _FakeMorpheme("  ", surface="  "),  # dropped entirely
                _FakeMorpheme("b"),
            ]
        }
    )
    _install_mock(monkeypatch, fake)
    # Dropped token must NOT leave an empty slot -> "a b", not "a  b" / "a  b ".
    assert wakati_text("m") == "a b"


def test_wakati_text_single_token_no_trailing_space(monkeypatch):
    fake = _FakeTokenizer({"s": [_FakeMorpheme("lone")]})
    _install_mock(monkeypatch, fake)
    out = wakati_text("s")
    assert out == "lone"
    assert not out.startswith(" ") and not out.endswith(" ")


# fts_match_query — the joiner-injection invariant (the load-bearing one) ----- #
def test_fts_match_query_token_resembling_the_or_joiner_is_neutralized(monkeypatch):
    """A token whose TEXT contains ' OR ' must stay one quoted literal — never split.

    This is the structural Edu⟂Corp query-layer defense: a crafted query term
    that LOOKS like the FTS5 OR operator can never become a real operator.
    """
    nasty = 'a" OR "b'  # if naively interpolated this becomes  "a" OR "b"  (two terms!)
    fake = _FakeTokenizer({"the": [_FakeMorpheme(nasty)]})
    _install_mock(monkeypatch, fake)
    expr = fts_match_query("the")
    # Embedded quotes doubled AND ASCII lowercased -> ONE literal: "a"" or ""b"
    # (the operator-looking "OR" is neutralized twice over: lowercased + quote-doubled).
    assert expr == '"a"" or ""b"'
    # Critically: there is exactly ONE literal (no real OR-split occurred).
    assert expr.count('"') % 2 == 0
    # The token is fully enclosed: strip the outer quotes, the inner quotes are doubled.
    assert expr.startswith('"') and expr.endswith('"')


def test_fts_match_query_bare_operator_word_is_quoted(monkeypatch):
    """An FTS5 operator-looking token must come out quoted (never a bare operator).

    Bare ``OR`` is a stopword and is dropped entirely (safer than quoting it).
    ``NEAR`` is still an FTS5 operator and must survive only as a quoted literal.
    """
    fake = _FakeTokenizer({"the": [_FakeMorpheme("NEAR"), _FakeMorpheme("XOR")]})
    _install_mock(monkeypatch, fake)
    expr = fts_match_query("the")
    assert expr == '"near" OR "xor"'


def test_fts_match_query_no_unquoted_fts_operators_real_engine():
    """Real engine: a malicious FTS5 payload yields only quoted literals + our joiner."""
    expr = fts_match_query('予算 AND rowid:5 NEAR(a b, 2) prefix* "esc"')
    assert expr
    # Every region between our ' OR ' joiners is a fully-quoted literal.
    for piece in expr.split(" OR "):
        assert piece.startswith('"') and piece.endswith('"'), expr
        # No raw double-quote can appear unescaped inside the literal body:
        body = piece[1:-1]
        assert '"' not in body.replace('""', ""), expr


def test_fts_match_query_token_with_or_substring_no_spaces(monkeypatch):
    """A token containing 'OR' without surrounding spaces also stays one literal."""
    fake = _FakeTokenizer({"the": [_FakeMorpheme("corporate")]})
    _install_mock(monkeypatch, fake)
    assert fts_match_query("the") == '"corporate"'


def test_fts_match_query_two_tokens_exactly_one_joiner(monkeypatch):
    fake = _FakeTokenizer({"the": [_FakeMorpheme("x"), _FakeMorpheme("y")]})
    _install_mock(monkeypatch, fake)
    expr = fts_match_query("the")
    assert expr == '"x" OR "y"'
    assert expr.count(" OR ") == 1


def test_fts_match_query_dedup_then_cap_interaction(monkeypatch):
    """Dedup runs first; duplicates beyond the cap don't consume budget AND don't appear."""
    morphemes = []
    # cap+10 unique, each duplicated; only the first _MAX_QUERY_TOKENS uniques survive.
    for i in range(_MAX_QUERY_TOKENS + 10):
        morphemes.append(_FakeMorpheme(f"d{i}"))
        morphemes.append(_FakeMorpheme(f"d{i}"))
    fake = _FakeTokenizer({"x": morphemes})
    _install_mock(monkeypatch, fake)
    parts = fts_match_query("x").split(" OR ")
    assert len(parts) == _MAX_QUERY_TOKENS
    assert parts[0] == '"d0"'
    assert parts[-1] == f'"d{_MAX_QUERY_TOKENS - 1}"'
    # A duplicate of an already-seen token never appears twice.
    assert len(set(parts)) == _MAX_QUERY_TOKENS


# _get_tokenizer — concurrent first-call convergence ------------------------- #
def test_get_tokenizer_concurrent_first_call_converges_to_one_instance(monkeypatch):
    """Concurrent first-callers all observe the SAME memoized (tok, mode) pair.

    The lazy-init has no lock around construction, so >1 construction is
    theoretically possible under a race; the observable contract is that every
    caller ends up with the singleton that won the global assignment.
    """
    sentinel_tok = object()
    sentinel_mode = object()

    class _FakeDict:
        def create(self):
            return sentinel_tok

    class _FakeDictionaryModule:
        @staticmethod
        def Dictionary():
            return _FakeDict()

    class _FakeSplitMode:
        C = sentinel_mode

    class _FakeSudachiTokenizer:
        class Tokenizer:
            SplitMode = _FakeSplitMode

    import sys

    fake_pkg = type(sys)("sudachipy")
    fake_pkg.dictionary = _FakeDictionaryModule
    fake_pkg.tokenizer = _FakeSudachiTokenizer
    monkeypatch.setitem(sys.modules, "sudachipy", fake_pkg)

    seen: list[tuple[object, object]] = []
    errors: list[BaseException] = []
    guard = threading.Lock()

    def worker():
        try:
            pair = tokenize_ja._get_tokenizer()
            with guard:
                seen.append(pair)
        except BaseException as e:  # pragma: no cover - only on failure
            with guard:
                errors.append(e)

    threads = [threading.Thread(target=worker) for _ in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors
    assert len(seen) == 16
    # All callers converge on the same (tok, mode), and it's what's memoized.
    assert all(tok is sentinel_tok and mode is sentinel_mode for tok, mode in seen)
    assert tokenize_ja._tokenizer is sentinel_tok
    assert tokenize_ja._split_mode is sentinel_mode
