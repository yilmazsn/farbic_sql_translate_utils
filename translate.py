#!/usr/bin/env python
"""Translate Synapse Dedicated SQL pool scripts to Fabric Warehouse.

Examples
  python translate.py --src C:\\repo                       # dry run, reports only
  python translate.py --src C:\\repo --out C:\\repo_fabric   # mirror copy, translated
  python translate.py --src C:\\repo --in-place            # overwrite changed files
  python translate.py --src C:\\repo --only hybrid_visa_applications
"""
import argparse
import os
import sys

from translator.config import default_rules_dir, load_detectors, load_settings
from translator.engine import Translator, run
from translator.report import write_reports


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", required=True, help="repository root containing hybrid_* folders")
    ap.add_argument("--out", help="write translated mirror of the repo here (must be outside --src)")
    ap.add_argument("--in-place", action="store_true", help="overwrite changed .sql files in --src")
    ap.add_argument("--config", help="settings YAML (default: rules/settings.yaml)")
    ap.add_argument("--detectors", help="detectors YAML (default: rules/detectors.yaml)")
    ap.add_argument("--report-dir", default="reports", help="where to write CSV/Markdown reports")
    ap.add_argument("--only", help="process only this top-level folder, e.g. hybrid_visa_applications")
    ap.add_argument("--no-copy-other", action="store_true", help="in --out mode, do not copy non-SQL files")
    args = ap.parse_args(argv)

    if args.out and args.in_place:
        ap.error("use either --out or --in-place, not both")
    if not os.path.isdir(args.src):
        ap.error("--src is not a folder: %s" % args.src)

    settings = load_settings(args.config)
    translator = Translator(settings, load_detectors(args.detectors))
    mode = "mirror -> %s" % args.out if args.out else ("in-place" if args.in_place else "dry run (no SQL written)")
    try:
        rows, stats = run(args.src, args.out, args.in_place, translator, args.only, not args.no_copy_other)
    except ValueError as exc:
        ap.error(str(exc))
    csv_path, md_path = write_reports(rows, stats, args.report_dir, mode, os.path.abspath(args.src))

    print("Mode           : %s" % mode)
    print("SQL files      : %d scanned, %d would change/changed, %d errors"
          % (stats["sql_files"], stats["changed"], stats["errors"]))
    print("Findings       : %d" % len(rows))
    print("CSV report     : %s" % csv_path)
    print("Summary        : %s" % md_path)
    return 1 if stats["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
