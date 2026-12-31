"""Replace comments, string literals and quoted identifiers with placeholders.

Rules then work on code only. Placeholder format: \\ue000<index>\\ue001.
"""
import re

PH_OPEN = "\ue000"
PH_CLOSE = "\ue001"
PH_RE = re.compile("\ue000(\\d+)\ue001")
PH_PATTERN = "\ue000\\d+\ue001"  # for embedding in other regexes

_SPECIAL = re.compile(r"--|/\*|'|\[|\"")


def mask(sql):
    """Return (masked_text, segments). segments[i] = (kind, original_text)."""
    if PH_OPEN in sql or PH_CLOSE in sql:
        raise ValueError("input contains reserved private-use characters")
    out = []
    segs = []
    n = len(sql)
    i = 0

    def put(kind, s):
        segs.append((kind, s))
        out.append("%s%d%s" % (PH_OPEN, len(segs) - 1, PH_CLOSE))

    while i < n:
        m = _SPECIAL.search(sql, i)
        if not m:
            out.append(sql[i:])
            break
        if m.start() > i:
            out.append(sql[i:m.start()])
        i = m.start()
        tok = m.group(0)
        if tok == "--":
            j = sql.find("\n", i)
            if j == -1:
                j = n
            if j > i and sql[j - 1] == "\r":
                j -= 1
            put("comment", sql[i:j])
            i = j
        elif tok == "/*":
            depth = 1
            j = i + 2
            while j < n and depth:
                if sql.startswith("/*", j):
                    depth += 1
                    j += 2
                elif sql.startswith("*/", j):
                    depth -= 1
                    j += 2
                else:
                    j += 1
            put("comment", sql[i:j])
            i = j
        else:
            close = {"'": "'", "[": "]", '"': '"'}[tok]
            kind = "string" if tok == "'" else "ident"
            j = i + 1
            while True:
                k = sql.find(close, j)
                if k == -1:
                    j = n
                    break
                # doubled closing char is an escape (''  ]]  "")
                if k + 1 < n and sql[k + 1] == close:
                    j = k + 2
                    continue
                j = k + 1
                break
            put(kind, sql[i:j])
            i = j
    return "".join(out), segs


def unmask(text, segs):
    return PH_RE.sub(lambda m: segs[int(m.group(1))][1], text)
