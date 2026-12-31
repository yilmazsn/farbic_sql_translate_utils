"""Resolve Synapse linked services (and SQL pools) to Fabric connections or warehouses."""
import copy

from .config import is_set, workspace_id


class Binding(object):
    def __init__(self, kind, connection_id=None, linked_service=None, label=""):
        self.kind = kind                    # connection | warehouse
        self.connection_id = connection_id
        self.linked_service = linked_service
        self.label = label

    def describe(self):
        if self.kind == "connection":
            return "Fabric connection %s" % self.connection_id
        return "Fabric Warehouse %s" % self.label


def resolve_entry(cfg, entry, name):
    """Return (Binding or None, reason)."""
    if not isinstance(entry, dict):
        return None, "no mapping entry"
    kind = entry.get("type", "connection")
    if kind == "connection":
        cid = entry.get("connection_id")
        if not is_set(cid):
            return None, "connection_id is not set"
        return Binding("connection", connection_id=cid, label=name), None
    if kind == "warehouse":
        ws = workspace_id(cfg, entry)
        art = entry.get("artifact_id")
        ep = entry.get("endpoint")
        missing = [k for k, v in (("workspace", ws), ("artifact_id", art), ("endpoint", ep)) if not is_set(v)]
        if missing:
            return None, "warehouse mapping incomplete (%s)" % ", ".join(missing)
        wh_name = entry.get("name") if is_set(entry.get("name")) else name
        ls = {
            "name": wh_name,
            "properties": {
                "annotations": [],
                "type": "DataWarehouse",
                "typeProperties": {"endpoint": ep, "artifactId": art, "workspaceId": ws},
            },
        }
        return Binding("warehouse", linked_service=ls, label=wh_name), None
    return None, "unknown mapping type '%s'" % kind


def resolve_linked_service(cfg, ls_name):
    return resolve_entry(cfg, cfg["connections"].get(ls_name), ls_name)


def resolve_sql_pool(cfg, pool_name):
    entry = cfg["sql_pools"].get(pool_name)
    if isinstance(entry, str):  # key into connections
        return resolve_entry(cfg, cfg["connections"].get(entry), entry)
    return resolve_entry(cfg, entry, pool_name)


def apply_binding(target, binding):
    """Attach a binding to an activity or datasetSettings dict."""
    if binding.kind == "connection":
        target["externalReferences"] = {"connection": binding.connection_id}
    else:
        target["linkedService"] = copy.deepcopy(binding.linked_service)
