-- CTAS with inferred schema, window functions and a hash key
-- (CTAS pattern from Microsoft Learn / TechBrothersIT examples)
IF OBJECT_ID('derived.ReturnSummary') IS NOT NULL DROP TABLE derived.ReturnSummary;

CREATE TABLE derived.ReturnSummary
WITH
(
    DISTRIBUTION = HASH(CaseId),
    CLUSTERED COLUMNSTORE INDEX
)
AS
SELECT  f.CaseId,
        CAST(f.CustomerName AS NVARCHAR(30))                  AS CustomerName,
        CONVERT(NVARCHAR(10), f.ReturnedAt, 120)              AS ReturnDay,
        CAST(f.ReturnedAt AS DATETIME)                        AS ReturnedAtLegacy,
        CAST(f.Priority AS TINYINT)                           AS Priority,
        HASHBYTES('SHA2_256', CONCAT(f.CaseId, '|', f.CustomerName)) AS RowHash,
        ROW_NUMBER() OVER (PARTITION BY f.CaseId ORDER BY f.ReturnedAt DESC) AS rn,
        SUM(f.Amount) OVER (PARTITION BY f.CaseId)             AS TotalAmount
FROM    dbo.FactReturns AS f
JOIN    #Keys AS k ON k.CaseId = f.CaseId;
