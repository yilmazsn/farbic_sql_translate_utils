import copy
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from pipeline_translator.config import load_mapping  # noqa: E402
from pipeline_translator.engine import logical_id_for, run, translate_pipeline  # noqa: E402
from pipeline_translator.expressions import DatasetSubstituter, load_detectors  # noqa: E402
from pipeline_translator.flow import build_graph, find_cycles, pipeline_signature  # noqa: E402
from pipeline_translator.repo import SynapseRepo  # noqa: E402

SAMPLE = os.path.join(ROOT, "samples", "synapse_repo")
MAPPING = os.path.join(ROOT, "config", "mapping.sample.yaml")
DETECTORS = load_detectors(os.path.join(ROOT, "config", "detectors.yaml"))


def _run_sample(tmp_path, **opts):
    cfg = load_mapping(MAPPING)
    cfg["options"].update(opts)
    repo = SynapseRepo(SAMPLE)
    out = tmp_path / "out"
    findings, summary = run(repo, cfg, DETECTORS, str(out), ["PL_Master_Hybrids"])
    return cfg, repo, out, findings, summary


def _content(out, *parts):
    with open(os.path.join(str(out), *parts), encoding="utf-8") as f:
        return json.load(f)


def _find(acts, name):
    for a in acts:
        if a["name"] == name:
            return a
        tp = a.get("typeProperties", {})
        for key in ("activities", "ifTrueActivities", "ifFalseActivities", "defaultActivities"):
            hit = _find(tp.get(key, []), name) if isinstance(tp.get(key), list) else None
            if hit:
                return hit
        for c in tp.get("cases", []):
            hit = _find(c.get("activities", []), name)
            if hit:
                return hit
    return None


def _write_repo(tmp_path, pipelines, datasets=(), linked=()):
    root = tmp_path / "repo"
    for folder, items in (("pipeline", pipelines), ("dataset", datasets), ("linkedService", linked)):
        d = root / folder
        d.mkdir(parents=True, exist_ok=True)
        for item in items:
            (d / (item["name"] + ".json")).write_text(json.dumps(item), encoding="utf-8")
    return SynapseRepo(str(root))


# ------------------------------------------------------------------ end to end
def test_children_included_and_git_layout(tmp_path):
    _cfg, _repo, out, findings, s = _run_sample(tmp_path)
    assert set(s["selected"]) == {"PL_Master_Hybrids", "PL_Load_Hybrid", "PL_Notify", "PL_Archive_Files"}
    assert not s["failed"]
    item = os.path.join(str(out), "Hybrids", "Load", "PL_Load_Hybrid.DataPipeline")
    assert os.path.isfile(os.path.join(item, "pipeline-content.json"))
    plat = _content(item, ".platform")
    assert plat["metadata"] == {"type": "DataPipeline", "displayName": "PL_Load_Hybrid",
                                "description": "Loads one hybrid: landing CSV -> staging table, runs the hybrid SQL, archives files."}
    assert plat["config"]["logicalId"] == s["logical_ids"]["PL_Load_Hybrid"]


def test_deploy_order_children_first(tmp_path):
    s = _run_sample(tmp_path)[4]
    order = s["deploy_order"]
    assert order.index("PL_Archive_Files") < order.index("PL_Load_Hybrid") < order.index("PL_Master_Hybrids")
    assert order.index("PL_Notify") < order.index("PL_Master_Hybrids")


def test_nested_execute_pipeline_uses_child_logical_ids(tmp_path):
    _cfg, _repo, out, _f, s = _run_sample(tmp_path)
    master = _content(out, "Hybrids", "Orchestration", "PL_Master_Hybrids.DataPipeline", "pipeline-content.json")
    acts = master["properties"]["activities"]
    run_load = _find(acts, "Run Hybrid Load")       # inside ForEach
    notify = _find(acts, "Notify Failure")          # inside IfCondition
    assert run_load["typeProperties"]["pipeline"] == {"referenceName": s["logical_ids"]["PL_Load_Hybrid"], "type": "PipelineReference"}
    assert notify["typeProperties"]["pipeline"]["referenceName"] == s["logical_ids"]["PL_Notify"]
    assert run_load["typeProperties"]["parameters"]["hybridName"]["value"] == "@item().HybridName"
    load = _content(out, "Hybrids", "Load", "PL_Load_Hybrid.DataPipeline", "pipeline-content.json")
    archive = _find(load["properties"]["activities"], "Archive Files")  # inside Switch default
    assert archive["typeProperties"]["pipeline"]["referenceName"] == s["logical_ids"]["PL_Archive_Files"]


def test_flow_preserved_names_dependencies_parameters(tmp_path):
    _cfg, repo, out, _f, _s = _run_sample(tmp_path)
    for name, parts in (("PL_Master_Hybrids", ("Hybrids", "Orchestration")), ("PL_Load_Hybrid", ("Hybrids", "Load")),
                        ("PL_Archive_Files", ("Hybrids", "Housekeeping")), ("PL_Notify", ("Shared",))):
        out_props = _content(out, *(parts + (name + ".DataPipeline", "pipeline-content.json")))["properties"]
        assert pipeline_signature(out_props) == pipeline_signature(repo.pipelines[name]["properties"])


def test_copy_csv_to_warehouse(tmp_path):
    out = _run_sample(tmp_path)[2]
    load = _content(out, "Hybrids", "Load", "PL_Load_Hybrid.DataPipeline", "pipeline-content.json")
    copy_act = _find(load["properties"]["activities"], "Copy CSV To Stage")
    assert "inputs" not in copy_act and "outputs" not in copy_act
    src = copy_act["typeProperties"]["source"]["datasetSettings"]
    assert src["externalReferences"] == {"connection": "22222222-2222-2222-2222-222222222222"}
    loc = src["typeProperties"]["location"]
    assert loc["fileSystem"] == "raw"  # dataset default
    assert loc["folderPath"]["value"] == "@concat('hybrids/', pipeline().parameters.hybridName)"
    sink = copy_act["typeProperties"]["sink"]
    assert sink["type"] == "DataWarehouseSink" and sink["allowCopyCommand"] is True
    assert "allowPolyBase" not in sink and "polyBaseSettings" not in sink
    ds = sink["datasetSettings"]
    assert ds["type"] == "DataWarehouseTable"
    assert ds["typeProperties"] == {"schema": "stg", "table": {"value": "@pipeline().parameters.hybridName", "type": "Expression"}}
    assert ds["linkedService"]["properties"]["typeProperties"]["artifactId"] == "55555555-5555-5555-5555-555555555555"
    assert copy_act["typeProperties"]["stagingSettings"] == {
        "path": "staging/polybase", "externalReferences": {"connection": "33333333-3333-3333-3333-333333333333"}}


def test_sql_pool_sp_and_script_bound_to_warehouse(tmp_path):
    out = _run_sample(tmp_path)[2]
    load = _content(out, "Hybrids", "Load", "PL_Load_Hybrid.DataPipeline", "pipeline-content.json")
    sp = _find(load["properties"]["activities"], "Run Hybrid SQL")
    assert sp["type"] == "SqlServerStoredProcedure" and "sqlPool" not in sp
    assert sp["linkedService"]["properties"]["type"] == "DataWarehouse"
    script = _find(load["properties"]["activities"], "Truncate Stage")
    assert "linkedServiceName" not in script and script["linkedService"]["name"] == "WH_Hybrids"


def test_notebook_mapped_and_spark_job_unmapped_deactivated(tmp_path):
    _cfg, _repo, out, findings, _s = _run_sample(tmp_path)
    load = _content(out, "Hybrids", "Load", "PL_Load_Hybrid.DataPipeline", "pipeline-content.json")
    nb = _find(load["properties"]["activities"], "Enrich With Spark")
    assert nb["type"] == "TridentNotebook"
    assert nb["typeProperties"]["notebookId"] == "66666666-6666-6666-6666-666666666666"
    assert nb["typeProperties"]["workspaceId"] == "11111111-1111-1111-1111-111111111111"
    assert "sparkPool" not in nb["typeProperties"] and "state" not in nb
    sj = _find(load["properties"]["activities"], "Run Spark Aggregation")
    assert sj["type"] == "SparkJobDefinition" and sj["state"] == "Inactive" and sj["onInactiveMarkAs"] == "Failed"
    assert sj["typeProperties"]["commandLineArguments"] == "--hybrid all"
    assert any(f.rule_id == "A08" and f.severity == "manual" for f in findings)


def test_web_activity_split_and_dynamic_url_flagged(tmp_path):
    _cfg, _repo, out, findings, _s = _run_sample(tmp_path)
    notify = _content(out, "Shared", "PL_Notify.DataPipeline", "pipeline-content.json")["properties"]["activities"]
    post = _find(notify, "Post To Logic App")
    assert post["externalReferences"] == {"connection": "77777777-7777-7777-7777-777777777777"}
    assert post["typeProperties"]["relativeUrl"].startswith("/workflows/abc123/")
    assert "url" not in post["typeProperties"]
    rest = _find(notify, "Call Synapse REST")
    assert rest["state"] == "Inactive"
    rules = {f.rule_id for f in findings if f.pipeline == "PL_Notify"}
    assert {"A09", "X02", "X04"} <= rules


def test_trigger_and_ir_reported(tmp_path):
    findings = _run_sample(tmp_path)[3]
    assert any(f.rule_id == "T01" and f.pipeline == "PL_Master_Hybrids" for f in findings)
    assert any(f.rule_id == "R01" and "SHIR-OnPrem" in f.message for f in findings)


def test_logical_ids_deterministic_and_overridable():
    cfg = load_mapping(MAPPING)
    assert logical_id_for(cfg, "PL_X") == logical_id_for(cfg, "PL_X")
    cfg["pipelines"]["logical_ids"]["PL_X"] = "abc"
    assert logical_id_for(cfg, "PL_X") == "abc"


def test_flat_layout(tmp_path):
    out = _run_sample(tmp_path, layout="flat", preserve_folders=False)[2]
    d = _content(out, "PL_Notify.json")
    assert d["name"] == "PL_Notify" and "activities" in d["properties"] and d["logicalId"]


def test_dry_run_writes_nothing(tmp_path):
    cfg = load_mapping(MAPPING)
    findings, s = run(SynapseRepo(SAMPLE), cfg, DETECTORS, None, ["PL_Notify"])
    assert s["selected"] == ["PL_Notify"] and not (tmp_path / "out").exists()


# ------------------------------------------------------------------ unit level
def test_dataset_substitution_forms():
    sub = DatasetSubstituter(
        {"a": "x'y", "e": {"value": "@item().name", "type": "Expression"}, "n": 5},
        {"d": {"type": "string", "defaultValue": "def"}})
    assert sub.value({"value": "@dataset().a", "type": "Expression"}) == "x'y"
    assert sub.value({"value": "@dataset().e", "type": "Expression"}) == {"value": "@item().name", "type": "Expression"}
    assert sub.value({"value": "@concat(dataset().a, dataset().e, dataset().n)", "type": "Expression"}) == \
        {"value": "@concat('x''y', item().name, 5)", "type": "Expression"}
    assert sub.value({"value": "p/@{dataset().d}/@{dataset().e}", "type": "Expression"}) == \
        {"value": "p/def/@{item().name}", "type": "Expression"}
    assert not sub.issues


def test_dataset_substitution_missing_parameter_flagged():
    sub = DatasetSubstituter({}, {"x": {"type": "string"}})
    r = sub.value({"value": "@dataset().x", "type": "Expression"})
    assert r == {"value": "@dataset().x", "type": "Expression"} and sub.issues


def _pipe(name, acts, **props):
    p = {"name": name, "properties": dict(activities=acts, **props)}
    return p


def test_unmapped_linked_service_deactivates_and_reports(tmp_path):
    ds = {"name": "DS1", "properties": {"type": "AzureSqlDWTable", "linkedServiceName": {"referenceName": "LS_X", "type": "LinkedServiceReference"},
                                         "typeProperties": {"schema": "dbo", "table": "t"}}}
    p = _pipe("P", [{"name": "L", "type": "Lookup", "dependsOn": [], "typeProperties": {
        "source": {"type": "SqlDWSource"}, "dataset": {"referenceName": "DS1", "type": "DatasetReference"}}}])
    repo = _write_repo(tmp_path, [p], [ds])
    findings = []
    content = translate_pipeline("P", repo, load_mapping(None), {"P": "id"}, DETECTORS, findings)
    act = content["properties"]["activities"][0]
    assert act["state"] == "Inactive" and act["onInactiveMarkAs"] == "Failed"
    assert any(f.rule_id == "A04" and f.severity == "manual" for f in findings)


def test_unmapped_action_fail_stops_pipeline(tmp_path):
    p = _pipe("P", [{"name": "X", "type": "ExecutePipeline", "dependsOn": [],
                     "typeProperties": {"pipeline": {"referenceName": "Missing", "type": "PipelineReference"}}}])
    repo = _write_repo(tmp_path, [p])
    cfg = load_mapping(None)
    cfg["options"]["unmapped_action"] = "fail"
    findings = []
    assert translate_pipeline("P", repo, cfg, {"P": "id"}, DETECTORS, findings) is None
    assert any(f.status == "error" for f in findings)


def test_external_child_pipeline_mapping(tmp_path):
    p = _pipe("P", [{"name": "X", "type": "ExecutePipeline", "dependsOn": [],
                     "typeProperties": {"pipeline": {"referenceName": "Existing", "type": "PipelineReference"}}}])
    repo = _write_repo(tmp_path, [p])
    cfg = load_mapping(None)
    cfg["pipelines"]["external"]["Existing"] = {"pipeline_id": "99999999-9999-9999-9999-999999999999"}
    findings, s = run(repo, cfg, DETECTORS, None, ["P"])
    assert "Existing" in s["missing"]  # not in repo: still reported
    content = translate_pipeline("P", repo, cfg, {"P": "id"}, DETECTORS, [])
    assert content["properties"]["activities"][0]["typeProperties"]["pipeline"]["referenceName"] == "99999999-9999-9999-9999-999999999999"


def test_unsupported_activity_type(tmp_path):
    p = _pipe("P", [{"name": "DF", "type": "ExecuteDataFlow", "dependsOn": [], "typeProperties": {}}])
    repo = _write_repo(tmp_path, [p])
    findings = []
    content = translate_pipeline("P", repo, load_mapping(None), {"P": "id"}, DETECTORS, findings)
    assert content["properties"]["activities"][0]["state"] == "Inactive"
    assert any(f.rule_id == "A10" for f in findings)


def test_text_replacements_do_not_touch_names(tmp_path):
    p = _pipe("P", [
        {"name": "old step", "type": "Wait", "dependsOn": [], "typeProperties": {"waitTimeInSeconds": 1}},
        {"name": "B", "type": "SetVariable", "dependsOn": [{"activity": "old step", "dependencyConditions": ["Succeeded"]}],
         "typeProperties": {"variableName": "v", "value": "old value"}}], variables={"v": {"type": "String"}})
    repo = _write_repo(tmp_path, [p])
    cfg = load_mapping(None)
    cfg["text_replacements"] = [{"find": "old", "replace": "new"}]
    content = translate_pipeline("P", repo, cfg, {"P": "id"}, DETECTORS, [])
    acts = content["properties"]["activities"]
    assert acts[0]["name"] == "old step" and acts[1]["dependsOn"][0]["activity"] == "old step"
    assert acts[1]["typeProperties"]["value"] == "new value"


def test_cycle_detection(tmp_path):
    a = _pipe("A", [{"name": "x", "type": "ExecutePipeline", "dependsOn": [], "typeProperties": {"pipeline": {"referenceName": "B", "type": "PipelineReference"}}}])
    b = _pipe("B", [{"name": "y", "type": "ExecutePipeline", "dependsOn": [], "typeProperties": {"pipeline": {"referenceName": "A", "type": "PipelineReference"}}}])
    repo = _write_repo(tmp_path, [a, b])
    assert find_cycles(build_graph(repo), ["A", "B"])
    findings, _s = run(repo, load_mapping(None), DETECTORS, None, ["A"])
    assert any(f.rule_id == "G01" for f in findings)


def test_invalid_json_reported(tmp_path):
    repo_dir = tmp_path / "repo" / "pipeline"
    repo_dir.mkdir(parents=True)
    (repo_dir / "bad.json").write_text("{ not json", encoding="utf-8")
    repo = SynapseRepo(str(tmp_path / "repo"))
    findings, _s = run(repo, load_mapping(None), DETECTORS, None, None)
    assert any(f.rule_id == "L01" for f in findings)


def test_source_pipeline_not_mutated(tmp_path):
    repo = SynapseRepo(SAMPLE)
    before = copy.deepcopy(repo.pipelines)
    run(repo, load_mapping(MAPPING), DETECTORS, None, None)
    assert repo.pipelines == before


def test_out_inside_src_rejected():
    from pipeline_translator.engine import check_out_dir
    with pytest.raises(ValueError):
        check_out_dir(SAMPLE, os.path.join(SAMPLE, "out"))
