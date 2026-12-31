import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from translator.engine import Translator, decode_bytes, run  # noqa: E402

T = Translator()


def tr(sql):
    return T.translate_text(sql)


def out(sql):
    return tr(sql)[0]


def rules_hit(sql):
    return {f.rule_id for f in tr(sql)[1]}


def test_r01_distribution_hash():
    assert out("CREATE TABLE dbo.Cases (CaseId INT) WITH (DISTRIBUTION = HASH(CaseId));") == \
        "CREATE TABLE dbo.Cases (CaseId INT);"


def test_r01_keeps_other_options():
    r = out("CREATE TABLE dbo.C (a INT) WITH (DISTRIBUTION = ROUND_ROBIN, HEAP, FOO = 1);")
    assert r == "CREATE TABLE dbo.C (a INT) WITH (FOO = 1);"


def test_r01_r02_multiline_with_on_own_line():
    sql = "CREATE TABLE dbo.C\n(\n  a INT\n)\nWITH\n(\n DISTRIBUTION = HASH(a),\n CLUSTERED COLUMNSTORE INDEX\n)\n;"
    r = out(sql)
    assert "WITH" not in r and "DISTRIBUTION" not in r
    assert r.startswith("CREATE TABLE dbo.C\n(\n  a INT\n)")


def test_r02_columnstore_and_heap():
    assert out("CREATE TABLE dbo.Cases (CaseId INT) WITH (CLUSTERED COLUMNSTORE INDEX);") == \
        "CREATE TABLE dbo.Cases (CaseId INT);"
    assert out("CREATE TABLE dbo.Cases (CaseId INT) WITH (HEAP);") == "CREATE TABLE dbo.Cases (CaseId INT);"


def test_r02_does_not_touch_constraints():
    sql = "CREATE TABLE dbo.C (a INT NOT NULL, PRIMARY KEY CLUSTERED (a) NOT ENFORCED);"
    assert out(sql) == sql


def test_r03_physical_partition_removed_window_partition_by_kept():
    sql = ("CREATE TABLE dbo.Cases (CaseId INT, DateKey INT) WITH (PARTITION (DateKey RANGE LEFT FOR VALUES (20230101, 20240101)));\n"
           "SELECT ROW_NUMBER() OVER (PARTITION BY CaseId ORDER BY DateKey) FROM dbo.Cases;")
    r = out(sql)
    assert r.startswith("CREATE TABLE dbo.Cases (CaseId INT, DateKey INT);")
    assert "PARTITION BY CaseId" in r


def test_temp_table_keeps_distribution():
    sql = "CREATE TABLE #Keys (CaseId INT) WITH (DISTRIBUTION = ROUND_ROBIN);"
    r, f = tr(sql)
    assert r == sql
    assert any(x.rule_id == "R01" and x.status == "kept" for x in f)


def test_ctas_removes_with_and_converts_cast():
    sql = ("CREATE TABLE dbo.Stage WITH (DISTRIBUTION = ROUND_ROBIN) AS "
           "SELECT CAST(DisplayName AS NVARCHAR(30)) AS DisplayName FROM dbo.InputNames;")
    assert out(sql) == ("CREATE TABLE dbo.Stage AS "
                        "SELECT CAST(DisplayName AS VARCHAR(60)) COLLATE Latin1_General_100_BIN2_UTF8 AS DisplayName FROM dbo.InputNames;")


def test_ctas_convert_style():
    sql = "CREATE TABLE dbo.S AS SELECT CONVERT(NVARCHAR(10), x) AS y FROM t;"
    assert "CONVERT(VARCHAR(20), x) COLLATE Latin1_General_100_BIN2_UTF8" in out(sql)


def test_r07_nvarchar_multiplier_and_collation():
    assert out("CREATE TABLE dbo.Names (DisplayName NVARCHAR(30));") == \
        "CREATE TABLE dbo.Names (DisplayName VARCHAR(60) COLLATE Latin1_General_100_BIN2_UTF8);"


def test_r07_nchar_and_max_and_cap():
    r = out("CREATE TABLE dbo.N (a NCHAR(5) NOT NULL, b NVARCHAR(MAX), c NVARCHAR(4000));")
    assert "a CHAR(10) COLLATE Latin1_General_100_BIN2_UTF8 NOT NULL" in r
    assert "b VARCHAR(MAX) COLLATE" in r
    assert "c VARCHAR(8000) COLLATE" in r


def test_r07_over_cap_becomes_max():
    st = Translator()
    st.settings["nvarchar"]["multiplier"] = 3
    r = st.translate_text("CREATE TABLE dbo.N (c NVARCHAR(4000));")[0]
    assert "VARCHAR(MAX)" in r


def test_r07_existing_collate_not_duplicated():
    r = out("CREATE TABLE dbo.N (a NVARCHAR(10) COLLATE Latin1_General_CI_AS);")
    assert r.count("COLLATE") == 1 and "VARCHAR(20)" in r


def test_variables_and_parameters_not_changed():
    sql = "DECLARE @n NVARCHAR(30) = N'abc';\nSELECT @n;"
    r, f = tr(sql)
    assert r == sql
    assert any(x.rule_id == "R99" for x in f)


def test_r04_r05_r06_types():
    r = out("CREATE TABLE dbo.E (a DATETIME, b SMALLDATETIME, c DATETIME2(7), d DATETIME2, e TIME, f TIME(3), g DATETIME2(3), h TINYINT);")
    assert r == "CREATE TABLE dbo.E (a DATETIME2(6), b DATETIME2(0), c DATETIME2(6), d DATETIME2(6), e TIME(6), f TIME(3), g DATETIME2(3), h SMALLINT);"


def test_r08_default_removed_explicit_kept():
    r = out("CREATE TABLE dbo.Cases (CaseId INT, Flag VARCHAR(3) DEFAULT 'No', Dt DATETIME2(6) NOT NULL DEFAULT GETDATE(), "
            "N INT CONSTRAINT df_n DEFAULT (0));")
    assert r == "CREATE TABLE dbo.Cases (CaseId INT, Flag VARCHAR(3), Dt DATETIME2(6) NOT NULL, N INT);"


def test_r08_unicode_string_default():
    r = out("CREATE TABLE dbo.T (s NCHAR(3) NOT NULL CONSTRAINT df DEFAULT N'HYB', t INT);")
    assert "'HYB'" not in r and r.endswith("NOT NULL, t INT);")


def test_select_into_casts_converted():
    sql = ("SELECT CaseId, CAST(Name AS NVARCHAR(30)) AS Name, CONVERT(DATETIME, x) AS d, CAST(p AS TINYINT) AS p\n"
           "INTO dbo.Stage\nFROM dbo.Src\nWHERE CAST(y AS NVARCHAR(5)) = 'a';")
    r, f = tr(sql)
    assert "CAST(Name AS VARCHAR(60)) COLLATE Latin1_General_100_BIN2_UTF8" in r
    assert "CONVERT(DATETIME2(6), x)" in r and "CAST(p AS SMALLINT)" in r
    assert "CAST(y AS NVARCHAR(5))" in r  # WHERE clause not a persisted column
    assert any(x.rule_id == "R10" for x in f)


def test_select_into_temp_and_insert_select_untouched_for_r10():
    r, f = tr("INSERT INTO dbo.T (a) SELECT CAST(a AS NVARCHAR(5)) FROM dbo.S;")
    assert "NVARCHAR(5)" in r and not any(x.rule_id == "R10" for x in f)
    r, f = tr("SELECT CAST(a AS NVARCHAR(5)) AS a INTO #t FROM dbo.S;")
    assert "VARCHAR(10)" in r and not any(x.rule_id == "R10" for x in f)


def test_select_into_without_from_or_semicolon():
    r = out("SELECT CAST(1 AS NVARCHAR(5)) AS a INTO dbo.T\nSELECT 2;")
    assert r.startswith("SELECT CAST(1 AS VARCHAR(10)) COLLATE") and r.endswith("SELECT 2;")


def test_alter_table_add_and_alter_column():
    r = out("ALTER TABLE dbo.T ADD NewName NVARCHAR(20) NULL, Seen DATETIME NULL, Pr TINYINT NULL;")
    assert r == ("ALTER TABLE dbo.T ADD NewName VARCHAR(40) COLLATE Latin1_General_100_BIN2_UTF8 NULL, "
                 "Seen DATETIME2(6) NULL, Pr SMALLINT NULL;")
    r = out("ALTER TABLE dbo.T ALTER COLUMN Nm NVARCHAR(50) NOT NULL;")
    assert r == "ALTER TABLE dbo.T ALTER COLUMN Nm VARCHAR(100) COLLATE Latin1_General_100_BIN2_UTF8 NOT NULL;"


def test_alter_table_constraints_and_default_handling():
    sql = "ALTER TABLE dbo.T ADD CONSTRAINT pk PRIMARY KEY NONCLUSTERED (a) NOT ENFORCED;"
    assert out(sql) == sql
    r = out("ALTER TABLE dbo.T ADD Flag VARCHAR(3) DEFAULT 'No'\nSELECT 1;")
    assert r == "ALTER TABLE dbo.T ADD Flag VARCHAR(3)\nSELECT 1;"


def test_alter_table_without_semicolon_does_not_swallow_next_statement():
    r = out("ALTER TABLE dbo.T ADD a NVARCHAR(5)\nDECLARE @x NVARCHAR(9);")
    assert "a VARCHAR(10) COLLATE" in r and "DECLARE @x NVARCHAR(9);" in r


def test_new_rules_idempotent():
    sql = ("SELECT CAST(a AS NVARCHAR(5)) AS a INTO dbo.T FROM dbo.S;\n"
           "ALTER TABLE dbo.T ADD b NVARCHAR(7), c TINYINT;\nALTER TABLE dbo.T ALTER COLUMN b NVARCHAR(9);")
    once = out(sql)
    assert out(once) == once


def test_r09_multi_column_statistics_commented():
    r = out("CREATE STATISTICS st_case ON dbo.Cases (SourceId, CaseId);\nSELECT 1;")
    assert r.splitlines()[-1] == "SELECT 1;"
    assert "-- CREATE STATISTICS st_case ON dbo.Cases (SourceId, CaseId);" in r
    single = "CREATE STATISTICS st ON dbo.Cases (CaseId);"
    assert out(single) == single


def test_strings_and_comments_untouched():
    sql = "-- NVARCHAR(30) DISTRIBUTION\nSELECT 'CREATE TABLE x (a NVARCHAR(3)) WITH (HEAP)' AS s, [NVARCHAR] FROM t;"
    assert out(sql) == sql


def test_detectors_and_dynamic_body():
    sql = "EXEC('CREATE TABLE x (a NVARCHAR(3))');\nSELECT HASHBYTES('SHA2_256', c) FROM t;\nEXEC lookups.duplicate_check 'a','b';"
    hit = rules_hit(sql)
    assert {"D01", "D02", "D07", "D20"} <= hit


def test_idempotent():
    sql = ("CREATE TABLE dbo.A (a NVARCHAR(30), b DATETIME, c TINYINT DEFAULT 1) WITH (DISTRIBUTION = HASH(a), CLUSTERED COLUMNSTORE INDEX);\n"
           "CREATE TABLE dbo.S WITH (DISTRIBUTION = ROUND_ROBIN) AS SELECT CAST(x AS NVARCHAR(5)) AS x FROM t;\n"
           "CREATE STATISTICS s ON dbo.A (a, b);\n")
    once = out(sql)
    assert out(once) == once


def test_crlf_preserved():
    sql = "CREATE TABLE dbo.A (a INT)\r\nWITH (HEAP);\r\nSELECT 1;\r\n"
    r = out(sql)
    assert r == "CREATE TABLE dbo.A (a INT);\r\nSELECT 1;\r\n"


def test_bom_and_encoding_roundtrip(tmp_path):
    src = tmp_path / "src" / "hybrid_x" / "sql_template"
    src.mkdir(parents=True)
    f = src / "a_1_load.sql"
    f.write_bytes(b"\xef\xbb\xbf" + "CREATE TABLE dbo.A (a NVARCHAR(3)) WITH (HEAP);\r\n-- caf\u00e9\r\n".encode("utf-8"))
    (tmp_path / "src" / "readme.txt").write_text("hi")
    out_dir = tmp_path / "out"
    rows, stats = run(str(tmp_path / "src"), str(out_dir))
    res = (out_dir / "hybrid_x" / "sql_template" / "a_1_load.sql").read_bytes()
    assert res.startswith(b"\xef\xbb\xbf")
    text = decode_bytes(res)[0]
    assert "VARCHAR(6)" in text and "HEAP" not in text and "caf\u00e9" in text and "\r\n" in text
    assert (out_dir / "readme.txt").exists()
    assert stats["changed"] == 1


def test_out_inside_src_rejected(tmp_path):
    with pytest.raises(ValueError):
        run(str(tmp_path), str(tmp_path / "o"))
