"""Write Fabric pipeline definitions to a local folder."""
import json
import os
import re

PLATFORM_SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json"
_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def safe_dir_name(name):
    """Folder-safe version of a name (the display name itself is never changed)."""
    s = _BAD_CHARS.sub("_", name).rstrip(" .")
    return s or "_"


def platform_file(name, logical_id, description=None):
    metadata = {"type": "DataPipeline", "displayName": name}
    if description:
        metadata["description"] = description
    return {"$schema": PLATFORM_SCHEMA, "metadata": metadata,
            "config": {"version": "2.0", "logicalId": logical_id}}


def folder_parts(src_pipeline):
    folder = ((src_pipeline.get("properties") or {}).get("folder") or {}).get("name")
    if not isinstance(folder, str) or not folder.strip():
        return []
    return [safe_dir_name(p) for p in folder.replace("\\", "/").split("/") if p.strip()]


def _dump(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
        f.write("\n")


def write_pipeline(out_root, name, content, logical_id, src_pipeline, layout="git", preserve_folders=True):
    """Return the list of files written (relative to out_root)."""
    parts = folder_parts(src_pipeline) if preserve_folders else []
    base = os.path.join(out_root, *parts) if parts else out_root
    written = []
    if layout == "git":
        item_dir = os.path.join(base, safe_dir_name(name) + ".DataPipeline")
        desc = (content.get("properties") or {}).get("description")
        for fn, obj in (("pipeline-content.json", content), (".platform", platform_file(name, logical_id, desc))):
            p = os.path.join(item_dir, fn)
            _dump(p, obj)
            written.append(os.path.relpath(p, out_root))
    else:
        p = os.path.join(base, safe_dir_name(name) + ".json")
        _dump(p, dict(name=name, logicalId=logical_id, **content))
        written.append(os.path.relpath(p, out_root))
    return written
