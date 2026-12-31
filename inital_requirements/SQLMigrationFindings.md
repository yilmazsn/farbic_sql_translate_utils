I’ve tried to sum up the analysis in a compact and usable form, so please have a read through this table for each feature that needs to be changed for Fabric Data Warehouse, a suggestion of what do and an example.

The main ones are as follows:
•	Warehouse does not have NVARCHAR only VARCHAR, so we can just swap one to the other but some analysis is needed on the lengths of the actual data first
•	Distribution and indexing are not supported so we simply remove those
•	Use DATETIME2 instead of DATETIME


This is the output from GitHub Copilot run against all Hybrids:

Synapse hybrid SQL: what to change for Fabric Warehouse
Scope: the 902 original hybrid SQL files (863 templates and 39 lookup-metadata files), not historical conversions, support scripts, or the shared platform schema. See the per-script assessment for source evidence.

The examples are illustrative SQL fragments, not deployment scripts. Names and literals are simplified. An unchanged example means preserve the syntax, not that its dependencies or behaviour have been verified in Fabric.

Feature	What it does	What to do in Fabric Warehouse	Before: Synapse SQL	After: Fabric Warehouse SQL
Permanent-table distribution	Uses HASH, ROUND_ROBIN, or REPLICATE to control how rows are placed.	Remove the complete permanent-table DISTRIBUTION declaration because Fabric manages distribution, storage, and indexing. Repair the enclosing option list.	CREATE TABLE dbo.Cases (CaseId INT) WITH (DISTRIBUTION = HASH(CaseId));	CREATE TABLE dbo.Cases (CaseId INT);
Physical storage and indexing	Chooses a heap or clustered columnstore layout in Synapse.	Remove the complete CLUSTERED COLUMNSTORE INDEX declaration because Fabric manages distribution, storage, and indexing. Remove Synapse HEAP options where present; do not strip unrelated constraints.	CREATE TABLE dbo.Cases (CaseId INT) WITH (CLUSTERED COLUMNSTORE INDEX);	CREATE TABLE dbo.Cases (CaseId INT);
Physical table partitioning	Places rows in physical ranges. The one hybrid occurrence uses RANGE LEFT.	Remove the physical partition declaration, keep the partition key as an ordinary column, and check consumers and maintenance scripts. Do not remove window-function PARTITION BY.	CREATE TABLE dbo.Cases (CaseId INT, DateKey INT) WITH (PARTITION (DateKey RANGE LEFT FOR VALUES (20230101, 20240101)));	CREATE TABLE dbo.Cases (CaseId INT, DateKey INT);
Temporary tables and session scope	Uses # tables for intermediate results within one connection.	Keep the temporary table and its session lifetime. Preserve explicit ROUND_ROBIN where a supported distributed temporary-table design is required.	CREATE TABLE #Keys (CaseId INT) WITH (DISTRIBUTION = ROUND_ROBIN);	CREATE TABLE #Keys (CaseId INT) WITH (DISTRIBUTION = ROUND_ROBIN);
Unicode storage	NVARCHAR and NCHAR store Unicode using UTF-16.	For persisted output, select an approved UTF-8 collation and size the VARCHAR column in bytes. Check joins, comparisons, and fixed-length padding. Do not change runtime variables and parameters just because storage changes.	CREATE TABLE dbo.Names (DisplayName NVARCHAR(30));	CREATE TABLE dbo.Names (DisplayName VARCHAR(90) COLLATE Latin1_General_100_BIN2_UTF8);
DATETIME2 and TIME precision	Sets fractional-second precision; Synapse can use seven digits or omit the precision.	Specify an approved precision from 0 to 6 for stored values. Check rounding, ordering, and ties when reducing precision.	CREATE TABLE dbo.Events (SeenAt DATETIME2(7), StartTime TIME);	CREATE TABLE dbo.Events (SeenAt DATETIME2(6), StartTime TIME(6));
DATETIMEOFFSET storage	Stores local date/time and a UTC offset together.	Choose the required representation before rewriting. This example keeps the UTC instant and original offset; the loader must compute both, not simply cast away the offset.	CREATE TABLE dbo.Events (OccurredAt DATETIMEOFFSET(7));	CREATE TABLE dbo.Events (OccurredAtUtc DATETIME2(6), UtcOffsetMinutes SMALLINT);
Legacy date/time types	DATETIME and SMALLDATETIME use different rounding rules from DATETIME2.	Use explicit DATETIME2 precision for storage. Where source rounding is part of the contract, preserve it in the writer and test boundary values.	CREATE TABLE dbo.Events (SeenAt SMALLDATETIME);
INSERT dbo.Events VALUES (@EventTime);	CREATE TABLE dbo.Events (SeenAt DATETIME2(0));
INSERT dbo.Events VALUES (CAST(CAST(@EventTime AS SMALLDATETIME) AS DATETIME2(0)));
TINYINT storage	Holds whole numbers from 0 through 255.	Use SMALLINT and keep 0–255 validation in the loader or application. The target type alone does not enforce that range.	CREATE TABLE dbo.Cases (Priority TINYINT);	CREATE TABLE dbo.Cases (Priority SMALLINT);
Inferred schemas: CTAS and SELECT INTO	Creates columns from the types, widths, and nullability of SELECT expressions.	Keep the supported statement shape. Remove unsupported physical options and make persisted expression types explicit where needed. Check column order and nullability.	CREATE TABLE dbo.Stage WITH (DISTRIBUTION = ROUND_ROBIN) AS SELECT CAST(DisplayName AS NVARCHAR(30)) AS DisplayName FROM dbo.InputNames;	CREATE TABLE dbo.Stage AS SELECT CAST(DisplayName AS VARCHAR(90)) COLLATE Latin1_General_100_BIN2_UTF8 AS DisplayName FROM dbo.InputNames;
Column DEFAULT constraints	Supplies a value when the writer omits a column, not when it explicitly writes NULL.	Remove the unsupported column default and make each writer supply the same value when it would have omitted the column. Preserve explicit NULL.	CREATE TABLE dbo.Cases (CaseId INT, Flag VARCHAR(3) DEFAULT 'No');
INSERT dbo.Cases (CaseId) VALUES (42);	CREATE TABLE dbo.Cases (CaseId INT, Flag VARCHAR(3));
INSERT dbo.Cases (CaseId, Flag) VALUES (42, 'No');
Manual multi-column statistics	Describes the joint distribution of several columns for the optimizer.	Remove unsupported multi-column statistics only with a recorded disposition. Retain supported single-column statistics; they are not equivalent to multi-column statistics.	CREATE STATISTICS st_case ON dbo.Cases (SourceId, CaseId);	-- Use automatic statistics; verify plans for joins on both columns.
Dynamic SQL	Runs statements built or stored as strings; the outer EXEC can parse even when the body is incompatible.	Parse or trace the body, apply conversion rules there, and preserve parameters and quoting. Block unresolved bodies. This schema guard needs no change.	IF SCHEMA_ID(N'reporting') IS NULL EXEC(N'CREATE SCHEMA reporting');	IF SCHEMA_ID(N'reporting') IS NULL EXEC(N'CREATE SCHEMA reporting');
Inline TVFs and APPLY	Returns a table from a parameterized SELECT, often called for each input row via APPLY.	Preserve the supported function and call shape. Deploy the verified definition first; check its parameter defaults, outputs, and null behaviour.	SELECT c.CaseId, f.Years FROM dbo.Cases AS c OUTER APPLY lookups.tvf_YearsBetween(c.StartDate, c.EndDate) AS f;	SELECT c.CaseId, f.Years FROM dbo.Cases AS c OUTER APPLY lookups.tvf_YearsBetween(c.StartDate, c.EndDate) AS f;
Shared helper procedures	Delegates tasks such as lookup loading and duplicate checking to shared code.	Keep the call only with a compatible helper behind it. Verify the signature, storage/authentication where relevant, and failure behaviour. Do not replace it with a no-op.	EXEC lookups.duplicate_check 'dbo.Cases', 'CaseId';	EXEC lookups.duplicate_check 'dbo.Cases', 'CaseId';
Explicit COLLATE	Controls how text is compared or sorted, and can affect persisted text.	Preserve an intentional expression-level comparison where supported. For stored output, choose a supported storage collation and verify case, accent, and binary behaviour.	SELECT CaseCode COLLATE Latin1_General_CI_AS FROM dbo.Cases;	SELECT CaseCode COLLATE Latin1_General_CI_AS FROM dbo.Cases;
HASHBYTES keys	Hashes bytes, so the same text can produce a different key after a change from UTF-16 to UTF-8.	Preserve the source byte representation, algorithm, separators, and null handling. Use the example only when the source input was verified as NVARCHAR(30); compare representative old and new hashes.	SELECT HASHBYTES('SHA2_256', CaseCode) FROM dbo.Cases;	SELECT HASHBYTES('SHA2_256', CONVERT(NVARCHAR(30), CaseCode)) FROM dbo.Cases;
STRING_AGG	Concatenates values; input type determines output capacity, and ordering is explicit only when requested.	Preserve needed MAX casts, separator, ordering, and NULL behaviour. If materializing the result, validate its target type and byte capacity separately.	SELECT STRING_AGG(CAST(Code AS VARCHAR(MAX)), ',') WITHIN GROUP (ORDER BY Code) FROM dbo.Cases;	SELECT STRING_AGG(CAST(Code AS VARCHAR(MAX)), ',') WITHIN GROUP (ORDER BY Code) FROM dbo.Cases;
Date-format and culture semantics	Session settings and locale affect interpretation of strings and week/day calculations.	Preserve intended semantics or use an explicit conversion style where the input contract is known. Do not guess whether day or month comes first.	SET DATEFORMAT DMY;
SELECT CONVERT(DATE, '04/02/2020');	SELECT CONVERT(DATE, '04/02/2020', 103);
Object dependencies and deployment order	Scripts rely on other schemas, tables, functions, procedures, and permissions.	Resolve and deploy prerequisites before callers. Preserve names and contracts; a parser pass does not prove that referenced objects exist or are accessible.	SELECT CaseId FROM derived.Cases;	-- Deploy and validate derived.Cases first.
SELECT CaseId FROM derived.Cases;

Outside the original hybrid scripts: no SQL IDENTITY columns, partition switches, or split/merge operations were found in the 902 files. The tagged framework table declares hybridId INT IDENTITY(1,1) in the shared platform. That is a separate migration case: an illustrative Warehouse declaration is hybridId BIGINT IDENTITY, subject to preserving existing keys and updating dependent columns and writers.


Here are the main MS Learn articles on the topic:

Article	What to use it for
Migration planning: Synapse dedicated SQL pools to Fabric Data Warehouse
The overall migration guide: table design differences, source-to-target type mappings, and what to validate.
T-SQL surface area in Fabric Data Warehouse
The compatibility checklist: what Warehouse supports, what it doesn’t, and where Warehouse differs from the Lakehouse SQL analytics endpoint.
Data types in Fabric Data Warehouse
The reference for Unicode storage, temporal precision, DATETIMEOFFSET, and TINYINT. It distinguishes persisted columns from variables, parameters, and expressions.


As the Hybrids approach (sql scripts in a directory) is a custom approach it needs custom handling which is why we’ll end up either using SQL Tran with some kind of harness to control it or completely custom code.  I’ve converted hybrid_family_returns and hybrid_visa_applications and can provide those if you need.