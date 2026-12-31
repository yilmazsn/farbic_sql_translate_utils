"""CSV and Markdown reports."""
import csv
import os
import time
from collections import Counter

FIELDS = ["pipeline", "activity", "rule_id", "severity", "status", "message"]


def write_reports(findings, summary, report_dir, title):
    os.makedirs(report_dir, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    csv_path = os.path.join(report_dir, "pipeline_report_%s.csv" % stamp)
    md_path = os.path.join(report_dir, "pipeline_summary_%s.md" % stamp)

    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for fd in findings:
            w.writerow(fd._asdict())

    lines = ["# %s" % title, ""]
    for k, v in summary.get("facts", []):
        lines.append("- %s: %s" % (k, v))
    lines += ["", "## Findings per rule", "", "| Rule | Severity | Status | Count |", "|---|---|---|---|"]
    for (rid, sev, st), n in sorted(Counter((f.rule_id, f.severity, f.status) for f in findings).items()):
        lines.append("| %s | %s | %s | %d |" % (rid, sev, st, n))
    attention = Counter(f.pipeline for f in findings if f.severity == "manual" or f.status == "error")
    lines += ["", "## Pipelines with manual items or errors", ""]
    lines += ["- `%s`: %d" % (p, n) for p, n in attention.most_common()] or ["- none"]
    for heading, items in summary.get("sections", []):
        lines += ["", "## %s" % heading, ""]
        lines += ["- %s" % i for i in items] or ["- none"]
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return csv_path, md_path
