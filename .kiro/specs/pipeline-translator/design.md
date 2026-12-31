# Design: Pipeline Translator

## Layout

```
translator_pipeline/
  translate_pipelines.py          CLI: assess | translate
  config/mapping.sample.yaml      mapping for the sample repo
  config/detectors.yaml           expression/text detectors
  pipeline_translator/
    repo.py                       load Synapse Git-layout folder
    config.py                     mapping defaults, validation, placeholders
    connections.py                linked service -> Fabric binding
    expressions.py                dataset() substitution, text replacement, detectors
    datasets.py                   dataset inlining
    activities.py                 per-activity handlers + recursive walker
    flow.py                       flow signature, nesting graph, cycles, deploy order
    engine.py                     selection, per-pipeline translation, checks
    writer.py                     git / flat output
    assess.py                     inventory + mapping template
    report.py                     CSV + Markdown
  samples/synapse_repo/           mock Synapse repo
  tests/
```

## Per-pipeline translation

1. Deep-copy `properties`. Keep `description, activities, parameters, variables, annotations, concurrency, policy`; drop and report the rest (`folder` is used for the output path).
2. Walk activities recursively. Containers: IfCondition (`ifTrueActivities`, `ifFalseActivities`), ForEach/Until (`activities`), Switch (`cases[].activities`, `defaultActivities`).
3. Each activity: type handler (Copy, Lookup, GetMetadata, Delete, ExecutePipeline, SqlPoolStoredProcedure, SynapseNotebook, SparkJob, WebActivity, WebHook), then generic rebinding of activity-level `linkedServiceName` and nested `linkedServiceName` (staging, log settings), then the unsupported-type check.
4. Text replacements on string values (excluding `name`, `activity`, `referenceName`), detectors, leftover-reference scan.
5. Flow signature comparison: list of (scope, activity name, sorted dependencies); plus parameters and variables. Mismatch = error, pipeline not written.

## Dataset inlining

`datasetSettings = {annotations, type, schema, typeProperties}` with `dataset()` references substituted:
- whole value `@dataset().x` → the passed value as-is (literal or Expression object);
- `@{dataset().x}` in interpolated strings → literal text, or `@{<expr body>}`;
- `dataset().x` inside an expression → `'literal'` (quotes doubled), number/bool, or the passed expression body.
Passed expressions that themselves use interpolation are not inlined (flagged). Missing parameters fall back to the dataset default.

Binding: connection → `datasetSettings.externalReferences.connection`; warehouse → `datasetSettings.linkedService` (`type: DataWarehouse`, `endpoint`, `artifactId`, `workspaceId`) and dataset type `DataWarehouseTable`.

## Nesting

logicalId = `uuid5(options.logical_id_namespace, pipeline name)` unless overridden in `pipelines.logical_ids`. Execute Pipeline `typeProperties.pipeline.referenceName` becomes the child's logicalId (the Git format used by Fabric and resolved by fabric-cicd at deploy time). Graph from source Execute Pipeline references → closure for selection, cycle detection, children-first deploy order in the report.

## Unmapped items

`ctx.unresolved()` records a manual finding and applies `unmapped_action`. Deactivation uses the documented activity `state: Inactive` and `onInactiveMarkAs`. Whether Fabric accepts an inactive activity that still holds an unresolved reference is not documented; the report flags these so they can be fixed before import.

## Known uncertainties (to verify in a Fabric test workspace)

- `pipeline().DataFactory` / `pipeline().Pipeline` return values in Fabric.
- Script activity against Warehouse binding shape.
- Azure Function activity type name in Fabric (`AzureFunctionActivity`).
