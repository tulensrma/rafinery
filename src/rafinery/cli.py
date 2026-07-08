"""rafinery command-line interface.

  rafinery develop <src> <out> [--level L] [--no-denoise]
  rafinery preview <src> <out.jpg> [--samples a,b] [--n 6] [--levels ...]

`develop` batches a folder of raws into punchy JPEGs; `preview` builds a
side-by-side sheet of the punch levels so you can choose one first.
"""

from __future__ import annotations

import argparse
import sys

from . import analyze as analyze_mod
from . import grade
from .develop import develop
from .preview import build_preview


def _add_common(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--darktable", metavar="PATH", help="path to darktable-cli (else auto-detected)"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="rafinery",
        description="Batch-develop raw photos into a punchy, hand-tune-ready "
        "JPEG baseline (darktable + a scriptable grade).",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("develop", help="batch develop a folder of raws to JPEGs")
    d.add_argument("src", help="folder containing raw files")
    d.add_argument("out", help="output folder for JPEGs (kept separate from src)")
    d.add_argument(
        "--level",
        default="punchy",
        choices=list(grade.LEVELS),
        help="punch level (default: punchy)",
    )
    d.add_argument(
        "--no-denoise", action="store_true", help="disable ISO-gated chroma denoise"
    )
    _add_common(d)

    p = sub.add_parser("preview", help="build a punch-level comparison sheet")
    p.add_argument("src", help="folder containing raw files")
    p.add_argument("out", help="output image path for the comparison sheet")
    p.add_argument("--samples", help="comma-separated sample filenames/paths")
    p.add_argument("--n", type=int, default=6, help="samples to auto-pick (default 6)")
    p.add_argument(
        "--levels",
        default="natural,punchy,extra",
        help="comma-separated levels to compare",
    )
    p.add_argument("--width", type=int, default=1600, help="preview long edge px")
    _add_common(p)

    a = sub.add_parser(
        "analyze", help="analyze image quality / detect a lens-condition change"
    )
    a.add_argument("src", help="folder of images (JPEG/PNG/TIFF)")
    a.add_argument("--csv", metavar="PATH", help="write per-image metrics to CSV")
    a.add_argument(
        "--split",
        metavar="DATETIME",
        help="compare before/after this time, e.g. '2024-08-01 14:00'",
    )
    a.add_argument(
        "--sheet",
        metavar="PATH",
        help="with --split: corner-crop contact sheet of top suspects",
    )
    a.add_argument(
        "--top",
        type=int,
        default=12,
        help="number of suspect frames for the sheet (default 12)",
    )

    args = parser.parse_args(argv)

    try:
        if args.cmd == "develop":

            def progress(i, total, stem, status):
                mark = {"done": "", "skip": "skip ", "fail": "FAIL "}[status]
                print(f"[{i}/{total}] {mark}{stem}", flush=True)

            stats = develop(
                args.src,
                args.out,
                level=args.level,
                denoise=not args.no_denoise,
                darktable=args.darktable,
                on_progress=progress,
            )
            print(
                f"\nDone. rendered={stats['rendered']} "
                f"skipped={stats['skipped']} failed={stats['failed']}"
            )
            return 1 if stats["failed"] else 0

        if args.cmd == "preview":
            samples = args.samples.split(",") if args.samples else None
            levels = tuple(x.strip() for x in args.levels.split(","))
            out = build_preview(
                args.src,
                args.out,
                samples=samples,
                n=args.n,
                levels=levels,
                width=args.width,
                darktable=args.darktable,
            )
            print(f"wrote {out}")
            return 0

        if args.cmd == "analyze":

            def scan_progress(i, total, name):
                print(f"[{i}/{total}] {name}", flush=True)

            report = analyze_mod.run(
                args.src,
                csv_path=args.csv,
                split=args.split,
                sheet_path=args.sheet,
                top=args.top,
                on_progress=scan_progress,
            )
            if args.csv:
                print(f"wrote {args.csv}")
            if report is not None:
                print("\n" + analyze_mod.format_report(report))
            elif not args.csv:
                print(
                    "computed metrics for images (use --csv to save, "
                    "--split to compare before/after)"
                )
            return 0
    except (FileNotFoundError, ValueError, RuntimeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
