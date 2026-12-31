# Synapse → Fabric Warehouse SQL Translator

> The repository also contains a Synapse → Fabric **pipeline** translator. See [translator_pipeline/README.md](translator_pipeline/README.md).

A command-line Python tool that translates the SQL scripts in the hybrid repositories from Azure Synapse Dedicated SQL pool syntax to Microsoft Fabric Data Warehouse syntax.

The tool only changes the SQL inside each `.sql` file. Folder structure, file names, encoding and line endings stay the same. Every change, and every construct that needs a human decision, is listed in a report.

---

## 1. Prerequisites

| Requirement | Version | Check with |
|---|---|---|
| Python | 3.7 or later | `python --version` |
| PyYAML | 5.4 or later | `python -c "import yaml"` |
| pytest (only to run the tests) | 7.0 or later | `python -m pytest --version` |

Install the dependencies once from the project folder:

```powershell
pip install -r requirements.txt
```

## 2. Get the tool

```powershell
git clone https://github.com/yilmazsn/farbic_sql_translate_utils.git
cd farbic_sql_translate_utils
git checkout feature/sql-translator
```

Project layout:

```
translate.py            command-line entry point
rules/settings.yaml     settings: precision, NVARCHAR multiplier, collation, rule on/off
rules/detectors.yaml    report-only patterns
translator/             engine code
tests/                  automated tests
samples/                mock hybrid repositories to try the tool on
reports/                created on each run (CSV + Markdown reports)
```

## 3. Expected input structure

Point the tool at the folder that contains the hybrid folders:

```
<repo root>                      <- pass this as --src
├─ hybrid_family_returns/
│  └─ sql_template/
│     ├─ lookup_1_load_a.sql
│     ├─ union_1_create_a.sql
│     └─ hybird_1_calculate_a.sql
└─ hybrid_visa_applications/
   └─ sql_template/
      └─ ...
```

The tool processes every `.sql` file under `--src` at any depth, so the exact folder names don't matter. It skips `.git`, `__pycache__`, `.venv` and `node_modules`.

## 4. Running the tool

Open a terminal in VS Code (**Terminal → New Terminal**) in the project folder.

### Step 1: dry run (recommended first)

This mode writes no SQL files, only reports:

```powershell
python translate.py --src C:\path\to\repo
```

### Step 2: write a translated copy (recommended)

This mode writes a full mirror of the repo, with translated `.sql` files and all other files copied unchanged:

```powershell
python translate.py --src C:\path\to\repo --out C:\path\to\repo_fabric
```

The output folder must be outside `--src`. You can then compare the two folders in VS Code: right-click a file, choose **Select for Compare**, then right-click its pair and choose **Compare with Selected**.

### Step 3 (optional): translate in place

This mode overwrites the original `.sql` files. It only writes files whose content actually changed:

```powershell
python translate.py --src C:\path\to\repo --in-place
```

Only use this on a Git working copy with no uncommitted changes, so you can review the result with `git diff` and undo it with `git checkout -- .`.

### Translate a single hybrid

```powershell
python translate.py --src C:\path\to\repo --out C:\path\to\repo_fabric --only hybrid_visa_applications
```

### Try it on the samples

```powershell
python translate.py --src samples --out out_demo
```

### Command-line options

| Option | Meaning |
|---|---|
| `--src PATH` | Required. Repository root containing the hybrid folders. |
| `--out PATH` | Write a translated mirror of the repo here. Must be outside `--src`. |
| `--in-place` | Overwrite changed `.sql` files in `--src`. Cannot be combined with `--out`. |
| `--only NAME` | Process only this top-level folder, for example `hybrid_visa_applications`. |
| `--config FILE` | Use another settings file. The default is `rules/settings.yaml`. |
| `--detectors FILE` | Use another detectors file. The default is `rules/detectors.yaml`. |
| `--report-dir PATH` | Where to write reports. The default is `reports`. |
| `--no-copy-other` | With `--out`, copy only `.sql` files and skip all other files. |

With neither `--out` nor `--in-place`, the tool runs as a dry run.

### Console output and exit code

```
Mode           : mirror -> out_demo
SQL files      : 10 scanned, 8 would change/changed, 0 errors
Findings       : 79
CSV report     : reports\migration_report_20261231_160247.csv
Summary        : reports\migration_summary_20261231_160247.md
```

The exit code is `0` when every file was processed. It is `1` when at least one file failed. A failed file is copied unchanged and listed in the report with rule `ERR`.

## 5. Reading the reports

Each run writes two files with a timestamp in `reports/`:

- **`migration_summary_<timestamp>.md`** holds counts per rule, severity and status, plus the files that need the most attention.
- **`migration_report_<timestamp>.csv`** holds one row per finding. Open it in Excel and filter on it.

| Column | Meaning |
|---|---|
| `file` | Path relative to `--src` |
| `line` | Approximate line in the original file. It can be off by a few lines after earlier removals, so use `snippet` to find the exact spot. |
| `rule_id` | The rule or detector that produced the finding (see section 6) |
| `severity` | `auto`: a safe mechanical change. `review`: changed, a person should confirm. `manual`: not changed, needs a decision. `info`: a note only. |
| `status` | `applied`: text changed. `flagged`: not changed, needs attention. `kept`: deliberately left as-is. `error`: file not translated. |
| `message` | What was done or why it needs attention |
| `snippet` | The start of the affected code line |

Suggested review order:
1. `status = error`
2. `severity = manual`
3. `severity = review`
4. `severity = info`

## 6. What the tool changes

The tool never changes text inside comments, string literals or quoted/bracketed identifiers. Running it again on its own output makes no further changes.

### Translation rules

| ID | Change | Severity |
|---|---|---|
| R01 | Removes `DISTRIBUTION = HASH/ROUND_ROBIN/REPLICATE` from permanent tables and CTAS. `#temp` tables keep theirs and get status `kept`. | auto |
| R02 | Removes `CLUSTERED COLUMNSTORE INDEX` (including `ORDER (...)`) and `HEAP`. Table constraints such as `PRIMARY KEY NONCLUSTERED ... NOT ENFORCED` are kept. | auto |
| R03 | Removes physical `PARTITION (col RANGE ... FOR VALUES (...))`. A window function's `PARTITION BY` is not touched. | review |
| R04 | `DATETIME` becomes `DATETIME2(6)`, and `SMALLDATETIME` becomes `DATETIME2(0)`. | review |
| R05 | `DATETIME2`, `DATETIME2(7)` and `TIME` with no precision become precision 6. | review |
| R06 | `TINYINT` becomes `SMALLINT`. | review |
| R07 | `NVARCHAR(n)` becomes `VARCHAR(n×2) COLLATE Latin1_General_100_BIN2_UTF8`, and `NCHAR(n)` becomes `CHAR(n×2)` with the same collation. A length over 8000 becomes `VARCHAR(MAX)`. An existing `COLLATE` is kept. | review |
| R08 | Removes column `DEFAULT` constraints. Writers must then supply the value themselves. | review |
| R09 | Comments out multi-column `CREATE STATISTICS`. Single-column statistics are kept. | review |
| R10 | Adds a note for tables whose column types come from a query (permanent CTAS and `SELECT ... INTO`). | info |
| R99 | Lists leftover `NVARCHAR`, `DATETIME` and `TINYINT` uses that were left unchanged, such as variables and parameters. | info |

Where the type rules (R04–R07) apply:
- column definitions in `CREATE TABLE`
- `ALTER TABLE ... ADD`
- `ALTER TABLE ... ALTER COLUMN`
- `CAST` / `CONVERT` targets in a CTAS `SELECT`
- `CAST` / `CONVERT` targets in the select list of `SELECT ... INTO`

They don't apply to variables, procedure parameters, `WHERE` or `ON` clauses, or `INSERT ... SELECT`.

### Report-only detectors

These constructs are reported, never changed:

| ID | Construct |
|---|---|
| D01 | `HASHBYTES`: hashes change when text moves from UTF-16 to UTF-8 |
| D02 | Dynamic SQL (`EXEC(...)`, `sp_executesql`) |
| D03 | `STRING_AGG` |
| D04 | `SET DATEFORMAT` / `LANGUAGE` / `DATEFIRST` |
| D05 | Explicit `COLLATE` other than the configured one |
| D06 | `CROSS APPLY` / `OUTER APPLY` |
| D07 | Helper procedure calls such as `EXEC lookups.duplicate_check` |
| D08 | `DATETIMEOFFSET`, which needs a design decision |
| D09 | `IDENTITY` |
| D10 | `RENAME OBJECT` / `sp_rename` |
| D11 | `CREATE INDEX` |
| D20 | String literals that contain Synapse constructs, which may be dynamic SQL bodies to convert by hand |

## 7. Changing the settings

Edit `rules/settings.yaml`. You don't need to change any code:

```yaml
datetime2_precision: 6        # DATETIME2(n), 0-6
time_precision: 6             # TIME(n)
smalldatetime_precision: 0    # SMALLDATETIME -> DATETIME2(n)

nvarchar:
  multiplier: 2               # VARCHAR length = NVARCHAR length x multiplier
  max_varchar_bytes: 8000     # above this -> VARCHAR(MAX)
  collation: Latin1_General_100_BIN2_UTF8
  append_collation: true      # add COLLATE to converted columns and casts

rules:
  enabled:
    R08: false                # example: switch a rule off
```

**About the NVARCHAR multiplier.** UTF-8 uses 1 byte for ASCII and up to 3 bytes for other characters. A multiplier of 2 suits mostly Latin text. Profile the real data lengths before you settle on a value, for example with `MAX(DATALENGTH(CAST(col AS VARCHAR(MAX)) COLLATE Latin1_General_100_BIN2_UTF8))` on the source. Every R07 change is flagged `review` for this reason.

To add a report-only pattern, add an entry to `rules/detectors.yaml` with an `id`, `name`, regex `pattern`, `severity` and `message`. Patterns are matched against code only, so comments and strings are ignored.

## 8. Running the tests

```powershell
python -m pytest -q tests
```

All tests should pass. Run them again after you change any rule code.

## 9. Recommended workflow

1. Commit or back up the source repo.
2. Run a dry run and read the summary.
3. Adjust `rules/settings.yaml` if needed, for example the multiplier after data profiling.
4. Run with `--out` to a separate folder.
5. Compare the source and output folders in VS Code, and work through the `review` and `manual` findings in the CSV.
6. Deploy the output to a Fabric test warehouse, and run the scripts in dependency order (lookups first).
7. Once the output is accepted, copy it over the repo, or run `--in-place` on a clean Git branch.

## 10. Known limitations

- The tool uses pattern and structure matching, not a full T-SQL parser. Unusual formatting can be missed, so check the R99 findings and the detectors.
- Dynamic SQL bodies (SQL inside strings) are reported but not translated.
- In `SELECT ... INTO`, only the first `SELECT` of a `UNION` is converted, and subqueries are not.
- A column that gets its type from a source column, for example `SELECT NvarcharCol INTO t`, cannot be converted without schema knowledge. R10 flags it.
- The tool does not change loader code. Removed `DEFAULT`s, `DATETIMEOFFSET` splitting and `HASHBYTES` keys need manual work.
- The tool does not deploy or validate against a live Fabric warehouse.

## 11. Troubleshooting

| Problem | Fix |
|---|---|
| `ModuleNotFoundError: No module named 'yaml'` | Run `pip install -r requirements.txt` |
| `--out must not be inside --src` | Choose an output folder outside the source repo |
| A file shows `ERR` with "safety check failed" | The translation would have unbalanced the parentheses, so the file was left unchanged. Convert it by hand and report the case so a rule can be fixed. |
| Strange characters after translation | Check the source file's encoding. UTF-8, UTF-8 with BOM, UTF-16 with BOM and cp1252 are supported and preserved. |
| Line numbers in the report are slightly off | Use the `snippet` column to find the exact spot |
