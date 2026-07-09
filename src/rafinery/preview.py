"""Build a comparison sheet so you can pick a punch level before batching.

Renders a few sample raws to neutral bases, applies each level, and lays them
out as a grid: one row per photo, columns = [base, level1, level2, ...].
"""

from __future__ import annotations

import os
import shutil
import tempfile

from PIL import Image, ImageDraw

from . import dt, grade
from .develop import find_raws

CELL_W = 460
PAD = 4
LABEL_H = 20


def _pick_samples(src: str, samples: list[str] | None, n: int) -> list[str]:
    if samples:
        out = []
        for s in samples:
            out.append(
                s if os.path.isabs(s) or os.path.exists(s) else os.path.join(src, s)
            )
        return out
    raws = find_raws(src)
    if not raws:
        raise FileNotFoundError(f"no raw files found in {src}")
    if len(raws) <= n:
        return raws
    step = len(raws) / n  # evenly spaced across the shoot
    return [raws[int(i * step)] for i in range(n)]


def build_preview(
    src: str,
    out_path: str,
    samples: list[str] | None = None,
    n: int = 6,
    levels: tuple[str, ...] = ("natural", "punchy", "extra"),
    width: int = 1600,
    darktable: str | None = None,
) -> str:
    unknown = [lv for lv in levels if lv not in grade.LEVELS]
    if unknown:
        raise ValueError(
            f"unknown level(s) {', '.join(unknown)}; choose from {list(grade.LEVELS)}"
        )
    if not samples and n < 1:
        raise ValueError(f"n must be at least 1 (got {n})")
    dtbin = dt.resolve_darktable(darktable)
    picks = _pick_samples(src, samples, n)
    cols = [("base", None), *[(lv, lv) for lv in levels]]
    config_dir = tempfile.mkdtemp(prefix="rafinery-dt-")

    try:
        rows = []  # each: (stem, {col_name: PIL image})
        with tempfile.TemporaryDirectory() as td:
            for raw in picks:
                stem = os.path.splitext(os.path.basename(raw))[0]
                base_png = os.path.join(td, stem + ".png")
                dt.render(dtbin, raw, base_png, config_dir, width=width, height=width)
                base = Image.open(base_png).convert("RGB")
                variants = {"base": base}
                for lv in levels:
                    variants[lv] = grade.grade(base.copy(), grade.LEVELS[lv], 0)
                rows.append((stem, variants))

        # layout: per-row height from that row's aspect (portrait/landscape)
        row_h = [round(CELL_W * v["base"].size[1] / v["base"].size[0]) for _, v in rows]
        W = len(cols) * (CELL_W + PAD) + PAD
        H = sum(h + LABEL_H + PAD for h in row_h) + PAD
        canvas = Image.new("RGB", (W, H), (20, 20, 20))
        d = ImageDraw.Draw(canvas)
        y = PAD
        for r, (stem, variants) in enumerate(rows):
            ch = row_h[r]
            for c, (name, _key) in enumerate(cols):
                im = variants[name].resize((CELL_W, ch), Image.LANCZOS)
                x = PAD + c * (CELL_W + PAD)
                d.rectangle([x, y, x + CELL_W, y + LABEL_H], fill=(0, 0, 0))
                d.text((x + 5, y + 5), f"{stem}   {name.upper()}", fill=(255, 255, 255))
                canvas.paste(im, (x, y + LABEL_H))
            y += ch + LABEL_H + PAD
        canvas.save(out_path, quality=92)
    finally:
        shutil.rmtree(config_dir, ignore_errors=True)
    return out_path
