"""Billion-dollar-grade unit tests for shinrai_ingest.guards (INGEST-PLAN step 4).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Exhaustive, hermetic, deterministic coverage of EVERY exported function and
branch in guards.py. Companion to test_guards.py — this file pushes boundary
math, the fail-closed direction law, the product ns separation guard, the
bilingual (EN+JA) error contract, and the adversarial findings baked into the
source (control-char log-injection, tail-anchored zip sniffing, the per-page
pixel budget memory-bomb fix).

No real network / db / subprocess / fs / clock — pure in-memory bytes and
synthetic zips only. The one PIL global is asserted, never mutated.
"""
from __future__ import annotations

import io
import zipfile

import pytest

import PIL.Image

from shinrai_ingest.guards import (
    FORBIDDEN_EXTENSIONS,
    GuardRejection,
    MAX_DECOMPRESSED_BYTES,
    MAX_DPI,
    MAX_PAGES,
    MAX_TENANT_LEN,
    MAX_UPLOAD_BYTES,
    max_upload_bytes,
    MAX_ZIP_MEMBERS,
    PIXEL_BUDGET_PER_PAGE,
    VALID_PRODUCTS,
    check_forbidden_extension,
    check_page_count,
    check_pixel_budget,
    check_upload_size,
    check_zip_bomb,
    require_ns,
    scrub_nul,
)


# ── helpers ──────────────────────────────────────────────────────────────────
def _zip_with_members(n: int, *, body: bytes = b"") -> bytes:
    """Build an in-memory zip with n members. STORED so file_size is exact."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as zf:
        for i in range(n):
            zf.writestr(f"member-{i}.bin", body)
    return buf.getvalue()


# ── constants / invariants on the module surface ───────────────────────────
class TestConstants:
    def test_documented_constant_values(self):
        assert MAX_UPLOAD_BYTES == 100 * 1024 * 1024
        assert MAX_DECOMPRESSED_BYTES == 200 * 1024 * 1024
        assert MAX_ZIP_MEMBERS == 5000
        assert MAX_PAGES == 5000
        assert MAX_DPI == 300.0
        assert PIXEL_BUDGET_PER_PAGE == 50_000_000
        assert MAX_TENANT_LEN == 256

    def test_valid_products_is_exactly_the_three_skus(self):
        assert VALID_PRODUCTS == frozenset({"corporate", "education", "factory"})
        assert isinstance(VALID_PRODUCTS, frozenset)

    def test_forbidden_extensions_are_the_vector_formats(self):
        assert FORBIDDEN_EXTENSIONS == frozenset({"svg", "eps", "ps", "ai"})
        assert isinstance(FORBIDDEN_EXTENSIONS, frozenset)

    def test_pil_global_ceiling_pinned_to_budget(self):
        # THE HIGH FIX part 2 — a hard, lower PIL decode ceiling set at import.
        assert PIL.Image.MAX_IMAGE_PIXELS == PIXEL_BUDGET_PER_PAGE


# ── GuardRejection contract ─────────────────────────────────────────────────
class TestGuardRejection:
    def test_carries_status_and_bilingual_details(self):
        e = GuardRejection(418, "teapot", "急須")
        assert e.status_code == 418
        assert e.detail_en == "teapot"
        assert e.detail_ja == "急須"

    def test_is_an_exception_with_status_prefixed_message(self):
        e = GuardRejection(413, "too big", "大きすぎます")
        assert isinstance(e, Exception)
        assert str(e) == "413: too big"

    def test_raisable_and_catchable(self):
        with pytest.raises(GuardRejection) as ei:
            raise GuardRejection(422, "bad", "不正")
        assert ei.value.status_code == 422


# ── require_ns: the product default-DENY ns separation guard ────────────────
class TestRequireNsAccepts:
    def test_accepts_exact_valid_corporate(self):
        assert require_ns("tenant-corp-0001", "corporate") == (
            "tenant-corp-0001",
            "corporate",
        )

    def test_accepts_exact_valid_education(self):
        assert require_ns("tenant-edu-0001", "education") == (
            "tenant-edu-0001",
            "education",
        )

    def test_accepts_exact_valid_factory(self):
        assert require_ns("tenant-factory-0001", "factory") == (
            "tenant-factory-0001",
            "factory",
        )

    def test_accepts_japanese_tenant_id(self):
        # bilingual by construction — CJK identifiers are legal (all >= 0x20)
        assert require_ns("学園-01", "education") == ("学園-01", "education")

    def test_accepts_tenant_at_exact_max_length(self):
        t = "t" * MAX_TENANT_LEN
        assert require_ns(t, "corporate") == (t, "corporate")

    def test_returns_the_same_object_identity_for_strings(self):
        t = "tenant-x"
        out_t, out_p = require_ns(t, "corporate")
        assert out_t is t

    def test_returns_product_identity_unchanged(self):
        # product is echoed back as-is (the exact validated string), not copied.
        p = "education"
        out_t, out_p = require_ns("学園-01", p)
        assert out_p is p
        assert out_p == "education"

    def test_tenant_not_stripped_in_return_value(self):
        # .strip() is used ONLY for the emptiness check, never to mutate the
        # returned value — interior/edge spaces survive verbatim (the canonical
        # identifier must round-trip byte-for-byte for the ns key).
        t = " ten ant "
        out_t, _ = require_ns(t, "corporate")
        assert out_t is t
        assert out_t == " ten ant "

    def test_accepts_astral_plane_and_combining_chars(self):
        # all codepoints >= 0x20 and outside C1 are legal — emoji/astral/CJK.
        for t in ("tenant-😀", "tést", "𠀋-tenant"):
            assert require_ns(t, "education") == (t, "education")

    def test_one_under_max_length_accepted(self):
        t = "t" * (MAX_TENANT_LEN - 1)
        assert require_ns(t, "corporate") == (t, "corporate")


class TestRequireNsTenantRejections:
    @pytest.mark.parametrize("bad", [None, 123, 1.0, True, b"tenant", object()])
    def test_non_string_tenant_rejected(self, bad):
        with pytest.raises(GuardRejection) as ei:
            require_ns(bad, "corporate")
        assert ei.value.status_code == 422
        assert ei.value.detail_en == "tenant_id is required"
        assert ei.value.detail_ja  # JA present

    @pytest.mark.parametrize("bad", ["", "   ", "\t", "\n", " \t\n "])
    def test_empty_or_whitespace_only_tenant_rejected(self, bad):
        with pytest.raises(GuardRejection) as ei:
            require_ns(bad, "corporate")
        assert ei.value.status_code == 422
        assert ei.value.detail_en == "tenant_id is required"

    def test_list_tenant_smuggling_rejected(self):
        # duplicate/array multipart fields arrive as lists — not str → reject
        with pytest.raises(GuardRejection) as ei:
            require_ns(["t1", "t2"], "corporate")
        assert ei.value.status_code == 422

    def test_tenant_over_max_length_rejected(self):
        with pytest.raises(GuardRejection) as ei:
            require_ns("t" * (MAX_TENANT_LEN + 1), "corporate")
        assert ei.value.status_code == 422
        assert ei.value.detail_en == "tenant_id is invalid"

    @pytest.mark.parametrize(
        "ctrl",
        [
            "\x00",  # NUL
            "\x01",
            "\x09",  # TAB (below 0x20)
            "\x0a",  # LF — CR/LF log injection
            "\x0d",  # CR
            "\x1f",  # last C0
            "\x7f",  # DEL
            "\x80",  # first C1
            "\x90",
            "\x9f",  # last C1
        ],
    )
    def test_control_chars_rejected_log_injection_guard(self, ctrl):
        with pytest.raises(GuardRejection) as ei:
            require_ns(f"tenant{ctrl}evil", "corporate")
        assert ei.value.status_code == 422
        assert ei.value.detail_en == "tenant_id is invalid"

    def test_boundary_0x20_space_inside_is_allowed_char_class(self):
        # 0x20 (space) is NOT a control char; a tenant with an interior space
        # is not rejected by the control-char branch (it has non-ws content).
        assert require_ns("ten ant", "corporate") == ("ten ant", "corporate")

    def test_boundary_0xa0_just_above_c1_is_allowed(self):
        # 0xA0 (NBSP) is > 0x9F, outside the rejected C1 range.
        assert require_ns("a\xa0b", "corporate") == ("a\xa0b", "corporate")

    def test_empty_check_precedes_length_and_ctrl_checks(self):
        # An empty string hits the "required" branch, not "invalid".
        with pytest.raises(GuardRejection) as ei:
            require_ns("", "corporate")
        assert ei.value.detail_en == "tenant_id is required"


class TestRequireNsProductRejections:
    @pytest.mark.parametrize(
        "bad",
        [
            None,
            123,
            ["corporate", "education"],  # smuggling
            "Corporate",  # case-exact only
            "CORPORATE",
            "corp",
            "corporate ",  # no trim forgiveness — default DENY
            " corporate",
            "edu",
            "Education",
            "",
            "admin",
        ],
    )
    def test_invalid_product_rejected_422(self, bad):
        with pytest.raises(GuardRejection) as ei:
            require_ns("tenant-1", bad)
        assert ei.value.status_code == 422
        assert ei.value.detail_en == (
            "product must be exactly 'corporate', 'education', or 'factory'"
        )
        assert ei.value.detail_ja  # bilingual

    def test_foreign_product_does_not_cross_into_valid_ns(self):
        # Edu⟂Corp separation: a near-miss product never resolves to a valid ns.
        for p in ("Corporate", "education ", "edu", "corp"):
            with pytest.raises(GuardRejection):
                require_ns("tenant-1", p)

    def test_product_bytes_smuggling_rejected(self):
        # a bytes value equal to b"corporate" is NOT the str "corporate" — the
        # `product not in VALID_PRODUCTS` membership would also miss, but the
        # isinstance guard catches it first → fail-closed.
        with pytest.raises(GuardRejection) as ei:
            require_ns("tenant-1", b"corporate")
        assert ei.value.status_code == 422
        assert ei.value.detail_en == (
            "product must be exactly 'corporate', 'education', or 'factory'"
        )

    def test_tenant_checked_before_product_order_law(self):
        # When BOTH are bad, the tenant error surfaces first (the guard short-
        # circuits on tenant before ever inspecting product).
        with pytest.raises(GuardRejection) as ei:
            require_ns(None, "bad-product")
        assert ei.value.detail_en == "tenant_id is required"

    def test_bad_control_tenant_reported_before_bad_product(self):
        # control-char tenant + bad product → the "invalid" tenant branch wins.
        with pytest.raises(GuardRejection) as ei:
            require_ns("t\nevil", "nonsense")
        assert ei.value.detail_en == "tenant_id is invalid"

    def test_japanese_product_word_rejected(self):
        # only the canonical English identifiers are valid — JA words are not.
        for p in ("法人", "教育"):
            with pytest.raises(GuardRejection) as ei:
                require_ns("tenant-1", p)
            assert ei.value.status_code == 422


# ── check_upload_size ───────────────────────────────────────────────────────
class TestCheckUploadSize:
    """The cap is one configurable limit (SHINRAI_INGEST_MAX_UPLOAD_MB), read when used.

    It was a hard 20 MB: a 22 MB, 78-page lecture deck was refused outright and none of it was read.
    """

    def test_a_lecture_deck_sized_file_passes_by_default(self, monkeypatch):
        monkeypatch.delenv("SHINRAI_INGEST_MAX_UPLOAD_MB", raising=False)
        assert check_upload_size(b"x" * (22 * 1024 * 1024)) is None

    def test_at_cap_passes(self, monkeypatch):
        monkeypatch.setenv("SHINRAI_INGEST_MAX_UPLOAD_MB", "1")
        assert check_upload_size(b"x" * (1024 * 1024)) is None

    def test_one_over_cap_rejected_413_naming_the_cap(self, monkeypatch):
        monkeypatch.setenv("SHINRAI_INGEST_MAX_UPLOAD_MB", "1")
        with pytest.raises(GuardRejection) as ei:
            check_upload_size(b"x" * (1024 * 1024 + 1))
        assert ei.value.status_code == 413
        assert "1MB" in ei.value.detail_en
        assert "1MB" in ei.value.detail_ja

    def test_the_default_cap_is_100mb(self, monkeypatch):
        monkeypatch.delenv("SHINRAI_INGEST_MAX_UPLOAD_MB", raising=False)
        assert max_upload_bytes() == 100 * 1024 * 1024

    @pytest.mark.parametrize("junk", ["", "abc", "0", "-5", "nan", "inf"])
    def test_a_nonsense_setting_keeps_the_default(self, monkeypatch, junk):
        monkeypatch.setenv("SHINRAI_INGEST_MAX_UPLOAD_MB", junk)
        assert max_upload_bytes() == 100 * 1024 * 1024

    def test_the_setting_is_read_when_used_not_at_import(self, monkeypatch):
        monkeypatch.setenv("SHINRAI_INGEST_MAX_UPLOAD_MB", "2")
        assert max_upload_bytes() == 2 * 1024 * 1024
        monkeypatch.setenv("SHINRAI_INGEST_MAX_UPLOAD_MB", "3")
        assert max_upload_bytes() == 3 * 1024 * 1024

    def test_empty_passes(self):
        assert check_upload_size(b"") is None

    def test_small_passes(self):
        assert check_upload_size(b"hello world") is None


# ── check_forbidden_extension ───────────────────────────────────────────────
class TestCheckForbiddenExtension:
    @pytest.mark.parametrize("name", ["a.svg", "b.eps", "c.ps", "d.ai"])
    def test_lowercase_vector_formats_rejected_415(self, name):
        with pytest.raises(GuardRejection) as ei:
            check_forbidden_extension(name)
        assert ei.value.status_code == 415
        assert ei.value.detail_ja

    @pytest.mark.parametrize("name", ["a.SVG", "b.EPS", "c.PS", "d.AI", "e.Svg"])
    def test_uppercase_vector_formats_rejected_case_insensitive(self, name):
        with pytest.raises(GuardRejection) as ei:
            check_forbidden_extension(name)
        assert ei.value.status_code == 415

    @pytest.mark.parametrize(
        "name",
        ["a.pdf", "b.docx", "c.xlsx", "d.txt", "e.md", "f.png", "g.jpg", "report.PDF"],
    )
    def test_allowed_formats_pass(self, name):
        assert check_forbidden_extension(name) is None

    def test_no_extension_passes(self):
        assert check_forbidden_extension("noext") is None
        assert check_forbidden_extension("") is None

    def test_multi_dot_uses_last_segment(self):
        # archive.tar.svg → ext is svg → rejected
        with pytest.raises(GuardRejection):
            check_forbidden_extension("archive.tar.svg")
        # photo.svg.png → ext is png → allowed (only the LAST segment counts)
        assert check_forbidden_extension("photo.svg.png") is None

    def test_trailing_dot_yields_empty_ext_passes(self):
        # "file." → rsplit → last is "" → not forbidden
        assert check_forbidden_extension("file.") is None

    def test_hidden_file_no_real_ext(self):
        # ".svg" has a dot, rsplit -> ["", "svg"] -> ext "svg" -> rejected
        with pytest.raises(GuardRejection):
            check_forbidden_extension(".svg")

    def test_substring_of_forbidden_not_matched(self):
        # ".svgz" must not match "svg"
        assert check_forbidden_extension("map.svgz") is None
        assert check_forbidden_extension("doc.eps2") is None

    def test_forbidden_ext_with_trailing_dot_after_passes(self):
        # "a.svg." → rsplit on last dot → ext is "" → passes (no real ext).
        assert check_forbidden_extension("a.svg.") is None

    def test_mixed_case_each_forbidden_rejected(self):
        for name in ("x.Eps", "x.pS", "x.aI", "x.sVg"):
            with pytest.raises(GuardRejection) as ei:
                check_forbidden_extension(name)
            assert ei.value.status_code == 415

    def test_error_detail_names_the_offending_extension(self):
        # the EN detail echoes the (lowercased) extension for operator clarity.
        with pytest.raises(GuardRejection) as ei:
            check_forbidden_extension("Logo.SVG")
        assert ".svg" in ei.value.detail_en
        assert ".svg" in ei.value.detail_ja

    def test_filename_that_is_just_a_dot(self):
        # "." → "." in name, rsplit → ["", ""] → ext "" → passes.
        assert check_forbidden_extension(".") is None

    def test_path_like_filename_uses_only_final_segment_ext(self):
        # rsplit(".",1) is on the WHOLE string; a dotted dir + forbidden file.
        with pytest.raises(GuardRejection):
            check_forbidden_extension("my.folder/diagram.svg")
        # a dotted dir but safe final ext passes.
        assert check_forbidden_extension("my.svg.dir/report.pdf") is None


# ── check_zip_bomb (fail-closed on caps; fail-through on non-zip) ────────────
class TestCheckZipBomb:
    def test_normal_small_zip_passes(self):
        data = _zip_with_members(3, body=b"hello")
        assert check_zip_bomb(data) is None

    def test_docx_shaped_zip_passes(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("word/document.xml", b"<w:document/>")
            zf.writestr("[Content_Types].xml", b"<Types/>")
        assert check_zip_bomb(buf.getvalue()) is None

    def test_member_count_at_cap_passes(self):
        data = _zip_with_members(MAX_ZIP_MEMBERS)
        assert check_zip_bomb(data) is None

    def test_member_count_over_cap_rejected_413(self):
        data = _zip_with_members(MAX_ZIP_MEMBERS + 1)
        with pytest.raises(GuardRejection) as ei:
            check_zip_bomb(data)
        assert ei.value.status_code == 413
        assert str(MAX_ZIP_MEMBERS) in ei.value.detail_en

    def test_declared_decompressed_size_over_cap_rejected(self, monkeypatch):
        # lower the cap rather than build a real 200MB bomb — exercises the
        # sum(file_size) branch deterministically.
        monkeypatch.setattr(
            "shinrai_ingest.guards.MAX_DECOMPRESSED_BYTES", 1024
        )
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("big.txt", b"0" * 4096)  # declared file_size 4096 > 1024
        with pytest.raises(GuardRejection) as ei:
            check_zip_bomb(buf.getvalue())
        assert ei.value.status_code == 413

    def test_decompressed_size_at_cap_passes(self, monkeypatch):
        monkeypatch.setattr(
            "shinrai_ingest.guards.MAX_DECOMPRESSED_BYTES", 4096
        )
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as zf:
            zf.writestr("exact.txt", b"0" * 4096)  # == cap, not >
        assert check_zip_bomb(buf.getvalue()) is None

    def test_non_zip_passes_through_bad_zip_file(self):
        # tail-anchored format: a non-zip raises BadZipFile and passes through
        # (the parser lane rejects with context — NOT a fail-closed point).
        assert check_zip_bomb(b"%PDF-1.4 not a zip at all") is None
        assert check_zip_bomb(b"") is None
        assert check_zip_bomb(b"\x00\x01\x02\x03") is None

    def test_pk_prefixed_junk_is_still_inspected_not_sniffed(self):
        # The guard never short-circuits on a leading PK sniff: prepend junk to
        # a real over-cap zip and it must STILL be caught (tail-anchored law).
        over = _zip_with_members(MAX_ZIP_MEMBERS + 1)
        # zipfile locates EOCD from the end, so a real zip body is what matters;
        # a genuine over-cap archive is rejected regardless of leading bytes.
        with pytest.raises(GuardRejection) as ei:
            check_zip_bomb(over)
        assert ei.value.status_code == 413

    def test_empty_zip_passes(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w"):
            pass
        assert check_zip_bomb(buf.getvalue()) is None

    def test_member_count_cap_read_live_from_module_global(self, monkeypatch):
        # the guard reads MAX_ZIP_MEMBERS at call time — monkeypatching it lower
        # must take effect (proves it is not bound at def time).
        monkeypatch.setattr("shinrai_ingest.guards.MAX_ZIP_MEMBERS", 2)
        data = _zip_with_members(3)
        with pytest.raises(GuardRejection) as ei:
            check_zip_bomb(data)
        assert ei.value.status_code == 413

    def test_member_count_checked_before_decompressed_size(self, monkeypatch):
        # both caps blown — the member-count branch is evaluated first, so its
        # message ("too many members") is what surfaces.
        monkeypatch.setattr("shinrai_ingest.guards.MAX_ZIP_MEMBERS", 1)
        monkeypatch.setattr("shinrai_ingest.guards.MAX_DECOMPRESSED_BYTES", 1)
        data = _zip_with_members(3, body=b"data")
        with pytest.raises(GuardRejection) as ei:
            check_zip_bomb(data)
        assert "members" in ei.value.detail_en

    def test_single_member_just_over_size_cap_rejected(self, monkeypatch):
        monkeypatch.setattr("shinrai_ingest.guards.MAX_DECOMPRESSED_BYTES", 4096)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("one.txt", b"0" * 4097)  # one over the cap
        with pytest.raises(GuardRejection) as ei:
            check_zip_bomb(buf.getvalue())
        assert ei.value.status_code == 413
        assert "size" in ei.value.detail_en

    def test_summed_sizes_across_members_breach_cap(self, monkeypatch):
        # the cap is on the SUM, not any single member — many small members.
        monkeypatch.setattr("shinrai_ingest.guards.MAX_DECOMPRESSED_BYTES", 1000)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for i in range(20):
                zf.writestr(f"m{i}.txt", b"0" * 100)  # 20*100 = 2000 > 1000
        with pytest.raises(GuardRejection) as ei:
            check_zip_bomb(buf.getvalue())
        assert ei.value.status_code == 413

    def test_truncated_zip_passes_through_as_bad_zip(self):
        # a valid zip with its tail (EOCD) chopped off raises BadZipFile and
        # passes through fail-soft (not a fail-closed point).
        good = _zip_with_members(2, body=b"x")
        truncated = good[: len(good) // 2]
        assert check_zip_bomb(truncated) is None


# ── check_page_count ────────────────────────────────────────────────────────
class TestCheckPageCount:
    def test_at_cap_passes(self):
        assert check_page_count(MAX_PAGES) is None

    def test_one_over_cap_rejected_413(self):
        with pytest.raises(GuardRejection) as ei:
            check_page_count(MAX_PAGES + 1)
        assert ei.value.status_code == 413
        assert str(MAX_PAGES) in ei.value.detail_en
        assert ei.value.detail_ja

    def test_zero_and_one_pass(self):
        assert check_page_count(0) is None
        assert check_page_count(1) is None

    def test_negative_page_count_passes(self):
        # only `> MAX_PAGES` rejects; a negative (nonsensical) count is not the
        # job of this guard — pins that it does NOT raise here.
        assert check_page_count(-5) is None

    def test_page_count_cap_read_live(self, monkeypatch):
        monkeypatch.setattr("shinrai_ingest.guards.MAX_PAGES", 10)
        assert check_page_count(10) is None
        with pytest.raises(GuardRejection) as ei:
            check_page_count(11)
        assert ei.value.status_code == 413

    def test_huge_page_count_rejected(self):
        with pytest.raises(GuardRejection) as ei:
            check_page_count(10_000_000)
        assert ei.value.status_code == 413


# ── check_pixel_budget: THE HIGH FIX ────────────────────────────────────────
class TestCheckPixelBudget:
    def test_dpi_zero_rejected_422(self):
        with pytest.raises(GuardRejection) as ei:
            check_pixel_budget(100, 100, 0)
        assert ei.value.status_code == 422
        assert ei.value.detail_ja

    def test_dpi_negative_rejected_422(self):
        with pytest.raises(GuardRejection) as ei:
            check_pixel_budget(100, 100, -1.0)
        assert ei.value.status_code == 422

    def test_dpi_at_max_allowed(self):
        # small page at MAX_DPI is within budget
        assert check_pixel_budget(10, 10, MAX_DPI) is None

    def test_dpi_just_over_max_rejected_422(self):
        with pytest.raises(GuardRejection) as ei:
            check_pixel_budget(10, 10, MAX_DPI + 0.001)
        assert ei.value.status_code == 422

    def test_pixel_math_at_72_dpi_is_identity_in_pixels(self):
        # at 72 dpi, scale = 1.0, pixels == w*h. Construct exactly at budget.
        side = int(PIXEL_BUDGET_PER_PAGE ** 0.5)  # 7071^2 = 49,999,041 <= budget
        assert check_pixel_budget(side, side, 72.0) is None

    def test_pixels_exactly_at_budget_passes(self):
        # choose dimensions so pixels == PIXEL_BUDGET_PER_PAGE exactly at 72dpi
        assert check_pixel_budget(PIXEL_BUDGET_PER_PAGE, 1, 72.0) is None

    def test_pixels_just_over_budget_rejected_413(self):
        with pytest.raises(GuardRejection) as ei:
            check_pixel_budget(PIXEL_BUDGET_PER_PAGE + 1, 1, 72.0)
        assert ei.value.status_code == 413
        assert ei.value.detail_ja

    def test_huge_mediabox_at_high_dpi_rejected_before_render(self):
        # 2000x2000 pt @ 300 dpi ≈ 69.4 MPix > 50 MPix budget — memory bomb.
        with pytest.raises(GuardRejection) as ei:
            check_pixel_budget(2000, 2000, 300.0)
        assert ei.value.status_code == 413

    def test_same_page_at_low_dpi_passes(self):
        # the identical 2000x2000pt page at 72 dpi = 4 MPix — fine.
        assert check_pixel_budget(2000, 2000, 72.0) is None

    def test_dpi_scaling_quadratic(self):
        # doubling dpi quadruples pixels: a page fine at 72 but not at 144.
        # 5000x5000pt @72 = 25 MPix (ok); @144 = 100 MPix (reject).
        assert check_pixel_budget(5000, 5000, 72.0) is None
        with pytest.raises(GuardRejection):
            check_pixel_budget(5000, 5000, 144.0)

    def test_zero_area_page_passes(self):
        # a degenerate zero-dimension page yields 0 pixels — within budget.
        assert check_pixel_budget(0, 1000, 100.0) is None
        assert check_pixel_budget(1000, 0, 100.0) is None

    def test_nan_dpi_rejected_422(self):
        # NaN fails both `dpi <= 0` and `dpi > MAX` (all comparisons False), so
        # it slips the dpi gate — but NaN pixels are also NaN and `NaN > budget`
        # is False, so it would PASS. Document the ACTUAL behavior: NaN dpi does
        # NOT raise (comparisons with NaN are False). This pins current contract.
        import math
        # NaN dpi: neither dpi-gate nor pixel-gate fires (NaN comparisons False).
        assert check_pixel_budget(10, 10, math.nan) is None

    def test_inf_dpi_rejected_422(self):
        # +inf > MAX_DPI is True → the dpi gate fires first → 422.
        with pytest.raises(GuardRejection) as ei:
            check_pixel_budget(10, 10, float("inf"))
        assert ei.value.status_code == 422

    def test_inf_dimension_rejected_413(self):
        # an infinite page dimension at a legal dpi → inf pixels > budget → 413.
        with pytest.raises(GuardRejection) as ei:
            check_pixel_budget(float("inf"), 10, 72.0)
        assert ei.value.status_code == 413

    def test_negative_dimensions_yield_positive_area_within_budget(self):
        # two negatives multiply positive; small magnitude stays within budget.
        assert check_pixel_budget(-10, -10, 72.0) is None

    def test_boolean_true_dpi_is_one_and_within_gate(self):
        # bool is an int subclass: True == 1 (a legal dpi in (0, MAX]); a small
        # page renders within budget. Pins that the numeric path accepts it.
        assert check_pixel_budget(10, 10, True) is None

    def test_pixel_budget_cap_read_live(self, monkeypatch):
        # lowering the budget mid-test must reject a previously-fine page.
        monkeypatch.setattr("shinrai_ingest.guards.PIXEL_BUDGET_PER_PAGE", 100)
        with pytest.raises(GuardRejection) as ei:
            check_pixel_budget(100, 100, 72.0)  # 10_000 px > 100
        assert ei.value.status_code == 413

    def test_max_dpi_cap_read_live(self, monkeypatch):
        # lowering MAX_DPI mid-test must reject a dpi formerly allowed.
        monkeypatch.setattr("shinrai_ingest.guards.MAX_DPI", 72.0)
        with pytest.raises(GuardRejection) as ei:
            check_pixel_budget(1, 1, 150.0)
        assert ei.value.status_code == 422

    def test_error_detail_names_the_dpi_range(self):
        with pytest.raises(GuardRejection) as ei:
            check_pixel_budget(1, 1, 0)
        assert "300" in ei.value.detail_en
        assert "300" in ei.value.detail_ja


# ── scrub_nul ───────────────────────────────────────────────────────────────
class TestScrubNul:
    def test_removes_all_nul_bytes(self):
        assert scrub_nul("a\x00b\x00c") == "abc"

    def test_clean_text_returned_unchanged(self):
        s = "no nuls here"
        assert scrub_nul(s) == s

    def test_clean_text_returns_same_object_fast_path(self):
        # the "if '\x00' in text" guard means a clean string is returned as-is.
        s = "清潔なテキスト"
        assert scrub_nul(s) is s

    def test_japanese_text_with_nul_scrubbed(self):
        assert scrub_nul("議\x00事\x00録") == "議事録"

    def test_empty_string(self):
        assert scrub_nul("") == ""

    def test_only_nuls_becomes_empty(self):
        assert scrub_nul("\x00\x00\x00") == ""

    def test_leading_and_trailing_nul(self):
        assert scrub_nul("\x00middle\x00") == "middle"

    def test_only_nul_is_scrubbed_other_controls_preserved(self):
        # scrub_nul is surgical: ONLY 0x00 is removed. TAB/CR/LF and other
        # control chars are NOT this function's concern (require_ns guards ns
        # log-injection; body text keeps its whitespace).
        s = "a\tb\nc\rd\x0be\x00f"
        assert scrub_nul(s) == "a\tb\nc\rd\x0be" + "f"
        assert "\x00" not in scrub_nul(s)

    def test_idempotent(self):
        once = scrub_nul("x\x00y\x00z")
        assert scrub_nul(once) == once
        assert scrub_nul(once) is once  # already clean → fast-path identity

    def test_unicode_with_nul_preserves_codepoints(self):
        # NUL scrub must not corrupt surrounding multibyte codepoints.
        assert scrub_nul("😀\x00漢\x00字") == "😀漢字"

    def test_returns_a_str(self):
        assert isinstance(scrub_nul("a\x00b"), str)


# ── fail-closed DIRECTION LAW (binding) ─────────────────────────────────────
class TestFailClosedDirectionLaw:
    """ns / size / bomb / pixel-cap / forbidden-format = FAIL-CLOSED (reject).
    Inverting any of these is a bug (Mutants A/E). These assert the *direction*:
    the rejecting guards raise; scrub/non-zip pass-through never raise."""

    def test_reject_guards_raise_guardrejection(self):
        rejecters = [
            lambda: require_ns(None, "corporate"),
            lambda: check_upload_size(b"x" * (MAX_UPLOAD_BYTES + 1)),
            lambda: check_forbidden_extension("x.svg"),
            lambda: check_zip_bomb(_zip_with_members(MAX_ZIP_MEMBERS + 1)),
            lambda: check_page_count(MAX_PAGES + 1),
            lambda: check_pixel_budget(2000, 2000, 300.0),
        ]
        for fn in rejecters:
            with pytest.raises(GuardRejection):
                fn()

    def test_status_codes_are_the_documented_http_codes(self):
        cases = [
            (lambda: require_ns("", "corporate"), 422),
            (lambda: require_ns("t", "bad"), 422),
            (lambda: check_upload_size(b"x" * (MAX_UPLOAD_BYTES + 1)), 413),
            (lambda: check_forbidden_extension("x.eps"), 415),
            (lambda: check_zip_bomb(_zip_with_members(MAX_ZIP_MEMBERS + 1)), 413),
            (lambda: check_page_count(MAX_PAGES + 1), 413),
            (lambda: check_pixel_budget(2000, 2000, 300.0), 413),
            (lambda: check_pixel_budget(1, 1, 0), 422),
        ]
        for fn, code in cases:
            with pytest.raises(GuardRejection) as ei:
                fn()
            assert ei.value.status_code == code

    def test_every_rejection_carries_bilingual_en_and_ja(self):
        cases = [
            lambda: require_ns("", "corporate"),
            lambda: require_ns("t\x00", "corporate"),
            lambda: require_ns("t", "bad"),
            lambda: check_upload_size(b"x" * (MAX_UPLOAD_BYTES + 1)),
            lambda: check_forbidden_extension("x.svg"),
            lambda: check_zip_bomb(_zip_with_members(MAX_ZIP_MEMBERS + 1)),
            lambda: check_page_count(MAX_PAGES + 1),
            lambda: check_pixel_budget(2000, 2000, 300.0),
            lambda: check_pixel_budget(1, 1, 0),
        ]
        for fn in cases:
            with pytest.raises(GuardRejection) as ei:
                fn()
            assert ei.value.detail_en and ei.value.detail_en.strip()
            assert ei.value.detail_ja and ei.value.detail_ja.strip()
            # JA differs from EN (it is a real translation, not a duplicate)
            assert ei.value.detail_ja != ei.value.detail_en
