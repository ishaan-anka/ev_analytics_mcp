import pytest

from sql_guard import validate_sql

ALLOWED = {
    "EV_PROD.GOLD.FCT_APPOINTMENT",
    "EV_PROD.GOLD.DIM_CLIENT",
}
DB = "EV_PROD"
SCHEMA = "GOLD"


def check(sql):
    return validate_sql(sql, ALLOWED, DB, SCHEMA)


# --- allowed queries ---

def test_simple_select_allowed():
    assert check("SELECT * FROM FCT_APPOINTMENT").ok


def test_qualified_select_allowed():
    assert check("SELECT * FROM EV_PROD.GOLD.FCT_APPOINTMENT").ok


def test_cte_allowed():
    sql = "WITH recent AS (SELECT * FROM FCT_APPOINTMENT) SELECT * FROM recent"
    assert check(sql).ok


def test_union_allowed():
    sql = (
        "SELECT CLIENT_ID FROM DIM_CLIENT UNION "
        "SELECT CLIENT_ID FROM FCT_APPOINTMENT"
    )
    assert check(sql).ok


def test_join_allowed():
    sql = (
        "SELECT a.* FROM FCT_APPOINTMENT a "
        "JOIN DIM_CLIENT c ON a.CLIENT_ID = c.CLIENT_ID"
    )
    assert check(sql).ok


# --- blocked statement types ---

@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM FCT_APPOINTMENT",
        "UPDATE FCT_APPOINTMENT SET STATUS = 'x'",
        "INSERT INTO FCT_APPOINTMENT VALUES (1)",
        "CREATE TABLE t AS SELECT 1",
        "DROP TABLE FCT_APPOINTMENT",
        "SHOW TABLES",
        "DESCRIBE TABLE FCT_APPOINTMENT",
        "CALL some_procedure()",
        "COPY INTO t FROM @stage",
        "PUT file:///tmp/x @stage",
        "GET @stage file:///tmp/",
        "SET x = 1",
        "USE ROLE ACCOUNTADMIN",
        "GRANT SELECT ON FCT_APPOINTMENT TO ROLE PUBLIC",
    ],
)
def test_blocked_statement_types(sql):
    result = check(sql)
    assert not result.ok


def test_multi_statement_injection_blocked():
    result = check("SELECT 1; DROP TABLE FCT_APPOINTMENT")
    assert not result.ok


def test_statement_hidden_in_comment_does_not_bypass():
    # the comment is inert to the parser; single SELECT, no injected statement
    result = check("SELECT * FROM FCT_APPOINTMENT -- ; DROP TABLE FCT_APPOINTMENT")
    assert result.ok


# --- table allowlist ---

def test_non_allowlisted_table_blocked():
    result = check("SELECT * FROM NOT_A_REAL_TABLE")
    assert not result.ok


def test_cross_schema_table_blocked():
    result = check("SELECT * FROM EV_PROD.SILVER.FCT_APPOINTMENT")
    assert not result.ok


def test_cross_database_table_blocked():
    result = check("SELECT * FROM EV_TEST.GOLD.FCT_APPOINTMENT")
    assert not result.ok


def test_cte_shadowing_allowed():
    # CTE named after a non-allowlisted table should not be treated as a real table
    sql = "WITH NOT_A_REAL_TABLE AS (SELECT * FROM FCT_APPOINTMENT) SELECT * FROM NOT_A_REAL_TABLE"
    assert check(sql).ok


# --- function denylist ---

def test_denylisted_function_blocked():
    result = check("SELECT SYSTEM$CANCEL_ALL_QUERIES()")
    assert not result.ok


# --- malformed SQL ---

def test_unparseable_sql_blocked():
    result = check("garbage sql ((")
    assert not result.ok
