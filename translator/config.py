"""Load settings and detectors, falling back to built-in defaults."""
import copy
import os

import yaml

DEFAULTS = {
    "datetime2_precision": 6,
    "time_precision": 6,
    "smalldatetime_precision": 0,
    "nvarchar": {
        "multiplier": 2,
        "max_varchar_bytes": 8000,
        "collation": "Latin1_General_100_BIN2_UTF8",
        "append_collation": True,
    },
    "rules": {"enabled": {}},
}


def _merge(base, over):
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = v
    return base


def default_rules_dir():
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "rules")


def load_settings(path=None):
    path = path or os.path.join(default_rules_dir(), "settings.yaml")
    settings = copy.deepcopy(DEFAULTS)
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            _merge(settings, yaml.safe_load(f) or {})
    p = settings["datetime2_precision"]
    if not (isinstance(p, int) and 0 <= p <= 6):
        raise ValueError("datetime2_precision must be an integer 0-6")
    return settings


def load_detectors(path=None):
    path = path or os.path.join(default_rules_dir(), "detectors.yaml")
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        return (yaml.safe_load(f) or {}).get("detectors", [])


def rule_enabled(settings, rule_id):
    return bool(settings["rules"]["enabled"].get(rule_id, True))
