"""Mapping configuration: defaults, loading, placeholders."""
import copy
import os
import re

import yaml

DEFAULTS = {
    "options": {
        "layout": "git",                 # git | flat
        "preserve_folders": True,        # Synapse folder.name -> output subfolders
        "include_children": True,        # auto-include Execute Pipeline children
        "unmapped_action": "deactivate",  # deactivate | keep | fail
        "inactive_mark_as": "Failed",    # Succeeded | Failed | Skipped
        "logical_id_namespace": "6f1c2b9e-3f7a-4c55-9a0e-2d4b8f1e7a10",
        "default_workspace": None,       # key in workspaces
    },
    "workspaces": {},
    "connections": {},
    "sql_pools": {},
    "notebooks": {},
    "spark_jobs": {},
    "pipelines": {"logical_ids": {}, "external": {}},
    "web_connections": [],
    "text_replacements": [],
}

_PLACEHOLDER = re.compile(r"^\s*(TODO.*|<.*>)?\s*$", re.I)


def is_set(value):
    """False for None, empty strings and TODO / <placeholder> values."""
    if value is None:
        return False
    if isinstance(value, str):
        return not _PLACEHOLDER.match(value)
    return True


def _merge(base, over):
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = v
    return base


def load_mapping(path=None):
    cfg = copy.deepcopy(DEFAULTS)
    if path:
        if not os.path.exists(path):
            raise ValueError("mapping file not found: %s" % path)
        with open(path, "r", encoding="utf-8") as f:
            _merge(cfg, yaml.safe_load(f) or {})
    for key in ("workspaces", "connections", "sql_pools", "notebooks", "spark_jobs"):
        if cfg[key] is None:
            cfg[key] = {}
    for key in ("logical_ids", "external"):
        if cfg["pipelines"].get(key) is None:
            cfg["pipelines"][key] = {}
    cfg["web_connections"] = cfg["web_connections"] or []
    cfg["text_replacements"] = cfg["text_replacements"] or []
    opt = cfg["options"]
    if opt["layout"] not in ("git", "flat"):
        raise ValueError("options.layout must be git or flat")
    if opt["unmapped_action"] not in ("deactivate", "keep", "fail"):
        raise ValueError("options.unmapped_action must be deactivate, keep or fail")
    if opt["inactive_mark_as"] not in ("Succeeded", "Failed", "Skipped"):
        raise ValueError("options.inactive_mark_as must be Succeeded, Failed or Skipped")
    return cfg


def workspace_id(cfg, entry):
    """Fabric workspace id for a mapping entry: workspace_id, or workspace key, or default."""
    entry = entry or {}
    if is_set(entry.get("workspace_id")):
        return entry["workspace_id"]
    key = entry.get("workspace") or cfg["options"].get("default_workspace")
    ws = cfg["workspaces"].get(key) if key else None
    if ws and is_set(ws.get("fabric_workspace_id")):
        return ws["fabric_workspace_id"]
    return None
