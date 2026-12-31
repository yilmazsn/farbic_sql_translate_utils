-- Generic T-SQL: SELECT ... INTO, ALTER TABLE ... ADD / ALTER COLUMN, variables
DECLARE @cutoff DATETIME = '2024-01-01';   -- runtime variable: stays unchanged

IF OBJECT_ID('derived.ReturnsSnapshot') IS NOT NULL DROP TABLE derived.ReturnsSnapshot;

SELECT  f.CaseId,
        CAST(f.CustomerName AS NVARCHAR(50)) AS CustomerName,
        CONVERT(DATETIME, f.ReturnedAt)      AS ReturnedAt,
        f.Amount
INTO    derived.ReturnsSnapshot
FROM    dbo.FactReturns AS f
WHERE   f.ReturnedAt >= @cutoff
  AND   CAST(f.CaseId AS NVARCHAR(20)) <> N'0';   -- predicate: not persisted, unchanged

SELECT  CaseId, CAST(Notes AS NVARCHAR(200)) AS Notes
INTO    #tmp_notes
FROM    dbo.FactReturns;

ALTER TABLE derived.ReturnsSnapshot ADD ReviewedBy NVARCHAR(60) NULL, ReviewedAt DATETIME NULL;
ALTER TABLE derived.ReturnsSnapshot ALTER COLUMN CustomerName NVARCHAR(100) NOT NULL;
ALTER TABLE derived.ReturnsSnapshot ADD CONSTRAINT pk_snapshot PRIMARY KEY NONCLUSTERED (CaseId) NOT ENFORCED;
