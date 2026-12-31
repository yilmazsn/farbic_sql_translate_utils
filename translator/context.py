"""Per-file working context shared by rules and detectors."""
from collections import namedtuple

from .masking import PH_RE, PH_OPEN, PH_CLOSE, unmask

Finding = namedtuple("Finding", "rule_id severity status line message snippet")

SEVERITIES = ("auto", "review", "manual", "info")
STATUSES = ("applied", "flagged", "kept", "error")


class Context(object):
    def __init__(self, text, segments, settings, eol="\n"):
        self.text = text
        self.segments = segments
        self.settings = settings
        self.eol = eol
        self.findings = []

    # -- helpers -----------------------------------------------------
    def line_at(self, pos):
        prefix = self.text[:pos]
        n = prefix.count("\n")
        for m in PH_RE.finditer(prefix):
            n += self.segments[int(m.group(1))][1].count("\n")
        return n + 1

    def unmask(self, s):
        return unmask(s, self.segments)

    def snippet(self, pos, length=110):
        end = self.text.find("\n", pos)
        if end == -1:
            end = len(self.text)
        raw = self.unmask(self.text[pos:min(end, pos + length * 3)])
        raw = " ".join(raw.split())
        return raw[:length]

    def new_segment(self, kind, text):
        self.segments.append((kind, text))
        return "%s%d%s" % (PH_OPEN, len(self.segments) - 1, PH_CLOSE)

    def add(self, rule_id, severity, status, message, pos):
        self.findings.append(Finding(
            rule_id, severity, status, self.line_at(pos), message, self.snippet(pos)))
