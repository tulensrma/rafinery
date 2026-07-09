"""darktable-cli discovery and headless rendering.

rafinery uses darktable purely as a raw *developer* (demosaic, highlight
recovery, color, lens correction) and does the punch grade itself. darktable
must be installed separately; see the README.
"""

from __future__ import annotations

import os
import shutil
import subprocess


def resolve_darktable(explicit: str | None = None) -> str:
    """Locate the darktable-cli binary.

    Order: explicit arg -> $RAFINERY_DARKTABLE -> PATH -> well-known locations.
    Raises FileNotFoundError with install guidance if not found.
    """
    candidates = []
    if explicit:
        candidates.append(explicit)
    if os.environ.get("RAFINERY_DARKTABLE"):
        candidates.append(os.environ["RAFINERY_DARKTABLE"])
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
        if c and os.path.exists(c):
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
    proc = subprocess.run(
        cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True
    )
    if proc.returncode != 0:
        # surface the tail of stderr — darktable is chatty, the cause is last
        tail = [ln for ln in (proc.stderr or "").splitlines() if ln.strip()][-3:]
        raise RuntimeError(
            f"darktable-cli failed on {os.path.basename(raw)} "
            f"(exit {proc.returncode})" + (":\n  " + "\n  ".join(tail) if tail else "")
        )
