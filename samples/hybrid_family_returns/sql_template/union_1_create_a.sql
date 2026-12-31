-- Fact table, hash distributed and partitioned by month key
-- (pattern from Microsoft Learn: partitioning tables in dedicated SQL pool)
IF OBJECT_ID('dbo.FactReturns') IS NOT NULL DROP TABLE dbo.FactReturns;
GO

CREATE TABLE [dbo].[FactReturns]
(
    [ReturnKey]        BIGINT         NOT NULL,
    [CaseId]           INT            NOT NULL,
    [ReturnDateKey]    INT            NOT NULL,
    [ReturnedAt]       DATETIME2(7)   NOT NULL,
    [ProcessedAt]      DATETIME2      NULL,
    [CutoffTime]       TIME           NULL,
    [ReceivedAt]       SMALLDATETIME  NULL,
    [Priority]         TINYINT        NULL,
    [CustomerName]     NVARCHAR(100)  NULL,
    [Amount]           DECIMAL(18,2)  NOT NULL,
    [Notes]            NVARCHAR(MAX)  NULL,
    CONSTRAINT [PK_FactReturns] PRIMARY KEY NONCLUSTERED ([ReturnKey]) NOT ENFORCED
)
WITH
(   CLUSTERED COLUMNSTORE INDEX
,   DISTRIBUTION = HASH([CaseId])
,   PARTITION   (   [ReturnDateKey] RANGE RIGHT FOR VALUES
                    (20230101, 20240101, 20250101)
                )
);
GO

CREATE STATISTICS st_returns_case_date ON dbo.FactReturns (CaseId, ReturnDateKey);
CREATE STATISTICS st_returns_case ON dbo.FactReturns (CaseId);
