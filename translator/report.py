"""CSV and Markdown reports."""
import csv
import os
import time
from collections import Counter

FIELDS = ["file", "line", "rule_id", "severity", "status", "message", "snippet"]


def write_reports(rows, stats, report_dir, mode, src):
    os.makedirs(report_dir, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    csv_path = os.path.join(report_dir, "migration_report_%s.csv" % stamp)
    md_path = os.path.join(report_dir, "migration_summary_%s.md" % stamp)

    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        for r in sorted(rows, key=lambda r: (r["file"], r["line"], r["rule_id"])):
            w.writerow(r)

    by_rule = Counter((r["rule_id"], r["severity"], r["status"]) for r in rows)
    review_files = Counter(r["file"] for r in rows if r["severity"] in ("review", "manual"))
    lines = [
        "# SQL migration summary",
        "",
        "- Source: `%s`" % src,
        "- Mode: %s" % mode,
        "- SQL files scanned: %d" % stats["sql_files"],
        "- SQL files changed: %d" % stats["changed"],
        "- Files with errors (left unchanged): %d" % stats["errors"],
        "- Findings: %d" % len(rows),
        "",
        "## Findings per rule",
        "",
        "| Rule | Severity | Status | Count |",
        "|------|----------|--------|-------|",
    ]
    for (rid, sev, st), n in sorted(by_rule.items()):
        lines.append("| %s | %s | %s | %d |" % (rid, sev, st, n))
    lines += ["", "## Files needing most attention (review/manual findings)", ""]
    for fn, n in review_files.most_common(25):
        lines.append("- `%s`: %d" % (fn, n))
    if not review_files:
        lines.append("- none")
    errs = [r for r in rows if r["status"] == "error"]
    if errs:
        lines += ["", "## Errors", ""]
        for r in errs:
            lines.append("- `%s`: %s" % (r["file"], r["message"]))
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return csv_path, md_path
