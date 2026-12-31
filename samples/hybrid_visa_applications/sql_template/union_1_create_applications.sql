CREATE TABLE dbo.VisaApplications
(
    ApplicationId   BIGINT         NOT NULL,
    ApplicantName   NVARCHAR(120)  NOT NULL,
    VisaCode        NVARCHAR(15)   NOT NULL,
    SubmittedAt     DATETIME2(3)   NOT NULL,
    DecisionAt      DATETIME2(7)   NULL,
    Status          VARCHAR(12)    NOT NULL DEFAULT ('Pending'),
    Score           TINYINT        NULL
)
WITH
(
    DISTRIBUTION = HASH(ApplicationId),
    CLUSTERED COLUMNSTORE INDEX ORDER (SubmittedAt)
);

CREATE TABLE dbo.VisaApplicationsCopy
WITH (DISTRIBUTION = ROUND_ROBIN, HEAP)
AS SELECT * FROM dbo.VisaApplications;
