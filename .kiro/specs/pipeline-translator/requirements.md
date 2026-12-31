# Requirements: Synapse → Fabric Data Factory Pipeline Translator

## Introduction

The client keeps Synapse workspace artifacts in an Azure DevOps Git repository (Synapse Git integration layout: `pipeline/`, `dataset/`, `linkedService/`, `trigger/`, `integrationRuntime/`, ...). A selected list of Synapse pipelines must be translated into Microsoft Fabric Data Factory pipelines. The tool reads the repo from a local folder and writes Fabric pipeline definitions as JSON into a local output folder.

Pipeline names, activity names, dependencies, parameters, variables and expressions must stay as they are, so that the control flow and logic are preserved. Pipelines are nested through Execute Pipeline activities. Notebooks and Spark job definitions are migrated separately; the tool only references them.

Sources: Microsoft Learn: [DataPipeline definition](https://learn.microsoft.com/en-us/rest/api/fabric/articles/item-management/definitions/datapipeline-definition), [Git source code format](https://learn.microsoft.com/en-us/fabric/cicd/git-integration/source-code-format?tabs=v2), [ADF vs Fabric Data Factory](https://learn.microsoft.com/en-us/fabric/data-factory/compare-fabric-data-factory-and-azure-data-factory), [Synapse pipeline upgrade](https://learn.microsoft.com/en-us/fabric/data-factory/how-to-upgrade-your-azure-synapse-analytics-pipelines-to-fabric-data-factory), [PowerShell upgrade module](https://learn.microsoft.com/en-us/fabric/data-factory/upgrade-pipelines-powershell-module-for-azure-data-factory-to-fabric), [Warehouse copy activity](https://learn.microsoft.com/en-us/fabric/data-factory/connector-data-warehouse-copy-activity); fabric-cicd [issue #234](https://github.com/microsoft/fabric-cicd/issues/234) (Execute Pipeline references use logicalIds in Git).

## Glossary

- **Synapse repo**: the local folder exported from Azure DevOps.
- **Mapping file**: YAML config that maps Synapse linked services, SQL pools, workspaces, notebooks, Spark jobs and web endpoints to Fabric.
- **Connection**: a Fabric connection, referenced by GUID (`externalReferences.connection`).
- **logicalId**: the GUID in a Fabric item's `.platform` file that Git integration uses to identify an item and that Execute Pipeline uses to reference a child pipeline.
- **Finding**: a report row (pipeline, activity path, rule, severity, status, message).

## Requirements

### PR-1 Input
1. The tool SHALL read pipelines, datasets, linked services, triggers and integration runtimes from a local Synapse Git-layout folder.
2. The tool SHALL accept a list of pipelines to translate (`--pipelines` or `--pipeline-list` file); WHEN no list is given THEN all pipelines are selected.
3. WHEN a selected pipeline calls a child pipeline through Execute Pipeline THEN the child SHALL be included automatically (unless `--no-children`).
4. IF a JSON file cannot be parsed THEN the tool SHALL report it and continue.

### PR-2 Output
1. Output SHALL be written to a local folder as JSON.
2. Default layout SHALL be Fabric Git format: `<pipeline name>.DataPipeline/pipeline-content.json` and `.platform`. A `flat` layout (`<pipeline name>.json`) SHALL be available.
3. Pipeline display names SHALL equal the Synapse pipeline names.
4. WHEN `preserve_folders` is on THEN the Synapse pipeline folder (`properties.folder.name`) SHALL become output subfolders.
5. logicalIds SHALL be deterministic (UUID5 of the pipeline name), and overridable per pipeline in the mapping file.
6. The output folder SHALL NOT be inside the source folder.

### PR-3 Flow and logic preservation
1. Activity names, nesting (If/ForEach/Until/Switch), `dependsOn` (activities and conditions), pipeline parameters and variables SHALL be unchanged.
2. Expressions SHALL be copied unchanged, except where a mapped text replacement or dataset parameter inlining applies.
3. The tool SHALL compare a flow signature of source and output; IF they differ THEN the pipeline SHALL NOT be written and an error SHALL be reported.

### PR-4 Mapping configuration
1. Linked services SHALL map to either a Fabric connection (`connection_id`) or a Fabric Warehouse (`workspace_id`, `artifact_id`, `endpoint`).
2. Synapse SQL pools (`SqlPoolReference`) SHALL map to a connection entry.
3. Synapse workspace names SHALL map to Fabric workspace IDs/names; entries can refer to a workspace key instead of repeating the ID.
4. Notebooks and Spark job definitions SHALL map by name to Fabric item IDs.
5. Web endpoints SHALL map by base URL to Fabric connections.
6. Child pipelines outside the translation set SHALL map by name to an existing Fabric pipeline ID or logicalId.
7. Literal text replacements SHALL be configurable and SHALL NOT change activity names, dependency names or references.
8. An `assess` command SHALL generate a mapping template listing every item that needs mapping.

### PR-5 Translation rules
| ID | Rule |
|----|------|
| A01 | Inline referenced datasets as `datasetSettings` (Copy source/sink, Lookup, GetMetadata, Delete); remove `inputs`/`outputs`. |
| A02 | Substitute `@dataset().x` with the passed parameter value (or the dataset default); flag what cannot be substituted. |
| A03 | Bind mapped linked services: connection → `externalReferences.connection`; warehouse → inline `DataWarehouse` linked service. |
| A04 | Unmapped linked service → finding plus unmapped action. |
| A05 | Warehouse targets: `SqlDWSource`/`SqlDWSink` (and SQL equivalents) → `DataWarehouseSource`/`DataWarehouseSink`; dataset type → `DataWarehouseTable`; PolyBase settings removed, COPY command enabled. |
| A06 | `SqlPoolStoredProcedure` → `SqlServerStoredProcedure` against the mapped warehouse. |
| A07 | Execute Pipeline → child `referenceName` set to the child logicalId (or mapped external ID). |
| A08 | `SynapseNotebook` → `TridentNotebook`; `SparkJob` → `SparkJobDefinition`, using mapped IDs; Spark pool settings removed. |
| A09 | Web / WebHook: absolute URL → mapped connection + `relativeUrl`; authentication moves to the connection. |
| A10 | Activity types not available in Fabric (Data flow, SSIS, Validation, ...) are flagged. |
| A11 | Linked service parameters (dropped with Fabric connections) are flagged. |
| P01 | Pipeline properties not used by Fabric (`folder`, ...) are dropped and reported. |
| X-series | Expression and text detectors from `detectors.yaml` (e.g. `pipeline().DataFactory`, `pipeline().Pipeline`, Synapse endpoints). |
| X90 | Any unresolved Synapse reference left in the output is reported. |
| G01/G02 | Nesting cycles and missing child pipelines are reported. |
| T01 | Triggers that start translated pipelines are reported (Fabric schedules are configured separately). |
| R01 | Linked services that use a self-hosted integration runtime are reported (Fabric uses an on-premises data gateway). |

Unmapped action (`options.unmapped_action`): `deactivate` (default; sets `state: Inactive` and `onInactiveMarkAs`, default `Failed` so a missing step never silently succeeds), `keep`, or `fail` (stop the pipeline's translation).

### PR-6 Reporting
1. Each run SHALL write a CSV of findings and a Markdown summary (counts per rule, pipelines written, deploy order children-first, triggers).
2. Severities: `auto`, `review`, `manual`, `info`. Statuses: `applied`, `flagged`, `error`.

### PR-7 Operation
1. Python 3.7+, PyYAML only. Run from VS Code terminal.
2. Commands: `assess` and `translate`; `translate --dry-run` writes reports only.

### Out of scope
- Deploying to Fabric (use Git sync or fabric-cicd).
- Creating Fabric connections, schedules or notebooks.
- Translating mapping data flows.
