"""Select pipelines, translate them, check flow preservation, write output."""
import copy
import os
import re
import uuid

from .activities import translate_activities
from .context import Finding, PipelineContext, TranslationError
from .expressions import apply_replacements, iter_strings
from .flow import build_graph, closure, deploy_order, diff_signatures, find_cycles, pipeline_signature
from .writer import write_pipeline

KEEP_PROPERTIES = ("description", "activities", "parameters", "variables", "annotations", "concurrency", "policy")
SYNAPSE_REF_TYPES = {"DatasetReference", "LinkedServiceReference", "SqlPoolReference", "NotebookReference",
                     "SparkJobDefinitionReference", "BigDataPoolReference", "IntegrationRuntimeReference",
                     "DataFlowReference"}


def logical_id_for(cfg, name):
    override = cfg["pipelines"]["logical_ids"].get(name)
    if override:
        return str(override)
    ns = uuid.UUID(str(cfg["options"]["logical_id_namespace"]))
    return str(uuid.uuid5(ns, name))


def replacement_pairs(cfg):
    pairs = []
    for r in cfg["text_replacements"]:
        if isinstance(r, dict) and r.get("find"):
            pairs.append((str(r["find"]), str(r.get("replace", ""))))
    for syn_name, ws in cfg["workspaces"].items():
        if (ws or {}).get("replace_name_in_strings") and ws.get("fabric_workspace_name"):
            pairs.append((syn_name, str(ws["fabric_workspace_name"])))
    return pairs


def _leftover_refs(obj, act_path=()):
    if isinstance(obj, dict):
        if "name" in obj and "type" in obj and ("typeProperties" in obj or "dependsOn" in obj):
            act_path = act_path + (obj["name"],)
        if obj.get("type") in SYNAPSE_REF_TYPES and "referenceName" in obj:
            yield act_path, obj["type"], obj["referenceName"]
        for v in obj.values():
            for x in _leftover_refs(v, act_path):
                yield x
    elif isinstance(obj, list):
        for v in obj:
            for x in _leftover_refs(v, act_path):
                yield x


def translate_pipeline(name, repo, cfg, logical_ids, detectors, findings):
    """Return Fabric pipeline-content dict, or None on error."""
    src = repo.pipelines[name]
    props = src.get("properties") or {}
    ctx = PipelineContext(name, cfg, repo, logical_ids, findings)
    out = {}
    try:
        for k, v in props.items():
            if k == "activities":
                out["activities"] = translate_activities(v, ctx, [])
            elif k in KEEP_PROPERTIES:
                out[k] = copy.deepcopy(v)
            else:
                detail = " (used for the output folder)" if k == "folder" else ""
                ctx.add([], "P01", "info", "applied", "Dropped pipeline property '%s'%s." % (k, detail))
    except TranslationError:
        return None

    counter = {}
    out = apply_replacements(out, replacement_pairs(cfg), counter)
    for find, n in sorted(counter.items()):
        ctx.add([], "X99", "review", "applied", "Replaced '%s' %d time(s) via text_replacements/workspaces." % (find, n))

    seen = set()
    ws_names = [w for w in cfg["workspaces"] if w]
    for act_path, key, s in iter_strings(out.get("activities", [])):
        for d, rx in detectors:
            if rx.search(s) and (act_path, d["id"]) not in seen:
                seen.add((act_path, d["id"]))
                ctx.add(list(act_path), d["id"], d["severity"], "flagged", "%s: %s" % (d["name"], d["message"]))
        if key in ("name", "activity", "referenceName"):
            continue
        for w in ws_names:
            if re.search(re.escape(w), s, re.I) and (act_path, "X20", w) not in seen:
                seen.add((act_path, "X20", w))
                ctx.add(list(act_path), "X20", "review", "flagged",
                        "Synapse workspace name '%s' appears in a value; map it with text_replacements if needed." % w)
    for act_path, rtype, rname in _leftover_refs(out):
        ctx.add(list(act_path), "X90", "manual", "flagged",
                "Unresolved Synapse %s '%s' remains in the output." % (rtype, rname))

    problems = diff_signatures(pipeline_signature(props), pipeline_signature(out))
    if problems:
        ctx.add([], "F01", "manual", "error", "Flow check failed (%s); pipeline not written." % "; ".join(problems))
        return None
    return {"properties": out}


def select(repo, cfg, names=None, include_children=None):
    graph = build_graph(repo)
    if include_children is None:
        include_children = cfg["options"]["include_children"]
    selected = names or sorted(repo.pipelines)
    order, missing = closure(graph, selected, include_children)
    return graph, order, missing


def run(repo, cfg, detectors, out_dir=None, names=None, include_children=None):
    """Translate the selection. Returns (findings, summary dict)."""
    findings = []
    for rel, msg in repo.load_errors:
        findings.append(Finding("", rel, "L01", "manual", "error", "Could not read JSON: %s" % msg))
    graph, order, missing = select(repo, cfg, names, include_children)
    for m in missing:
        parents = sorted(p for p, ch in graph.items() if m in ch and p in order)
        findings.append(Finding(m, "", "G02", "manual", "error",
                                "Pipeline '%s' not found in pipeline/%s." % (m, " (called by %s)" % ", ".join(parents) if parents else "")))
    for cyc in find_cycles(graph, order):
        findings.append(Finding(cyc[0], "", "G01", "manual", "flagged", "Execute Pipeline cycle: %s." % " -> ".join(cyc)))

    logical_ids = dict((n, logical_id_for(cfg, n)) for n in order)
    written, failed = [], []
    for name in order:
        content = translate_pipeline(name, repo, cfg, logical_ids, detectors, findings)
        if content is None:
            failed.append(name)
            continue
        for t in repo.triggers_for(name):
            findings.append(Finding(name, "", "T01", "info", "flagged",
                                    "Started by Synapse trigger '%s'; create a Fabric schedule or event trigger." % t))
        if out_dir:
            files = write_pipeline(out_dir, name, content, logical_ids[name], repo.pipelines[name],
                                   cfg["options"]["layout"], cfg["options"]["preserve_folders"])
            written.extend(files)
        else:
            written.append(name)
    deploy = deploy_order(graph, [n for n in order if n not in failed])
    summary = {
        "selected": order, "failed": failed, "written": written, "missing": missing,
        "deploy_order": deploy, "logical_ids": logical_ids,
    }
    return findings, summary


def check_out_dir(src, out):
    src, out = os.path.abspath(src), os.path.abspath(out)
    if out == src or out.startswith(src + os.sep):
        raise ValueError("--out must not be inside --src")
