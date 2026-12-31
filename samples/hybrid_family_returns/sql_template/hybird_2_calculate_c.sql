-- Dynamic SQL and schema guards
IF SCHEMA_ID(N'reporting') IS NULL EXEC(N'CREATE SCHEMA reporting');

DECLARE @sql NVARCHAR(MAX) = N'
CREATE TABLE reporting.ReturnsByRegion
(
    Region NVARCHAR(10),
    Total  INT
)
WITH (DISTRIBUTION = ROUND_ROBIN, HEAP);';
EXEC sp_executesql @sql;

RENAME OBJECT reporting.ReturnsByRegion TO ReturnsByRegion_old;

CREATE NONCLUSTERED INDEX ix_returns_case ON dbo.FactReturns (CaseId);
