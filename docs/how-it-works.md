# How rafinery works

rafinery is a thin, opinionated pipeline on top of two mature tools
(darktable, exiftool) plus a small Pillow grade.

## Per-photo pipeline

```
raw file
  │
  ▼  darktable-cli (isolated config, in-memory library)
neutral base render  ── demosaic, white balance, filmic highlight/shadow
  │                     recovery, color, lens correction
  ▼  rafinery grade (Pillow)
  ├─ ISO-gated chroma denoise   (blur Cb/Cr only; luma detail preserved)
  ├─ brightness
  ├─ local contrast / "clarity" (large-radius unsharp mask)
  ├─ global contrast
  ├─ vibrance / saturation
  └─ capture sharpening         (small-radius unsharp mask)
  │
  ▼  save JPEG (quality 95)
  ▼  exiftool: copy all metadata from the raw, force Orientation=1
output JPEG
```

## Design choices

- **darktable for the raw stage, not the look.** darktable's scene-referred
  default already does excellent demosaic and highlight recovery. Its *look*
  presets store parameters as binary blobs authored in the GUI, which are
  impractical to drive headless — so rafinery does the look itself, in code,
  where every parameter is legible and tweakable.

- **The grade runs in display-referred sRGB** (on darktable's 8-bit output),
  the same space Lightroom-style sliders operate in. Simple, predictable, and
  Pillow-only so it has no heavy dependencies.

- **Chroma-only denoise.** Color-noise blotches are the objectionable part of
  high-ISO noise; luma grain is film-like and best left for a dedicated
  denoiser on keepers. rafinery blurs only the Cb/Cr channels, gated by ISO,
  so low-ISO frames are untouched.

- **Orientation.** darktable bakes rotation into the pixels, so the output
  must declare `Orientation=1`; otherwise EXIF-aware viewers would rotate an
  already-upright image. rafinery forces this after copying metadata.

- **Safety & resumability.** Originals are read-only. Output goes to a
  separate folder. One temp file exists at a time (low disk). Existing outputs
  are skipped so runs resume cleanly.

## Limitations

- The look is a single consistent grade, not per-image auto-optimization —
  by design, it's a *baseline* to hand-tune.
- White balance is left as the camera recorded it; strong tungsten casts get
  more saturated under the punch and are best corrected per-image later.
- darktable's own profiled denoise (which acts on linear raw data) is not used;
  rafinery's chroma denoise is a lighter, display-referred substitute.

## The `analyze` command

`analyze` is a separate, self-contained tool for image-quality measurement and
lens-condition change detection. It needs only numpy/Pillow (plus exiftool for
the `--split` comparison) — no darktable.

Per image, at a normalized resolution, it computes:

- **Sharpness** — variance of the Laplacian, globally and on a 3×3 tile grid.
  The tiles yield a **corner/center ratio**, which flags *localized* softness
  (a smudge in one region) largely independent of subject.
- **Haze / contrast** — black-point (1st percentile luma; haze lifts it),
  dynamic range, RMS contrast, dark-channel level, and mean saturation.

Why the two controls matter: absolute sharpness/haze numbers are dominated by
subject, focus and aperture, not by the lens. So the before/after comparison

1. compares **only within matched apertures**, and
2. establishes a **control baseline** by splitting the *before* period in half
   and comparing those halves — this quantifies the natural shot-to-shot wander
   with no lens change.

A change is only credible if it (a) points in the degradation direction
(black-point up, contrast/saturation/corner-sharpness down), (b) exceeds the
control's wander, and (c) is *consistent across apertures*. Suspicious frames
are ranked by a z-scored sum of the metrics versus their aperture-matched
before-set, and the top ones can be dumped to a 100% corner-crop sheet for the
final call — which belongs to your eyes, not the statistics.
