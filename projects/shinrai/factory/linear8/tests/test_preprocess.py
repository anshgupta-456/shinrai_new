"""Stage 1b — the preprocessing variant cache."""

from pathlib import Path

import numpy as np
import pytest

from linear8 import VARIANTS, preprocess, raster

FIXTURES = Path(__file__).parent / "fixtures"


def _page(tmp_path: Path):
    return raster(FIXTURES / "blank.png", tmp_path).pages[0]


def _colour_page(tmp_path: Path):
    """A white page with black ink, a yellow highlighter stripe and a red mark."""
    import cv2

    img = np.full((120, 200, 3), 255, dtype=np.uint8)
    img[40:70, 20:160] = (60, 255, 255)      # BGR: yellow highlighter
    img[10:20, 10:60] = (0, 0, 0)            # black ink
    img[90:100, 20:80] = (40, 40, 220)       # BGR: red pen
    path = tmp_path / "colour.png"
    cv2.imwrite(str(path), img)
    return raster(path, tmp_path / "r").pages[0]


def test_every_named_variant_is_available(tmp_path: Path):
    pre = preprocess(_page(tmp_path))
    assert pre.names() == VARIANTS
    for name in VARIANTS:
        assert pre.get(name) is not None


def test_original_stays_rgb_and_every_other_variant_is_derived(tmp_path: Path):
    """Spec §4.1 1b: colour is extracted BEFORE any greyscale conversion.

    `original` must keep three channels. If it is ever greyscaled in place, the
    16% of pages carrying highlighter lose the customer's own emphasis marks and
    nothing downstream can recover them.
    """
    pre = preprocess(_page(tmp_path))
    assert pre.get("original").ndim == 3
    assert pre.get("original").shape[2] == 3
    assert pre.get("gray").ndim == 2


def test_colour_survives_preprocessing(tmp_path: Path):
    """The evidence that the rule held, not just the assertion that it did."""
    pre = preprocess(_colour_page(tmp_path))
    ink, highlighter, red = pre.colour()
    assert ink > 0
    assert highlighter > 1000, "the yellow stripe must survive"
    assert red > 200, "the red mark must survive"
    # and it is still there after every greyscale variant has been built
    for name in ("gray", "clahe", "binary", "adaptive", "deskewed"):
        pre.get(name)
    assert pre.colour() == (ink, highlighter, red)


def test_an_unknown_variant_raises_rather_than_returning_a_default(tmp_path: Path):
    """A typo'd name must not read as 'nothing there'."""
    pre = preprocess(_page(tmp_path))
    with pytest.raises(KeyError):
        pre.get("greyscale")


def test_variants_are_cached_not_recomputed(tmp_path: Path):
    pre = preprocess(_page(tmp_path))
    assert pre.get("clahe") is pre.get("clahe")
    assert preprocess(pre.page).get("gray") is pre.get("gray")


def test_upscaled_3x_is_three_times(tmp_path: Path):
    pre = preprocess(_page(tmp_path))
    gray = pre.get("gray")
    up = pre.get("upscaled_3x")
    assert up.shape[0] == gray.shape[0] * 3
    assert up.shape[1] == gray.shape[1] * 3


def test_dewarp_is_identity_on_a_flat_scan(tmp_path: Path):
    """Additional, never a replacement.

    On a flat page the ink quad is the frame, so the homography is the identity by
    construction. If this ever distorts a flat scan it would corrupt every measured
    span on the page, which is why it is a variant nothing is forced to consume.
    """
    import cv2

    img = np.full((120, 200), 255, dtype=np.uint8)
    cv2.rectangle(img, (10, 10), (189, 109), 0, 2)
    path = tmp_path / "flat.png"
    cv2.imwrite(str(path), img)
    pre = preprocess(raster(path, tmp_path / "r").pages[0])
    gray, dewarped = pre.get("gray"), pre.get("dewarped")
    assert dewarped.shape == gray.shape
    assert float(np.mean(np.abs(gray.astype(int) - dewarped.astype(int)))) < 6.0


def test_a_cached_variant_cannot_be_mutated_by_one_consumer(tmp_path: Path):
    """The cache has two consumers by design; a numpy array is mutable.

    Stage 2's treatment grid and Stage 3's geometry both draw from here. Without
    freezing, an in-place threshold or draw by one silently poisons the other's
    view of the same page -- wrong geometry, no error, no trace.
    """
    pre = preprocess(_page(tmp_path))
    gray = pre.get("gray")
    with pytest.raises(ValueError):
        gray[0, 0] = 7
    assert pre.get("gray")[0, 0] == gray[0, 0]


def test_an_unreadable_page_names_the_file(tmp_path: Path):
    """cv2.imread returns None rather than raising; without a check the failure
    surfaces inside cvtColor as an opaque error naming no file."""
    from linear8.preprocess import _original

    with pytest.raises(OSError, match="missing or undecodable"):
        _original(str(tmp_path / "nope.png"))


def test_cache_is_sized_in_pages_not_entries():
    """147.6 MB of variants per real page -- an entry-count cap is a memory bomb."""
    from linear8.preprocess import CACHE_PAGES, VARIANTS, _variant

    assert _variant.cache_info().maxsize == CACHE_PAGES * len(VARIANTS)
    assert CACHE_PAGES <= 4


def test_learned_restoration_names_are_on_the_menu():
    """Spec §4.1 1b: restored_esrgan and restored_swinir are always-additional variants."""
    assert "restored_esrgan" in VARIANTS
    assert "restored_swinir" in VARIANTS
    assert VARIANTS.index("restored_esrgan") > VARIANTS.index("original")
    assert VARIANTS.index("restored_swinir") > VARIANTS.index("original")


def test_undeployed_restore_is_an_empty_array_not_a_fallback(tmp_path: Path):
    """Spec §6.1.1: a model that is not deployed contributes an empty set.

    Falling back to gray would make 'undeployed' indistinguishable from an
    identity restore, and a later producer would treat invented-looking strokes
    as present. Empty shape is the honest empty set.
    """
    pre = preprocess(_page(tmp_path))
    gray = pre.get("gray")
    for name in ("restored_esrgan", "restored_swinir"):
        restored = pre.get(name)
        assert restored.size == 0
        assert restored.shape != gray.shape


def test_restore_does_not_replace_original_or_gray(tmp_path: Path):
    """Additional, never a replacement -- original still feeds its own producers."""
    pre = preprocess(_page(tmp_path))
    original = pre.get("original")
    gray = pre.get("gray")
    pre.get("restored_esrgan")
    pre.get("restored_swinir")
    assert pre.get("original") is original
    assert pre.get("gray") is gray
    assert original.ndim == 3
    assert gray.ndim == 2


def test_a_deployed_restore_returns_the_runner_pixels(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """When a runner is registered and weights exist, those pixels are what get() returns.

    The model's own numbers are not stored here -- this module yields pixels, and
    geometry re-fits later. The assertion is only that undeployed emptiness is
    not what a deployed call produces.
    """
    import linear8.restore as restore

    sentinel = np.full((6, 7), 11, dtype=np.uint8)
    weights = tmp_path / "esrgan.pth"
    weights.write_bytes(b"weights")
    monkeypatch.setenv("FACTORY_ESRGAN_WEIGHTS", str(weights))
    monkeypatch.setitem(restore.RUNNERS, "esrgan", lambda rgb: sentinel)
    page = _page(tmp_path)
    from linear8.preprocess import _variant

    _variant.cache_clear()
    restored = preprocess(page).get("restored_esrgan")
    assert restored.shape == (6, 7)
    assert int(restored[0, 0]) == 11
    _variant.cache_clear()


def test_a_japanese_path_is_readable(tmp_path: Path):
    """61% of this corpus could not be preprocessed at all.

    `cv2.imread` hands the path to the C++ runtime as a narrow (ANSI) string on
    Windows, so any non-ASCII character makes it silently return None. 42 of the
    69 drawings carry Japanese customer names in their path, so every variant,
    the whole 24-treatment ladder and all of Stage 3's geometry were unreachable
    for them. Reading the bytes in Python and decoding the buffer has no path in
    it.
    """
    import cv2
    import numpy as np

    folder = tmp_path / "008_有限会社 秋山特殊鋼_66140001"
    folder.mkdir(parents=True)
    path = folder / "page_01.png"
    # Written with encode + Path.write_bytes: `cv2.imwrite` takes a path too and
    # fails on this name for exactly the same reason. Stage 1 itself writes page
    # PNGs through PIL `Image.save`, which handles the wide path correctly --
    # which is why the 69-file raster succeeded while preprocess could not read
    # what it had written.
    ok, buf = cv2.imencode(".png", np.full((40, 60, 3), 255, dtype=np.uint8))
    assert ok
    path.write_bytes(buf.tobytes())
    assert path.is_file() and not str(path).isascii()

    from linear8.preprocess import _original

    assert cv2.imread(str(path), cv2.IMREAD_COLOR) is None, (
        "if imread ever learns to do this, the workaround can go"
    )
    page = _original(str(path))
    assert page.shape == (40, 60, 3)

