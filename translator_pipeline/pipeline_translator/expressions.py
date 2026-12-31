"""Expression helpers: dataset() substitution, text replacements, detectors."""
import copy
import re

import yaml

DS_EXACT = re.compile(r"^@dataset\(\)\.(\w+)$")
DS_INTERP = re.compile(r"@\{\s*dataset\(\)\.(\w+)\s*\}")
DS_REF = re.compile(r"dataset\(\)\.(\w+)")

# keys whose string values must never be rewritten (names keep the flow intact)
PROTECTED_KEYS = {"name", "activity", "referenceName", "logicalId"}


def is_expr(v):
    return isinstance(v, dict) and v.get("type") == "Expression" and isinstance(v.get("value"), str)


def _is_expr_string(s):
    return isinstance(s, str) and s.startswith("@") and not s.startswith("@@")


def _literal(v):
    """A literal value written inside expression language."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if v is None:
        return "null"
    return "'" + str(v).replace("'", "''") + "'"


def _expr_body(v):
    """Body of a simple expression value (without leading @), or None."""
    s = v["value"] if is_expr(v) else v
    if _is_expr_string(s) and "@{" not in s:
        return s[1:]
    return None


class DatasetSubstituter(object):
    """Replace dataset() parameter references with values passed by the activity."""

    def __init__(self, passed, defaults):
        self.passed = passed or {}
        self.defaults = defaults or {}
        self.issues = []
        self.used = set()

    def _get(self, name):
        if name in self.passed:
            self.used.add(name)
            return True, self.passed[name]
        spec = self.defaults.get(name) or {}
        if "defaultValue" in spec:
            return True, spec["defaultValue"]
        self.issues.append("dataset parameter '%s' has no value and no default" % name)
        return False, None

    def value(self, v):
        if is_expr(v):
            return self._string(v["value"], True)
        if _is_expr_string(v) or (isinstance(v, str) and "@{" in v):
            return self._string(v, False)
        if isinstance(v, dict):
            return dict((k, self.value(x)) for k, x in v.items())
        if isinstance(v, list):
            return [self.value(x) for x in v]
        return v

    def _string(self, s, wrapped):
        if "dataset()" not in s:
            return {"value": s, "type": "Expression"} if wrapped else s
        m = DS_EXACT.match(s.strip())
        if m:
            ok, val = self._get(m.group(1))
            if ok:
                return copy.deepcopy(val)
            return {"value": s, "type": "Expression"} if wrapped else s

        def interp(mm):
            ok, val = self._get(mm.group(1))
            if not ok:
                return mm.group(0)
            if is_expr(val) or _is_expr_string(val):
                body = _expr_body(val)
                if body is None:
                    self.issues.append("parameter '%s' value is an interpolated string; inline it manually" % mm.group(1))
                    return mm.group(0)
                return "@{" + body + "}"
            return str(val).replace("@", "@@") if isinstance(val, str) else _literal(val).strip("'")

        def ref(mm):
            ok, val = self._get(mm.group(1))
            if not ok:
                return mm.group(0)
            if is_expr(val) or _is_expr_string(val):
                body = _expr_body(val)
                if body is None:
                    self.issues.append("parameter '%s' value is an interpolated string; inline it manually" % mm.group(1))
                    return mm.group(0)
                return body
            return _literal(val)

        out = DS_INTERP.sub(interp, s)
        out = DS_REF.sub(ref, out)
        if "dataset()" in out:
            self.issues.append("unresolved dataset() reference in: %s" % out[:120])
        return {"value": out, "type": "Expression"} if wrapped else out


def iter_strings(obj, act_path=(), key=None):
    """Yield (activity_path, key, string) for every string value in a pipeline JSON."""
    if isinstance(obj, dict):
        if "name" in obj and "type" in obj and ("typeProperties" in obj or "dependsOn" in obj):
            act_path = act_path + (obj["name"],)
        for k, v in obj.items():
            for x in iter_strings(v, act_path, k):
                yield x
    elif isinstance(obj, list):
        for v in obj:
            for x in iter_strings(v, act_path, key):
                yield x
    elif isinstance(obj, str):
        yield act_path, key, obj


def apply_replacements(obj, replacements, counter):
    """Literal find/replace on string values, never on protected keys."""
    if not replacements:
        return obj
    if isinstance(obj, dict):
        return dict((k, v if (k in PROTECTED_KEYS and isinstance(v, str)) else apply_replacements(v, replacements, counter))
                    for k, v in obj.items())
    if isinstance(obj, list):
        return [apply_replacements(v, replacements, counter) for v in obj]
    if isinstance(obj, str):
        out = obj
        for find, repl in replacements:
            if find and find in out:
                counter[find] = counter.get(find, 0) + out.count(find)
                out = out.replace(find, repl)
        return out
    return obj


def load_detectors(path):
    with open(path, "r", encoding="utf-8") as f:
        dets = (yaml.safe_load(f) or {}).get("detectors", [])
    return [(d, re.compile(d["pattern"], re.I)) for d in dets]
