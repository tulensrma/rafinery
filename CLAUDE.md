# CLAUDE.md

Guidance for AI assistants and contributors working in this repository.

## Project overview

**rafinery** batch-develops raw photos into a punchy, hand-tune-ready JPEG
baseline. It uses `darktable-cli` as the raw developer (demosaic, highlight
recovery, color, lens correction), then applies its own Pillow-based "punch"
grade (local contrast, contrast, vibrance, capture sharpening) with optional
ISO-gated chroma denoise. A secondary `analyze` command measures image quality
and detects lens-condition changes over time.

Originals are **never modified** — the tools only read raws/images and write to
a separate output directory.

## Tech stack

- Python ≥ 3.10, `numpy`, `Pillow` (only runtime deps)
- External tools invoked as subprocesses:
  - **darktable** (`darktable-cli`) — required for `develop`/`preview`
  - **exiftool** — optional; enables metadata copy and `analyze --split`
- `src/` layout; `pytest` for tests

## Setup & commands

The development virtualenv lives at **`.venv/`** in the repo root (gitignored).
Use it directly — `.venv/bin/python`, `.venv/bin/pytest`, `.venv/bin/rafinery` —
or activate it. If it's missing, recreate it:

```bash
python -m venv .venv
.venv/bin/pip install -r requirements-dev.txt   # pinned runtime deps + pytest
.venv/bin/pip install --no-deps -e .            # editable install of rafinery

.venv/bin/pytest -q          # run tests (no darktable/exiftool needed)
.venv/bin/rafinery --help    # CLI entry point (rafinery.cli:main)
```

## Architecture

One responsibility per module in `src/rafinery/`:

| Module | Responsibility |
|--------|----------------|
| `cli.py` | argparse entry point; `develop` / `preview` / `analyze` subcommands |
| `dt.py` | locate `darktable-cli`; render a raw to an image (isolated config) |
| `grade.py` | the punch grade + chroma denoise; `LEVELS` presets |
| `meta.py` | exiftool helpers (ISO lookup, metadata copy, EXIF fields); degrades gracefully if exiftool is absent |
| `develop.py` | batch orchestrator: raw → base → grade → EXIF-preserved JPEG |
| `preview.py` | punch-level comparison sheet |
| `analyze.py` | quality metrics + before/after lens-condition comparison |
| `sheets.py` | contact sheets (thumbnails, 100% corner crops) |

Data flow (`develop`): `raw → dt.render → grade.grade → save JPEG →
meta.copy_metadata`. One temp file exists at a time (low disk).

## Conventions & invariants

- **Never modify source images.** Read-only in; output to a separate folder.
- **Resumability:** `develop` skips existing outputs; per-file failures are
  counted and skipped, never aborting a run.
- **Orientation:** darktable bakes rotation into pixels, so outputs are stamped
  `Orientation=1` (numeric, via `-Orientation#=1`).
- **No image data in git.** `.gitignore` blocks all raw/rendered formats; do
  not commit photos, CSVs of shoot metadata, or output directories.
- **No secrets, no personal data.** This is a public repo — keep example paths
  and dates generic.
- External tools are optional-where-possible: guard on availability and fail
  with an actionable message rather than a traceback.

## Testing

Tests use synthetic images and cover the grade and analyze metrics; they do not
require darktable or exiftool. Add tests alongside behavior changes.
