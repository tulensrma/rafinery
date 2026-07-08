"""Visual contact sheets for the human eye. READ-ONLY on the images.

`corners` is the key one for lens diagnostics: a strip of 100% crops
[top-left | centre | bottom-right] per image, where a localized smudge or
soft patch shows up plainly regardless of subject.
"""

from __future__ import annotations

import os

from PIL import Image, ImageDraw

PAD = 6
LABEL_H = 20


def _label(canvas, x, y, text, w=260):
    d = ImageDraw.Draw(canvas)
    d.rectangle([x, y, x + w, y + LABEL_H], fill=(0, 0, 0))
    d.text((x + 4, y + 4), text, fill=(255, 255, 255))


def thumbs(files: list[str], out: str, cell: int = 360, cols: int = 4) -> str:
    ims = []
    for f in files:
        im = Image.open(f).convert("RGB")
        w, h = im.size
        s = cell / max(w, h)
        ims.append(
            (
                os.path.basename(f),
                im.resize((round(w * s), round(h * s)), Image.LANCZOS),
            )
        )
    cw = max(i.size[0] for _, i in ims)
    rowh = max(i.size[1] for _, i in ims) + LABEL_H
    cols = min(cols, len(ims))
    rows = (len(ims) + cols - 1) // cols
    canvas = Image.new(
        "RGB", (cols * (cw + PAD) + PAD, rows * (rowh + PAD) + PAD), (30, 30, 30)
    )
    for k, (name, im) in enumerate(ims):
        r, c = divmod(k, cols)
        x, y = PAD + c * (cw + PAD), PAD + r * (rowh + PAD)
        canvas.paste(im, (x, y + LABEL_H))
        _label(canvas, x, y, name)
    canvas.save(out, quality=92)
    return out


def corners(files: list[str], out: str, crop: int = 500, thumb: int = 320) -> str:
    """One row per image: 100% crops of [top-left, centre, bottom-right]."""
    names = ["TL corner", "centre", "BR corner"]
    strips = []
    for f in files:
        im = Image.open(f).convert("RGB")
        w, h = im.size
        cc = min(crop, w, h)
        boxes = [
            (0, 0, cc, cc),
            ((w - cc) // 2, (h - cc) // 2, (w - cc) // 2 + cc, (h - cc) // 2 + cc),
            (w - cc, h - cc, w, h),
        ]
        strip = Image.new(
            "RGB", (3 * (thumb + PAD) + PAD, thumb + LABEL_H + PAD), (30, 30, 30)
        )
        for j, box in enumerate(boxes):
            c = im.crop(box).resize((thumb, thumb), Image.LANCZOS)
            x = PAD + j * (thumb + PAD)
            strip.paste(c, (x, LABEL_H))
            _label(strip, x, 0, f"{os.path.basename(f)} {names[j]}")
        strips.append(strip)
    W = max(s.size[0] for s in strips)
    H = sum(s.size[1] for s in strips) + PAD * (len(strips) + 1)
    canvas = Image.new("RGB", (W, H), (15, 15, 15))
    y = PAD
    for s in strips:
        canvas.paste(s, (0, y))
        y += s.size[1] + PAD
    canvas.save(out, quality=92)
    return out
