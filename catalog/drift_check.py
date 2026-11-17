"""Compares the documented catalog against live Snowflake INFORMATION_SCHEMA.

Error: a documented table or column is missing in Snowflake (catalog is stale/wrong).
Warning: a live table or column isn't documented yet (catalog is incomplete).
"""

from dataclasses import dataclass, field

from catalog.models import IndexDoc, TableDoc
from snowflake_client import SnowflakeClient


@dataclass
class DriftResult:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def _live_columns(
    client: SnowflakeClient, database: str, schema: str
) -> dict[str, set[str]]:
    cur = client.execute(
        f"SELECT TABLE_NAME, COLUMN_NAME FROM {database}.INFORMATION_SCHEMA.COLUMNS "
        f"WHERE TABLE_SCHEMA = %(schema)s",
        {"schema": schema},
    )
    live: dict[str, set[str]] = {}
    for row in cur.fetchall():
        live.setdefault(row["TABLE_NAME"], set()).add(row["COLUMN_NAME"])
    return live


def check_drift(
    client: SnowflakeClient, index: IndexDoc, tables: dict[str, TableDoc]
) -> DriftResult:
    result = DriftResult()
    live = _live_columns(client, index.database, index.schema_name)

    documented_names = {t.name for t in index.tables}
    for name in documented_names:
        if name not in live:
            result.errors.append(f"Documented table {name} not found in Snowflake.")

    for name in live:
        if name not in documented_names:
            result.warnings.append(f"Table {name} exists in Snowflake but is not documented in index.yaml.")

    for name, table_doc in tables.items():
        if name not in live:
            continue  # already reported above
        live_cols = live[name]
        documented_cols = {c.name for c in table_doc.columns}
        for col in documented_cols:
            if col not in live_cols:
                result.errors.append(f"Documented column {name}.{col} not found in Snowflake.")
        for col in live_cols:
            if col not in documented_cols:
                result.warnings.append(f"Column {name}.{col} exists in Snowflake but is not documented.")

    return result
