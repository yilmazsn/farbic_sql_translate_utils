"""Inline Synapse datasets into Fabric datasetSettings."""
import copy

from .connections import apply_binding
from .expressions import DatasetSubstituter

SQL_TABLE_TYPES = {"AzureSqlDWTable", "AzureSqlTable", "SqlServerTable", "AzureSynapseAnalyticsTable"}


def _to_warehouse_table(tp, ctx, path, ds_name):
    out = {}
    if "schema" in tp or "table" in tp:
        if "schema" in tp:
            out["schema"] = tp["schema"]
        if "table" in tp:
            out["table"] = tp["table"]
    elif "tableName" in tp:
        tn = tp["tableName"]
        if isinstance(tn, str) and not tn.startswith("@") and "." in tn:
            schema, table = tn.split(".", 1)
            out["schema"], out["table"] = schema.strip("[]"), table.strip("[]")
        else:
            out["table"] = tn
            ctx.add(path, "A05", "review", "flagged",
                    "Dataset '%s' uses legacy tableName; set schema and table on the Warehouse dataset settings." % ds_name)
    return out


def inline_dataset(ref, ctx, path, role):
    """Return (datasetSettings or None, binding or None, problem message or None).

    A problem message means the caller must treat the activity as unresolved.
    """
    name = (ref or {}).get("referenceName")
    if not isinstance(name, str):
        return None, None, "%s: dataset reference is dynamic; inline it manually." % role
    ds = ctx.repo.datasets.get(name)
    if ds is None:
        return None, None, "%s: dataset '%s' not found in dataset/." % (role, name)
    props = copy.deepcopy(ds.get("properties", {}))
    sub = DatasetSubstituter(ref.get("parameters"), props.get("parameters"))
    tp = sub.value(props.get("typeProperties", {}))
    schema = sub.value(props.get("schema", []))
    settings = {"annotations": props.get("annotations", []), "type": props.get("type"),
                "schema": schema, "typeProperties": tp}

    unknown = set((ref.get("parameters") or {}).keys()) - set((props.get("parameters") or {}).keys())
    if unknown:
        ctx.add(path, "A02", "review", "flagged",
                "%s: parameters %s are passed but not declared on dataset '%s'; ignored." % (role, sorted(unknown), name))
    for issue in sub.issues:
        ctx.add(path, "A02", "manual", "flagged", "%s: dataset '%s': %s." % (role, name, issue))

    ls_ref = props.get("linkedServiceName") or {}
    ls_name = ls_ref.get("referenceName")
    if ls_ref.get("parameters"):
        ctx.add(path, "A11", "review", "flagged",
                "%s: linked service parameters %s of '%s' are dropped (Fabric connections are not parameterized this way)."
                % (role, sorted(ls_ref["parameters"].keys()), ls_name))
    binding, why = (None, "no linked service on dataset")
    if isinstance(ls_name, str):
        binding, why = ctx.bind_linked_service(ls_name, path, "%s dataset '%s'" % (role, name))
    if binding is None:
        return settings, None, "%s: linked service '%s' of dataset '%s' is not mapped (%s)." % (role, ls_name, name, why)

    if binding.kind == "warehouse":
        if settings["type"] not in SQL_TABLE_TYPES:
            ctx.add(path, "A05", "review", "flagged",
                    "%s: dataset '%s' of type %s is bound to a Warehouse; check the dataset type." % (role, name, settings["type"]))
        else:
            settings["type"] = "DataWarehouseTable"
            settings["typeProperties"] = _to_warehouse_table(tp, ctx, path, name)
    apply_binding(settings, binding)
    ctx.add(path, "A01", "auto", "applied", "%s: dataset '%s' inlined as datasetSettings%s." %
            (role, name, " (parameters substituted: %s)" % ", ".join(sorted(sub.used)) if sub.used else ""))
    return settings, binding, None
