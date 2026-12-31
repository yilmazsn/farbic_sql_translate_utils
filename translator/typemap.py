"""Type mapping handlers for R04-R07.

A handler gets (type_name_upper, args_or_None, settings) and returns None (no
change) or a dict: new (str or None), severity, msg, collate (bool).
"""
import re

_INT = re.compile(r"^\d+$")


def _fmt(tname, args):
    return tname + ("(%s)" % args if args is not None else "")


def h_datetime(tname, args, st):  # R04
    if tname == "DATETIME":
        p = st["datetime2_precision"]
        return dict(new="DATETIME2(%d)" % p, severity="review", collate=False,
                    msg="DATETIME -> DATETIME2(%d). Rounding differs (DATETIME rounds to .000/.003/.007); test boundary values." % p)
    if tname == "SMALLDATETIME":
        p = st["smalldatetime_precision"]
        return dict(new="DATETIME2(%d)" % p, severity="review", collate=False,
                    msg="SMALLDATETIME -> DATETIME2(%d). SMALLDATETIME rounds to the minute; preserve rounding in the writer if it is part of the contract." % p)
    return None


def _prec(tname, args, target, label):
    if args is None:
        return dict(new="%s(%d)" % (tname, target), severity="review", collate=False,
                    msg="%s without precision (defaults to 7) -> %s(%d). Check rounding, ordering and ties." % (label, tname, target))
    if _INT.match(args) and int(args) > target:
        return dict(new="%s(%d)" % (tname, target), severity="review", collate=False,
                    msg="%s(%s) -> %s(%d). Precision reduced; check rounding, ordering and ties." % (label, args, tname, target))
    return None


def h_precision(tname, args, st):  # R05
    if tname == "DATETIME2":
        return _prec(tname, args, st["datetime2_precision"], "DATETIME2")
    if tname == "TIME":
        return _prec(tname, args, st["time_precision"], "TIME")
    return None


def h_tinyint(tname, args, st):  # R06
    if tname == "TINYINT":
        return dict(new="SMALLINT", severity="review", collate=False,
                    msg="TINYINT -> SMALLINT. Target type does not enforce 0-255; keep validation in the loader/application.")
    return None


def h_nchar(tname, args, st):  # R07
    cfg = st["nvarchar"]
    mult = cfg["multiplier"]
    cap = cfg["max_varchar_bytes"]
    collate = bool(cfg.get("append_collation", True))
    if tname not in ("NVARCHAR", "NCHAR"):
        return None
    target = "VARCHAR" if tname == "NVARCHAR" else "CHAR"
    if args is not None and args.upper() == "MAX":
        if tname == "NCHAR":
            return None
        return dict(new="VARCHAR(MAX)", severity="review", collate=collate,
                    msg="NVARCHAR(MAX) -> VARCHAR(MAX) with UTF-8 collation.")
    if args is None:
        n = 1
    elif _INT.match(args):
        n = int(args)
    else:
        return dict(new=None, severity="manual", collate=False,
                    msg="%s(%s): length is not a literal number; convert manually." % (tname, args))
    new_len = n * mult
    if new_len > cap:
        if tname == "NVARCHAR":
            return dict(new="VARCHAR(MAX)", severity="review", collate=collate,
                        msg="NVARCHAR(%d) x %d = %d bytes exceeds %d -> VARCHAR(MAX). Profile real data lengths." % (n, mult, new_len, cap))
        return dict(new=None, severity="manual", collate=False,
                    msg="NCHAR(%d) x %d = %d bytes exceeds %d; CHAR cannot be MAX. Convert manually." % (n, mult, new_len, cap))
    return dict(new="%s(%d)" % (target, new_len), severity="review", collate=collate,
                msg="%s(%d) -> %s(%d) (x%d, byte length). UTF-8 can need up to 3 bytes/char; verify against actual data." % (tname, n, target, new_len, mult))


# rule id -> handler, in execution order
HANDLERS = [("R04", h_datetime), ("R05", h_precision), ("R06", h_tinyint), ("R07", h_nchar)]
