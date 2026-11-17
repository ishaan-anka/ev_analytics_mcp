import pytest

from catalog.loader import (
    build_allowlist,
    load_all_tables,
    load_index,
    load_saved_queries,
    render_for_guard,
)
from sql_guard import validate_sql


def test_index_loads():
    index = load_index()
    assert index.database == "EV_PROD"
    assert index.schema_name == "GOLD"
    assert len(index.tables) > 0


def test_allowlist_built_from_index():
    index = load_index()
    allowlist = build_allowlist(index)
    assert "EV_PROD.GOLD.FCT_APPOINTMENT" in allowlist
    assert "EV_PROD.GOLD.DIM_CLIENT" in allowlist
    assert len(allowlist) == len(index.tables)


def test_detailed_tables_load():
    tables = load_all_tables()
    assert "FCT_APPOINTMENT" in tables
    assert "AGG_AUTOMATION_DAILY" in tables
    assert "DIM_CLIENT" in tables
    assert tables["FCT_APPOINTMENT"].columns


def test_saved_queries_load():
    queries = load_saved_queries()
    assert len(queries) > 0
    names = {q.name for q in queries}
    assert "weekly_inflow_by_client" in names


@pytest.mark.parametrize("query", load_saved_queries())
def test_every_saved_query_passes_guard(query):
    index = load_index()
    allowlist = build_allowlist(index)
    rendered = render_for_guard(query.sql, query.params)
    result = validate_sql(rendered, allowlist, index.database, index.schema_name)
    assert result.ok, f"{query.name}: {result.reason}"
