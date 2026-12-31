# Design: Synapse → Fabric Warehouse SQL Translator

## Approach

Custom Python, not a SQL parser/regenerator. Regenerating SQL would reformat the client's code. The tool edits text in place, and only where a rule matches.

Key mechanism: **masking**. Before any rule runs, comments, string literals and quoted/bracketed identifiers are replaced by placeholders (`\ue000<n>\ue001`). Rules therefore see only code, so parentheses are reliable and nothing inside strings or comments is touched. After all rules run, placeholders are restored.

## Layout

```
translate.py                 CLI entry point
rules/settings.yaml          tunables + rule on/off
rules/detectors.yaml         detect-only patterns
translator/
  masking.py                 mask()/unmask()
  context.py                 Context, Finding (line numbers, snippets)
  sqlparse.py                balanced parens, top-level split, CREATE TABLE parser
  types.py                   type mapping handlers (R04-R07)
  rules.py                   R01-R09, R99 + registry (fixed order)
  detectors.py               YAML detectors + dynamic-SQL body scan
  engine.py                  file discovery, encoding, pipeline, mirror/in-place
  report.py                  CSV + Markdown report
  config.py                  settings loading with defaults
tests/                       pytest, one case per rule + idempotency
samples/                     demo repo shaped like the client's hybrids
```

## Pipeline per file

1. Read bytes → detect BOM/encoding → decode (no newline translation).
2. `mask()` → `Context`.
3. Run enabled rules in order: R01, R02, R03 (WITH options), R04–R07 (types), R08 (defaults), R09 (statistics).
4. Run detectors (YAML + dynamic-SQL body scan) and the R99 leftover scan.
5. Safety check: parenthesis balance unchanged.
6. `unmask()` → encode with original encoding/BOM → write (mirror or in place).

## Structural parsing

`sqlparse.iter_tables()` finds `CREATE TABLE <name>` and records: column list parens, `WITH (...)` option list, whether it is a CTAS (`AS` follows), and the statement end (`;` or a `GO` line). Columns are split on top-level commas. This is what keeps `PARTITION (...)` distinct from `PARTITION BY`, avoids constraint keywords, and handles multi-line definitions.

- R01–R03 split the `WITH (...)` options on top-level commas, drop matching options, and rebuild or remove the clause. If no options remain, the whole `WITH (...)` and its surrounding whitespace go.
- R04–R07 use handlers `handler(type, args, settings)` on column types, and on `CAST/TRY_CAST/CONVERT` targets inside CTAS bodies. `COLLATE` is appended to a column type or after the closing parenthesis of a cast.
- R08 removes `[CONSTRAINT x] DEFAULT <expr>` from column definitions.
- R09 replaces a multi-column `CREATE STATISTICS` with a comment segment holding the original text.

## Severity and status

`severity`: auto / review / manual / info. `status`: applied (text changed), flagged (not changed, needs attention), kept (deliberately left, e.g. temp-table distribution), error.

## Line numbers

Each finding's line is computed on the text at the moment the rule fired, counting newlines inside placeholders. Earlier rules that removed multi-line text can shift later lines by a few. The snippet in the report identifies the exact spot.

## Idempotency

Every rule only matches the Synapse form (e.g. `NVARCHAR`, `DISTRIBUTION`), so output does not re-match. Detectors ignore the collation the tool adds.

## Known limits

- Regex/scan based, T-SQL only. Unusual formatting can be missed; `R99` and detectors catch the leftovers.
- `SELECT ... INTO`: only CAST/CONVERT targets in the select list (up to the top-level `FROM`) are converted. Unions' later SELECTs and subqueries are not. `ALTER TABLE ... ADD` items end at `;`, a `GO` line, or a line starting a new statement keyword.
- Collation `Latin1_General_100_BIN2_UTF8` and multiplier 2 are configuration defaults, to be confirmed by the client after data-length profiling.
