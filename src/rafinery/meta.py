"""EXIF helpers built on exiftool (optional dependency).

If exiftool is not installed, ISO lookups return 0 (denoise simply stays off)
and metadata copying is skipped with a warning, rather than failing the run.
"""

from __future__ import annotations

import shutil
import subprocess

HAVE_EXIFTOOL = shutil.which("exiftool") is not None


def iso_map(raws: list[str]) -> dict[str, int]:
    """Map each raw path -> ISO in one exiftool call. Missing -> 0."""
    result = {r: 0 for r in raws}
    if not HAVE_EXIFTOOL or not raws:
        return result
    out = subprocess.run(
        ["exiftool", "-ISO", "-s3", "-T", "-q", *raws],
        capture_output=True,
        text=True,
    )
    for raw, line in zip(raws, out.stdout.splitlines()):
        line = line.strip()
        if line and line != "-":
            try:
                result[raw] = int(float(line.split()[0]))
            except ValueError:
                pass
    return result


def copy_metadata(src: str, dst: str) -> None:
    """Copy all metadata from `src` (the raw) into `dst` (the rendered JPEG),
    forcing Orientation=1 because darktable bakes rotation into the pixels.
    """
    if not HAVE_EXIFTOOL:
        return
    subprocess.run(
        [
            "exiftool",
            "-TagsFromFile",
            src,
            "-all:all",
            "-Orientation#=1",
            "-overwrite_original",
            "-q",
            dst,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
