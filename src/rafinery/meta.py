"""EXIF helpers built on exiftool (optional dependency).

If exiftool is not installed, ISO lookups return 0 (denoise simply stays off)
and metadata copying is skipped with a warning, rather than failing the run.
"""

from __future__ import annotations

import shutil
import subprocess
from datetime import datetime

HAVE_EXIFTOOL = shutil.which("exiftool") is not None


def exif_fields(files: list[str]) -> dict[str, dict]:
    """Map each image path -> {dt, aperture, iso} via one exiftool call.
    Missing values are None. Returns all-None dicts if exiftool is absent.
    """
    result: dict[str, dict] = {
        f: {"dt": None, "aperture": None, "iso": None} for f in files
    }
    if not HAVE_EXIFTOOL or not files:
        return result
    out = subprocess.run(
        [
            "exiftool",
            "-DateTimeOriginal",
            "-Aperture",
            "-ISO",
            "-T",
            "-q",
            "-d",
            "%Y-%m-%d %H:%M:%S",
            *files,
        ],
        capture_output=True,
        text=True,
    )
    for f, line in zip(files, out.stdout.splitlines()):
        parts = line.rstrip("\n").split("\t")
        if len(parts) < 3:
            continue
        d, ap, iso = parts[0], parts[1], parts[2]
        if d and d != "-":
            try:
                result[f]["dt"] = datetime.strptime(d, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                pass
        if ap and ap != "-":
            try:
                result[f]["aperture"] = float(ap)
            except ValueError:
                pass
        if iso and iso != "-":
            try:
                result[f]["iso"] = int(float(iso.split()[0]))
            except ValueError:
                pass
    return result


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

    No-op without exiftool (graceful degradation), but if exiftool *is*
    present and fails, raises RuntimeError so the caller does not promote a
    JPEG that violates the metadata/Orientation invariant.
    """
    if not HAVE_EXIFTOOL:
        return
    proc = subprocess.run(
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
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or "").strip().splitlines()
        raise RuntimeError(
            f"exiftool failed copying metadata to {dst}: "
            f"{detail[-1] if detail else f'exit code {proc.returncode}'}"
        )
