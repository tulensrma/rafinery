"""Tests for analyze metrics and comparison. numpy/Pillow only."""

from datetime import datetime

import numpy as np
from PIL import Image

from rafinery import analyze


def _write(tmp_path, name, arr):
    p = tmp_path / name
    Image.fromarray(arr.astype(np.uint8), "RGB").save(p)
    return str(p)


def test_image_metrics_keys(tmp_path):
    rng = np.random.default_rng(0)
    p = _write(tmp_path, "a.jpg", rng.integers(0, 256, (80, 120, 3)))
    m = analyze.image_metrics(p)
    for k in analyze.METRICS:
        assert k in m


def test_sharp_image_scores_higher_than_blurred(tmp_path):
    from PIL import ImageFilter

    rng = np.random.default_rng(1)
    sharp = Image.fromarray(rng.integers(0, 256, (200, 200, 3)).astype(np.uint8), "RGB")
    sp = tmp_path / "sharp.png"
    sharp.save(sp)
    blur = sharp.filter(ImageFilter.GaussianBlur(5))
    bp = tmp_path / "blur.png"
    blur.save(bp)
    assert (
        analyze.image_metrics(str(sp))["lap_global"]
        > analyze.image_metrics(str(bp))["lap_global"]
    )


def test_parse_split_formats():
    assert analyze.parse_split("2024-08-01") == datetime(2024, 8, 1)
    assert analyze.parse_split("2024-08-01 14:00") == datetime(2024, 8, 1, 14, 0)


def test_compare_splits_and_ranks():
    # 12 synthetic rows, all f/5.6; after-frames hazier (higher black_point)
    rows = []
    for i in range(12):
        after = i >= 8
        rows.append(
            {
                "file": f"IMG{i}.jpg",
                "aperture": 5.6,
                "dt": datetime(2026, 1, 1 + i),
                "black_point": 20.0 if after else 5.0,
                "dark_p10": 30.0 if after else 10.0,
                "dyn_range": 200.0,
                "rms_contrast": 40.0 if after else 60.0,
                "sat_mean": 0.2,
                "corner_center_ratio": 0.8,
                "lap_global": 500.0,
            }
        )
    rep = analyze.compare(rows, datetime(2026, 1, 9))
    assert rep["n_before"] == 8 and rep["n_after"] == 4
    assert 5.6 in rep["test"]
    # black_point rising is flagged suspicious
    bp = [r for r in rep["test"][5.6]["rows"] if r["metric"] == "black_point"][0]
    assert bp["suspicious"]
