"""Batch develop: raw -> darktable base -> punch+denoise grade -> JPEG.

Reads raw files only; writes JPEGs to a separate output directory. One temp
image at a time (low disk). Resumable (skips existing outputs); outputs are
written atomically (temp name, renamed after save + metadata stamp), so a
partial file from an interrupted run is never mistaken for a finished one.
Per-file failures are counted and skipped, never aborting the whole run.
"""

from __future__ import annotations

import glob
import os
import shutil
import tempfile
from collections.abc import Callable

from PIL import Image

from . import dt, grade, meta

RAW_EXTS = (".raf", ".cr2", ".cr3", ".nef", ".arw", ".dng", ".orf", ".rw2")


def find_raws(src: str) -> list[str]:
    """All raw files in `src`, case-insensitive, de-duplicated and sorted."""
    seen: set[str] = set()
    for ext in RAW_EXTS:
        for pat in (ext, ext.upper()):
            for p in glob.glob(os.path.join(src, "*" + pat)):
                seen.add(p)
    return sorted(seen)


def output_names(raws: list[str]) -> dict[str, str]:
    """Map each raw path to a unique output JPEG basename.

    Same-stem raws (IMG001.RAF + IMG001.DNG) would otherwise collide on
    IMG001.jpg and silently lose one output; such stems get the raw extension
    folded into the name (IMG001.raf.jpg, IMG001.dng.jpg). Stems are grouped
    case-insensitively because the output filesystem may be too.
    """
    groups: dict[str, list[str]] = {}
    for r in raws:
        stem = os.path.splitext(os.path.basename(r))[0]
        groups.setdefault(stem.lower(), []).append(r)
    names: dict[str, str] = {}
    for group in groups.values():
        for r in group:
            stem, ext = os.path.splitext(os.path.basename(r))
            if len(group) == 1:
                names[r] = stem + ".jpg"
            else:
                names[r] = f"{stem}.{ext.lstrip('.').lower()}.jpg"

    # disambiguation is per-group; pathological inputs (A.RAF + A.DNG +
    # A.raf.NEF) can still collide across groups — refuse those up front
    # rather than silently skipping a raw mid-run
    by_out: dict[str, list[str]] = {}
    for r, n in names.items():
        by_out.setdefault(n.lower(), []).append(r)
    clashes = [rs for rs in by_out.values() if len(rs) > 1]
    if clashes:
        detail = "; ".join(
            f"{' + '.join(sorted(os.path.basename(r) for r in rs))} -> {names[min(rs)]}"
            for rs in sorted(clashes, key=min)
        )
        raise ValueError(
            f"output filename collision ({detail}); rename the offending raws"
        )
    return names


def develop(
    src: str,
    out_dir: str,
    level: str = "punchy",
    denoise: bool = True,
    darktable: str | None = None,
    on_progress: Callable[[int, int, str, str], None] | None = None,
) -> dict:
    """Develop every raw in `src` into `out_dir`. Returns run stats.

    on_progress(index, total, stem, status) is called per file with status in
    {"done", "skip", "fail"}.
    """
    if level not in grade.LEVELS:
        raise ValueError(f"unknown level {level!r}; choose from {list(grade.LEVELS)}")
    dtbin = dt.resolve_darktable(darktable)
    raws = find_raws(src)
    names = output_names(raws)
    os.makedirs(out_dir, exist_ok=True)
    isos = meta.iso_map(raws) if denoise else {}
    params = grade.LEVELS[level]
    config_dir = tempfile.mkdtemp(prefix="rafinery-dt-")
    stats = {"rendered": 0, "skipped": 0, "failed": 0, "total": len(raws)}
    umask = os.umask(0)  # read-and-restore; mkstemp files are 0600 otherwise
    os.umask(umask)
    try:
        for i, raw in enumerate(raws, 1):
            stem = os.path.splitext(names[raw])[0]  # unique; shown in progress
            out_jpg = os.path.join(out_dir, names[raw])
            if os.path.exists(out_jpg):
                stats["skipped"] += 1
                if on_progress:
                    on_progress(i, len(raws), stem, "skip")
                continue
            iso = isos.get(raw, 0)
            # Write to a uniquely named temp in out_dir and rename only after
            # the save *and* the metadata stamp succeed, so an interrupted run
            # never leaves a partial JPEG that a resume would skip as complete.
            # The random dotfile name cannot collide with any final output
            # (find_raws never picks hidden files, so no output starts with
            # "."), is safe under concurrent runs, and the cleanup below can
            # only ever remove this iteration's own file.
            fd, part = tempfile.mkstemp(
                dir=out_dir, prefix=".rafinery-", suffix=".part.jpg"
            )
            os.close(fd)
            os.chmod(part, 0o666 & ~umask)  # survives the rename to out_jpg
            ok = False
            try:
                for attempt in range(2):
                    try:
                        with tempfile.TemporaryDirectory() as td:
                            base = os.path.join(td, stem + ".png")
                            dt.render(dtbin, raw, base, config_dir)
                            img = Image.open(base)
                            grade.grade(img, params, iso).save(
                                part, quality=95, subsampling=0
                            )
                        meta.copy_metadata(raw, part)
                        os.replace(part, out_jpg)
                        ok = True
                        break
                    except Exception:
                        if attempt == 0:
                            continue
            finally:
                if os.path.exists(part):
                    os.remove(part)
            if ok:
                stats["rendered"] += 1
                if on_progress:
                    on_progress(i, len(raws), stem, "done")
            else:
                stats["failed"] += 1
                if on_progress:
                    on_progress(i, len(raws), stem, "fail")
    finally:
        shutil.rmtree(config_dir, ignore_errors=True)
    return stats
