"""Tests for the punch grade. These need only numpy/Pillow — no darktable."""

import numpy as np
from PIL import Image

from rafinery import grade


def _synthetic(seed=0):
    rng = np.random.default_rng(seed)
    arr = rng.integers(0, 256, size=(64, 96, 3), dtype=np.uint8)
    return Image.fromarray(arr, "RGB")


def test_levels_present():
    assert set(grade.LEVELS) == {"natural", "punchy", "extra"}


def test_grade_preserves_size_and_mode():
    im = _synthetic()
    out = grade.grade(im, grade.LEVELS["punchy"], iso=0)
    assert out.size == im.size
    assert out.mode == "RGB"


def test_chroma_denoise_noop_at_low_iso():
    im = _synthetic()
    same = grade.chroma_denoise(im, iso=200)
    assert list(same.getdata()) == list(im.convert("RGB").getdata())


def test_chroma_denoise_changes_high_iso():
    im = _synthetic()
    out = grade.chroma_denoise(im, iso=3200)
    assert list(out.getdata()) != list(im.convert("RGB").getdata())


def test_higher_level_more_saturated():
    """extra should not be less saturated than natural on a colorful image."""
    im = _synthetic(seed=3)

    def mean_sat(x):
        import colorsys

        px = list(x.convert("RGB").getdata())
        return sum(colorsys.rgb_to_hsv(*[c / 255 for c in p])[1] for p in px) / len(px)

    nat = mean_sat(grade.grade(im, grade.LEVELS["natural"], 0))
    ext = mean_sat(grade.grade(im, grade.LEVELS["extra"], 0))
    assert ext >= nat
