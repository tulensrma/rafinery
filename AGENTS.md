# AGENTS.md

Guidance for AI assistants and contributors working in this repository.
This file applies to the entire repo.

## Project Overview

`rafinery` batch-develops raw photos into a punchy, hand-tune-ready JPEG
baseline. It uses `darktable-cli` for raw development, then applies a
Pillow-based grade with optional ISO-gated chroma denoise. It also includes an
`analyze` command for image-quality metrics and lens-condition comparisons.

Original images must never be modified. The tools read source raws/images and
write outputs to separate paths.

## Public Repo Rules

- Keep examples generic. Do not add personal paths, private shoot names,
  customer data, secrets, access tokens, or real photo metadata.
- Do not commit image data or generated outputs. `.gitignore` blocks raw,
  rendered, sample, preview, and output formats/directories.
- Do not commit local environment artifacts such as `.venv/`, `*.egg-info/`,
  `__pycache__/`, `.pytest_cache/`, or editor files.
- Prefer actionable errors over tracebacks when optional external tools are
  missing.

## Setup

Use the repo-local virtualenv when available:

```bash
.venv/bin/python
.venv/bin/pytest -q
.venv/bin/rafinery --help
```

If it is missing, recreate it with:

```bash
python -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/pip install --no-deps -e .
```

Runtime dependencies are `numpy` and `Pillow`. `darktable-cli` is required for
`develop` and `preview`; `exiftool` is optional and enables metadata copy,
ISO-gated denoise, and `analyze --split`.

## Architecture

- `src/rafinery/cli.py`: argparse entry point for `develop`, `preview`, and
  `analyze`.
- `src/rafinery/dt.py`: resolves and invokes `darktable-cli` with isolated
  config.
- `src/rafinery/grade.py`: punch grade, denoise, and `LEVELS` presets.
- `src/rafinery/meta.py`: optional `exiftool` helpers.
- `src/rafinery/develop.py`: batch raw-to-JPEG orchestration.
- `src/rafinery/preview.py`: punch-level comparison sheets.
- `src/rafinery/analyze.py`: quality metrics and before/after comparison.
- `src/rafinery/sheets.py`: contact sheet helpers.

## Invariants

- Source images are read-only inputs.
- `develop` is resumable: existing final JPEG outputs are skipped, per-file
  failures are counted and skipped, and partial output files must not be
  mistaken for successful renders.
- darktable bakes orientation into pixels; copied metadata must force
  `Orientation=1`.
- `analyze --split` compares only matched apertures and should not make
  lens-condition claims without a control baseline.
- External tool absence should be handled deliberately. Tests should not require
  darktable or exiftool.

## Testing

Run:

```bash
.venv/bin/pytest -q
```

Tests use synthetic images. Add or update tests for behavior changes,
especially CLI error handling, metadata edge cases, resumability, and analysis
comparison logic.
