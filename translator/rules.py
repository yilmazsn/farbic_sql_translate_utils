"""Translation rules R01-R09 and R99. Each rule is rule(ctx) and mutates ctx.text."""
import re

from .masking import PH_PATTERN
from .sqlparse import (IDENT, NAME, STMT_END_RE, TYPE_RE, apply_edits, find_balanced,
                       find_top_level, iter_tables, skip_ws, split_top_level)
from .typemap import HANDLERS

_COLLATE_RE = re.compile(r"\bCOLLATE\b", re.I)
_NONCOL_KEYWORDS = {"CONSTRAINT", "PRIMARY", "UNIQUE", "FOREIGN", "CHECK", "INDEX",
                    "PERIOD", "CLUSTERED", "NONCLUSTERED"}
_COL_START = re.compile(r"\s*(%s)\s+" % IDENT)
_CAST_RE = re.compile(r"\b(CAST|TRY_CAST|CONVERT|TRY_CONVERT)\s*\(", re.I)
_AS_WORD = re.compile(r"AS\b", re.I)
_DEFAULT_RE = re.compile(r"(?:\bCONSTRAINT\s+%s\s+)?\bDEFAULT\b\s*" % IDENT, re.I)
_STATS_RE = re.compile(r"\bCREATE\s+STATISTICS\s+(%s)\s+ON\s+(%s)\s*\(" % (NAME, NAME), re.I)


def _norm(s):
    return " ".join(s.upper().split())


# ---------------------------------------------------------------- R01-R03
def _with_options_rule(ctx, rule_id, classify, what):
    """Remove options of a table WITH (...) list for which classify() returns a severity."""
    text = ctx.text
    edits = []
    for t in iter_tables(text):
        if t.with_open is None:
            continue
        keep, removed = [], []
        for s, e in split_top_level(text, t.with_open + 1, t.with_close):
            opt = text[s:e].strip()
            sev = classify(_norm(opt)) if opt else None
            if sev:
                removed.append((opt, sev))
            else:
                keep.append(opt)
        if not removed:
            continue
        if t.is_temp:
            for opt, _ in removed:
                ctx.add(rule_id, "info", "kept",
                        "Temporary table %s: kept '%s' (supported distributed temp-table design)." % (t.name, ctx.unmask(opt)),
                        t.with_start)
            continue
        for opt, sev in removed:
            ctx.add(rule_id, sev, "applied", "Removed %s: %s" % (what, " ".join(ctx.unmask(opt).split())), t.with_start)
        if keep:
            edits.append((t.with_open + 1, t.with_close, ", ".join(keep)))
        else:
            s, e = t.with_start, t.with_close + 1
            ls = text.rfind("\n", 0, s) + 1
            if text[ls:s].strip() == "":
                te = text.find("\n", e)
                rest = text[e:te if te != -1 else len(text)]
                if rest.strip() == "":
                    s = ls
                    e = te + 1 if te != -1 else len(text)
                elif rest.strip() == ";":
                    # WITH block alone on its line(s), statement ends right after: ")\n;" -> ");"
                    s = ls
                    if s > 0 and text[s - 1] == "\n":
                        s -= 1
                        if s > 0 and text[s - 1] == "\r":
                            s -= 1
                    e = e + (len(rest) - len(rest.lstrip()))
            else:
                while s > 0 and text[s - 1] in " \t":
                    s -= 1
            edits.append((s, e, ""))
    ctx.text = apply_edits(text, edits)


def r01_distribution(ctx):
    _with_options_rule(ctx, "R01", lambda o: "auto" if re.match(r"DISTRIBUTION\s*=", o) else None,
                       "DISTRIBUTION option")


def r02_storage(ctx):
    def classify(o):
        if o.startswith("CLUSTERED COLUMNSTORE INDEX") or o == "HEAP":
            return "auto"
        if o.startswith("CLUSTERED INDEX") or o.startswith("NONCLUSTERED INDEX"):
            return "review"
        return None
    _with_options_rule(ctx, "R02", classify, "storage/index option")


def r03_partition(ctx):
    _with_options_rule(ctx, "R03", lambda o: "review" if re.match(r"PARTITION\b", o) else None,
                       "physical PARTITION (check consumers and maintenance scripts)")


# ---------------------------------------------------------------- R04-R07
class _Col(object):
    pass


_ALTER_RE = re.compile(r"\bALTER\s+TABLE\s+(%s)\s+(ADD|ALTER\s+COLUMN)\b" % NAME, re.I)
_NEXT_STMT_RE = re.compile(
    r"^[ \t]*(?:ALTER|CREATE|DROP|INSERT|UPDATE|DELETE|SELECT|EXEC|EXECUTE|DECLARE|SET|IF|WITH|MERGE|"
    r"TRUNCATE|RENAME|BEGIN|END|PRINT|GRANT|DENY|REVOKE|USE|GO|COMMIT|ROLLBACK)\b", re.I | re.M)
_KW_AT = {k: re.compile(k + r"\b", re.I) for k in ("INTO", "FROM")}


def _stmt_end(text, start):
    """End of the statement starting before `start` (';', GO line, or next statement keyword)."""
    ends = [len(text)]
    m = STMT_END_RE.search(text, start)
    if m:
        ends.append(m.start())
    m = _NEXT_STMT_RE.search(text, start)
    if m:
        ends.append(m.start())
    return min(ends)


def _item_to_col(text, table, s, e, kind):
    m = _COL_START.match(text, s, e)
    if not m or m.group(1).upper() in _NONCOL_KEYWORDS:
        return None
    tm = TYPE_RE.match(text, m.end(), e)
    if not tm or tm.group(1).upper() == "AS":
        return None
    c = _Col()
    c.table, c.item_s, c.item_e, c.kind = table, s, e, kind
    c.tname, c.args = tm.group(1), tm.group(2)
    c.type_s, c.type_e = m.end(), tm.end()
    return c


def _iter_columns(text):
    """Column definitions: CREATE TABLE lists, ALTER TABLE ... ADD, ALTER COLUMN."""
    for t in iter_tables(text):
        if t.col_open is None or t.is_ctas:
            continue
        for s, e in split_top_level(text, t.col_open + 1, t.col_close):
            c = _item_to_col(text, t, s, e, "CREATE TABLE")
            if c:
                yield c
    for m in _ALTER_RE.finditer(text):
        end = _stmt_end(text, m.end())
        if m.group(2).upper() == "ADD":
            spans = split_top_level(text, m.end(), end)
            kind = "ALTER TABLE ADD"
        else:
            spans = [(m.end(), end)]
            kind = "ALTER COLUMN"
        for s, e in spans:
            c = _item_to_col(text, m.group(1), s, e, kind)
            if c:
                yield c


def _select_into_regions(text):
    """(select_list_start, select_list_end, into_pos, target) for SELECT ... INTO <table>."""
    out = []
    for m in re.finditer(r"\bSELECT\b", text, re.I):
        depth = 0
        into = None
        j = m.end()
        n = len(text)
        end = n
        while j < n:
            ch = text[j]
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth < 0:
                    end = j
                    break
            elif depth == 0:
                if ch == ";":
                    end = j
                    break
                prev_ok = not (text[j - 1].isalnum() or text[j - 1] == "_")
                if prev_ok and into is None and _KW_AT["INTO"].match(text, j):
                    nm = re.compile(r"INTO\s+(%s)" % NAME, re.I).match(text, j)
                    if nm:
                        into = (j, nm.group(1))
                elif prev_ok and _KW_AT["FROM"].match(text, j):
                    end = j
                    break
                elif ch == "\n":
                    nx = _NEXT_STMT_RE.match(text, j + 1)
                    if nx:
                        end = j
                        break
            j += 1
        if into:
            out.append((m.end(), end, into[0], into[1]))
    return out


def _cast_regions(text):
    """(start, end, label) regions whose CAST/CONVERT targets create persisted columns."""
    regions = []
    for t in iter_tables(text):
        if t.is_ctas:
            regions.append((t.body_start, t.body_end, "CTAS"))
    for s, e, _into, _target in _select_into_regions(text):
        regions.append((s, e, "SELECT INTO"))
    return regions


def _iter_cast_types(text):
    """Type spans inside CAST/CONVERT of CTAS bodies and SELECT ... INTO select lists."""
    for r_start, r_end, label in _cast_regions(text):
        for m in _CAST_RE.finditer(text, r_start, r_end):
            kw = m.group(1).upper()
            open_ = m.end() - 1
            close = find_balanced(text, open_)
            if close == -1 or close > r_end:
                continue
            if kw in ("CAST", "TRY_CAST"):
                hits = find_top_level(text, open_ + 1, close, _AS_WORD)
                if not hits:
                    continue
                type_s = skip_ws(text, hits[-1] + 2)
            else:
                type_s = skip_ws(text, open_ + 1)
            tm = TYPE_RE.match(text, type_s, close)
            if tm:
                yield dict(kw=kw, label=label, tname=tm.group(1), args=tm.group(2),
                           type_s=type_s, type_e=tm.end(), close=close)


def _type_rule(rule_id, handler):
    def rule(ctx):
        text = ctx.text
        st = ctx.settings
        coll = st["nvarchar"]["collation"]
        edits = []
        for c in _iter_columns(text):
            r = handler(c.tname.upper(), c.args, st)
            if not r:
                continue
            if r["new"] is None:
                ctx.add(rule_id, r["severity"], "flagged", "%s type not changed: %s" % (c.kind, r["msg"]), c.type_s)
                continue
            new, msg = r["new"], r["msg"]
            if r["collate"]:
                if _COLLATE_RE.search(text, c.type_e, c.item_e):
                    msg += " Existing COLLATE kept; confirm it is a UTF-8 collation."
                else:
                    new += " COLLATE " + coll
            if c.kind != "CREATE TABLE":
                msg = "%s: %s" % (c.kind, msg)
            ctx.add(rule_id, r["severity"], "applied", msg, c.type_s)
            edits.append((c.type_s, c.type_e, new))
        for c in _iter_cast_types(text):
            r = handler(c["tname"].upper(), c["args"], st)
            if not r:
                continue
            if r["new"] is None:
                ctx.add(rule_id, r["severity"], "flagged", "%s %s type not changed: %s" % (c["label"], c["kw"], r["msg"]), c["type_s"])
                continue
            msg = "%s %s: %s" % (c["label"], c["kw"], r["msg"])
            ctx.add(rule_id, r["severity"], "applied", msg, c["type_s"])
            edits.append((c["type_s"], c["type_e"], r["new"]))
            if r["collate"]:
                after = skip_ws(text, c["close"] + 1)
                if not _COLLATE_RE.match(text, after):
                    edits.append((c["close"] + 1, c["close"] + 1, " COLLATE " + coll))
        ctx.text = apply_edits(text, edits)
    return rule


# ---------------------------------------------------------------- R08
def _default_expr_end(text, pos, limit):
    pos = skip_ws(text, pos)
    if pos >= limit:
        return -1
    if text[pos] == "(":
        c = find_balanced(text, pos)
        return c + 1 if c != -1 else -1
    if text[pos] in "+-":
        pos = skip_ws(text, pos + 1)
    m = re.compile(r"(?:N?%s|[\w.]+)" % PH_PATTERN, re.I).match(text, pos, limit)
    if not m:
        return -1
    end = m.end()
    p2 = skip_ws(text, end)
    if p2 < limit and text[p2] == "(":
        c = find_balanced(text, p2)
        if c != -1:
            end = c + 1
    return end


def r08_defaults(ctx):
    text = ctx.text
    edits = []
    for c in _iter_columns(text):
        m = _DEFAULT_RE.search(text, c.type_e, c.item_e)
        if not m:
            continue
        end = _default_expr_end(text, m.end(), c.item_e)
        if end == -1:
            ctx.add("R08", "manual", "flagged", "DEFAULT expression not understood; remove manually.", m.start())
            continue
        s = m.start()
        while s > 0 and text[s - 1] in " \t":
            s -= 1
        ctx.add("R08", "review", "applied",
                "Removed '%s'. Writers must now supply this value when they omitted the column (explicit NULL stays NULL)."
                % " ".join(ctx.unmask(text[m.start():end]).split()), m.start())
        edits.append((s, end, ""))
    ctx.text = apply_edits(text, edits)


# ---------------------------------------------------------------- R09
def r09_statistics(ctx):
    text = ctx.text
    edits = []
    for m in _STATS_RE.finditer(text):
        open_ = m.end() - 1
        close = find_balanced(text, open_)
        if close == -1:
            continue
        cols = [s for s in split_top_level(text, open_ + 1, close) if text[s[0]:s[1]].strip()]
        if len(cols) < 2:
            continue
        end = close + 1
        wm = re.compile(r"[ \t]*WITH\b[^;\n]*", re.I).match(text, end)
        if wm:
            end = wm.end()
        sm = re.compile(r"[ \t]*;").match(text, end)
        if sm:
            end = sm.end()
        original = ctx.unmask(text[m.start():end])
        eol = ctx.eol
        body = eol.join("-- " + ln.rstrip("\r") for ln in original.split("\n"))
        note = "-- [Fabric migration R09] Multi-column statistics not supported; use automatic statistics and verify join plans." + eol
        ph = ctx.new_segment("comment", note + body)
        ctx.add("R09", "review", "applied",
                "Commented out multi-column statistics on %s (%d columns)." % (ctx.unmask(m.group(2)), len(cols)), m.start())
        edits.append((m.start(), end, ph))
    ctx.text = apply_edits(text, edits)


# ---------------------------------------------------------------- R10
def r10_inferred_schema(ctx):
    """Info only: persisted tables whose columns are inferred from a SELECT."""
    text = ctx.text
    for t in iter_tables(text):
        if t.is_ctas and not t.is_temp:
            ctx.add("R10", "info", "flagged",
                    "CTAS %s: columns are inferred from the SELECT. Check column order, nullability and that persisted expression types are explicit." % ctx.unmask(t.name),
                    t.start)
    for _s, _e, into_pos, target in _select_into_regions(text):
        if not target.startswith("#"):
            ctx.add("R10", "info", "flagged",
                    "SELECT ... INTO %s: columns are inferred from the SELECT. Check column order, nullability and types (consider an explicit CREATE TABLE or CTAS)." % ctx.unmask(target),
                    into_pos)


# ---------------------------------------------------------------- R99
_LEFTOVER = [
    (re.compile(r"\b(NVARCHAR|NCHAR)\b", re.I), "%s left unchanged (variable, parameter, expression or unsupported context). Do not change runtime variables just because storage changes."),
    (re.compile(r"\b(DATETIME|SMALLDATETIME)\b", re.I), "%s left unchanged (not a CREATE TABLE column or CTAS cast). Review if the value is persisted."),
    (re.compile(r"\b(TINYINT)\b", re.I), "%s left unchanged (not a CREATE TABLE column or CTAS cast)."),
    (re.compile(r"\b(DATETIME2)\b(?!\s*\()", re.I), "%s without precision left unchanged (defaults to 7)."),
    (re.compile(r"\b(DATETIME2)\s*\(\s*7\s*\)", re.I), "%s(7) left unchanged (not a column or CTAS cast)."),
]


def r99_leftovers(ctx):
    for rx, msg in _LEFTOVER:
        for m in rx.finditer(ctx.text):
            ctx.add("R99", "info", "flagged", msg % m.group(1).upper(), m.start())


# registry: fixed execution order
RULES = [("R01", r01_distribution), ("R02", r02_storage), ("R03", r03_partition)]
RULES += [(rid, _type_rule(rid, h)) for rid, h in HANDLERS]
RULES += [("R08", r08_defaults), ("R09", r09_statistics), ("R10", r10_inferred_schema)]
FINAL_RULES = [("R99", r99_leftovers)]
