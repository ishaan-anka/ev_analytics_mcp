"""MCP server exposing EV_PROD.GOLD analytics to Claude. See CLAUDE.md sections 7-10."""

import logging
import sys
import time
import uuid

from mcp.server.mcpserver import MCPServer

from audit import log_call
from catalog.loader import build_allowlist, load_all_tables, load_index, load_saved_queries, render_for_guard
from catalog.params import coerce_params
from config import Settings
from snowflake_client import SnowflakeClient
from sql_guard import validate_sql

logging.basicConfig(level=logging.INFO, stream=sys.stderr)
logger = logging.getLogger("ev_analytics_mcp")

ROW_CAP = 100

SERVER_INSTRUCTIONS = """\
1. Check saved queries first (list_saved_queries); use one if it answers the question.
2. Otherwise call list_tables, then describe_table only for the tables you need.
3. Apply the global rules and known issues from list_tables.
4. Aggregate in SQL.
5. State the date column, filters and exclusions used.
6. If the data can't answer the question, say so; never guess.
"""

settings = Settings()
client = SnowflakeClient(settings)
index = load_index()
tables = load_all_tables()
saved_queries = load_saved_queries()
allowlist = build_allowlist(index)
saved_queries_by_name = {q.name: q for q in saved_queries}

for q in saved_queries:
    result = validate_sql(render_for_guard(q.sql, q.params), allowlist, index.database, index.schema_name)
    if not result.ok:
        raise RuntimeError(f"Saved query '{q.name}' failed the SQL guard: {result.reason}")
logger.info("All %d saved queries passed the SQL guard.", len(saved_queries))

mcp = MCPServer("ev-analytics-mcp", instructions=SERVER_INSTRUCTIONS)


def _fetch_capped(cur):
    rows = cur.fetchmany(ROW_CAP + 1)
    truncated = len(rows) > ROW_CAP
    rows = rows[:ROW_CAP]
    return list(rows), len(rows), truncated


@mcp.tool()
def list_saved_queries() -> dict:
    """Check this first: if a saved query answers the question, use it instead of
    writing SQL. Returns each saved query's name, description, and parameters."""
    return {
        "saved_queries": [
            {
                "name": q.name,
                "description": q.description,
                "params": {k: v.model_dump() for k, v in q.params.items()},
            }
            for q in saved_queries
        ]
    }


@mcp.tool()
def run_saved_query(name: str, params: dict, user_question: str) -> dict:
    """Runs a saved query by name with validated parameters. Use list_saved_queries
    first to see available names, descriptions and parameters."""
    call_id = uuid.uuid4().hex
    query = saved_queries_by_name.get(name.strip())
    if query is None:
        reason = f"No saved query named '{name}'."
        log_call(tool="run_saved_query", status="rejected", user_question=user_question, saved_query=name, error=reason, query_id=call_id)
        return {"status": "rejected", "reason": reason}

    try:
        resolved_params = coerce_params(query, params)
    except ValueError as e:
        log_call(tool="run_saved_query", status="rejected", user_question=user_question, saved_query=name, params=params, error=str(e), query_id=call_id)
        return {"status": "rejected", "reason": str(e)}

    client.set_query_tag(f"anka-mcp:{call_id}")
    start = time.perf_counter()
    try:
        cur = client.execute(query.sql, resolved_params)
        columns = [d[0] for d in cur.description]
        rows, row_count, truncated = _fetch_capped(cur)
        duration_ms = (time.perf_counter() - start) * 1000
        log_call(tool="run_saved_query", status="ok", user_question=user_question, saved_query=name, params=resolved_params, sql=query.sql, row_count=row_count, duration_ms=duration_ms, query_id=getattr(cur, "sfqid", call_id))
        return {"columns": columns, "rows": rows, "row_count": row_count, "truncated": truncated, "query_id": getattr(cur, "sfqid", call_id)}
    except Exception as e:
        duration_ms = (time.perf_counter() - start) * 1000
        log_call(tool="run_saved_query", status="error", user_question=user_question, saved_query=name, params=resolved_params, sql=query.sql, error=str(e), duration_ms=duration_ms, query_id=call_id)
        return {"status": "error", "reason": str(e)}


@mcp.tool()
def list_tables() -> dict:
    """Returns global business rules, known data issues, and a one-line summary
    plus "use for" guidance for every allowlisted table. Call this before describe_table."""
    return index.model_dump(by_alias=True)


@mcp.tool()
def describe_table(table_name: str) -> dict:
    """Returns the documented grain, columns, rules, known issues and example
    queries for one allowlisted table. Only call for tables list_tables returned."""
    name = table_name.strip().upper()
    if f"{index.database}.{index.schema_name}.{name}" not in allowlist:
        return {"status": "rejected", "reason": f"Table '{table_name}' is not in the allowlist."}

    table_doc = tables.get(name)
    cur = client.execute(
        f"SELECT COLUMN_NAME, DATA_TYPE FROM {index.database}.INFORMATION_SCHEMA.COLUMNS "
        f"WHERE TABLE_SCHEMA = %(schema)s AND TABLE_NAME = %(table)s ORDER BY ORDINAL_POSITION",
        {"schema": index.schema_name, "table": name},
    )
    live_columns = [{"name": r["COLUMN_NAME"], "type": r["DATA_TYPE"]} for r in cur.fetchall()]

    return {
        "documentation": table_doc.model_dump() if table_doc else None,
        "live_columns": live_columns,
    }


@mcp.tool()
def run_query(sql: str, user_question: str, intent: str) -> dict:
    """Runs a single Claude-written read-only SQL query (SELECT/WITH/UNION only)
    against allowlisted EV_PROD.GOLD tables, behind the SQL guard. Use only when
    no saved query answers the question. Max 100 rows returned."""
    call_id = uuid.uuid4().hex
    guard_result = validate_sql(sql, allowlist, index.database, index.schema_name)
    if not guard_result.ok:
        log_call(tool="run_query", status="rejected", user_question=user_question, intent=intent, sql=sql, error=guard_result.reason, query_id=call_id)
        return {"status": "rejected", "reason": guard_result.reason}

    client.set_query_tag(f"anka-mcp:{call_id}")
    start = time.perf_counter()
    try:
        cur = client.execute(sql)
        columns = [d[0] for d in cur.description]
        rows, row_count, truncated = _fetch_capped(cur)
        duration_ms = (time.perf_counter() - start) * 1000
        log_call(tool="run_query", status="ok", user_question=user_question, intent=intent, sql=sql, row_count=row_count, duration_ms=duration_ms, query_id=getattr(cur, "sfqid", call_id))
        return {"columns": columns, "rows": rows, "row_count": row_count, "truncated": truncated, "query_id": getattr(cur, "sfqid", call_id)}
    except Exception as e:
        duration_ms = (time.perf_counter() - start) * 1000
        log_call(tool="run_query", status="error", user_question=user_question, intent=intent, sql=sql, error=str(e), duration_ms=duration_ms, query_id=call_id)
        return {"status": "error", "reason": str(e)}


if __name__ == "__main__":
    mcp.run()
