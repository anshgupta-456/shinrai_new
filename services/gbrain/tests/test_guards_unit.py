"""Billion-dollar-grade unit tests for shinrai_gbrain.guards.

Pure / hermetic / deterministic — guards.py touches NO I/O (only hashlib in
require_facts), so no mocking is required; we exercise every exported function,
every branch, all boundary inputs, and the SHINRAI fail-closed + bilingual
invariants (sacred invariant #5: gates BLOCK on bad input → GuardRejection 422,
and every rejection carries an EN + a JA message).

Source under test is NEVER modified.
"""
from __future__ import annotations

import hashlib

import pytest

from shinrai_gbrain.guards import (
    DEFAULT_TOP_K,
    MAX_CHUNK_CHARS,
    MAX_CHUNKS_PER_DOC,
    MAX_DOC_ID_LEN,
    MAX_FACT_CHARS,
    MAX_FACTS_PER_CALL,
    MAX_QUERY_LEN,
    MAX_TABLES_PER_DOC,
    MAX_TENANT_LEN,
    MAX_TITLE_LEN,
    MAX_TOP_K,
    VALID_PRODUCTS,
    GuardRejection,
    _has_control_chars,
    clamp_title,
    clamp_top_k,
    require_doc_id,
    require_facts,
    require_ns,
    require_query,
)


# --------------------------------------------------------------------------- #
# Module constants / contract surface                                          #
# --------------------------------------------------------------------------- #
def test_module_constants_are_the_frozen_contract():
    assert VALID_PRODUCTS == frozenset({"corporate", "education", "factory"})
    assert isinstance(VALID_PRODUCTS, frozenset)  # immutable contract
    assert MAX_TENANT_LEN == 256
    assert MAX_DOC_ID_LEN == 256
    assert MAX_TITLE_LEN == 1024
    assert MAX_QUERY_LEN == 4000
    assert MAX_CHUNKS_PER_DOC == 5000
    assert MAX_TABLES_PER_DOC == 1000
    assert MAX_CHUNK_CHARS == 20000
    assert MAX_TOP_K == 50
    assert DEFAULT_TOP_K == 8
    assert MAX_FACT_CHARS == 2000
    assert MAX_FACTS_PER_CALL == 64


# --------------------------------------------------------------------------- #
# GuardRejection — the bilingual fail-closed exception                         #
# --------------------------------------------------------------------------- #
def test_guard_rejection_carries_bilingual_payload_and_str():
    err = GuardRejection(422, "boom", "爆発")
    assert err.status_code == 422
    assert err.detail_en == "boom"
    assert err.detail_ja == "爆発"
    # str(exc) is the EN-prefixed form server.py logs
    assert str(err) == "422: boom"
    assert isinstance(err, Exception)


def test_guard_rejection_preserves_arbitrary_status_code():
    err = GuardRejection(404, "not found", "見つかりません")
    assert err.status_code == 404
    assert str(err) == "404: not found"


# --------------------------------------------------------------------------- #
# _has_control_chars — the log-injection primitive (private but load-bearing)  #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "ch",
    [
        "\x00",  # NUL
        "\x07",  # BEL
        "\x08",  # BS
        "\x09",  # TAB (C0 control — TRUE here; callers pre-substitute)
        "\x0a",  # LF
        "\x0d",  # CR
        "\x1b",  # ESC
        "\x1f",  # last C0
        "\x7f",  # DEL
        "\x80",  # first C1
        "\x85",  # NEL
        "\x9f",  # last C1
    ],
)
def test_has_control_chars_true_for_each_control(ch):
    assert _has_control_chars(f"a{ch}b") is True


@pytest.mark.parametrize(
    "s",
    [
        "",  # empty has no controls
        "plain ascii",
        "予算は来期に持ち越します",  # JA printable
        " ",  # space (0x20) is the boundary — NOT a control
        "~",  # 0x7E — just below DEL
        "\xa0",  # 0xA0 — just above the C1 range, printable NBSP
        "🦊",  # emoji / astral plane
    ],
)
def test_has_control_chars_false_for_printables(s):
    assert _has_control_chars(s) is False


def test_has_control_chars_boundary_exact():
    # 0x1F is a control; 0x20 (space) is not; 0x7E is not; 0x7F is.
    assert _has_control_chars(chr(0x1F)) is True
    assert _has_control_chars(chr(0x20)) is False
    assert _has_control_chars(chr(0x7E)) is False
    assert _has_control_chars(chr(0x7F)) is True
    assert _has_control_chars(chr(0x9F)) is True
    assert _has_control_chars(chr(0xA0)) is False


# --------------------------------------------------------------------------- #
# require_ns — product separation primitive; exact strings only, fail-closed   #
# --------------------------------------------------------------------------- #
def test_require_ns_happy_all_products():
    assert require_ns("tenant-corp-0001", "corporate") == ("tenant-corp-0001", "corporate")
    assert require_ns("tenant-edu-0001", "education") == ("tenant-edu-0001", "education")
    assert require_ns("tenant-factory-0001", "factory") == ("tenant-factory-0001", "factory")


def test_require_ns_accepts_japanese_tenant():
    assert require_ns("学校法人テスト", "education") == ("学校法人テスト", "education")


def test_require_ns_accepts_max_length_tenant():
    t = "x" * MAX_TENANT_LEN
    assert require_ns(t, "corporate") == (t, "corporate")


@pytest.mark.parametrize(
    "tenant",
    [
        None,
        "",
        "   ",
        "\t\t",  # whitespace-only via tab → .strip() empties it
        ["tenant"],  # smuggled list (JSON shape attack)
        {"tenant": "x"},  # smuggled dict
        123,
        1.5,
        True,  # bool is not str
        b"tenant",  # bytes is not str
    ],
)
def test_require_ns_rejects_bad_tenant_type_or_empty(tenant):
    with pytest.raises(GuardRejection) as e:
        require_ns(tenant, "corporate")
    assert e.value.status_code == 422
    assert e.value.detail_en and e.value.detail_ja  # bilingual


@pytest.mark.parametrize(
    "tenant",
    [
        "x" * (MAX_TENANT_LEN + 1),  # over length
        "t\x00x",  # NUL
        "t\nx",  # LF log-injection
        "t\rx",  # CR
        "t\x85x",  # C1
        "t\x7fx",  # DEL
        "t\x1bx",  # ESC
    ],
)
def test_require_ns_rejects_invalid_tenant_content(tenant):
    with pytest.raises(GuardRejection) as e:
        require_ns(tenant, "corporate")
    assert e.value.status_code == 422
    assert "invalid" in e.value.detail_en
    assert e.value.detail_ja == "tenant_id が不正です"


@pytest.mark.parametrize(
    "product",
    [
        None,
        "",
        "Corporate",  # case-sensitive — must be exact lowercase
        "EDUCATION",
        "corp",
        "corporate ",  # trailing space not trimmed for product
        " corporate",
        "education\n",
        ["corporate"],  # smuggled list
        {"product": "corporate"},
        1,
        True,
        "Education",
    ],
)
def test_require_ns_rejects_bad_product(product):
    with pytest.raises(GuardRejection) as e:
        require_ns("tenant-a", product)
    assert e.value.status_code == 422
    assert e.value.detail_en == "product must be exactly 'corporate', 'education', or 'factory'"
    assert e.value.detail_ja == "product は 'corporate' / 'education' / 'factory' のみ有効です"


def test_require_ns_tenant_checked_before_product():
    # Both bad → tenant message wins (order of checks is the contract).
    with pytest.raises(GuardRejection) as e:
        require_ns(None, "garbage")
    assert e.value.detail_en == "tenant_id is required"


# --------------------------------------------------------------------------- #
# require_doc_id                                                               #
# --------------------------------------------------------------------------- #
def test_require_doc_id_happy():
    assert require_doc_id("doc-123") == "doc-123"
    assert require_doc_id("文書-1") == "文書-1"
    t = "d" * MAX_DOC_ID_LEN
    assert require_doc_id(t) == t


@pytest.mark.parametrize("doc", [None, "", "   ", "\t", 5, 1.0, True, ["d"], {"d": 1}, b"d"])
def test_require_doc_id_rejects_empty_or_bad_type(doc):
    with pytest.raises(GuardRejection) as e:
        require_doc_id(doc)
    assert e.value.status_code == 422
    assert e.value.detail_en == "document_id is required"


@pytest.mark.parametrize(
    "doc",
    ["d" * (MAX_DOC_ID_LEN + 1), "d\x07x", "d\x00x", "d\nx", "d\x9fx", "d\x7fx"],
)
def test_require_doc_id_rejects_invalid_content(doc):
    with pytest.raises(GuardRejection) as e:
        require_doc_id(doc)
    assert e.value.status_code == 422
    assert e.value.detail_en == "document_id is invalid"
    assert e.value.detail_ja == "document_id が不正です"


# --------------------------------------------------------------------------- #
# clamp_title — sanitize-not-reject (titles reach logs + Sources panel)        #
# --------------------------------------------------------------------------- #
def test_clamp_title_non_str_becomes_empty():
    assert clamp_title(42) == ""
    assert clamp_title(None) == ""
    assert clamp_title(["title"]) == ""
    assert clamp_title({"t": 1}) == ""
    assert clamp_title(b"title") == ""


def test_clamp_title_plain_passthrough():
    assert clamp_title("Quarterly Report 議事録") == "Quarterly Report 議事録"


def test_clamp_title_tab_is_preserved_as_space_logic():
    # \t is replaced by a space ONLY for the control-detection probe; the
    # returned string keeps the original tab if nothing else is stripped.
    assert clamp_title("a\tb") == "a\tb"


def test_clamp_title_strips_controls_keeps_tab_path():
    # ESC + BEL get stripped; the original tab survives because stripping only
    # fires on the (tab→space) probe and removes non-tab controls.
    out = clamp_title("a\x1b]0;evil\x07b")
    assert out == "a]0;evilb"
    assert "\x1b" not in out
    assert "\x07" not in out


def test_clamp_title_strips_when_tab_present_with_other_control():
    # Probe sees a control (the ESC) after tab→space; strip pass removes ESC.
    # The tab itself is ALSO removed in the strip pass (ord('\t') < 0x20).
    out = clamp_title("a\tb\x1bc")
    assert out == "ab" + "c"  # tab and ESC both dropped in the comprehension
    assert "\x1b" not in out and "\t" not in out


def test_clamp_title_does_not_strip_when_only_tab():
    # Only a tab → probe replaces it with space → no control detected → no
    # strip pass → original (tab-bearing) title returned verbatim.
    assert clamp_title("col1\tcol2") == "col1\tcol2"


def test_clamp_title_caps_at_max_len():
    assert len(clamp_title("x" * 5000)) == MAX_TITLE_LEN
    assert clamp_title("x" * MAX_TITLE_LEN) == "x" * MAX_TITLE_LEN
    # cap applies AFTER stripping
    assert len(clamp_title("x" * 2000 + "\x1b")) == MAX_TITLE_LEN


def test_clamp_title_empty_string():
    assert clamp_title("") == ""


def test_clamp_title_strips_del_and_c1():
    out = clamp_title("a\x7fb\x85c")
    assert out == "abc"


# --------------------------------------------------------------------------- #
# require_query                                                                #
# --------------------------------------------------------------------------- #
def test_require_query_happy_bilingual():
    assert require_query("budget for next quarter") == "budget for next quarter"
    assert require_query("予算") == "予算"


def test_require_query_preserves_internal_whitespace_and_controls():
    # require_query does NOT control-char-check (only length + non-empty).
    assert require_query("a\tb") == "a\tb"
    assert require_query("line1\nline2") == "line1\nline2"


def test_require_query_at_max_len_ok():
    q = "x" * MAX_QUERY_LEN
    assert require_query(q) == q


@pytest.mark.parametrize("q", [None, "", "   ", "\t\n ", 5, 1.2, True, ["q"], {"q": 1}, b"q"])
def test_require_query_rejects_empty_or_bad_type(q):
    with pytest.raises(GuardRejection) as e:
        require_query(q)
    assert e.value.status_code == 422
    assert e.value.detail_en == "query is required"
    assert e.value.detail_ja == "query は必須です"


def test_require_query_rejects_too_long():
    with pytest.raises(GuardRejection) as e:
        require_query("x" * (MAX_QUERY_LEN + 1))
    assert e.value.status_code == 422
    assert e.value.detail_en == "query is too long"
    assert e.value.detail_ja == "query が長すぎます"


# --------------------------------------------------------------------------- #
# clamp_top_k — bool-is-not-int trap, boundaries, default                      #
# --------------------------------------------------------------------------- #
def test_clamp_top_k_none_is_default():
    assert clamp_top_k(None) == DEFAULT_TOP_K


def test_clamp_top_k_boundaries():
    assert clamp_top_k(1) == 1
    assert clamp_top_k(MAX_TOP_K) == MAX_TOP_K
    assert clamp_top_k(8) == 8


@pytest.mark.parametrize("bad", [0, -1, MAX_TOP_K + 1, 999])
def test_clamp_top_k_out_of_range(bad):
    with pytest.raises(GuardRejection) as e:
        clamp_top_k(bad)
    assert e.value.status_code == 422
    assert e.value.detail_en == f"top_k must be 1..{MAX_TOP_K}"
    assert e.value.detail_ja == f"top_k は 1〜{MAX_TOP_K} の範囲です"


@pytest.mark.parametrize("bad", [True, False, "8", 2.5, 8.0, ["8"], {"k": 8}, b"8"])
def test_clamp_top_k_rejects_non_int_types(bad):
    # CRITICAL: bool must be rejected (True would silently mean top_k=1).
    with pytest.raises(GuardRejection) as e:
        clamp_top_k(bad)
    assert e.value.status_code == 422
    assert e.value.detail_en == "top_k must be an integer"
    assert e.value.detail_ja == "top_k は整数のみ有効です"


# --------------------------------------------------------------------------- #
# require_facts — memory v2 (M-A) payload validation + deterministic dedup     #
# --------------------------------------------------------------------------- #
def _sha_id(content: str) -> str:
    return "fact:" + hashlib.sha256(content.strip().encode("utf-8")).hexdigest()[:32]


def test_require_facts_happy_minimal_derives_deterministic_id():
    out = require_facts([{"content": "KITSUNE-7 ships in July"}])
    assert len(out) == 1
    entry = out[0]
    assert entry["content"] == "KITSUNE-7 ships in July"
    assert entry["source_ref"] == ""
    assert entry["fact_id"] == _sha_id("KITSUNE-7 ships in July")


def test_require_facts_id_is_content_derived_and_dedups():
    # Same content → same derived id either way (re-summaries collapse).
    a = require_facts([{"content": "  budget is 2M¥  "}])[0]
    b = require_facts([{"content": "budget is 2M¥"}])[0]
    assert a["content"] == "budget is 2M¥"  # trimmed
    assert a["fact_id"] == b["fact_id"] == _sha_id("budget is 2M¥")


def test_require_facts_respects_caller_supplied_id():
    out = require_facts([{"content": "x", "fact_id": "stable-key-1"}])
    assert out[0]["fact_id"] == "stable-key-1"


def test_require_facts_empty_string_fact_id_is_derived():
    # falsy fact_id ("" passes the not-None type check but `not fact_id` is True)
    out = require_facts([{"content": "hello", "fact_id": ""}])
    assert out[0]["fact_id"] == _sha_id("hello")


def test_require_facts_keeps_valid_source_ref():
    out = require_facts([{"content": "x", "source_ref": "doc1#chunk3"}])
    assert out[0]["source_ref"] == "doc1#chunk3"


@pytest.mark.parametrize(
    "bad_ref",
    [
        None,  # not a str → ""
        123,  # not a str → ""
        ["ref"],  # not a str → ""
        "r" * 513,  # too long → ""
        "ref\ninject",  # control char → ""
        "ref\x00",  # NUL → ""
    ],
)
def test_require_facts_bad_source_ref_becomes_empty(bad_ref):
    out = require_facts([{"content": "x", "source_ref": bad_ref}])
    assert out[0]["source_ref"] == ""


def test_require_facts_source_ref_at_max_len_kept():
    ref = "r" * 512
    out = require_facts([{"content": "x", "source_ref": ref}])
    assert out[0]["source_ref"] == ref


def test_require_facts_bilingual_japanese_content():
    out = require_facts([{"content": "予算は2百万円です。"}])
    assert out[0]["content"] == "予算は2百万円です。"
    assert out[0]["fact_id"].startswith("fact:")


@pytest.mark.parametrize("facts", [None, [], "notalist", {}, 5, True])
def test_require_facts_rejects_non_list_or_empty(facts):
    with pytest.raises(GuardRejection) as e:
        require_facts(facts)
    assert e.value.status_code == 422
    assert e.value.detail_en == "facts must be a non-empty list"
    assert e.value.detail_ja == "facts は空でないリストです"


def test_require_facts_rejects_too_many():
    batch = [{"content": f"f{i}"} for i in range(MAX_FACTS_PER_CALL + 1)]
    with pytest.raises(GuardRejection) as e:
        require_facts(batch)
    assert e.value.status_code == 422
    assert e.value.detail_en == "too many facts in one call"


def test_require_facts_accepts_max_batch():
    batch = [{"content": f"fact number {i}"} for i in range(MAX_FACTS_PER_CALL)]
    out = require_facts(batch)
    assert len(out) == MAX_FACTS_PER_CALL


@pytest.mark.parametrize("entry", ["string", 5, None, ["x"], True])
def test_require_facts_rejects_non_object_entry(entry):
    with pytest.raises(GuardRejection) as e:
        require_facts([entry])
    assert e.value.status_code == 422
    assert e.value.detail_en == "fact entries must be objects"
    assert e.value.detail_ja == "facts の要素が不正です"


@pytest.mark.parametrize(
    "content",
    [None, "", "   ", "\t\n", 123, ["c"], {"c": 1}, True, b"c"],
)
def test_require_facts_rejects_bad_content(content):
    with pytest.raises(GuardRejection) as e:
        require_facts([{"content": content}])
    assert e.value.status_code == 422
    assert e.value.detail_en == "fact.content must be non-empty"
    assert e.value.detail_ja == "fact.content が不正です"


def test_require_facts_missing_content_key():
    with pytest.raises(GuardRejection) as e:
        require_facts([{"source_ref": "x"}])
    assert e.value.detail_en == "fact.content must be non-empty"


def test_require_facts_rejects_too_long_content():
    with pytest.raises(GuardRejection) as e:
        require_facts([{"content": "x" * (MAX_FACT_CHARS + 1)}])
    assert e.value.status_code == 422
    assert e.value.detail_en == "fact.content is too long"
    assert e.value.detail_ja == "fact.content が長すぎます"


def test_require_facts_content_at_max_len_ok():
    c = "x" * MAX_FACT_CHARS
    out = require_facts([{"content": c}])
    assert out[0]["content"] == c


@pytest.mark.parametrize(
    "fact_id",
    [123, ["id"], {"id": 1}, "i" * 257, "id\nx", "id\x00", "id\x7f", True],
)
def test_require_facts_rejects_invalid_fact_id(fact_id):
    with pytest.raises(GuardRejection) as e:
        require_facts([{"content": "x", "fact_id": fact_id}])
    assert e.value.status_code == 422
    assert e.value.detail_en == "fact.fact_id is invalid"
    assert e.value.detail_ja == "fact.fact_id が不正です"


def test_require_facts_fact_id_at_max_len_ok():
    fid = "i" * 256
    out = require_facts([{"content": "x", "fact_id": fid}])
    assert out[0]["fact_id"] == fid


def test_require_facts_one_bad_entry_in_batch_fails_closed():
    # Fail-closed: a single malformed entry rejects the WHOLE batch (no
    # partial acceptance) — the producer is our own BE, garbage = a bug.
    batch = [{"content": "good"}, {"content": ""}]
    with pytest.raises(GuardRejection):
        require_facts(batch)


def test_require_facts_preserves_order():
    out = require_facts([{"content": "first"}, {"content": "second"}, {"content": "third"}])
    assert [e["content"] for e in out] == ["first", "second", "third"]


def test_require_facts_distinct_content_distinct_ids():
    out = require_facts([{"content": "alpha"}, {"content": "beta"}])
    assert out[0]["fact_id"] != out[1]["fact_id"]


# --------------------------------------------------------------------------- #
# COVERAGE-CRITIC additions: gaps in the original suite                        #
# --------------------------------------------------------------------------- #

# --- require_ns: passthrough is NOT normalized (tenant returned verbatim) --- #
def test_require_ns_does_not_trim_tenant_whitespace():
    # A padded-but-non-empty tenant passes .strip() truthiness yet is returned
    # WITH its surrounding whitespace intact — the guard validates, it does not
    # mutate the namespace key. (If this ever trims, the ns key changes silently.)
    t = "  tenant-corp-0001  "
    out_t, out_p = require_ns(t, "corporate")
    assert out_t == t  # byte-identical, untrimmed
    assert out_p == "corporate"


def test_require_ns_returns_same_string_object_identity():
    t = "tenant-x"
    out_t, _ = require_ns(t, "education")
    assert out_t is t  # no copy / no normalization


def test_require_ns_invalid_tenant_content_checked_before_product():
    # tenant passes the type/empty gate but fails the len/control gate (line 45);
    # product is ALSO garbage. The tenant-INVALID message must win over product.
    with pytest.raises(GuardRejection) as e:
        require_ns("t\nx", "garbage")
    assert e.value.detail_en == "tenant_id is invalid"


def test_require_ns_over_length_tenant_message_is_invalid_not_required():
    with pytest.raises(GuardRejection) as e:
        require_ns("x" * (MAX_TENANT_LEN + 1), "corporate")
    assert e.value.detail_en == "tenant_id is invalid"
    assert e.value.detail_ja == "tenant_id が不正です"


def test_require_ns_tenant_with_internal_space_is_valid():
    # A space is 0x20 — not a control char — so an internal space is allowed.
    assert require_ns("acme japan", "corporate") == ("acme japan", "corporate")


# --- require_doc_id: passthrough identity, no trim --- #
def test_require_doc_id_does_not_trim():
    d = "  doc-1  "
    assert require_doc_id(d) == d


# --- require_query: passthrough, no trim, controls allowed --- #
def test_require_query_does_not_trim():
    q = "  budget  "
    assert require_query(q) == q


def test_require_query_allows_control_chars_in_body():
    # query is FTS-tokenized downstream; it is length+non-empty gated only.
    q = "a\x00b\x1bc\x7f"
    assert require_query(q) == q


# --- clamp_title: does NOT trim surrounding whitespace --- #
def test_clamp_title_does_not_trim_whitespace():
    assert clamp_title("  Report  ") == "  Report  "


def test_clamp_title_japanese_with_control_strips_only_control():
    out = clamp_title("議事録\x1b要約")
    assert out == "議事録要約"
    assert "\x1b" not in out


def test_clamp_title_nbsp_and_emoji_survive():
    # 0xA0 (NBSP) and astral-plane emoji are printable → not stripped.
    out = clamp_title("a\xa0b🦊c")
    assert out == "a\xa0b🦊c"


def test_clamp_title_cap_is_character_count_not_byte_count():
    # MAX_TITLE_LEN is a CHARACTER cap; multibyte JA must count as 1 char each.
    out = clamp_title("あ" * (MAX_TITLE_LEN + 100))
    assert len(out) == MAX_TITLE_LEN


# --- clamp_top_k: float that equals an int is still rejected --- #
def test_clamp_top_k_float_equal_to_valid_int_rejected():
    # 8.0 is in-range numerically but is NOT an int → must reject (type-strict).
    with pytest.raises(GuardRejection) as e:
        clamp_top_k(8.0)
    assert e.value.detail_en == "top_k must be an integer"


def test_clamp_top_k_false_is_rejected_as_bool_not_zero():
    # False would coerce to 0 (out of range) if treated as int — but the bool
    # gate fires FIRST, so the message is the integer-type one, not range.
    with pytest.raises(GuardRejection) as e:
        clamp_top_k(False)
    assert e.value.detail_en == "top_k must be an integer"


def test_clamp_top_k_large_negative():
    with pytest.raises(GuardRejection) as e:
        clamp_top_k(-999)
    assert e.value.detail_en == f"top_k must be 1..{MAX_TOP_K}"


# --- require_facts: in-batch behavior + uncovered field paths --- #
def test_require_facts_duplicate_content_in_one_batch_yields_same_id_no_collapse():
    # The guard DERIVES a stable id but does NOT collapse duplicates within a
    # single call — both entries are returned, sharing the derived id (the
    # dedup happens at the storage layer keyed on fact_id, not here).
    out = require_facts([{"content": "same fact"}, {"content": "same fact"}])
    assert len(out) == 2
    assert out[0]["fact_id"] == out[1]["fact_id"] == _sha_id("same fact")


def test_require_facts_content_control_chars_are_NOT_stripped_or_rejected():
    # content is length+non-empty gated only — unlike source_ref/fact_id it is
    # NOT control-char-checked. A newline-bearing content passes through intact.
    out = require_facts([{"content": "line1\nline2\x00"}])
    assert out[0]["content"] == "line1\nline2\x00"


def test_require_facts_content_only_trims_outer_whitespace():
    out = require_facts([{"content": "\t  hello world  \n"}])
    assert out[0]["content"] == "hello world"


def test_require_facts_whitespace_only_fact_id_is_kept_verbatim():
    # "   " is a non-empty truthy str → passes the type/len/control gate and is
    # NOT falsy, so it is KEPT as the id (not re-derived). Documents real behavior.
    out = require_facts([{"content": "x", "fact_id": "   "}])
    assert out[0]["fact_id"] == "   "


def test_require_facts_source_ref_c1_and_del_become_empty():
    out = require_facts([{"content": "x", "source_ref": "ref\x85"}])
    assert out[0]["source_ref"] == ""
    out2 = require_facts([{"content": "x", "source_ref": "ref\x7f"}])
    assert out2[0]["source_ref"] == ""


def test_require_facts_source_ref_over_max_by_one_becomes_empty():
    out = require_facts([{"content": "x", "source_ref": "r" * 513}])
    assert out[0]["source_ref"] == ""


def test_require_facts_fact_id_max_len_plus_one_rejected():
    with pytest.raises(GuardRejection) as e:
        require_facts([{"content": "x", "fact_id": "i" * 257}])
    assert e.value.detail_en == "fact.fact_id is invalid"


def test_require_facts_normalizes_to_exactly_three_keys_dropping_extras():
    out = require_facts([{"content": "x", "source_ref": "s", "fact_id": "k",
                          "evil": "drop me", "extra": 99}])
    assert set(out[0].keys()) == {"fact_id", "content", "source_ref"}
    assert "evil" not in out[0]


def test_require_facts_first_bad_entry_aborts_before_processing_rest():
    # Fail-closed mid-iteration: the second entry is bad → whole batch raises,
    # and a (hypothetical) side-effect-free pure function returns NOTHING.
    batch = [{"content": "good first"}, {"content": 123}, {"content": "third"}]
    with pytest.raises(GuardRejection) as e:
        require_facts(batch)
    assert e.value.detail_en == "fact.content must be non-empty"


def test_require_facts_id_derivation_uses_trimmed_content_hash():
    # The derived id must hash the TRIMMED content, so padded == unpadded id.
    padded = require_facts([{"content": "  needle  "}])[0]["fact_id"]
    assert padded == _sha_id("needle")
    assert padded == "fact:" + hashlib.sha256("needle".encode("utf-8")).hexdigest()[:32]


def test_require_facts_caller_id_with_internal_space_allowed():
    # A space is not a control char; an internal-space id is valid and kept.
    out = require_facts([{"content": "x", "fact_id": "my key 1"}])
    assert out[0]["fact_id"] == "my key 1"


# --- GuardRejection: args / message wiring --- #
def test_guard_rejection_args_contains_formatted_message():
    err = GuardRejection(422, "bad", "だめ")
    assert err.args == ("422: bad",)


def test_guard_rejection_allows_empty_messages():
    err = GuardRejection(422, "", "")
    assert err.detail_en == "" and err.detail_ja == ""
    assert str(err) == "422: "
