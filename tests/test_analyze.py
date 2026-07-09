"""Tests for analyze metrics and comparison. numpy/Pillow only."""

import math
from datetime import datetime

import numpy as np
import pytest
from PIL import Image

from rafinery import analyze, meta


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


def _row(i, day, black_point, aperture=5.6):
    return {
        "file": f"IMG{i}.jpg",
        "aperture": aperture,
        "dt": datetime(2026, 1, day),
        "black_point": black_point,
        "dark_p10": 10.0,
        "dyn_range": 200.0,
        "rms_contrast": 60.0,
        "sat_mean": 0.2,
        "corner_center_ratio": 0.8,
        "lap_global": 500.0,
    }


def test_suspicious_requires_exceeding_control_wander():
    # before-period drifts on its own: early half black_point 5, late half 10
    # -> control wander for black_point is +100%
    rows = [_row(i, 1 + i, 5.0 if i < 4 else 10.0) for i in range(8)]
    # after at 12: +60% vs before median 7.5 — degradation direction and >8%,
    # but *within* the control's natural wander -> not suspicious
    rows += [_row(8 + i, 20 + i, 12.0) for i in range(4)]
    rep = analyze.compare(rows, datetime(2026, 1, 15))
    bp = [r for r in rep["test"][5.6]["rows"] if r["metric"] == "black_point"][0]
    assert not bp["suspicious"]

    # after at 40: +433%, clearly beyond the control wander -> suspicious
    rows2 = rows[:8] + [_row(8 + i, 20 + i, 40.0) for i in range(4)]
    rep2 = analyze.compare(rows2, datetime(2026, 1, 15))
    bp2 = [r for r in rep2["test"][5.6]["rows"] if r["metric"] == "black_point"][0]
    assert bp2["suspicious"]


def test_zero_baseline_change_is_not_dropped():
    # black_point 0 -> 20 is the classic haze signature; a zero baseline must
    # not silently drop the metric (control halves stay 0 -> wander is 0%).
    # The floored denominator keeps the delta finite: 100*20/max(0,1) = 2000%.
    rows = [_row(i, 1 + i, 0.0) for i in range(8)]
    rows += [_row(8 + i, 20 + i, 20.0) for i in range(4)]
    rep = analyze.compare(rows, datetime(2026, 1, 15))
    bp = [r for r in rep["test"][5.6]["rows"] if r["metric"] == "black_point"][0]
    assert math.isfinite(bp["delta_pct"]) and bp["delta_pct"] == 2000.0
    assert bp["suspicious"]


def test_zero_baseline_control_wander_stays_finite():
    # control wanders 0 -> 1 (small in absolute terms); a real test change
    # (0.5 -> 20) must still be able to exceed it — an infinite control
    # wander would mask every real change at that aperture
    rows = [_row(i, 1 + i, 0.0 if i < 4 else 1.0) for i in range(8)]
    rows += [_row(8 + i, 20 + i, 20.0) for i in range(4)]
    rep = analyze.compare(rows, datetime(2026, 1, 15))
    ctrl = [r for r in rep["control"][5.6]["rows"] if r["metric"] == "black_point"][0]
    assert math.isfinite(ctrl["delta_pct"])  # 100*1/max(0,1) = 100%
    bp = [r for r in rep["test"][5.6]["rows"] if r["metric"] == "black_point"][0]
    # before median 0.5 -> after 20: 100*19.5/max(0.5,1) = 1950% > 100%
    assert bp["delta_pct"] > ctrl["delta_pct"]
    assert bp["suspicious"]


def test_nan_metrics_are_excluded_not_propagated():
    # flat images make corner_center_ratio NaN; it must drop out of the
    # sections and contribute nothing (not NaN) to suspect scores
    rows = [_row(i, 1 + i, 5.0) for i in range(8)]
    rows += [_row(8 + i, 20 + i, 6.0) for i in range(4)]
    for r in rows:
        r["corner_center_ratio"] = float("nan")
    rep = analyze.compare(rows, datetime(2026, 1, 15))
    metrics = [r["metric"] for r in rep["test"][5.6]["rows"]]
    assert "corner_center_ratio" not in metrics
    assert rep["suspects"] and all(math.isfinite(s["score"]) for s in rep["suspects"])


def test_no_control_baseline_means_no_suspicion():
    # f/5.6 spans the whole before-period; f/2.8 only appears in its late
    # half, so f/2.8 has no control bucket and can never be flagged — even
    # with a huge degradation-direction delta. Its deltas are still reported.
    rows = [_row(i, 1 + i, 5.0) for i in range(8)]  # f/5.6, days 1-8
    rows += [_row(8 + i, 9 + i, 5.0, aperture=2.8) for i in range(4)]  # days 9-12
    rows += [_row(12 + i, 20 + i, 50.0, aperture=2.8) for i in range(4)]  # after
    rep = analyze.compare(rows, datetime(2026, 1, 15))
    assert 2.8 not in rep["control"]
    assert 2.8 in rep["test"]
    bp = [r for r in rep["test"][2.8]["rows"] if r["metric"] == "black_point"][0]
    assert bp["delta_pct"] > 8 and not bp["suspicious"]


def _make_images(tmp_path, n=4):
    rng = np.random.default_rng(0)
    for i in range(n):
        _write(tmp_path, f"img{i}.jpg", rng.integers(0, 256, (40, 60, 3)))


def test_split_errors_when_metadata_missing(tmp_path, monkeypatch):
    _make_images(tmp_path)
    monkeypatch.setattr(meta, "HAVE_EXIFTOOL", True)
    monkeypatch.setattr(
        meta,
        "exif_fields",
        lambda files: {f: {"dt": None, "aperture": None, "iso": None} for f in files},
    )
    with pytest.raises(RuntimeError, match="DateTimeOriginal and aperture"):
        analyze.run(str(tmp_path), split="2026-01-01")


def test_split_errors_when_all_images_on_one_side(tmp_path, monkeypatch):
    _make_images(tmp_path)
    monkeypatch.setattr(meta, "HAVE_EXIFTOOL", True)
    monkeypatch.setattr(
        meta,
        "exif_fields",
        lambda files: {
            f: {"dt": datetime(2026, 1, 1), "aperture": 5.6, "iso": 200} for f in files
        },
    )
    with pytest.raises(RuntimeError, match="one side"):
        analyze.run(str(tmp_path), split="2027-01-01")


def test_split_errors_when_no_aperture_matches_across_split(tmp_path, monkeypatch):
    _make_images(tmp_path)
    monkeypatch.setattr(meta, "HAVE_EXIFTOOL", True)

    def fake_exif(files):
        out = {}
        for i, f in enumerate(sorted(files)):
            before = i < 2
            out[f] = {
                "dt": datetime(2026, 1 if before else 2, 1),
                "aperture": 2.8 if before else 8.0,
                "iso": 200,
            }
        return out

    monkeypatch.setattr(meta, "exif_fields", fake_exif)
    with pytest.raises(RuntimeError, match="no aperture appears on both sides"):
        analyze.run(str(tmp_path), split="2026-01-15")


def test_sheet_rejects_nonpositive_top(tmp_path):
    with pytest.raises(ValueError, match="top must be at least 1"):
        analyze.run(str(tmp_path), split="2026-01-01", sheet_path="s.jpg", top=0)
