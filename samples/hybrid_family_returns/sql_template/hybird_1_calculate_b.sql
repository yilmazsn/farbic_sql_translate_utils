-- Mixed constructs: STRING_AGG, APPLY, DATEFORMAT, helper procedure calls
SET DATEFORMAT DMY;

DECLARE @RunDate   DATETIME      = GETDATE();
DECLARE @Label     NVARCHAR(50)  = N'family_returns';

SELECT  c.CaseId,
        STRING_AGG(CAST(r.ReasonCode AS VARCHAR(MAX)), ',') WITHIN GROUP (ORDER BY r.ReasonCode) AS Reasons,
        f.Years
FROM    dbo.Cases AS c
JOIN    lookups.ReturnReason AS r ON r.ReasonId = c.ReasonId
OUTER APPLY lookups.tvf_YearsBetween(c.StartDate, c.EndDate) AS f
WHERE   c.ReturnedOn >= CONVERT(DATE, '04/02/2020')
GROUP BY c.CaseId, f.Years;

EXEC lookups.duplicate_check 'dbo.Cases', 'CaseId';
