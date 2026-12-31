#!/usr/bin/env python
"""Translate Synapse pipelines (Azure DevOps Git export) to Fabric Data Factory pipelines.

Examples
  python translator_pipeline\\translate_pipelines.py assess --src C:\\synapse_repo
  python translator_pipeline\\translate_pipelines.py translate --src C:\\synapse_repo --mapping mapping.yaml --out C:\\fabric_pipelines
  python translator_pipeline\\translate_pipelines.py translate --src C:\\synapse_repo --mapping mapping.yaml --dry-run
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from pipeline_translator.assess import inventory, inventory_markdown, mapping_template  # noqa: E402
from pipeline_translator.config import load_mapping  # noqa: E402
from pipeline_translator.engine import check_out_dir, run  # noqa: E402
from pipeline_translator.expressions import load_detectors  # noqa: E402
from pipeline_translator.flow import build_graph  # noqa: E402
from pipeline_translator.repo import SynapseRepo  # noqa: E402
from pipeline_translator.report import write_reports  # noqa: E402


def _names(args):
    names = []
    if args.pipelines:
        names += [n.strip() for n in args.pipelines.split(",") if n.strip()]
    if args.pipeline_list:
        with open(args.pipeline_list, "r", encoding="utf-8-sig") as f:
            names += [ln.strip() for ln in f if ln.strip() and not ln.strip().startswith("#")]
    return names or None


def cmd_assess(args, ap):
    repo = SynapseRepo(args.src)
    graph = build_graph(repo)
    names = _names(args) or sorted(repo.pipelines)
    inv = inventory(repo, graph, names)
    os.makedirs(args.report_dir, exist_ok=True)
    md = os.path.join(args.report_dir, "pipeline_assessment.md")
    with open(md, "w", encoding="utf-8") as f:
        f.write(inventory_markdown(inv))
    template = args.template or os.path.join(args.report_dir, "mapping.template.yaml")
    if os.path.exists(template) and not args.force:
        ap.error("%s exists; use --force to overwrite" % template)
    with open(template, "w", encoding="utf-8") as f:
        f.write(mapping_template(repo, inv))
    print("Pipelines      : %d (including children)" % len(inv["pipelines"]))
    print("Missing        : %s" % (", ".join(inv["missing"]) or "none"))
    print("Load errors    : %d" % len(repo.load_errors))
    print("Assessment     : %s" % md)
    print("Mapping draft  : %s" % template)
    return 0


def cmd_translate(args, ap):
    if not args.dry_run and not args.out:
        ap.error("--out is required unless --dry-run is given")
    if args.out:
        try:
            check_out_dir(args.src, args.out)
        except ValueError as exc:
            ap.error(str(exc))
    try:
        cfg = load_mapping(args.mapping)
    except ValueError as exc:
        ap.error(str(exc))
    if args.layout:
        cfg["options"]["layout"] = args.layout
    detectors = load_detectors(args.detectors)
    repo = SynapseRepo(args.src)
    include_children = False if args.no_children else None
    findings, s = run(repo, cfg, detectors, None if args.dry_run else args.out, _names(args), include_children)

    mode = "dry run (no files written)" if args.dry_run else "write -> %s (%s layout)" % (args.out, cfg["options"]["layout"])
    summary = {
        "facts": [("Source", "`%s`" % os.path.abspath(args.src)), ("Mapping", "`%s`" % args.mapping), ("Mode", mode),
                  ("Pipelines selected (with children)", len(s["selected"])),
                  ("Pipelines translated", len(s["selected"]) - len(s["failed"])),
                  ("Pipelines not written (errors)", ", ".join(s["failed"]) or "none")],
        "sections": [
            ("Deploy order (children first)", ["%s (logicalId `%s`)" % (n, s["logical_ids"][n]) for n in s["deploy_order"]]),
            ("Missing child pipelines", s["missing"]),
        ],
    }
    csv_path, md_path = write_reports(findings, summary, args.report_dir, "Pipeline translation summary")
    manual = sum(1 for f in findings if f.severity == "manual")
    print("Mode           : %s" % mode)
    print("Pipelines      : %d selected, %d translated, %d not written"
          % (len(s["selected"]), len(s["selected"]) - len(s["failed"]), len(s["failed"])))
    print("Findings       : %d (%d manual)" % (len(findings), manual))
    print("CSV report     : %s" % csv_path)
    print("Summary        : %s" % md_path)
    return 1 if s["failed"] or s["missing"] or any(f.status == "error" for f in findings) else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command")
    for name in ("assess", "translate"):
        p = sub.add_parser(name)
        p.add_argument("--src", required=True, help="Synapse repo folder (pipeline/, dataset/, linkedService/, ...)")
        p.add_argument("--pipelines", help="comma-separated pipeline names (default: all)")
        p.add_argument("--pipeline-list", help="text file with one pipeline name per line")
        p.add_argument("--report-dir", default="reports_pipelines", help="report folder")
        if name == "assess":
            p.add_argument("--template", help="where to write the mapping template")
            p.add_argument("--force", action="store_true", help="overwrite an existing template")
        else:
            p.add_argument("--mapping", required=True, help="mapping YAML")
            p.add_argument("--out", help="output folder for Fabric pipeline JSON")
            p.add_argument("--dry-run", action="store_true", help="reports only")
            p.add_argument("--layout", choices=["git", "flat"], help="override options.layout")
            p.add_argument("--no-children", action="store_true", help="do not auto-include child pipelines")
            p.add_argument("--detectors", default=os.path.join(HERE, "config", "detectors.yaml"))
    args = ap.parse_args(argv)
    if not args.command:
        ap.print_help()
        return 2
    if not os.path.isdir(args.src):
        ap.error("--src is not a folder: %s" % args.src)
    return cmd_assess(args, ap) if args.command == "assess" else cmd_translate(args, ap)


if __name__ == "__main__":
    sys.exit(main())
