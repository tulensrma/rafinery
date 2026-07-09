"""darktable-cli discovery and headless rendering.

rafinery uses darktable purely as a raw *developer* (demosaic, highlight
recovery, color, lens correction) and does the punch grade itself. darktable
must be installed separately; see the README.
"""

from __future__ import annotations

import os
import shutil
import subprocess


def _runnable(path: str) -> bool:
    return os.path.isfile(path) and os.access(path, os.X_OK)


def resolve_darktable(explicit: str | None = None) -> str:
    """Locate the darktable-cli binary.

    Order: explicit arg -> $RAFINERY_DARKTABLE -> PATH -> well-known locations.
    An explicitly chosen path that is missing or not executable is an error
    (never silently fall through to a different binary than the user asked
    for). Raises with install guidance if nothing is found.
    """
    for label, cand in (
        ("--darktable", explicit),
        ("RAFINERY_DARKTABLE", os.environ.get("RAFINERY_DARKTABLE")),
    ):
        if cand:
            if _runnable(cand):
                return cand
            problem = (
                "is not an executable file"
                if os.path.exists(cand)
                else "does not exist"
            )
            raise RuntimeError(f"{label} points to {cand}, which {problem}")
    candidates = []
    found = shutil.which("darktable-cli")
    if found:
        candidates.append(found)
    candidates += [
        "/Applications/darktable.app/Contents/MacOS/darktable-cli",  # macOS
        "/usr/bin/darktable-cli",  # Linux
        "/usr/local/bin/darktable-cli",
        "/opt/homebrew/bin/darktable-cli",
    ]
    for c in candidates:
        if _runnable(c):
            return c
    raise FileNotFoundError(
        "darktable-cli not found. Install darktable (https://www.darktable.org/"
        "install/), or set RAFINERY_DARKTABLE to the darktable-cli path."
    )


def render(
    darktable: str,
    raw: str,
    out_img: str,
    config_dir: str,
    width: int = 0,
    height: int = 0,
) -> None:
    """Develop one raw file to an image with darktable's default pipeline.

    Uses an isolated config dir and an in-memory library so it never touches
    the user's own darktable configuration. width/height of 0 = native size.
    """
    cmd = [darktable, raw, out_img]
    if width or height:
        cmd += ["--width", str(width or 0), "--height", str(height or 0)]
    cmd += [
        "--apply-custom-presets",
        "false",
        "--core",
        "--configdir",
        config_dir,
        "--library",
        ":memory:",
    ]
    try:
        proc = subprocess.run(
            cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True
        )
    except OSError as e:  # deleted/replaced binary, exec-format error, ...
        raise RuntimeError(f"could not run darktable-cli ({darktable}): {e}") from e
    if proc.returncode != 0:
        # surface the tail of stderr — darktable is chatty, the cause is last
        tail = [ln for ln in (proc.stderr or "").splitlines() if ln.strip()][-3:]
        raise RuntimeError(
            f"darktable-cli failed on {os.path.basename(raw)} "
            f"(exit {proc.returncode})" + (":\n  " + "\n  ".join(tail) if tail else "")
        )
