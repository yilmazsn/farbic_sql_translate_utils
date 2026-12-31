"""Load a Synapse workspace Git-layout folder (as exported from Azure DevOps)."""
import json
import os

# Synapse Git folder -> attribute name
FOLDERS = {
    "pipeline": "pipelines",
    "dataset": "datasets",
    "linkedService": "linked_services",
    "trigger": "triggers",
    "integrationRuntime": "integration_runtimes",
    "notebook": "notebooks",
    "sparkJobDefinition": "spark_jobs",
}


def load_json(path):
    with open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


class SynapseRepo(object):
    def __init__(self, root):
        self.root = os.path.abspath(root)
        self.paths = {}
        self.load_errors = []  # (relative path, message)
        for folder, attr in FOLDERS.items():
            items = {}
            d = os.path.join(self.root, folder)
            if os.path.isdir(d):
                for fn in sorted(os.listdir(d)):
                    if not fn.lower().endswith(".json"):
                        continue
                    p = os.path.join(d, fn)
                    try:
                        obj = load_json(p)
                    except (ValueError, OSError) as exc:
                        self.load_errors.append((os.path.relpath(p, self.root), str(exc)))
                        continue
                    name = obj.get("name") or os.path.splitext(fn)[0]
                    items[name] = obj
                    self.paths[(attr, name)] = os.path.relpath(p, self.root)
            setattr(self, attr, items)

    def linked_service_type(self, name):
        ls = self.linked_services.get(name)
        return (ls or {}).get("properties", {}).get("type")

    def linked_service_ir(self, name):
        """Integration runtime name used by a linked service, or None."""
        ls = self.linked_services.get(name) or {}
        ref = ls.get("properties", {}).get("connectVia") or {}
        return ref.get("referenceName")

    def triggers_for(self, pipeline_name):
        out = []
        for tname, t in self.triggers.items():
            for p in t.get("properties", {}).get("pipelines", []) or []:
                if (p.get("pipelineReference") or {}).get("referenceName") == pipeline_name:
                    out.append(tname)
        return out
