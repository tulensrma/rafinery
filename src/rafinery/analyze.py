"""Image-quality / lens-condition analysis.

Computes per-image sharpness and haze/contrast metrics, and can compare two
time periods (before/after a suspected lens change — a smudge, a knock, a
cleaning) to see whether lens condition measurably changed, while controlling
for scene content.

Why the controls matter: raw sharpness/haze numbers are dominated by subject,
focus and aperture, not by the lens itself. So a naive before/after average is
meaningless. analyze (a) compares only within matched apertures, and (b)
establishes a control baseline by splitting the *before* period in half — if
the before/after change is no larger than that natural wander, there is no
detectable effect.
"""

from __future__ import annotations

import csv as csvmod
import glob
import math
import os
import statistics as st
from collections.abc import Callable
from datetime import datetime

import numpy as np
from PIL import Image

from . import meta, sheets

IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".tif", ".tiff")

LONG_EDGE = 2000  # normalize resolution so metrics compare across shots

# metrics and the direction a degrading lens (haze/smudge) pushes each one
METRICS = [
    "black_point",
    "dark_p10",
    "dyn_range",
    "rms_contrast",
    "sat_mean",
    "corner_center_ratio",
    "lap_global",
]
DEGRADE_DIR = {
    "black_point": +1,
    "dark_p10": +1,
    "dyn_range": -1,
    "rms_contrast": -1,
    "sat_mean": -1,
    "corner_center_ratio": -1,
    "lap_global": -1,
}
# floor for the %-change denominator: each metric's smallest meaningful
# scale, so zero/near-zero baselines yield large-but-*finite* deltas that
# stay comparable (an infinite control wander would mask any real change)
PCT_FLOOR = {
    "black_point": 1.0,  # one 8-bit luma level
    "dark_p10": 1.0,
    "dyn_range": 1.0,
    "rms_contrast": 1.0,
    "sat_mean": 0.01,
    "corner_center_ratio": 0.01,
    "lap_global": 1.0,
}


def _laplacian_var(gray: np.ndarray) -> float:
    lap = (
        -4.0 * gray[1:-1, 1:-1]
        + gray[:-2, 1:-1]
        + gray[2:, 1:-1]
        + gray[1:-1, :-2]
        + gray[1:-1, 2:]
    )
    return float(lap.var())


def _tile_sharpness(gray: np.ndarray, n: int = 3) -> np.ndarray:
    h, w = gray.shape
    ys = np.linspace(0, h, n + 1).astype(int)
    xs = np.linspace(0, w, n + 1).astype(int)
    grid = np.empty((n, n))
    for i in range(n):
        for j in range(n):
            grid[i, j] = _laplacian_var(gray[ys[i] : ys[i + 1], xs[j] : xs[j + 1]])
    return grid


def image_metrics(path: str) -> dict:
    """Sharpness + haze/contrast metrics for one image, at normalized size."""
    im = Image.open(path)
    im.draft("RGB", (LONG_EDGE, LONG_EDGE))  # fast partial JPEG decode
    im = im.convert("RGB")
    w, h = im.size
    scale = LONG_EDGE / max(w, h)
    if scale < 1:
        im = im.resize(
            (max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS
        )
    rgb = np.asarray(im, dtype=np.float32)
    gray = rgb @ np.array([0.299, 0.587, 0.114], dtype=np.float32)

    grid = _tile_sharpness(gray, 3)
    center = grid[1, 1]
    corners = float(np.mean([grid[0, 0], grid[0, 2], grid[2, 0], grid[2, 2]]))
    p1, _p50, p99 = np.percentile(gray, [1, 50, 99])
    dark = rgb.min(axis=2)
    mx, mn = rgb.max(axis=2), rgb.min(axis=2)
    sat = np.where(mx > 0, (mx - mn) / (mx + 1e-6), 0.0)

    return {
        "lap_global": round(_laplacian_var(gray), 3),
        "corner_center_ratio": round(
            corners / center if center > 0 else float("nan"), 4
        ),
        "black_point": round(float(p1), 2),
        "dyn_range": round(float(p99 - p1), 2),
        "rms_contrast": round(float(gray.std()), 3),
        "dark_p10": round(float(np.percentile(dark, 10)), 2),
        "sat_mean": round(float(sat.mean()), 4),
    }


def _median(rows, key):
    """Median of the *finite* values (flat/degenerate images can yield NaN
    metrics, e.g. corner_center_ratio with a zero-detail centre)."""
    vals = [r[key] for r in rows if r.get(key) is not None and math.isfinite(r[key])]
    return st.median(vals) if vals else float("nan")


def _pct_change(metric: str, ma: float, mb: float) -> float:
    """Percent change with the denominator floored at the metric's smallest
    meaningful scale. A black_point going 0 -> 20 must register as a huge
    (finite) change, not be dropped — and a control wander of 0 -> 1 must
    stay small enough that a real test change can still exceed it."""
    return 100.0 * (mb - ma) / max(abs(ma), PCT_FLOOR[metric])


def _bucket(rows, ap, tol=0.15):
    return [r for r in rows if r.get("aperture") and abs(r["aperture"] - ap) < tol]


def compare(rows: list[dict], split_dt) -> dict:
    """Split rows at split_dt and build a before/after comparison with a
    control baseline. Each row needs dt, aperture and the metric keys.
    Returns a structured report (dict) for the caller to render."""
    dated = [r for r in rows if r.get("dt") is not None]
    before = sorted([r for r in dated if r["dt"] < split_dt], key=lambda r: r["dt"])
    after = [r for r in dated if r["dt"] >= split_dt]
    mid = len(before) // 2
    control = (before[:mid], before[mid:])  # early vs late, no lens change

    apertures = sorted({round(r["aperture"], 1) for r in dated if r.get("aperture")})

    def section(a, b, wander=None):
        # wander: per-metric |delta%| from the control split at this aperture
        # (test sections only; None means this IS the control section). A test
        # delta is suspicious only if it exceeds that natural wander — with no
        # control baseline for a metric, nothing can credibly be flagged.
        out = []
        for m in METRICS:
            ma, mb = _median(a, m), _median(b, m)
            if math.isnan(ma) or math.isnan(mb):  # no finite data on a side
                continue
            dpct = _pct_change(m, ma, mb)
            suspicious = dpct * DEGRADE_DIR[m] > 0 and abs(dpct) > 8
            if suspicious and wander is not None:
                suspicious = m in wander and abs(dpct) > wander[m]
            out.append(
                {
                    "metric": m,
                    "a": ma,
                    "b": mb,
                    "delta_pct": round(dpct, 1),
                    "suspicious": suspicious,
                }
            )
        return out

    report = {
        "n_before": len(before),
        "n_after": len(after),
        "control": {},
        "test": {},
    }
    for ap in apertures:
        cb = [_bucket(control[0], ap), _bucket(control[1], ap)]
        ctrl_rows = None
        if cb[0] and cb[1]:
            ctrl_rows = section(cb[0], cb[1])
            report["control"][ap] = {
                "n_a": len(cb[0]),
                "n_b": len(cb[1]),
                "rows": ctrl_rows,
            }
        ba, aa = _bucket(before, ap), _bucket(after, ap)
        if ba and aa:
            # no control bucket at this aperture -> empty wander, so nothing
            # at this aperture can be flagged (deltas are still reported)
            wander = (
                {r["metric"]: abs(r["delta_pct"]) for r in ctrl_rows}
                if ctrl_rows
                else {}
            )
            report["test"][ap] = {
                "n_a": len(ba),
                "n_b": len(aa),
                "rows": section(ba, aa, wander),
            }

    # rank suspicious AFTER frames vs aperture-matched before (z-score sum)
    scored = []
    for r in after:
        ba = _bucket(before, round(r["aperture"], 1)) if r.get("aperture") else []
        if len(ba) < 5:
            continue
        score = 0.0
        for m in METRICS:
            vals = [x[m] for x in ba if math.isfinite(x[m])]
            if not vals or not math.isfinite(r[m]):
                continue  # NaN metrics contribute nothing, not NaN scores
            mu, sd = st.mean(vals), (st.pstdev(vals) or 1e-6)
            score += ((r[m] - mu) / sd) * DEGRADE_DIR[m]
        scored.append(
            {
                "file": r["file"],
                "aperture": r.get("aperture"),
                "iso": r.get("iso"),
                "score": round(score, 2),
            }
        )
    scored.sort(key=lambda x: x["score"], reverse=True)
    report["suspects"] = scored
    return report


def find_images(src: str) -> list[str]:
    """All image files in `src`, case-insensitive, de-duplicated and sorted."""
    seen: set[str] = set()
    for ext in IMAGE_EXTS:
        for pat in (ext, ext.upper()):
            seen.update(glob.glob(os.path.join(src, "*" + pat)))
    return sorted(seen)


def parse_split(s: str) -> datetime:
    """Parse a --split value: date, date+time, or full timestamp."""
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    raise ValueError(
        f"could not parse split datetime {s!r} (use e.g. '2024-08-01 14:00')"
    )


def run(
    src: str,
    csv_path: str | None = None,
    split: str | None = None,
    sheet_path: str | None = None,
    top: int = 12,
    on_progress: Callable[[int, int, str], None] | None = None,
) -> dict | None:
    """Compute metrics for all images in `src`; optionally write a CSV, and if
    `split` is given, build a before/after comparison (and a corner-crop sheet
    of the top suspects). Returns the comparison report, or None if no split."""
    if sheet_path and top < 1:
        raise ValueError(f"top must be at least 1 (got {top})")
    files = find_images(src)
    if not files:
        raise FileNotFoundError(f"no images found in {src}")
    rows = []
    for i, p in enumerate(files, 1):
        rows.append({"file": os.path.basename(p), "path": p, **image_metrics(p)})
        if on_progress:
            on_progress(i, len(files), os.path.basename(p))

    if csv_path:
        cols = ["file"] + METRICS
        with open(csv_path, "w", newline="") as fh:
            w = csvmod.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)

    if not split:
        return None

    if not meta.HAVE_EXIFTOOL:
        raise RuntimeError(
            "--split needs exiftool (for date/aperture/ISO). "
            "Install exiftool or run without --split."
        )
    ex = meta.exif_fields([r["path"] for r in rows])
    for r in rows:
        r.update(ex[r["path"]])
    if not any(r.get("dt") is not None and r.get("aperture") for r in rows):
        raise RuntimeError(
            "--split: no images had both DateTimeOriginal and aperture "
            "metadata, so a before/after comparison is not possible"
        )
    report = compare(rows, parse_split(split))
    if not report["n_before"] or not report["n_after"]:
        raise RuntimeError(
            f"--split {split!r} puts all dated images on one side "
            f"(before={report['n_before']}, after={report['n_after']}); "
            "adjust the split datetime"
        )
    if not report["test"]:
        raise RuntimeError(
            "--split: no aperture appears on both sides of the split, so "
            "there is nothing to compare (analyze only compares within "
            "matched apertures)"
        )

    if sheet_path and report["suspects"]:
        by_name = {r["file"]: r["path"] for r in rows}
        picks = [by_name[s["file"]] for s in report["suspects"][:top]]
        sheets.corners(picks, sheet_path)
        report["sheet"] = sheet_path
    return report


def format_report(report: dict) -> str:
    """Render a compare() report as plain text."""
    lines = [f"before: {report['n_before']}   after: {report['n_after']}", ""]

    def block(title, groups, name_a, name_b):
        lines.append(title)
        for ap, g in sorted(groups.items()):
            lines.append(f"  f/{ap}  ({name_a}={g['n_a']} vs {name_b}={g['n_b']})")
            for row in g["rows"]:
                flag = "  <-- suspicious" if row["suspicious"] else ""
                lines.append(
                    f"    {row['metric']:<20}{row['a']:>10.2f}"
                    f"{row['b']:>10.2f}{row['delta_pct']:>9.1f}%{flag}"
                )
        lines.append("")

    lines.append(
        "CONTROL — natural wander within the before-period (no lens change here):"
    )
    block("", report["control"], "early", "late")
    lines.append("TEST — before vs after, matched by aperture:")
    block("", report["test"], "before", "after")

    if report.get("suspects"):
        lines.append("Most suspicious AFTER frames (z-scored vs matched before):")
        lines.append(f"    {'file':<18}{'f/':>5}{'iso':>6}{'score':>9}")
        for s in report["suspects"][:15]:
            lines.append(
                f"    {s['file']:<18}{str(s['aperture'] or '-'):>5}"
                f"{str(s['iso'] or '-'):>6}{s['score']:>9.2f}"
            )
    if report.get("sheet"):
        lines.append(f"\nCorner-crop sheet of top suspects: {report['sheet']}")
    return "\n".join(lines)
