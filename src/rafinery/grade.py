"""The "punch" grade applied on top of darktable's neutral base render.

Pipeline order: ISO-gated chroma denoise -> brightness -> local-contrast
"clarity" (large-radius unsharp) -> global contrast -> vibrance/saturation
-> capture sharpening. Pure Pillow, so it works anywhere numpy/Pillow do.

Levels go from gentle ("natural") to strong ("extra"); "punchy" is the
recommended baseline. Tune or add your own in LEVELS.
"""

from __future__ import annotations

from PIL import Image, ImageEnhance, ImageFilter

LEVELS: dict[str, dict] = {
    #            bright  clarity(radius,pct)  contrast  saturation  sharpen_pct
    "natural": dict(bright=1.02, cl_r=40, cl_p=22, contrast=1.08, sat=1.12, sharp=60),
    "punchy": dict(bright=1.03, cl_r=60, cl_p=40, contrast=1.15, sat=1.22, sharp=90),
    "extra": dict(bright=1.04, cl_r=80, cl_p=60, contrast=1.22, sat=1.35, sharp=110),
}


def chroma_denoise(im: Image.Image, iso: int) -> Image.Image:
    """Blur only the Cb/Cr (color) channels to remove color-noise blotches
    while preserving luminance detail. Radius scales with ISO; no-op below 400.
    """
    if iso < 400:
        return im
    radius = 1.0 if iso < 640 else (1.6 if iso < 1600 else 2.4)
    y, cb, cr = im.convert("YCbCr").split()
    cb = cb.filter(ImageFilter.GaussianBlur(radius))
    cr = cr.filter(ImageFilter.GaussianBlur(radius))
    return Image.merge("YCbCr", (y, cb, cr)).convert("RGB")


def grade(im: Image.Image, params: dict, iso: int = 0) -> Image.Image:
    """Apply a punch grade. `params` is one of the LEVELS dicts; `iso` gates
    the optional chroma denoise (pass 0 to disable)."""
    im = im.convert("RGB")
    im = chroma_denoise(im, iso)
    im = ImageEnhance.Brightness(im).enhance(params["bright"])
    # local contrast / clarity: large-radius, low-strength unsharp
    im = im.filter(
        ImageFilter.UnsharpMask(
            radius=params["cl_r"], percent=params["cl_p"], threshold=0
        )
    )
    im = ImageEnhance.Contrast(im).enhance(params["contrast"])
    im = ImageEnhance.Color(im).enhance(params["sat"])
    # capture sharpening: small radius
    im = im.filter(
        ImageFilter.UnsharpMask(radius=2, percent=params["sharp"], threshold=2)
    )
    return im
