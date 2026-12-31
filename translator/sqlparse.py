"""Small structural helpers that work on masked T-SQL."""
import re

from .masking import PH_PATTERN

IDENT = r"(?:[\w#@$]+|%s)" % PH_PATTERN
NAME = r"%s(?:\s*\.\s*%s){0,3}" % (IDENT, IDENT)

CREATE_TABLE_RE = re.compile(r"\bCREATE\s+TABLE\s+(%s)" % NAME, re.I)
WITH_OPEN_RE = re.compile(r"WITH\s*\(", re.I)
AS_RE = re.compile(r"AS\b", re.I)
STMT_END_RE = re.compile(r";|^[ \t]*GO[ \t]*\r?$", re.I | re.M)
TYPE_RE = re.compile(r"([A-Za-z_]\w*)(?:\s*\(\s*([^()]*?)\s*\))?")
_WS = re.compile(r"\s*")


def find_balanced(text, open_idx):
    """Index of the ')' matching the '(' at open_idx, or -1."""
    depth = 0
    for j in range(open_idx, len(text)):
        ch = text[j]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return j
    return -1


def split_top_level(text, start, end, sep=","):
    """Spans of text[start:end] split on sep at parenthesis depth 0."""
    spans = []
    depth = 0
    s = start
    for j in range(start, end):
        ch = text[j]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == sep and depth == 0:
            spans.append((s, j))
            s = j + 1
    spans.append((s, end))
    return spans


def find_top_level(text, start, end, regex):
    """Start offsets of regex matches located at parenthesis depth 0."""
    hits = []
    depth = 0
    for j in range(start, end):
        ch = text[j]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif depth == 0 and regex.match(text, j, end):
            if j == start or not (text[j - 1].isalnum() or text[j - 1] == "_"):
                hits.append(j)
    return hits


def skip_ws(text, pos):
    return _WS.match(text, pos).end()


class TableDecl(object):
    """A parsed CREATE TABLE statement header."""

    def __init__(self):
        self.name = None
        self.is_temp = False
        self.start = 0
        self.col_open = None
        self.col_close = None
        self.with_start = None
        self.with_open = None
        self.with_close = None
        self.is_ctas = False
        self.body_start = None
        self.body_end = None


def iter_tables(text):
    tables = []
    for m in CREATE_TABLE_RE.finditer(text):
        t = TableDecl()
        t.name = m.group(1)
        t.is_temp = t.name.startswith("#")
        t.start = m.start()
        pos = skip_ws(text, m.end())
        if pos < len(text) and text[pos] == "(":
            close = find_balanced(text, pos)
            if close == -1:
                continue
            t.col_open, t.col_close = pos, close
            pos = skip_ws(text, close + 1)
        wm = WITH_OPEN_RE.match(text, pos)
        if wm:
            wopen = wm.end() - 1
            wclose = find_balanced(text, wopen)
            if wclose == -1:
                continue
            t.with_start, t.with_open, t.with_close = pos, wopen, wclose
            pos = skip_ws(text, wclose + 1)
        am = AS_RE.match(text, pos)
        if am:
            t.is_ctas = True
            t.body_start = am.end()
            em = STMT_END_RE.search(text, t.body_start)
            t.body_end = em.start() if em else len(text)
        tables.append(t)
    return tables


def apply_edits(text, edits):
    """edits: list of (start, end, replacement). Applied right to left."""
    for s, e, r in sorted(edits, key=lambda x: (x[0], x[1]), reverse=True):
        text = text[:s] + r + text[e:]
    return text
