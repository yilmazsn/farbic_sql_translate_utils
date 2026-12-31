"""Detect-only checks: YAML pattern detectors and dynamic SQL body scan."""
import re

from .masking import PH_RE

_DYN_BODY = re.compile(
    r"\b(DISTRIBUTION\s*=|CLUSTERED\s+COLUMNSTORE|NVARCHAR|NCHAR|SMALLDATETIME|DATETIME2?\b(?!\s*\(\s*[0-6]\s*\))|TINYINT|CREATE\s+TABLE)",
    re.I)


def compile_detectors(detectors, settings):
    coll = re.escape(settings["nvarchar"]["collation"])
    out = []
    for d in detectors:
        pat = d["pattern"].replace("__COLLATION__", coll)
        out.append((d, re.compile(pat, re.I)))
    return out


def run_detectors(ctx, compiled):
    for d, rx in compiled:
        for m in rx.finditer(ctx.text):
            status = "flagged"
            ctx.add(d["id"], d["severity"], status, "%s: %s" % (d["name"], d["message"]), m.start())
    # dynamic SQL bodies: string literals holding Synapse-specific constructs
    for m in PH_RE.finditer(ctx.text):
        kind, body = ctx.segments[int(m.group(1))]
        if kind != "string":
            continue
        hit = _DYN_BODY.search(body)
        if hit:
            ctx.add("D20", "review", "flagged",
                    "String literal contains '%s'. If this is dynamic SQL, convert the body manually (rules do not rewrite string bodies)."
                    % " ".join(hit.group(1).split()), m.start())
