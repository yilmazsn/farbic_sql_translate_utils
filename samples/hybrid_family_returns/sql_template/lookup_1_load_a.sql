/* ------------------------------------------------------------------
   Lookup load: return reason codes
   NOTE: mock script modelled on public Synapse dedicated SQL pool examples
   ------------------------------------------------------------------ */
IF OBJECT_ID(N'lookups.ReturnReason') IS NOT NULL
    DROP TABLE lookups.ReturnReason;

CREATE TABLE lookups.ReturnReason
(
    ReasonId        TINYINT          NOT NULL,
    ReasonCode      NVARCHAR(20)     NOT NULL,
    ReasonText      NVARCHAR(200)    NULL,
    IsActive        BIT              NOT NULL DEFAULT 1,
    LoadedAt        DATETIME         NOT NULL DEFAULT GETDATE(),
    SourceSystem    NCHAR(3)         NOT NULL CONSTRAINT df_reason_src DEFAULT N'HYB'
)
WITH
(
    DISTRIBUTION = REPLICATE,
    CLUSTERED COLUMNSTORE INDEX
);

INSERT INTO lookups.ReturnReason (ReasonId, ReasonCode, ReasonText)
VALUES (1, N'LATE',  N'Late return -- see policy /* not a comment */'),
       (2, N'WRONG', N'Wrong address: WITH (HEAP) is only text here');

CREATE STATISTICS st_reason_code ON lookups.ReturnReason (ReasonCode);
