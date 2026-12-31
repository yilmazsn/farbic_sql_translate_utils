CREATE TABLE derived.DecisionStats
WITH (DISTRIBUTION = HASH(VisaCode), CLUSTERED COLUMNSTORE INDEX)
AS
SELECT  VisaCode,
        COUNT(*)                                           AS Applications,
        AVG(CAST(Score AS DECIMAL(9,2)))                   AS AvgScore,
        MAX(DecisionAt)                                    AS LastDecision,
        CAST(MAX(ApplicantName) AS NVARCHAR(60))           AS SampleApplicant
FROM    dbo.VisaApplications
GROUP BY VisaCode;

UPDATE STATISTICS derived.DecisionStats;
