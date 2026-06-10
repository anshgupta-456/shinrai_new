"""Fail-closed guard semantics (mirror of the ingest guard suite)."""
import pytest

from shinrai_gbrain.guards import (
    GuardRejection,
    clamp_title,
    clamp_top_k,
    require_doc_id,
    require_ns,
    require_query,
)


@pytest.mark.parametrize(
    "tenant,product",
    [
        (None, "corporate"),
        ("", "corporate"),
        ("   ", "corporate"),
        (["t1"], "corporate"),          # smuggled list
        (123, "corporate"),
        ("t\x00x", "corporate"),        # NUL
        ("t\nx", "corporate"),          # LF (log injection)
        ("t\x85x", "corporate"),        # C1 control
        ("x" * 257, "corporate"),
        ("t1", None),
        ("t1", "Corporate"),            # case-exact only
        ("t1", "corp"),
        ("t1", ["corporate"]),
        ("t1", "corporate "),
    ],
)
def test_require_ns_rejects(tenant, product):
    with pytest.raises(GuardRejection) as e:
        require_ns(tenant, product)
    assert e.value.status_code == 422


def test_require_ns_accepts_both_products():
    assert require_ns("t1", "corporate") == ("t1", "corporate")
    assert require_ns("学校法人テスト", "education") == ("学校法人テスト", "education")


@pytest.mark.parametrize("doc", [None, "", " ", 5, ["d"], "d\x07x", "x" * 300])
def test_require_doc_id_rejects(doc):
    with pytest.raises(GuardRejection):
        require_doc_id(doc)


def test_clamp_title_strips_controls_and_caps():
    assert clamp_title("a\x1b]0;evil\x07b") == "a]0;evilb"  # ESC/BEL stripped
    assert "\x1b" not in clamp_title("a\x1bb")
    assert len(clamp_title("x" * 5000)) == 1024
    assert clamp_title(42) == ""


def test_query_and_top_k_bounds():
    with pytest.raises(GuardRejection):
        require_query("")
    with pytest.raises(GuardRejection):
        require_query("x" * 4001)
    assert require_query("予算") == "予算"
    assert clamp_top_k(None) == 8
    assert clamp_top_k(1) == 1
    assert clamp_top_k(50) == 50
    for bad in (0, 51, -1, "8", 2.5, True):
        with pytest.raises(GuardRejection):
            clamp_top_k(bad)
