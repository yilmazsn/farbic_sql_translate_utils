CREATE TABLE lookups.VisaType
(
    VisaTypeId   INT IDENTITY(1,1) NOT NULL,
    VisaCode     NVARCHAR(15)      NOT NULL,
    Description  NVARCHAR(255)     NULL,
    ValidFrom    DATETIME2         NOT NULL,
    ValidTo      DATETIME2(7)      NULL
)
WITH (DISTRIBUTION = ROUND_ROBIN, CLUSTERED COLUMNSTORE INDEX);
