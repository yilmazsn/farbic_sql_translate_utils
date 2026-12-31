-- Staging table with heap storage plus a temp table, both common in the hybrids
CREATE TABLE stg.ReturnsStage
(
    CaseId        INT           NOT NULL,
    ReturnedAt    DATETIME      NULL,
    ReasonCode    NVARCHAR(20)  NULL,
    OffsetValue   DATETIMEOFFSET(7) NULL,
    Region        VARCHAR(10)   COLLATE Latin1_General_CI_AS NULL
)
WITH (HEAP, DISTRIBUTION = ROUND_ROBIN);

CREATE TABLE #Keys
(
    CaseId INT NOT NULL
)
WITH (DISTRIBUTION = ROUND_ROBIN, HEAP);

INSERT INTO #Keys
SELECT DISTINCT CaseId FROM stg.ReturnsStage;
