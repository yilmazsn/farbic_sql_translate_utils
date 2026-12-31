"""Activity handlers and the recursive activity walker."""
import copy

from .config import is_set, workspace_id
from .connections import apply_binding
from .datasets import inline_dataset
from .expressions import is_expr

# Documented Fabric pipeline activity types (DataPipeline definition article) plus the
# type names Synapse/ADF use for the same activities.
FABRIC_TYPES = {
    "Copy", "AzureHDInsight", "SparkJobDefinition", "InvokeCopyJob", "SqlServerStoredProcedure",
    "InvokePipeline", "ExecutePipeline", "Delete", "KustoQueryLanguage", "Lookup", "WebActivity",
    "GetMetadata", "IfCondition", "Switch", "ForEach", "AzureMLExecutePipeline", "DataLakeAnalyticsScope",
    "Wait", "Fail", "Until", "Filter", "TridentNotebook", "DatabricksNotebook", "SetVariable",
    "AppendVariable", "AzureFunction", "AzureFunctionActivity", "Custom", "WebHook", "RefreshDataFlow",
    "Script", "Office365Email", "Email", "MicrosoftTeams", "Teams", "PBISemanticModelRefresh",
}

UNSUPPORTED = {
    "ExecuteDataFlow": "Mapping data flows run as Dataflow Gen2 (MDF transforms) in Fabric; upgrade the data flow and reference it from a Dataflow activity.",
    "ExecuteWranglingDataflow": "Power Query (wrangling) data flows are replaced by Dataflow Gen2.",
    "Validation": "Validation is not available; use Get Metadata with If Condition or Until.",
    "ExecuteSSISPackage": "SSIS is not available in Fabric pipelines.",
}

CONTAINERS = {"IfCondition", "ForEach", "Until", "Switch"}

SRC_TO_WH = {"SqlDWSource", "AzureSqlSource", "SqlSource", "SqlServerSource"}
SINK_TO_WH = {"SqlDWSink", "AzureSqlSink", "SqlSink", "SqlServerSink"}
POLYBASE_KEYS = ("allowPolyBase", "polyBaseSettings")


def child_lists(act):
    """(holder, key, label) for every nested activity list of a container activity."""
    tp = act.get("typeProperties") or {}
    t = act.get("type")
    refs = []
    if t == "IfCondition":
        for k in ("ifTrueActivities", "ifFalseActivities"):
            if isinstance(tp.get(k), list):
                refs.append((tp, k, k))
    elif t in ("ForEach", "Until"):
        if isinstance(tp.get("activities"), list):
            refs.append((tp, "activities", "activities"))
    elif t == "Switch":
        for i, case in enumerate(tp.get("cases") or []):
            if isinstance(case.get("activities"), list):
                refs.append((case, "activities", "case:%s" % case.get("value", i)))
        if isinstance(tp.get("defaultActivities"), list):
            refs.append((tp, "defaultActivities", "defaultActivities"))
    return refs


def translate_activities(acts, ctx, path):
    out = []
    for a in acts or []:
        a = copy.deepcopy(a)
        p = path + [str(a.get("name", "?"))]
        translate_activity(a, ctx, p)
        for holder, key, _label in child_lists(a):
            holder[key] = translate_activities(holder[key], ctx, p)
        out.append(a)
    return out


def translate_activity(a, ctx, path):
    handler = HANDLERS.get(a.get("type"))
    if handler:
        handler(a, ctx, path)
    if a.get("type") not in CONTAINERS:
        _rebind_activity_linked_service(a, ctx, path)
        _rebind_nested(a.get("typeProperties"), a, ctx, path)
    t = a.get("type")
    if t in UNSUPPORTED:
        ctx.unresolved(a, path, "A10", "Activity type '%s' is not available in Fabric. %s" % (t, UNSUPPORTED[t]))
    elif t not in FABRIC_TYPES:
        ctx.add(path, "A10", "review", "flagged",
                "Activity type '%s' is not in the documented Fabric activity list; verify it in Fabric." % t)


# ------------------------------------------------------------ linked services
def _rebind_activity_linked_service(a, ctx, path):
    ref = a.get("linkedServiceName")
    if not (isinstance(ref, dict) and ref.get("type") == "LinkedServiceReference"):
        return
    name = ref.get("referenceName")
    b, why = ctx.bind_linked_service(name, path, "Activity connection") if isinstance(name, str) else (None, "dynamic reference")
    if not b:
        ctx.unresolved(a, path, "A04", "Activity linked service '%s' is not mapped (%s)." % (name, why))
        return
    del a["linkedServiceName"]
    if ref.get("parameters"):
        ctx.add(path, "A11", "review", "flagged",
                "Linked service parameters %s of '%s' are dropped." % (sorted(ref["parameters"].keys()), name))
    if b.kind == "warehouse" and a.get("type") not in ("Script", "SqlServerStoredProcedure"):
        ctx.add(path, "A05", "review", "flagged",
                "A Warehouse is bound to a '%s' activity; verify this combination in Fabric." % a.get("type"))
    apply_binding(a, b)


def _rebind_nested(obj, activity, ctx, path):
    """Staging / log settings etc.: nested linkedServiceName -> externalReferences."""
    if isinstance(obj, list):
        for x in obj:
            _rebind_nested(x, activity, ctx, path)
        return
    if not isinstance(obj, dict):
        return
    ref = obj.get("linkedServiceName")
    if isinstance(ref, dict) and ref.get("type") == "LinkedServiceReference":
        name = ref.get("referenceName")
        b, why = ctx.bind_linked_service(name, path, "Nested setting") if isinstance(name, str) else (None, "dynamic reference")
        if b and b.kind == "connection":
            del obj["linkedServiceName"]
            apply_binding(obj, b)
        elif b:
            ctx.add(path, "A05", "review", "flagged",
                    "Linked service '%s' in a nested setting is mapped to a Warehouse; use a storage connection here." % name)
        else:
            ctx.unresolved(activity, path, "A04", "Linked service '%s' in a nested setting is not mapped (%s)." % (name, why))
    for k, v in obj.items():
        if k != "linkedServiceName":
            _rebind_nested(v, activity, ctx, path)


# ------------------------------------------------------------ dataset-based
def _warehouse_source(src, ctx, path):
    if src.get("type") in SRC_TO_WH:
        ctx.add(path, "A05", "review", "applied", "Source type %s -> DataWarehouseSource." % src["type"])
        src["type"] = "DataWarehouseSource"
    elif src.get("type") != "DataWarehouseSource":
        ctx.add(path, "A05", "review", "flagged", "Source type %s read from a Warehouse; verify." % src.get("type"))


def _warehouse_sink(snk, ctx, path):
    if snk.get("type") in SINK_TO_WH:
        ctx.add(path, "A05", "review", "applied", "Sink type %s -> DataWarehouseSink." % snk["type"])
        snk["type"] = "DataWarehouseSink"
    elif snk.get("type") != "DataWarehouseSink":
        ctx.add(path, "A05", "review", "flagged", "Sink type %s writes to a Warehouse; verify." % snk.get("type"))
    removed = [k for k in POLYBASE_KEYS if k in snk]
    if removed:
        used_polybase = snk.get("allowPolyBase") is True
        for k in removed:
            del snk[k]
        if used_polybase or "allowCopyCommand" not in snk:
            snk["allowCopyCommand"] = True
        ctx.add(path, "A05", "review", "applied",
                "Removed PolyBase settings (%s); Warehouse loads use the COPY command (allowCopyCommand: true)." % ", ".join(removed))


def _attach_dataset(a, ctx, path, ref, holder, role):
    settings, binding, problem = inline_dataset(ref, ctx, path, role)
    if settings is not None:
        holder["datasetSettings"] = settings
    if problem:
        ctx.unresolved(a, path, "A04" if settings is not None else "A01", problem)
    return binding


def h_copy(a, ctx, path):
    tp = a.setdefault("typeProperties", {})
    for key, refs_key, role in (("source", "inputs", "Copy source"), ("sink", "outputs", "Copy sink")):
        refs = a.pop(refs_key, None) or []
        if not refs:
            continue
        if len(refs) > 1:
            ctx.add(path, "A01", "review", "flagged", "%s: %d datasets referenced; only the first is used." % (role, len(refs)))
        holder = tp.setdefault(key, {})
        b = _attach_dataset(a, ctx, path, refs[0], holder, role)
        if "datasetSettings" not in holder:
            a[refs_key] = refs  # nothing inlined: keep the original reference for manual work
        if b and b.kind == "warehouse":
            (_warehouse_source if key == "source" else _warehouse_sink)(holder, ctx, path)


def _single_dataset(role):
    def handler(a, ctx, path):
        tp = a.setdefault("typeProperties", {})
        ref = tp.pop("dataset", None)
        if ref is None:
            return
        b = _attach_dataset(a, ctx, path, ref, tp, role)
        if b and b.kind == "warehouse" and isinstance(tp.get("source"), dict):
            _warehouse_source(tp["source"], ctx, path)
    return handler


# ------------------------------------------------------------ Synapse-specific
def h_sql_pool_sp(a, ctx, path):
    pool_ref = a.pop("sqlPool", None) or {}
    pool = pool_ref.get("referenceName")
    a["type"] = "SqlServerStoredProcedure"
    b, why = ctx.bind_sql_pool(pool, path) if isinstance(pool, str) else (None, "dynamic reference")
    if not b:
        a["sqlPool"] = pool_ref
        ctx.unresolved(a, path, "A06", "SqlPoolStoredProcedure: SQL pool '%s' is not mapped in sql_pools (%s)." % (pool, why))
        return
    apply_binding(a, b)
    ctx.add(path, "A06", "review", "applied",
            "SqlPoolStoredProcedure -> SqlServerStoredProcedure on %s. Check the procedure exists in the Warehouse." % b.describe())


def h_execute_pipeline(a, ctx, path):
    tp = a.setdefault("typeProperties", {})
    ref = tp.get("pipeline") or {}
    name = ref.get("referenceName")
    if not isinstance(name, str):
        ctx.unresolved(a, path, "A07", "Execute Pipeline uses a dynamic pipeline reference; set the child manually.")
        return
    target, how = ctx.pipeline_ref(name)
    if not target:
        ctx.unresolved(a, path, "A07",
                       "Child pipeline '%s' is not part of this translation and not mapped in pipelines.external." % name)
        return
    ref["referenceName"] = target
    ref["type"] = "PipelineReference"
    tp["pipeline"] = ref
    ctx.add(path, "A07", "auto", "applied", "Execute Pipeline '%s' -> reference %s (%s)." % (name, target, how))


def _spark_item(a, ctx, path, ref_key, cfg_key, cfg_id_key, new_type, id_key, label):
    tp = a.get("typeProperties") or {}
    item = (tp.get(ref_key) or {}).get("referenceName")
    entry = ctx.cfg[cfg_key].get(item) if isinstance(item, str) else None
    a["type"] = new_type
    new_tp = {}
    if "parameters" in tp:
        new_tp["parameters"] = tp["parameters"]
    dropped = sorted(k for k in tp if k not in (ref_key, "parameters", "args", "file", "className"))
    if new_type == "SparkJobDefinition":
        if isinstance(tp.get("args"), list) and all(isinstance(x, str) for x in tp["args"]):
            new_tp["commandLineArguments"] = " ".join(tp["args"])
        elif "args" in tp:
            new_tp["commandLineArguments"] = tp["args"]
            ctx.add(path, "A08", "review", "flagged", "Spark job args are not a list of literals; check commandLineArguments.")
        if "file" in tp:
            new_tp["executableFile"] = tp["file"]
        if "className" in tp:
            new_tp["mainClass"] = tp["className"]
    item_id = (entry or {}).get(cfg_id_key)
    ws = workspace_id(ctx.cfg, entry) if entry else None
    new_tp[id_key] = item_id if is_set(item_id) else ""
    new_tp["workspaceId"] = ws or ""
    a["typeProperties"] = new_tp
    note = " Removed Synapse Spark settings: %s." % ", ".join(dropped) if dropped else ""
    if is_set(item_id) and ws:
        ctx.add(path, "A08", "review", "applied", "%s '%s' -> %s %s.%s" % (label, item, new_type, item_id, note))
    else:
        ctx.unresolved(a, path, "A08", "%s '%s' is not mapped in %s (Fabric item id / workspace).%s" % (label, item, cfg_key, note))


def h_notebook(a, ctx, path):
    _spark_item(a, ctx, path, "notebook", "notebooks", "notebook_id", "TridentNotebook", "notebookId", "Synapse notebook")


def h_spark_job(a, ctx, path):
    _spark_item(a, ctx, path, "sparkJob", "spark_jobs", "spark_job_definition_id", "SparkJobDefinition",
                "sparkJobDefinitionId", "Synapse Spark job")


def _match_web(cfg, url):
    best = None
    for e in cfg["web_connections"]:
        base = (e or {}).get("base_url") or ""
        if base and url.lower().startswith(base.lower()) and (best is None or len(base) > len(best[0])):
            best = (base, e.get("connection_id"))
    return best


def h_web(a, ctx, path):
    tp = a.setdefault("typeProperties", {})
    for k in ("linkedServices", "datasets"):
        if k in tp:
            tp.pop(k)
            ctx.add(path, "A09", "review", "flagged", "Removed Web activity '%s' (not used by Fabric Web activities)." % k)
    url = tp.get("url")
    text = url["value"] if is_expr(url) else url
    if not isinstance(text, str) or text.startswith("@"):
        ctx.unresolved(a, path, "A09",
                       "Web URL is a full expression; Fabric needs a connection plus relativeUrl. Split it manually.")
        return
    match = _match_web(ctx.cfg, text)
    if not match or not is_set(match[1]):
        ctx.unresolved(a, path, "A09", "No web_connections entry (with connection_id) matches URL '%s'." % text[:100])
        return
    base, cid = match
    rel = text[len(base):]
    del tp["url"]
    tp["relativeUrl"] = {"value": rel, "type": "Expression"} if is_expr(url) else rel
    a["externalReferences"] = {"connection": cid}
    msg = "URL split into connection %s + relativeUrl '%s'." % (cid, rel[:80])
    if "authentication" in tp:
        auth = tp.pop("authentication")
        msg += " Removed authentication (%s); configure it on the Fabric connection." % (auth or {}).get("type")
        ctx.add(path, "A09", "review", "applied", msg)
    else:
        ctx.add(path, "A09", "auto", "applied", msg)


HANDLERS = {
    "Copy": h_copy,
    "Lookup": _single_dataset("Lookup"),
    "GetMetadata": _single_dataset("GetMetadata"),
    "Delete": _single_dataset("Delete"),
    "SqlPoolStoredProcedure": h_sql_pool_sp,
    "ExecutePipeline": h_execute_pipeline,
    "SynapseNotebook": h_notebook,
    "SparkJob": h_spark_job,
    "WebActivity": h_web,
    "WebHook": h_web,
}
