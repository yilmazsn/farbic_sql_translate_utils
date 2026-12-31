# Synapse → Fabric Pipeline Translator

Reads Synapse pipelines from a local Azure DevOps Git export and writes Fabric Data Factory pipeline definitions as JSON to a local folder. Pipeline names, activity names, nesting, dependencies, parameters, variables and expressions are kept, so the flow and logic stay the same. Linked services, SQL pools, workspaces, notebooks, Spark jobs and web endpoints are mapped through a YAML file.

## 1. Prerequisites

- Python 3.7 or later and PyYAML: `pip install -r requirements.txt` from the repository root.
- The Synapse repo exported from Azure DevOps, in Synapse Git layout:

```
<synapse repo>          <- pass as --src
├─ pipeline/            required
├─ dataset/             required for Copy, Lookup, GetMetadata, Delete
├─ linkedService/       required for connection mapping and IR checks
├─ trigger/             optional (reported)
└─ integrationRuntime/  optional
```

## 2. Workflow

All commands run from the repository root in a VS Code terminal.

**Step 1: assess.** This lists what the selected pipelines use and writes a mapping draft:

```powershell
python translator_pipeline\translate_pipelines.py assess --src C:\synapse_repo --pipeline-list my_pipelines.txt
```

This writes `reports_pipelines\pipeline_assessment.md` and `reports_pipelines\mapping.template.yaml`. Child pipelines called through Execute Pipeline are included automatically.

**Step 2: fill in the mapping.** Copy the template, for example to `mapping.yaml`, and replace every `TODO` with Fabric IDs. Any entry left as `TODO` is treated as unmapped. `config\mapping.sample.yaml` shows a complete example.

**Step 3: dry run.** This writes reports only:

```powershell
python translator_pipeline\translate_pipelines.py translate --src C:\synapse_repo --mapping mapping.yaml --pipeline-list my_pipelines.txt --dry-run
```

**Step 4: translate.**

```powershell
python translator_pipeline\translate_pipelines.py translate --src C:\synapse_repo --mapping mapping.yaml --pipeline-list my_pipelines.txt --out C:\fabric_pipelines
```

**Step 5: review.** Open `reports_pipelines\pipeline_summary_<time>.md` and work through the `manual` and `review` rows in the CSV. Then import the output into a Fabric test workspace, using Git sync or fabric-cicd, in the deploy order listed in the summary.

Try it on the mock repo:

```powershell
python translator_pipeline\translate_pipelines.py translate --src translator_pipeline\samples\synapse_repo --mapping translator_pipeline\config\mapping.sample.yaml --pipeline-list translator_pipeline\samples\pipelines_to_translate.txt --out out_pipelines
```

### Options

| Option | Command | Meaning |
|---|---|---|
| `--src` | both | Synapse repo folder |
| `--pipelines A,B` | both | Pipelines to translate. The default is all. |
| `--pipeline-list FILE` | both | One pipeline name per line. Lines starting with `#` are ignored. |
| `--report-dir` | both | The default is `reports_pipelines` |
| `--template`, `--force` | assess | Where to write the mapping draft, and whether to overwrite it |
| `--mapping` | translate | Mapping YAML (required) |
| `--out` | translate | Output folder. It must be outside `--src`. |
| `--dry-run` | translate | Reports only |
| `--layout git\|flat` | translate | Overrides `options.layout` |
| `--no-children` | translate | Don't add child pipelines automatically |

The exit code is `1` if a pipeline was not written, a child pipeline is missing, or a JSON file could not be read. Otherwise it is `0`.

## 3. Output

`git` layout (the default) is the Fabric Git integration format:

```
<out>/Hybrids/Load/PL_Load_Hybrid.DataPipeline/pipeline-content.json
<out>/Hybrids/Load/PL_Load_Hybrid.DataPipeline/.platform
```

- `displayName` in `.platform` is the Synapse pipeline name, unchanged.
- The Synapse folder (`properties.folder.name`) becomes subfolders when `preserve_folders: true`.
- `logicalId` is a UUID5 of the pipeline name, so it is the same on every run. If a pipeline already exists in a Fabric Git repo, set its existing ID under `pipelines.logical_ids`.

`flat` layout writes `<out>/<name>.json` containing `name`, `logicalId` and `properties`.

## 4. Nested pipelines

Execute Pipeline activities keep their name, parameters and `waitOnCompletion`. Only `typeProperties.pipeline.referenceName` changes: it becomes the child's logicalId, which is how Fabric Git references a child pipeline. This works inside ForEach, If Condition, Switch and Until.

The summary lists the deploy order, children first. Cycles are reported as `G01`. A child that is not in the repo is reported as `G02`. If such a child already exists in Fabric, add it under `pipelines.external` with its pipeline ID or logicalId.

## 5. Mapping file

| Section | Maps | Example |
|---|---|---|
| `workspaces` | Synapse workspace name → Fabric workspace ID and name. Other entries can use `workspace: <key>`. `replace_name_in_strings: true` replaces the name in string values. | `syn-hybrids-prod: {fabric_workspace_id: ..., fabric_workspace_name: ...}` |
| `connections` | Linked service → `type: connection` (`connection_id`) or `type: warehouse` (`workspace`, `artifact_id`, `endpoint`, `name`) | |
| `sql_pools` | SQL pool used by SqlPoolStoredProcedure → a `connections` key or a full entry | `dwpool: LS_SynapseDW` |
| `notebooks` | Notebook name → `notebook_id`, `workspace` | |
| `spark_jobs` | Spark job definition → `spark_job_definition_id`, `workspace` | |
| `pipelines.logical_ids` | Pipeline name → existing logicalId | |
| `pipelines.external` | Child pipeline not in this run → `pipeline_id` or `logical_id` | |
| `web_connections` | Base URL → connection. The rest of the URL becomes `relativeUrl`. | |
| `text_replacements` | Literal `find` / `replace` in string values. Never applied to names, dependencies or references. | |
| `options` | `layout`, `preserve_folders`, `include_children`, `unmapped_action` (`deactivate`/`keep`/`fail`), `inactive_mark_as` (default `Failed`), `default_workspace`, `logical_id_namespace` | |

**Unmapped items.** With `unmapped_action: deactivate`, the activity is set to `state: Inactive` and reported as `manual`. The default `inactive_mark_as: Failed` means a missing step stops the run instead of silently succeeding. Set it to `Succeeded` to match the Microsoft upgrade tool's behaviour.

## 6. What is translated

| ID | Synapse | Fabric |
|---|---|---|
| A01/A02 | Dataset references (`inputs`/`outputs`, `typeProperties.dataset`) | Inline `datasetSettings`, with `@dataset().x` replaced by the passed value or the default |
| A03 | `linkedServiceName` on datasets, activities, staging and log settings | `externalReferences.connection`, or an inline `DataWarehouse` linked service |
| A05 | `SqlDWSource` / `SqlDWSink`, `AzureSqlDWTable`, PolyBase | `DataWarehouseSource` / `DataWarehouseSink`, `DataWarehouseTable`, COPY command |
| A06 | `SqlPoolStoredProcedure` | `SqlServerStoredProcedure` on the Warehouse |
| A07 | `ExecutePipeline` child name | Child logicalId |
| A08 | `SynapseNotebook`, `SparkJob` | `TridentNotebook`, `SparkJobDefinition`, with Spark pool settings removed |
| A09 | Web / WebHook absolute URL and authentication | Connection plus `relativeUrl`. Authentication moves to the connection. |
| A10 | Data flow, SSIS, Validation | Deactivated and reported |
| A11 | Linked service parameters | Dropped and reported |
| P01 | `folder`, `lastPublishTime`, ... | Dropped (folder is used for the output path) |
| X01–X07 | `pipeline().DataFactory`, `pipeline().Pipeline`, global parameters, Synapse URLs, `linkedService()`, leftover `dataset()`, `trigger()` | Reported (`config\detectors.yaml`) |
| X20/X90/X99 | Synapse workspace name in values / unresolved Synapse references / text replacements applied | Reported |
| R01 | Linked service on a self-hosted IR | Reported (needs an on-premises data gateway) |
| T01 | Triggers | Reported (create Fabric schedules) |
| F01 | Any change to activity names, dependencies, parameters or variables | The pipeline is not written |

Other activities (ForEach, If, Switch, Until, Set/Append Variable, Wait, Fail, Filter, Script, ...) are copied as-is, apart from the connection binding.

## 7. Tests

```powershell
python -m pytest -q translator_pipeline\tests
```

## 8. Limitations and points to verify in Fabric

- The tool hasn't been checked against a live Fabric workspace yet. Import the output into a test workspace first.
- Whether Fabric accepts an inactive activity that still holds an unresolved reference is not documented. Fix `manual` items before importing.
- Things to confirm: the Script activity's Warehouse binding shape, the Azure Function activity type name, and what `pipeline().DataFactory` returns in Fabric.
- Mapping data flows, SSIS, triggers, schedules, connections, notebooks and Spark jobs aren't created by this tool.
- Dynamic dataset or pipeline references (expressions in `referenceName`) and dynamic Web URLs need manual work.
