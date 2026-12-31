# Requirements: Synapse → Fabric Warehouse SQL Translator

## Introduction

A client keeps large SQL repositories ("hybrids"). Each `hybrid_<name>/` folder has a `sql_template/` subfolder holding a varying number of `.sql` scripts written for a Synapse Dedicated SQL pool. The scripts must be adapted to Microsoft Fabric Data Warehouse. The repository layout and file names must not change; only the SQL inside each file may change.

The translation rules come from `inital_requirements/SQLMigrationFindings.md` (Copilot analysis of 902 hybrid files plus Microsoft Learn guidance). The tool is a Python command line program run from VS Code. Rules are defined in configuration, separate from the engine.

## Glossary

- **Hybrid**: a top-level folder `hybrid_<name>` containing `sql_template/*.sql`.
- **Rule**: one translation step with an ID (R01, R02, ...).
- **Detector**: a pattern that reports a construct needing attention without changing it.
- **Finding**: one report row (file, line, rule, severity, status, message).
- **Severity**: `auto` (mechanical change, safe), `review` (changed, a human must confirm), `manual` (not changed, needs a decision), `info` (note only).

## Requirements

### R-1 Structure and name preservation
**User story:** As the migration owner, I want the repo structure and file names untouched, so that the client's tooling and references keep working.

Acceptance criteria
1. WHEN the tool writes output THEN every `.sql` file SHALL keep its relative path and file name.
2. WHEN running in mirror mode (`--out`) THEN the tool SHALL write the same folder tree to the output folder and copy non-SQL files unchanged (unless `--no-copy-other` is given).
3. WHEN running in `--in-place` mode THEN the tool SHALL only overwrite files whose content actually changed.
4. WHEN neither `--out` nor `--in-place` is given THEN the tool SHALL write nothing except reports (dry run).
5. The tool SHALL preserve each file's encoding (including BOM) and line-ending style.

### R-2 Rules engine
**User story:** As an engineer, I want translation rules defined outside the engine, so that I can enable, disable and tune them without rewriting code.

Acceptance criteria
1. The tool SHALL load settings from `rules/settings.yaml` (precision, multiplier, collation, rule on/off).
2. The tool SHALL load pattern detectors from `rules/detectors.yaml`.
3. Each rule SHALL have a stable ID and SHALL be switchable via `rules.enabled.<ID>`.
4. Rules SHALL run in a fixed documented order.

### R-3 Safe matching
Acceptance criteria
1. Rules SHALL NOT change text inside comments, string literals, or quoted/bracketed identifiers.
2. Window-function `PARTITION BY` SHALL NOT be treated as a table partition declaration.
3. Table constraints (e.g. `PRIMARY KEY CLUSTERED`) SHALL NOT be removed by the index rules.
4. Temporary tables (`#name`) SHALL keep their `WITH (DISTRIBUTION = ROUND_ROBIN)` options, and an info finding SHALL be recorded.
5. Running the tool on its own output SHALL produce no further changes (idempotent).
6. IF a translated file has unbalanced parentheses relative to the original THEN the tool SHALL keep the original content and report an error.

### R-4 Translation rules (from the findings document)

| ID | Rule | Severity |
|----|------|----------|
| R01 | Remove `DISTRIBUTION = HASH/ROUND_ROBIN/REPLICATE` from permanent `CREATE TABLE` / CTAS and repair the `WITH` list | auto |
| R02 | Remove `CLUSTERED COLUMNSTORE INDEX` and `HEAP` (clustered/nonclustered index options flagged) | auto / review |
| R03 | Remove physical `PARTITION (col RANGE LEFT/RIGHT FOR VALUES (...))` | review |
| R04 | `DATETIME` → `DATETIME2(6)`, `SMALLDATETIME` → `DATETIME2(0)` (persisted columns and CTAS casts) | review |
| R05 | `DATETIME2` / `DATETIME2(n>6)` / `DATETIME2` without precision → `DATETIME2(6)`; same for `TIME` | review |
| R06 | `TINYINT` → `SMALLINT` | review |
| R07 | `NVARCHAR(n)`/`NCHAR(n)` → `VARCHAR(n*2)`/`CHAR(n*2)` + UTF-8 collation, with length check | review |
| R08 | Remove column `DEFAULT` constraints | review |
| R09 | Comment out multi-column `CREATE STATISTICS` | review |
| R04–R07 (extended) | Type rules also apply to `ALTER TABLE ... ADD` column definitions, `ALTER TABLE ... ALTER COLUMN`, and the select list (not WHERE/ON) of `SELECT ... INTO` | as above |
| R08 (extended) | Also removes column `DEFAULT` in `ALTER TABLE ... ADD` | review |
| R10 | Info note for inferred-schema tables: permanent CTAS and `SELECT ... INTO` | info |
| R99 | Report remaining `NVARCHAR`/`NCHAR`/`DATETIME`/`TINYINT` uses left unchanged (variables, parameters, expressions) | info |
| D-series | Detect only: HASHBYTES, dynamic SQL (and Fabric-incompatible constructs inside string bodies), SET DATEFORMAT, DATETIMEOFFSET, IDENTITY, sp_rename, CREATE INDEX, explicit COLLATE, APPLY, STRING_AGG, helper procedure calls | review / info |

Acceptance criteria for R07
1. The length multiplier SHALL default to 2 and be configurable.
2. IF `n * multiplier` exceeds 8000 THEN the type SHALL become `VARCHAR(MAX)` and the finding SHALL say so.
3. `NVARCHAR(MAX)` SHALL become `VARCHAR(MAX)`.
4. The default collation SHALL be `Latin1_General_100_BIN2_UTF8` and be configurable; it SHALL NOT be added if the column already has a `COLLATE`.
5. Variables and procedure parameters SHALL NOT be changed.

Acceptance criteria for R04/R05
1. Datetime2/time precision SHALL default to 6 and be configurable.

### R-5 Reporting
Acceptance criteria
1. Each run SHALL write a CSV (one row per finding) and a Markdown summary to a report folder.
2. A finding SHALL contain relative file path, line, rule ID, severity, status (`applied`, `flagged`, `kept`, `error`), message and a short code snippet.
3. The summary SHALL list counts per rule and severity, files changed, and files with errors.

### R-6 Operation
Acceptance criteria
1. The tool SHALL run with Python 3.7+ and only `pyyaml` as a runtime dependency.
2. The tool SHALL accept `--src`, `--out`, `--in-place`, `--config`, `--report-dir`, `--only <hybrid folder name>`.
3. A failure in one file SHALL NOT stop the run; the file is reported and copied unchanged.

### Out of scope (this iteration)
- Rewriting loaders/writers for removed `DEFAULT`s, `DATETIMEOFFSET` splitting, `HASHBYTES` keys.
- Deploying or validating against a live Fabric warehouse.
- Object dependency ordering across scripts (reported by detectors only where simple).
- Types of columns inferred without an explicit CAST/CONVERT (e.g. `SELECT NVARCHAR_col INTO t`): reported by R10 only.
