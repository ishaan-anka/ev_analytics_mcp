"""Validates SQL before it reaches Snowflake. See CLAUDE.md section 9 for the rules.

Only single-statement SELECT/WITH/UNION queries against allowlisted EV_PROD.GOLD
tables are permitted. Everything else (DML, DDL, SHOW, multi-statement injection,
denylisted functions) is rejected with a clear reason.
"""

from dataclasses import dataclass

import sqlglot
from sqlglot import exp

ALLOWED_STATEMENT_TYPES = (exp.Select, exp.Union)

DEFAULT_DENYLISTED_FUNCTIONS = {
    "SYSTEM$CANCEL_ALL_QUERIES",
    "SYSTEM$CANCEL_QUERY",
    "GET_DDL",
}


@dataclass
class GuardResult:
    ok: bool
    reason: str | None = None


def validate_sql(
    sql: str,
    allowed_tables: set[str],
    default_database: str,
    default_schema: str,
    denylisted_functions: set[str] = DEFAULT_DENYLISTED_FUNCTIONS,
) -> GuardResult:
    allowed_tables = {t.upper() for t in allowed_tables}
    denylisted_functions = {f.upper() for f in denylisted_functions}

    try:
        statements = sqlglot.parse(sql, dialect="snowflake")
    except Exception as e:
        return GuardResult(ok=False, reason=f"Could not parse SQL: {e}")

    statements = [s for s in statements if s is not None]
    if len(statements) != 1:
        return GuardResult(
            ok=False,
            reason=f"Exactly one statement is allowed, found {len(statements)}.",
        )

    stmt = statements[0]
    if not isinstance(stmt, ALLOWED_STATEMENT_TYPES):
        return GuardResult(
            ok=False,
            reason=f"Statement type '{stmt.key}' is not allowed; only SELECT/WITH/UNION queries are permitted.",
        )

    cte_names = {cte.alias.upper() for cte in stmt.find_all(exp.CTE)}

    for table in stmt.find_all(exp.Table):
        if table.name.upper() in cte_names and not table.db:
            continue
        qualified = _qualify(table, default_database, default_schema)
        if qualified not in allowed_tables:
            return GuardResult(
                ok=False,
                reason=f"Table '{qualified}' is not in the allowlist.",
            )

    for func in stmt.find_all(exp.Func):
        name = (func.name or func.sql_name()).upper()
        if name in denylisted_functions:
            return GuardResult(ok=False, reason=f"Function '{name}' is not allowed.")

    return GuardResult(ok=True)


def _qualify(table: exp.Table, default_database: str, default_schema: str) -> str:
    db = table.catalog.upper() if table.catalog else default_database.upper()
    schema = table.db.upper() if table.db else default_schema.upper()
    return f"{db}.{schema}.{table.name.upper()}"
